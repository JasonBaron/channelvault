"""all playlist API views"""

import re
import uuid

from channel.src.admission import excluded_ids
from common.serializers import (
    AsyncTaskResponseSerializer,
    ErrorResponseSerializer,
)
from common.src.env_settings import EnvironmentSettings
from common.src.es_connect import ElasticWrap
from common.src.file_paths import indexed_video
from common.views_base import AdminWriteOnly, ApiBaseView
from drf_spectacular.utils import OpenApiResponse, extend_schema
from playlist.management_api import apply_visibility
from playlist.models import PlaylistResume
from playlist.serializers import (
    PlaylistBulkAddSerializer,
    PlaylistChannelQuerySerializer,
    PlaylistChannelsSerializer,
    PlaylistCustomPostSerializer,
    PlaylistDeleteQuerySerializer,
    PlaylistListCustomPostSerializer,
    PlaylistListQuerySerializer,
    PlaylistListSerializer,
    PlaylistSerializer,
    PlaylistSingleUpdate,
    ResumeSerializer,
)
from playlist.src.index import YoutubePlaylist
from playlist.src.query_building import QueryBuilder
from requests.exceptions import RequestException
from rest_framework.response import Response
from task.tasks import extrac_dl, subscribe_to
from user.src.user_config import UserConfig


def add_saved_upload_dates(playlists):
    """Look up saved dates once per page when publication is unknown."""
    filters = {}
    for index, playlist in enumerate(playlists):
        if playlist.get("playlist_published"):
            continue
        ids = [
            entry["youtube_id"]
            for entry in playlist.get("playlist_entries") or []
            if entry.get("downloaded") and entry.get("youtube_id")
        ]
        if ids:
            filters[str(index)] = {"ids": {"values": ids}}
    if not filters:
        return

    metric = {"field": "published", "format": "strict_date"}
    query = {
        "size": 0,
        "query": {"range": {"published": {"gt": 0}}},
        "aggs": {
            "ranges": {
                "filters": {"filters": filters},
                "aggs": {
                    "first": {"min": metric},
                    "last": {"max": metric},
                },
            }
        },
    }
    try:
        result, code = ElasticWrap("ta_video/_search").get(
            data=query, timeout=3, print_error=False
        )
    except RequestException:
        return
    if (
        code != 200
        or result.get("timed_out")
        or result.get("_shards", {}).get("failed")
    ):
        return
    buckets = (
        result.get("aggregations", {}).get("ranges", {}).get("buckets", {})
    )
    for index in filters:
        bucket = buckets.get(index, {})
        first = bucket.get("first", {}).get("value_as_string")
        last = bucket.get("last", {}).get("value_as_string")
        if first and last:
            playlists[int(index)].update(
                first_saved_upload=first, last_saved_upload=last
            )


class PlaylistChannelsView(ApiBaseView):
    """List all indexed playlist owners regardless of subscription."""

    page_size = 250

    @extend_schema(
        parameters=[PlaylistChannelQuerySerializer],
        responses={200: PlaylistChannelsSerializer},
    )
    def get(self, request):
        params = PlaylistChannelQuerySerializer(data=request.query_params)
        params.is_valid(raise_exception=True)
        # Use stable IDs even when owners rename or share a display name.
        groups = {
            "size": self.page_size,
            "sources": [{"id": {"terms": {"field": "playlist_channel_id"}}}],
        }
        if cursor := params.validated_data.get("after"):
            groups["after"] = {"id": cursor}

        latest = {
            "size": 1,
            "_source": ["playlist_channel"],
            "sort": [{"playlist_last_refresh": "desc"}],
        }
        query = {
            "size": 0,
            "aggs": {
                "owners": {
                    "composite": groups,
                    "aggs": {"latest": {"top_hits": latest}},
                }
            },
        }
        unavailable = Response(
            {"error": "Could not load playlist channels."}, status=503
        )
        try:
            result, code = ElasticWrap("ta_playlist/_search").get(
                data=query, timeout=5
            )
        except RequestException:
            return unavailable
        if (
            code != 200
            or result.get("timed_out")
            or result.get("_shards", {}).get("failed")
        ):
            return unavailable
        owners = result.get("aggregations", {}).get("owners")
        if not owners or "buckets" not in owners:
            return unavailable
        channels = []
        for bucket in owners["buckets"]:
            cid = bucket["key"]["id"]
            if not cid:
                continue
            source = bucket["latest"]["hits"]["hits"][0]["_source"]
            channels.append(
                {"id": cid, "name": source.get("playlist_channel") or cid}
            )
        after = owners.get("after_key", {}).get("id")
        if len(owners["buckets"]) < groups["size"]:
            after = None
        return Response({"channels": channels, "after": after})


class PlaylistApiListView(ApiBaseView):
    """resolves to /api/playlist/
    GET: returns list of indexed playlists
    params:
    - channel:str=<channel-id> (repeat to match any selected channel)
    - subscribed: bool
    - type:enum=regular|custom
    POST: change subscribe state
    """

    search_base = "ta_playlist/_search/"
    permission_classes = [AdminWriteOnly]

    @extend_schema(
        responses={
            200: OpenApiResponse(PlaylistListSerializer()),
            400: OpenApiResponse(
                ErrorResponseSerializer(), description="Bad request"
            ),
        },
        parameters=[PlaylistListQuerySerializer],
    )
    def get(self, request):
        """get playlist list"""
        query_serializer = PlaylistListQuerySerializer(
            data=request.query_params
        )
        query_serializer.is_valid(raise_exception=True)
        validated_query = query_serializer.validated_data
        try:
            data = QueryBuilder(**validated_query).build_data()
        except ValueError as err:
            error = ErrorResponseSerializer({"error": str(err)})
            return Response(error.data, status=400)

        rules = apply_visibility(
            request.user, validated_query.get("visibility"), data
        )
        self.data = data
        self.get_document_list(request)
        if rules is not None:
            self.response["hidden_rules"] = rules

        if validated_query.get("counts"):
            add_counts(self.response["data"] or [])
        add_saved_upload_dates(self.response["data"] or [])
        response_serializer = PlaylistListSerializer(self.response)

        return Response(response_serializer.data)

    @extend_schema(
        request=PlaylistBulkAddSerializer(),
        responses={
            200: OpenApiResponse(AsyncTaskResponseSerializer()),
            400: OpenApiResponse(
                ErrorResponseSerializer(), description="Bad request"
            ),
        },
    )
    def post(self, request):
        """async subscribe to list of playlists"""
        data_serializer = PlaylistBulkAddSerializer(data=request.data)
        data_serializer.is_valid(raise_exception=True)
        validated_data = data_serializer.validated_data

        pending = [i["playlist_id"] for i in validated_data["data"]]
        if not pending:
            error = ErrorResponseSerializer({"error": "nothing to subscribe"})
            return Response(error.data, status=400)

        url_str = " ".join(pending)
        task = subscribe_to.delay(url_str, expected_type="playlist")

        message = {
            "message": "playlist subscribe task started",
            "task_id": task.id,
        }
        serializer = AsyncTaskResponseSerializer(message)

        return Response(serializer.data)


class PlaylistCustomApiListView(ApiBaseView):
    """resolves to /api/playlist/custom/
    POST: Create new custom playlist
    """

    search_base = "ta_playlist/_search/"
    permission_classes = [AdminWriteOnly]

    @extend_schema(
        request=PlaylistListCustomPostSerializer(),
        responses={
            200: OpenApiResponse(PlaylistSerializer()),
            400: OpenApiResponse(
                ErrorResponseSerializer(), description="Bad request"
            ),
        },
    )
    def post(self, request):
        """create new custom playlist"""
        serializer = PlaylistListCustomPostSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        validated_data = serializer.validated_data

        custom_name = validated_data["playlist_name"]
        playlist_id = f"TA_playlist_{uuid.uuid4()}"
        custom_playlist = YoutubePlaylist(playlist_id)
        custom_playlist.create(custom_name)

        response_serializer = PlaylistSerializer(custom_playlist.json_data)

        return Response(response_serializer.data)


class PlaylistCustomApiView(ApiBaseView):
    """resolves to /api/playlist/custom/<playlist_id>/
    POST: modify custom playlist
    """

    search_base = "ta_playlist/_doc/"
    permission_classes = [AdminWriteOnly]

    @extend_schema(
        request=PlaylistCustomPostSerializer(),
        responses={
            200: OpenApiResponse(PlaylistSerializer()),
            400: OpenApiResponse(
                ErrorResponseSerializer(), description="bad request"
            ),
            404: OpenApiResponse(
                ErrorResponseSerializer(), description="playlist not found"
            ),
        },
    )
    def post(self, request, playlist_id):
        """modify custom playlist"""
        data_serializer = PlaylistCustomPostSerializer(data=request.data)
        data_serializer.is_valid(raise_exception=True)
        validated_data = data_serializer.validated_data

        self.get_document(playlist_id)
        if not self.response:
            error = ErrorResponseSerializer({"error": "playlist not found"})
            return Response(error.data, status=404)

        if not self.response["playlist_type"] == "custom":
            error = ErrorResponseSerializer(
                {"error": f"playlist with ID {playlist_id} is not custom"}
            )
            return Response(error.data, status=400)

        action = validated_data.get("action")
        video_id = validated_data.get("video_id")

        playlist = YoutubePlaylist(playlist_id)
        if action == "create":
            try:
                playlist.add_video_to_playlist(video_id)
            except TypeError:
                error = ErrorResponseSerializer(
                    {"error": f"failed to add video {video_id} to playlist"}
                )
                return Response(error.data, status=400)
        else:
            hide = UserConfig(request.user.id).get_value("hide_watched")
            playlist.move_video(video_id, action, hide_watched=hide)

        response_serializer = PlaylistSerializer(playlist.json_data)

        return Response(response_serializer.data)


def missing_ids(states):
    if states is None:
        return None
    return [vid for vid, state in states.items() if state == "missing"]


def selected_entries(entries, data):
    ids = data.get("ids") if isinstance(data, dict) else None
    if not isinstance(ids, list) or not all(isinstance(i, str) for i in ids):
        return []
    wanted = set(ids)
    rows = [r for r in entries if r.get("youtube_id") in wanted]
    if {r["youtube_id"] for r in rows} != wanted:
        return []
    return rows


def playable(source, vid):
    """Only final, nonempty media at the indexed path can be played."""
    try:
        path = indexed_video(EnvironmentSettings.MEDIA_DIR, source, vid)
        return path.is_file() and path.stat().st_size > 0
    except (ValueError, OSError):
        return False


def sync_hit(expected, hit, states, paths):
    """Export only verified files. Explicit exclusions always win."""
    vid = expected["_id"]
    # Reindexed libraries expose aliases backed by ta_video_vN, etc.
    if not re.fullmatch(
        expected["_index"] + r"(?:_v[0-9]+)?", hit.get("_index", "")
    ):
        return False
    if not hit["found"] or states[vid] == "excluded":
        return True
    source = hit.get("_source")
    if not isinstance(source, dict):
        return False
    if expected["_index"] == "ta_video":
        if not playable(source, vid):
            return False
        paths[vid] = source["media_url"]
        states[vid] = "saved"
    elif source.get("status") == "ignore":
        states[vid] = "ignored"
    elif source.get("status") != "pending":
        return False
    elif states[vid] == "missing":
        states[vid] = "queued"
    return True


def apply_hit(expected, hit, states, watched, sync_paths=None):
    vid = expected["_id"]
    if (
        hit.get("_id") != vid
        or hit.get("error")
        or type(hit.get("found")) is not bool
    ):
        return False
    if sync_paths is not None:
        return sync_hit(expected, hit, states, sync_paths)
    if not hit["found"]:
        return True
    source = hit.get("_source") or {}
    if expected["_index"] == "ta_video":
        states[vid] = "saved"
        if watched is not None:
            if playable(source, vid):
                watched[vid] = bool(source.get("player", {}).get("watched"))
            else:
                states[vid] = "unavailable"
    elif states[vid] == "missing":
        pending = source.get("status") == "pending"
        states[vid] = "queued" if pending else "ignored"
    return True


def add_counts(playlists):
    """Deduplicate lookups across the page, count repeated slots per list."""
    entries = [r for p in playlists for r in p.get("playlist_entries") or []]
    watched = {}
    try:
        states = PlaylistMissingView.availability(
            entries, watched, saved_only=True
        )
    except RequestException:
        return
    if states is None:
        return
    for playlist in playlists:
        rows = playlist.get("playlist_entries") or []
        saved = [
            watched[r["youtube_id"]]
            for r in rows
            if r.get("youtube_id") in watched
        ]
        playlist["playlist_counts"] = {
            "downloaded": len(saved),
            "watched": sum(saved),
            "unwatched": len(saved) - sum(saved),
            "total": len(rows),
        }


class PlaylistMissingView(ApiBaseView):
    """Queue the indexed playlist once without changing its subscription."""

    search_base = "ta_playlist/_doc/"
    permission_classes = [AdminWriteOnly]

    @staticmethod
    def availability(
        entries, watched=None, *, saved_only=False, sync_paths=None
    ):
        # Queue admission uses indexed ownership even if a mount is offline.
        ids = list(
            dict.fromkeys(
                row["youtube_id"]
                for row in entries
                if isinstance(row, dict)
                and isinstance(row.get("youtube_id"), str)
                and re.fullmatch(r"[A-Za-z0-9_-]{11}", row["youtube_id"])
            )
        )
        skip = set() if saved_only else excluded_ids(ids)
        states = {vid: "excluded" if vid in skip else "missing" for vid in ids}
        indices = ("ta_video",) if saved_only else ("ta_video", "ta_download")
        path = "_mget?_source=status"
        if watched is not None or sync_paths is not None:
            path += ",player.watched,channel.channel_id,media_url"
        for start in range(0, len(ids), 500):
            end = start + 500
            docs = [
                {"_index": index, "_id": vid}
                for vid in ids[start:end]
                for index in indices
            ]
            result, status = ElasticWrap(path).post({"docs": docs})
            hits = result.get("docs", [])
            if status != 200 or len(hits) != len(docs):
                return None
            for expected, hit in zip(docs, hits):
                if not apply_hit(expected, hit, states, watched, sync_paths):
                    return None
        return states

    def get(self, request, playlist_id, video_id=None):
        """Check a single member while waiting for a download to finish."""
        if not video_id:
            return Response(status=405)
        try:
            self.get_document(playlist_id)
            if self.status_code != 200 or not self.response:
                return Response(status=404 if self.status_code == 404 else 503)
            rows = [
                r
                for r in self.response.get("playlist_entries") or []
                if r.get("youtube_id") == video_id
            ]
            if not rows:
                return Response(
                    {"error": "Video no longer in playlist."}, status=404
                )
            states = self.availability(rows, {})
        except RequestException:
            states = None
        if states is None:
            return Response(
                {"error": "Availability check failed."}, status=503
            )
        return Response({"availability": states.get(video_id, "unavailable")})

    @staticmethod
    def single(entries, vid, mode):
        if mode not in ("queue", "now"):
            return Response({"error": "Select a queue."}, status=400)
        rows = [r for r in entries if r.get("youtube_id") == vid]
        states = PlaylistMissingView.availability(rows)
        if states is None:
            raise RequestException
        state = states.get(vid)
        if state == "queued" and mode == "now":
            from download.src.queue_interact import PendingInteract
            from download.views import request_download

            item, code = PendingInteract(vid).get_item()
            if code != 200:
                raise RequestException
            return request_download(vid, item)
        if state != "missing":
            return Response(
                {
                    "error": "Unavailable or already "
                    + (state or "removed")
                    + ". Refresh the list."
                },
                status=409,
            )
        job = extrac_dl.delay(
            [{"type": "video", "url": vid, "vid_type": None}],
            auto_start=False,
            immediate=mode == "now",
        )
        return Response(
            {"task_id": job.id, "count": 1, "message": "Checking video."},
            status=202,
        )

    @extend_schema(
        request=None, responses={202: AsyncTaskResponseSerializer(), 204: None}
    )
    def post(self, request, playlist_id, video_id=None):
        """Check one member or all indexed entries across pages."""
        try:
            self.get_document(playlist_id)
            if self.status_code == 404:
                return Response({"error": "Playlist not found."}, status=404)
            if self.status_code != 200 or not self.response:
                return Response(
                    {"error": "Could not read playlist."}, status=503
                )
            if self.response.get("playlist_type") != "regular":
                return Response(
                    {"error": "Select a YouTube playlist."}, status=400
                )
            entries = self.response.get("playlist_entries") or []
            if video_id is not None:
                return self.single(
                    entries, video_id, request.query_params.get("mode")
                )
            return self.batch(entries, request)
        except RequestException:
            return self.queue(None)

    @classmethod
    def batch(cls, entries, request):
        mode = request.query_params.get("mode")
        if mode and mode != "selected":
            return Response({"error": "Invalid mode."}, status=400)
        if mode == "selected":
            subset = selected_entries(entries, request.data)
            if not subset:
                return Response(
                    {"error": "Check the selected videos."}, status=400
                )
            entries = subset
        states = cls.availability(entries)
        return cls.queue(states)

    @staticmethod
    def queue(states):
        ids = missing_ids(states)
        if ids is None:
            return Response(
                {"error": "Could not verify missing videos."}, status=503
            )
        if not ids:
            return Response(status=204)
        # The worker checks saved, queued, ignored and excluded IDs again
        # and applies the actual uploader's channel limit.
        job = extrac_dl.delay(
            [{"type": "video", "url": vid, "vid_type": None} for vid in ids],
            auto_start=False,
        )
        return Response(
            {
                "task_id": job.id,
                "message": "Checking missing videos.",
                "count": len(ids),
            },
            status=202,
        )


class PlaylistResumeView(ApiBaseView):
    """Update the viewer's bookmark without editing the shared playlist."""

    search_base = "ta_playlist/_doc/"

    @extend_schema(request=ResumeSerializer, responses={204: None})
    def post(self, request, playlist_id):
        serializer = ResumeSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        key = {"user": request.user, "playlist_id": playlist_id}
        previous = PlaylistResume.objects.filter(**key).first()
        if not previous or previous.bookmark["video"] != data["video"]:
            self.get_document(playlist_id)
            rows = self.response.get("playlist_entries") or []
            if not any(row.get("youtube_id") == data["video"] for row in rows):
                return Response(
                    {"error": "Video no longer in playlist."}, status=404
                )
        PlaylistResume.objects.update_or_create(
            **key, defaults={"bookmark": data}
        )
        return Response(status=204)

    @extend_schema(responses={204: None})
    def delete(self, request, playlist_id):
        PlaylistResume.objects.filter(
            user=request.user, playlist_id=playlist_id
        ).delete()
        return Response(status=204)


class PlaylistApiView(ApiBaseView):
    """resolves to /api/playlist/<playlist_id>/
    GET: returns metadata dict of playlist
    """

    search_base = "ta_playlist/_doc/"
    permission_classes = [AdminWriteOnly]
    valid_custom_actions = ["create", "remove", "up", "down", "top", "bottom"]

    @extend_schema(
        responses={
            200: OpenApiResponse(PlaylistSerializer()),
            404: OpenApiResponse(
                ErrorResponseSerializer(), description="playlist not found"
            ),
        },
    )
    def get(self, request, playlist_id):
        # pylint: disable=unused-argument
        """get playlist"""
        self.get_document(playlist_id)
        if not self.response:
            error = ErrorResponseSerializer({"error": "playlist not found"})
            return Response(error.data, status=404)

        self.response.pop("resume", None)
        if request.query_params.get("availability") == "1":
            bookmark = (
                PlaylistResume.objects.filter(
                    user=request.user, playlist_id=playlist_id
                )
                .values_list("bookmark", flat=True)
                .first()
            )
            if bookmark:
                self.response["resume"] = bookmark
            entries = self.response.get("playlist_entries") or []
            try:
                watched = {}
                states = PlaylistMissingView.availability(entries, watched)
            except RequestException:
                states = None
            if states is not None:
                for row in entries:
                    state = states.get(row["youtube_id"], "unavailable")
                    row.update(availability=state, downloaded=state == "saved")
                    if state == "saved":
                        row["watched"] = watched[row["youtube_id"]]
        add_saved_upload_dates([self.response])
        response_serializer = PlaylistSerializer(self.response)

        return Response(response_serializer.data)

    @extend_schema(
        request=PlaylistSingleUpdate(),
        responses={
            200: OpenApiResponse(PlaylistSerializer()),
            404: OpenApiResponse(
                ErrorResponseSerializer(), description="playlist not found"
            ),
        },
    )
    def post(self, request, playlist_id):
        """update subscribed state of playlist"""
        data_serializer = PlaylistSingleUpdate(data=request.data)
        data_serializer.is_valid(raise_exception=True)
        validated_data = data_serializer.validated_data

        self.get_document(playlist_id)
        if not self.response:
            error = ErrorResponseSerializer({"error": "playlist not found"})
            return Response(error.data, status=404)

        if self.response["playlist_type"] == "custom":
            error = ErrorResponseSerializer(
                {"error": f"playlist with ID {playlist_id} is custom"}
            )
            return Response(error.data, status=400)

        subscribed = validated_data.get("playlist_subscribed")
        sort_order = validated_data.get("playlist_sort_order")

        json_data = None
        if subscribed is not None:
            json_data = YoutubePlaylist(playlist_id).change_subscribe(
                new_subscribe_state=subscribed
            )

        if sort_order:
            json_data = YoutubePlaylist(playlist_id).change_sort_order(
                new_sort_order=sort_order
            )

        if not json_data:
            error = ErrorResponseSerializer(
                {"error": "expect playlist_subscribed or playlist_sort_order"}
            )
            return Response(error.data, status=400)

        response_serializer = PlaylistSerializer(json_data)
        return Response(response_serializer.data)

    @extend_schema(
        parameters=[PlaylistDeleteQuerySerializer],
        responses={
            204: OpenApiResponse(description="playlist deleted"),
        },
    )
    def delete(self, request, playlist_id):
        """delete playlist"""
        print(f"{playlist_id}: delete playlist")

        query_serializer = PlaylistDeleteQuerySerializer(
            data=request.query_params
        )
        query_serializer.is_valid(raise_exception=True)
        validated_query = query_serializer.validated_data

        delete_videos = validated_query.get("delete_videos", False)

        if delete_videos:
            YoutubePlaylist(playlist_id).delete_videos_playlist()
        else:
            YoutubePlaylist(playlist_id).delete_metadata()

        return Response(status=204)
