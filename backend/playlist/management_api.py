"""Personal visibility and administrator removal of imported playlists."""

import json

from common.src.es_connect import ElasticWrap
from common.views_base import AdminOnly, ApiBaseView
from django.core import signing
from playlist.models import HiddenPlaylist
from requests.exceptions import RequestException
from rest_framework import serializers
from rest_framework.exceptions import APIException, NotFound, ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

SALT = "remove-imported-playlist"


class CatalogError(APIException):
    status_code = 503
    default_detail = "Could not verify the catalog. Refresh and retry."


def imported(playlist_id):
    try:
        doc, code = ElasticWrap(f"ta_playlist/_doc/{playlist_id}").get()
    except (RequestException, ValueError) as exc:
        raise CatalogError from exc
    if code == 404:
        raise NotFound("Playlist no longer exists.")
    data = doc.get("_source") or {}
    if code != 200 or data.get("playlist_id") != playlist_id:
        raise CatalogError
    if data.get("playlist_type") != "regular":
        raise ValidationError("Choose an imported playlist.")
    return doc


def apply_visibility(user, mode, data):
    """Filter before pagination. Leave clients without a mode unchanged."""
    if not mode:
        return None
    rules = list(
        HiddenPlaylist.objects.filter(user=user)
        .order_by("label", "target")
        .values("kind", "target", "label")
    )
    if mode == "visible":
        exclude = []
        for kind, field in (
            ("playlist", "playlist_id"),
            ("channel", "playlist_channel_id"),
        ):
            ids = [r["target"] for r in rules if r["kind"] == kind]
            if ids:
                exclude.append({"terms": {field: ids}})
        if exclude:
            data["query"]["bool"]["must_not"] = exclude
    return rules


class VisibilityChange(serializers.Serializer):
    kind = serializers.ChoiceField(choices=["playlist", "channel"])
    target = serializers.SlugField(max_length=200)
    hide = serializers.BooleanField()
    playlist = serializers.SlugField(max_length=200, required=False)


class VisibilityView(ApiBaseView):
    """A user may hide an owner or playlist without changing subscriptions."""

    def post(self, request):
        params = VisibilityChange(data=request.data)
        params.is_valid(raise_exception=True)
        values = params.validated_data
        kind, target = values["kind"], values["target"]
        rules = HiddenPlaylist.objects.filter(user=request.user)
        if not values["hide"]:
            rules.filter(kind=kind, target=target).delete()
            return Response(status=204)
        if not values.get("playlist"):
            raise ValidationError("Select a playlist.")
        data = imported(values["playlist"])["_source"]
        field = "playlist_channel" if kind == "channel" else "playlist"
        if target != data.get(field + "_id"):
            raise ValidationError("Playlist changed. Refresh and retry.")
        name = "playlist_name" if kind == "playlist" else "playlist_channel"
        HiddenPlaylist.objects.update_or_create(
            user=request.user,
            kind=kind,
            target=target,
            defaults={"label": data.get(name) or target},
        )
        return Response(status=204)


def unlink_videos(pid):
    """Clear only this membership, including stale and repeated links."""
    result, code = ElasticWrap("ta_video/_update_by_query?refresh=true").post(
        {
            "query": {"term": {"playlist.keyword": pid}},
            "script": {
                "source": (
                    "ctx._source.playlist.removeAll("
                    "Collections.singleton(params.id))"
                ),
                "params": {"id": pid},
            },
        }
    )
    if (
        code != 200
        or result.get("failures")
        or result.get("timed_out")
        or result.get("version_conflicts")
        or "updated" not in result
    ):
        raise CatalogError


def remove_import(doc):
    data = doc["_source"]
    pid = data["playlist_id"]
    action = {
        "delete": {
            "_index": "ta_playlist",
            "_id": pid,
            "if_seq_no": doc["_seq_no"],
            "if_primary_term": doc["_primary_term"],
        }
    }
    # Keep the playlist available for retry if updating memberships fails.
    unlink_videos(pid)
    result, code = ElasticWrap("_bulk?refresh=true").post(
        data=json.dumps(action) + "\n", ndjson=True
    )
    if (
        code != 200
        or result.get("errors")
        or result["items"][0]["delete"]["status"] != 200
    ):
        raise CatalogError


class RemoveImportView(ApiBaseView):
    """No media deletion option is accepted on this endpoint."""

    permission_classes = [IsAuthenticated, AdminOnly]

    def post(self, request, playlist_id):
        if not isinstance(request.data, dict):
            raise ValidationError("Invalid action.")
        doc = imported(playlist_id)
        try:
            return self.review(request, doc)
        except signing.BadSignature:
            return Response(
                {"error": "Preview expired or data changed. Retry."},
                status=409,
            )
        except (
            CatalogError,
            RequestException,
            KeyError,
            IndexError,
            ValueError,
        ):
            return Response(
                {
                    "error": "Could not verify removal. Some playlist "
                    "links may have changed. Refresh and retry."
                },
                status=503,
            )

    @staticmethod
    def review(request, doc):
        data = doc["_source"]
        snapshot = [
            request.user.pk,
            data["playlist_id"],
            doc["_seq_no"],
            doc["_primary_term"],
        ]
        if request.data == {"action": "preview"}:
            entries = data.get("playlist_entries") or []
            return Response(
                {
                    "name": data["playlist_name"],
                    "subscribed": data.get("playlist_subscribed", False),
                    "entries": len(entries),
                    "saved": len(
                        {
                            e["youtube_id"]
                            for e in entries
                            if e.get("downloaded")
                        }
                    ),
                    "token": signing.dumps(snapshot, salt=SALT),
                }
            )
        token = request.data.get("token")
        if (
            request.data != {"action": "remove", "token": token}
            or not isinstance(token, str)
            or signing.loads(token, salt=SALT, max_age=300) != snapshot
        ):
            raise signing.BadSignature
        remove_import(doc)
        return Response(status=204)
