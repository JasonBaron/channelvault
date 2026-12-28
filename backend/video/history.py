"""Private playback history, independent of shared watched flags."""

from common.src.es_connect import ElasticWrap
from common.src.ta_redis import RedisArchivist
from common.views_base import ApiBaseView
from django.utils import timezone
from playlist.models import PlaylistResume
from rest_framework import serializers
from rest_framework.response import Response
from video.models import PlaybackHistory, PlexPlayback

PAGE_SIZE = 25


def playlist_sources(user, ids):
    """Use the actual last session. Infer older sessions only if unique."""
    sources = dict(
        PlaybackHistory.objects.filter(
            user=user, video_id__in=ids
        ).values_list("video_id", "playlist_id")
    )
    missing = set(ids) - sources.keys()
    if missing:
        # Keep numeric-looking video IDs as strings on SQLite.
        bookmarks = PlaylistResume.objects.filter(user=user).values_list(
            "bookmark", "playlist_id"
        )
        for bookmark, playlist in bookmarks:
            video = bookmark.get("video")
            if video in missing:
                sources[video] = playlist if video not in sources else ""
    return sources


def record(user, video, position, finished, playlist):
    PlaybackHistory.objects.update_or_create(
        user=user,
        video_id=video,
        defaults={
            "position": position,
            "finished": finished,
            "playlist_id": playlist,
            "dismissed": False,
            "last_played": timezone.now(),
        },
    )


def history_rows(user):
    """Merge personal observations without using shared watched flags."""
    rows = {
        video: (int(when.timestamp()) if when else 0, position, finished)
        for video, when, position, finished in PlaybackHistory.objects.filter(
            user=user
        ).values_list("video_id", "last_played", "position", "finished")
    }
    for item in RedisArchivist().list_items(f"{user.id}:progress:"):
        if item.get("youtube_id") and item.get("position"):
            rows.setdefault(
                item["youtube_id"],
                (0, item["position"], bool(item.get("watched"))),
            )
    for video, stamp, offset, plays in PlexPlayback.objects.filter(
        user=user
    ).values_list("video_id", "last_viewed", "offset_ms", "plays"):
        if not (offset or plays):
            continue
        if video not in rows or stamp > rows[video][0]:
            rows[video] = (stamp, offset / 1000, not offset)
    return sorted(rows.items(), key=lambda row: (-row[1][0], row[0]))


class HistoryQuery(serializers.Serializer):
    page = serializers.IntegerField(min_value=1, default=1)
    partial = serializers.BooleanField(default=False)


class PlaybackHistoryView(ApiBaseView):
    """One row per video with the viewer's most recent position."""

    def get(self, request):
        query = HistoryQuery(data=request.query_params)
        query.is_valid(raise_exception=True)
        start = (query.validated_data["page"] - 1) * PAGE_SIZE
        history = history_rows(request.user)
        if query.validated_data["partial"]:
            history = [row for row in history if not row[1][2]]
        end = start + PAGE_SIZE
        page = history[start:end]
        ids = [video for video, _ in page]
        if not ids:
            return Response({"items": [], "total": len(history)})
        result, code = ElasticWrap(
            "ta_video/_mget?_source=title,player.duration"
        ).post({"ids": ids})
        if code != 200 or any("error" in d for d in result.get("docs", [])):
            return Response({"error": "Cannot load history."}, status=503)
        docs = {d["_id"]: d["_source"] for d in result["docs"] if d["found"]}
        sources = playlist_sources(request.user, ids)
        items = []
        for video, (stamp, position, finished) in page:
            doc = docs.get(video, {})
            items.append(
                {
                    "id": video,
                    "title": doc.get("title", video),
                    "available": video in docs,
                    "last_played": stamp,
                    "position": position,
                    "duration": doc.get("player", {}).get("duration", 0),
                    "finished": finished,
                    "playlist": sources.get(video, ""),
                }
            )
        return Response(
            {
                "items": items,
                "total": len(history),
                "more": start + PAGE_SIZE < len(history),
            }
        )
