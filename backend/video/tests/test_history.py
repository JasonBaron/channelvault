"""Personal history, legacy progress and playlist continuity."""

# flake8: noqa: E402
import os
from unittest.mock import patch

import django
import pytest

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()

from playlist.models import PlaylistResume
from rest_framework.test import APIRequestFactory, force_authenticate
from video.history import PlaybackHistoryView, playlist_sources, record
from video.models import PlaybackHistory, PlexPlayback
from video.src.query_building import QueryBuilder
from video.views import VideoProgressView

pytestmark = pytest.mark.django_db
VIDEO = "11111111111"
OTHER = "22222222222"


@pytest.fixture
def viewer(django_user_model):
    return django_user_model.objects.create(name="viewer")


def request(user, method, data=None):
    req = getattr(APIRequestFactory(), method)("/", data or {}, format="json")
    force_authenticate(req, user=user)
    if method == "get":
        return PlaybackHistoryView.as_view()(req)
    return VideoProgressView.as_view()(req, video_id=VIDEO)


def test_hide_only_then_resume(viewer, django_user_model):
    other = django_user_model.objects.create(name="other")
    mark = PlaylistResume.objects.create(
        user=viewer,
        playlist_id="PL1",
        bookmark={"video": VIDEO, "seconds": 31},
    )
    saved = dict(
        youtube_id=VIDEO,
        position=31,
        watched=False,
        duration=200,
        duration_str="3m 20s",
    )

    with patch("video.views.RedisArchivist") as redis, patch(
        "video.src.query_building.RedisArchivist", redis
    ), patch("video.views.WatchState") as watch:
        redis.return_value.get_message_dict.return_value = saved.copy()
        redis.return_value.list_items.return_value = [saved]
        assert request(viewer, "patch").status_code == 204
        assert request(viewer, "patch").status_code == 204
        redis.return_value.del_message.assert_not_called()
        redis.return_value.set_message.assert_not_called()
        watch.assert_not_called()
        row = PlaybackHistory.objects.get(user=viewer)
        assert (
            row.position == 31 and row.dismissed and row.playlist_id == "PL1"
        )
        mark.refresh_from_db()
        assert mark.bookmark["seconds"] == 31
        assert QueryBuilder(viewer.id).parse_watch("continue") is None
        assert QueryBuilder(other.id).parse_watch("continue")

        def load_video(view, _video_id):
            view.response = {"player": saved.copy()}

        with patch.object(VideoProgressView, "get_document", load_video):
            response = request(
                viewer, "post", {"playlist_id": "PL1", "position": 42.25}
            )
        assert response.status_code == 200
        row.refresh_from_db()
        assert row.position == 42.25 and not row.dismissed
        assert QueryBuilder(viewer.id).parse_watch("continue")


def test_source_never_guesses_between_playlists(viewer):
    for playlist in ("PL1", "PL2"):
        PlaylistResume.objects.create(
            user=viewer, playlist_id=playlist, bookmark={"video": VIDEO}
        )
    assert not playlist_sources(viewer, [VIDEO])[VIDEO]
    record(viewer, VIDEO, 25, False, "PL2")
    assert playlist_sources(viewer, [VIDEO])[VIDEO] == "PL2"
    record(viewer, VIDEO, 50, False, "")
    assert not playlist_sources(viewer, [VIDEO])[VIDEO]


def test_private_history_and_plex(viewer, django_user_model):
    other = django_user_model.objects.create(name="other")
    record(other, "33333333333", 10, False, "")
    record(viewer, VIDEO, 30, True, "PL1")
    PlexPlayback.objects.create(user=viewer, video_id=OTHER, offset_ms=12500)
    with patch("video.history.RedisArchivist") as redis, patch(
        "video.history.ElasticWrap"
    ) as es:
        redis.return_value.list_items.return_value = [
            {"youtube_id": "44444444444", "position": 19}
        ]
        es.return_value.post.return_value = (
            {
                "docs": [
                    {"_id": VIDEO, "found": True, "_source": {"title": "One"}},
                    {"_id": OTHER, "found": False},
                ]
            },
            200,
        )
        data = request(viewer, "get").data
        assert data["total"] == 3
        assert data["items"][0]["finished"]
        assert data["items"][0]["playlist"] == "PL1"
        partial = request(viewer, "get", {"partial": True}).data
        assert partial["total"] == 2
        assert partial["items"][0]["position"] == 12.5
        assert not partial["items"][0]["available"]
        assert request(viewer, "get", {"page": 0}).status_code == 400
