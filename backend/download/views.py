"""all download API views"""

import re

from channel.src import admission
from common.serializers import (
    AsyncTaskResponseSerializer,
    ErrorResponseSerializer,
)
from common.src.es_connect import ElasticWrap
from common.src.search_processor import SearchProcess
from common.views_base import AdminOnly, ApiBaseView
from download.serializers import (
    AddToDownloadListSerializer,
    AddToDownloadQuerySerializer,
    BulkUpdateDowloadDataSerializer,
    BulkUpdateDowloadQuerySerializer,
    DownloadAggsSerializer,
    DownloadItemSerializer,
    DownloadListQuerySerializer,
    DownloadListQueueDeleteQuerySerializer,
    DownloadListSerializer,
    DownloadQueueItemUpdateSerializer,
    ScheduledOrderSerializer,
    UpNextEditSerializer,
    WaitingGroupSerializer,
)
from download.src import scheduled
from download.src.channel_order import remember_request, subscribed_videos
from download.src.download_now import DownloadRun
from download.src.queue_interact import PendingInteract
from download.src.verification import VerificationGate
from drf_spectacular.utils import OpenApiResponse, extend_schema
from requests import RequestException
from rest_framework.response import Response
from task.src.download_window import download_window
from task.tasks import download_pending, extrac_dl


class DownloadApiListView(ApiBaseView):
    """resolves to /api/download/
    GET: returns latest videos in the download queue
    POST: add a list of videos to download queue
    DELETE: remove items based on query filter
    """

    search_base = "ta_download/_search/"
    valid_filter = ["pending", "ignore"]
    permission_classes = [AdminOnly]

    @extend_schema(
        responses={
            200: OpenApiResponse(DownloadListSerializer()),
        },
        parameters=[DownloadListQuerySerializer()],
    )
    def get(self, request):
        """get download queue list"""
        schedule = scheduled.read()
        self.data.update(
            {
                "sort": scheduled.sort(schedule)
                + [
                    {"auto_start": {"order": "desc"}},
                    {"timestamp": {"order": "asc"}},
                    "youtube_id",
                ],
            }
        )

        serializer = DownloadListQuerySerializer(data=request.query_params)
        serializer.is_valid(raise_exception=True)
        validated_data = serializer.validated_data

        must_list = []
        query_filter = validated_data.get("filter")
        if query_filter:
            must_list.append({"term": {"status": {"value": query_filter}}})

        filter_channel = validated_data.get("channel")
        if filter_channel:
            must_list.append(
                {"term": {"channel_id": {"value": filter_channel}}}
            )

        vid_type_filter = validated_data.get("vid_type")
        if vid_type_filter:
            must_list.append(
                {"term": {"vid_type": {"value": vid_type_filter}}}
            )

        search_query = validated_data.get("q")
        if search_query:
            must_list.append({"match_phrase_prefix": {"title": search_query}})

        if validated_data.get("error") is not None:
            operator = "must" if validated_data["error"] else "must_not"
            must_list.append(
                {"bool": {operator: [{"exists": {"field": "message"}}]}}
            )

        self.data["query"] = {"bool": {"must": must_list}}

        self.get_document_list(request)
        window = download_window()
        self.response["scheduled"] = schedule
        self.response["window"] = window
        if window and window["open"]:
            self.response["verification"] = VerificationGate(window).status()
        items = self.response.get("data", [])
        self.response["up_next"] = self._up_next(items)
        pending = {
            item["youtube_id"]: item
            for item in items
            if item.get("status") == "pending" and not item.get("message")
        }
        for video in subscribed_videos(list(pending)):
            pending[video]["playlist_priority"] = True
        serializer = DownloadListSerializer(self.response)

        return Response(serializer.data)

    @staticmethod
    def _load_missing(positions, rows):
        complete = True
        missing = [vid for vid in positions if vid not in rows]
        for start in range(0, len(missing), 500):
            end = start + 500
            ids = missing[start:end]
            query = {"size": len(ids), "query": {"ids": {"values": ids}}}
            try:
                result, status = ElasticWrap("ta_download/_search").get(
                    data=query
                )
            except RequestException:
                complete = False
                break
            if (
                status != 200
                or result.get("timed_out")
                or result.get("_shards", {}).get("failed")
            ):
                complete = False
                break
            for row in SearchProcess(result).process() or []:
                if row.get("status") == "pending":
                    rows[row["youtube_id"]] = row
        return complete

    @staticmethod
    def _up_next(items):
        """Resolve only off-page manual requests, preserving worker order."""
        positions = DownloadRun().positions()
        rows = {row["youtube_id"]: row for row in items}
        complete = DownloadApiListView._load_missing(positions, rows)
        if not complete:
            # Keep the original badges, never promote a partial list to #1.
            admission.annotate(items)
            for row in items:
                if (
                    row["status"] == "pending"
                    and row["youtube_id"] in positions
                ):
                    row["now_position"] = positions[row["youtube_id"]]
            return []
        admission.annotate(list(rows.values()))
        waiting = []
        for vid in positions:
            row = rows.get(vid)
            if row and row.get("status") == "pending":
                row["now_position"] = len(waiting) + 1
                waiting.append(row)
        return waiting

    @staticmethod
    @extend_schema(
        request=AddToDownloadListSerializer(),
        parameters=[AddToDownloadQuerySerializer()],
        responses={
            200: OpenApiResponse(
                AsyncTaskResponseSerializer(),
                description="New async task started",
            ),
            400: OpenApiResponse(
                ErrorResponseSerializer(), description="Bad request"
            ),
        },
    )
    def post(request):
        """add list of videos to download queue"""
        data_serializer = AddToDownloadListSerializer(data=request.data)
        data_serializer.is_valid(raise_exception=True)
        validated_data = data_serializer.validated_data

        query_serializer = AddToDownloadQuerySerializer(
            data=request.query_params
        )
        query_serializer.is_valid(raise_exception=True)
        validated_query = query_serializer.validated_data

        auto_start = validated_query.get("autostart")
        flat = validated_query.get("flat", False)
        force = validated_query.get("force", False)
        print(f"auto_start: {auto_start}, flat: {flat}, force: {force}")
        to_add = validated_data["data"]

        pending = [i["youtube_id"] for i in to_add if i["status"] == "pending"]
        url_str = " ".join(pending)
        print(f"url_str: {url_str}")
        task = extrac_dl.delay(
            url_str, auto_start=auto_start, flat=flat, force=force
        )

        message = {
            "message": "add to queue task started",
            "task_id": task.id,
        }
        response_serializer = AsyncTaskResponseSerializer(message)

        return Response(response_serializer.data)

    @staticmethod
    @extend_schema(
        request=BulkUpdateDowloadDataSerializer(),
        parameters=[BulkUpdateDowloadQuerySerializer()],
        responses={204: OpenApiResponse(description="Status updated")},
    )
    def patch(request):
        """bulk update status"""
        data_serializer = BulkUpdateDowloadDataSerializer(data=request.data)
        data_serializer.is_valid(raise_exception=True)
        validated_data = data_serializer.validated_data

        new_status = validated_data["status"]

        query_serializer = BulkUpdateDowloadQuerySerializer(
            data=request.query_params
        )
        query_serializer.is_valid(raise_exception=True)
        validated_query = query_serializer.validated_data
        status_filter = validated_query.get("filter")

        PendingInteract(status=status_filter).update_bulk(
            channel_id=validated_query.get("channel"),
            vid_type=validated_query.get("vid_type"),
            new_status=validated_data["status"],
            error=validated_query.get("error"),
        )

        if new_status == "ignore":
            scheduled.prune()
        if new_status == "priority":
            download_pending.delay(auto_only=True)

        return Response(status=204)

    @extend_schema(
        parameters=[DownloadListQueueDeleteQuerySerializer()],
        responses={
            204: OpenApiResponse(description="Download items deleted"),
            400: OpenApiResponse(
                ErrorResponseSerializer(), description="Bad request"
            ),
        },
    )
    def delete(self, request):
        """bulk delete download queue items by filter"""
        serializer = DownloadListQueueDeleteQuerySerializer(
            data=request.query_params
        )
        serializer.is_valid(raise_exception=True)
        validated_query = serializer.validated_data

        query_filter = validated_query["filter"]
        channel = validated_query.get("channel")
        vid_type = validated_query.get("vid_type")
        message = f"delete queue by status: {query_filter}"
        if channel:
            message += f" - filter by channel: {channel}"
        if vid_type:
            message += f" - filter by vid_type: {vid_type}"

        print(message)
        PendingInteract(status=query_filter).delete_bulk(
            channel_id=channel, vid_type=vid_type
        )
        scheduled.prune()

        return Response(status=204)


def request_download(video_id, item):
    if item.get("status") != "pending" or item.get("youtube_id") != video_id:
        return Response({"error": "Video is no longer pending."}, status=409)
    gate = VerificationGate.current()
    if gate and gate.status():
        return Response(
            {"error": "Waiting for YouTube verification."}, status=409
        )
    run = DownloadRun()
    status = run.request(video_id)
    if status == "requested":
        try:
            download_pending.apply_async(
                kwargs={"single_id": video_id}, task_id=run.job
            )
        except Exception:
            run.release()
            raise
    messages = {
        "requested": "Download requested",
        "active": "Already downloading",
        "queued": "Queued after the current download",
    }
    return Response(
        {
            "task_id": run.job,
            "status": status,
            "message": messages[status],
        },
        status=202,
    )


class ImmediateVideoView(ApiBaseView):
    """Start one known video or ask the worker to admit only that ID."""

    permission_classes = [AdminOnly]

    @extend_schema(
        request=None,
        responses={
            202: AsyncTaskResponseSerializer(),
            409: ErrorResponseSerializer(),
        },
    )
    def post(self, request, video_id):
        if not re.fullmatch(r"[A-Za-z0-9_-]{11}", video_id):
            return Response({"error": "Invalid video ID."}, status=400)
        try:
            doc, code = ElasticWrap(f"ta_video/_doc/{video_id}").get(
                print_error=False
            )
            if code == 200:
                return Response(
                    {"error": "Already in the library."}, status=409
                )
            if code != 404 or doc.get("found") is not False:
                raise RequestException
            item, code = PendingInteract(video_id).get_item()
            if code == 200:
                return self.start_pending(video_id, item)
            if code != 404:
                raise RequestException
        except RequestException:
            return Response(
                {"error": "Cannot verify the library or queue."}, status=503
            )
        if admission.excluded_ids([video_id]):
            return Response({"error": admission.EXCLUDED}, status=409)
        job = extrac_dl.delay(
            [{"type": "video", "url": video_id, "vid_type": None}],
            auto_start=False,
            immediate=True,
        )
        return Response(
            {
                "task_id": job.id,
                "message": "Checking availability for immediate download.",
            },
            status=202,
        )

    @staticmethod
    def start_pending(video_id, item):
        if (
            item.get("status") != "pending"
            or item.get("youtube_id") != video_id
        ):
            return Response(
                {"error": "Check this video in Downloads."}, status=409
            )
        cap = admission.limits().get(item.get("channel_id"))
        if reason := admission.blocked(item, cap, reserve=True):
            return Response({"error": reason}, status=409)
        return request_download(video_id, item)


class DownloadApiView(ApiBaseView):
    """resolves to /api/download/<video_id>/
    GET: returns metadata dict of an item in the download queue
    PATCH: edit a waiting Download now selection
    POST: update status of item to pending or ignore
    DELETE: forget from download queue
    """

    search_base = "ta_download/_doc/"
    valid_status = ["pending", "ignore", "ignore-force", "priority", "now"]
    permission_classes = [AdminOnly]

    @extend_schema(
        responses={
            200: OpenApiResponse(DownloadItemSerializer()),
            404: OpenApiResponse(
                ErrorResponseSerializer(),
                description="Download item not found",
            ),
        },
    )
    def get(self, request, video_id):
        # pylint: disable=unused-argument
        """get download queue item"""
        self.get_document(video_id)
        if not self.response:
            error = ErrorResponseSerializer(
                {"error": "Download item not found"}
            )
            return Response(error.data, status=404)

        response_serializer = DownloadItemSerializer(self.response)

        return Response(response_serializer.data, status=self.status_code)

    @extend_schema(
        request=UpNextEditSerializer(),
        responses={204: None, 409: ErrorResponseSerializer()},
    )
    def patch(self, request, video_id):
        """Leave the regular queue and active transfer untouched."""
        edit = UpNextEditSerializer(data=request.data)
        edit.is_valid(raise_exception=True)
        if not DownloadRun().edit_waiting(video_id, **edit.validated_data):
            return Response(
                {"error": "Up next changed. Check the updated order."},
                status=409,
            )
        return Response(status=204)

    @extend_schema(
        request=DownloadQueueItemUpdateSerializer(),
        responses={
            202: OpenApiResponse(AsyncTaskResponseSerializer()),
            409: OpenApiResponse(ErrorResponseSerializer()),
            200: OpenApiResponse(
                DownloadQueueItemUpdateSerializer(),
                description="Download item update",
            ),
            400: OpenApiResponse(
                ErrorResponseSerializer(), description="Bad request"
            ),
            404: OpenApiResponse(
                ErrorResponseSerializer(),
                description="Download item not found",
            ),
        },
    )
    def post(self, request, video_id):
        """post to video to change status"""
        data_serializer = DownloadQueueItemUpdateSerializer(data=request.data)
        data_serializer.is_valid(raise_exception=True)
        validated_data = data_serializer.validated_data
        item_status = validated_data["status"]

        if item_status == "ignore-force":
            extrac_dl.delay(video_id, status="ignore")
            return Response(data_serializer.data)

        item, status_code = PendingInteract(video_id).get_item()
        if status_code == 404:
            error = ErrorResponseSerializer(
                {"error": "Download item not found"}
            )
            return Response(error.data, status=404)

        if item_status in ("now", "priority", "pending"):
            cap = admission.limits().get(item.get("channel_id"))
            if reason := admission.blocked(item, cap, reserve=True):
                return Response({"error": reason}, status=409)

        if item_status == "now":
            return request_download(video_id, item)
        print(f"{video_id}: change status to {item_status}")
        handler = PendingInteract(video_id, item_status)
        if (
            item_status in ("priority", "pending")
            and item.get("status") == "ignore"
        ):
            with admission.admit([item]) as (accepted, _):
                if not accepted:
                    return Response(
                        {"error": "Video excluded or channel full."},
                        status=409,
                    )
                handler.update_status()
        else:
            handler.update_status()
        scheduled.discard(video_id)
        if item_status == "priority":
            remember_request(video_id)
            download_pending.delay(auto_only=True)

        return Response(data_serializer.data)

    @staticmethod
    @extend_schema(
        responses={
            204: OpenApiResponse(description="delete download item"),
            404: OpenApiResponse(
                ErrorResponseSerializer(),
                description="Download item not found",
            ),
        },
    )
    def delete(request, video_id):
        # pylint: disable=unused-argument
        """delete single video from queue"""
        print(f"{video_id}: delete from queue")
        PendingInteract(video_id).delete_item()
        scheduled.discard(video_id)

        return Response(status=204)


class DownloadAggsApiView(ApiBaseView):
    """resolves to /api/download/aggs/
    GET: get download aggregations
    """

    search_base = "ta_download/_search"
    valid_filter_view = ["ignore", "pending"]

    @extend_schema(
        parameters=[DownloadListQueueDeleteQuerySerializer()],
        responses={
            200: OpenApiResponse(DownloadAggsSerializer()),
            400: OpenApiResponse(
                ErrorResponseSerializer(), description="bad request"
            ),
        },
    )
    def get(self, request):
        """get aggs"""
        serializer = DownloadListQueueDeleteQuerySerializer(
            data=request.query_params
        )
        serializer.is_valid(raise_exception=True)
        validated_query = serializer.validated_data

        filter_view = validated_query.get("filter")
        if filter_view:
            if filter_view not in self.valid_filter_view:
                message = f"invalid filter: {filter_view}"
                return Response({"message": message}, status=400)

            self.data.update(
                {
                    "query": {"term": {"status": {"value": filter_view}}},
                }
            )

        self.data.update(
            {
                "aggs": {
                    "channel_downloads": {
                        "multi_terms": {
                            "size": 30,
                            "terms": [
                                {"field": "channel_name.keyword"},
                                {"field": "channel_id"},
                            ],
                            "order": {"_count": "desc"},
                        }
                    }
                }
            }
        )
        self.get_aggs()
        serializer = DownloadAggsSerializer(self.response["channel_downloads"])

        return Response(serializer.data)


class ScheduledOrderView(ApiBaseView):
    """Edit regular order without starting a job or changing a window."""

    permission_classes = [AdminOnly]

    @extend_schema(request=WaitingGroupSerializer(), responses={204: None})
    def patch(self, request):
        serializer = WaitingGroupSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        run = DownloadRun()
        if data["action"] in ("up", "down"):
            positions = run.positions()
            rows = {}
            if not DownloadApiListView._load_missing(positions, rows):
                return Response({"error": "Check Up next again."}, status=503)
            data.update(snapshot=list(positions), visible=set(rows))
        if not run.edit_group(**data):
            return Response({"error": "Up next changed."}, status=409)
        return Response(status=204)

    @extend_schema(request=ScheduledOrderSerializer(), responses={204: None})
    def post(self, request):
        serializer = ScheduledOrderSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        ids = data["ids"]
        query = {
            "bool": {
                "filter": [
                    {"ids": {"values": ids}},
                    {"term": {"status": "pending"}},
                ],
                "must_not": [{"exists": {"field": "message"}}],
            }
        }
        result = scheduled.channel_order.search(
            {"query": query, "size": len(ids), "_source": False}
        )
        found = {row["_id"] for row in result["hits"]["hits"]}
        if found != set(ids) or not scheduled.edit(**data):
            return Response(
                {"error": "Queue changed. Refresh and retry."}, status=409
            )
        return Response(status=204)
