"""Read-only playlist snapshots for external media servers."""

from collections import Counter

from common.src.es_connect import ElasticWrap
from common.src.file_paths import media_id
from common.views_base import ApiBaseView
from django.db.models import Q
from django.utils.decorators import method_decorator
from django.views.decorators.cache import never_cache
from drf_spectacular.utils import extend_schema
from playlist.management_api import CatalogError
from playlist.models import HiddenPlaylist
from playlist.views import PlaylistMissingView
from requests.exceptions import RequestException
from rest_framework import serializers
from rest_framework.exceptions import NotFound
from rest_framework.response import Response


class SyncEntry(serializers.Serializer):
    position = serializers.IntegerField()
    youtube_id = serializers.CharField()
    media_path = serializers.CharField()


class Snapshot(serializers.Serializer):
    playlist_id = serializers.CharField()
    playlist_name = serializers.CharField()
    entries = SyncEntry(many=True)
    omitted = serializers.DictField(child=serializers.IntegerField())


def visible_playlist(user, pid):
    doc, status = ElasticWrap(f"ta_playlist/_doc/{media_id(pid)}").get()
    if status == 404:
        raise NotFound()
    source = doc.get("_source") or {}
    if status != 200 or source.get("playlist_id") != pid:
        raise CatalogError
    hidden = Q(kind="playlist", target=pid)
    if owner := source.get("playlist_channel_id"):
        hidden |= Q(kind="channel", target=owner)
    if HiddenPlaylist.objects.filter(hidden, user=user).exists():
        raise NotFound()
    return source


def snapshot(playlist):
    rows = playlist.get("playlist_entries")
    if not isinstance(rows, list) or not playlist.get("playlist_name"):
        raise CatalogError
    paths = {}
    states = PlaylistMissingView.availability(rows, sync_paths=paths)
    if states is None:
        raise CatalogError
    # The stored array already reflects reverse order and custom edits.
    # Deduplicate lookups, never occurrences in the exported playlist.
    entries = []
    omitted = Counter()
    for position, row in enumerate(rows, 1):
        vid = row.get("youtube_id")
        if vid not in states:
            raise CatalogError
        if states[vid] == "saved":
            entries.append(
                dict(position=position, youtube_id=vid, media_path=paths[vid])
            )
        else:
            omitted[states[vid]] += 1
    return dict(
        playlist_id=playlist["playlist_id"],
        playlist_name=playlist["playlist_name"],
        entries=entries,
        omitted=dict(omitted),
    )


@method_decorator(never_cache, name="dispatch")
class PlaylistSyncView(ApiBaseView):
    """Return the complete ordered list of eligible local members."""

    @extend_schema(responses={200: Snapshot, 404: None, 503: None})
    def get(self, request, playlist_id):
        try:
            data = snapshot(visible_playlist(request.user, playlist_id))
        except (
            RequestException,
            ValueError,
            AttributeError,
            TypeError,
        ) as exc:
            raise CatalogError from exc
        return Response(Snapshot(data).data)
