"""Progress, replay and playlist navigation for a single viewer."""

# flake8: noqa: E402
import os
from types import SimpleNamespace
from unittest.mock import Mock, patch

import django
import pytest

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()

from video import views

VIDEO = "abcdefghijk"


@pytest.mark.parametrize(
    "position,prior,watched",
    [
        (5, False, False),
        (89, False, False),
        (90, False, True),
        (20, True, True),
        (99, True, True),
    ],
)
def test_progress_expiry_and_watched_transition(position, prior, watched):
    viewer = SimpleNamespace(id=17)
    request = SimpleNamespace(
        user=viewer, data={"position": position, "playlist_id": "PLone"}
    )
    view = views.VideoProgressView()
    view.get_document = Mock()
    view.response = {
        "player": {"duration": 100, "duration_str": "1:40", "watched": prior}
    }
    key = f"17:progress:{VIDEO}"
    with patch.object(views, "RedisArchivist") as redis, patch.object(
        views, "WatchState"
    ) as state, patch.object(views, "record") as history:
        cache = redis.return_value
        response = view.post(request, VIDEO)
        assert response.data["watched"] is watched
        if watched and not prior:
            state.assert_called_once_with(VIDEO, True, 17)
            state.return_value.change.assert_called_once_with()
        else:
            state.assert_not_called()
        if position <= 5:
            cache.set_message.assert_not_called()
            history.assert_not_called()
        else:
            cache.set_message.assert_called_once()
            assert cache.set_message.call_args.args[0] == key
            assert cache.set_message.call_args.args[1]["position"] == position
            finished = position >= 90
            assert cache.set_message.call_args.args[1]["watched"] is finished
            assert cache.set_message.call_args.kwargs["expire"] == (
                60 if finished else False
            )
            history.assert_called_once_with(
                viewer, VIDEO, position, position >= 90, "PLone"
            )


def test_end_without_position_clears_stale_replay_for_this_viewer():
    viewer = SimpleNamespace(id=17)
    request = SimpleNamespace(user=viewer, data={"ended": True})
    view = views.VideoProgressView()
    view.get_document = Mock()
    view.response = {
        "player": {"duration": 100, "duration_str": "1:40", "watched": True}
    }
    with patch.object(views, "RedisArchivist") as redis, patch.object(
        views, "record"
    ) as history:
        assert view.post(request, VIDEO).data["watched"]
        redis.return_value.del_message.assert_called_once_with(
            f"17:progress:{VIDEO}"
        )
        history.assert_called_once_with(viewer, VIDEO, 0, True, "")


def test_clear_only_viewers_own_progress():
    request = SimpleNamespace(user=SimpleNamespace(id=23))
    with patch.object(views, "RedisArchivist") as cache:
        assert (
            views.VideoProgressView().delete(request, VIDEO).status_code == 204
        )
        cache.return_value.del_message.assert_called_once_with(
            f"23:progress:{VIDEO}"
        )


@pytest.mark.parametrize(
    "view_type,method",
    [
        (views.VideoApiView, "get"),
        (views.VideoProgressView, "post"),
        (views.VideoApiNavView, "get"),
    ],
)
def test_missing_video_never_records_progress(view_type, method):
    view = view_type()
    view.get_document = Mock()
    view.status_code = 404
    with patch.object(views, "RedisArchivist") as cache, patch.object(
        views, "record"
    ) as history:
        result = getattr(view, method)(
            SimpleNamespace(user=SimpleNamespace(id=3), data={"position": 42}),
            VIDEO,
        )
        assert result.status_code == 404
        cache.assert_not_called()
        history.assert_not_called()


def test_navigation_skips_unavailable_playlist_and_preserves_neighbors():
    view = views.VideoApiNavView()
    view.get_document = Mock()
    following = {
        "youtube_id": "12345678901",
        "title": "Next",
        "uploader": "a",
        "idx": 1,
        "downloaded": True,
        "vid_thumb": "thumb",
    }
    nav = {
        "playlist_meta": {
            "current_idx": 0,
            "playlist_id": "visible",
            "playlist_name": "Set",
            "playlist_channel": "user",
        },
        "playlist_previous": None,
        "playlist_next": following,
    }
    with patch.object(views, "YoutubePlaylist") as playlist:
        assert view.get(None, VIDEO).data == []
        playlist.assert_not_called()
        view.response = {"playlist": ["missing", "visible"]}
        present = Mock(nav=nav)
        playlist.side_effect = [Mock(nav=None), present]
        assert view.get(None, VIDEO).data == [nav]
        present.build_nav.assert_called_once_with(VIDEO)


def test_similar_results_are_bounded_to_six_and_seeded_by_video():
    view = views.VideoSimilarView()
    view.get_document_list = Mock()
    view.response = {"data": []}
    assert view.get(None, VIDEO).data == []
    assert view.data["size"] == 6
    assert view.data["query"]["more_like_this"]["like"] == {"_id": VIDEO}
    view.get_document_list.assert_called_once_with(None, pagination=False)


def test_missing_media_file_returns_not_found():
    with patch.object(views, "YoutubeVideo") as video:
        video.return_value.delete_media_file.side_effect = FileNotFoundError
        request = SimpleNamespace(query_params={})
        assert views.VideoApiView().delete(request, VIDEO).status_code == 404
        video.return_value.delete_media_file.assert_called_once_with(
            exclude=True
        )


def test_invalid_rating_id_rejected_before_lookup():
    request = SimpleNamespace(data={"rating": "like"})
    with patch("video.src.comments.video_fields") as lookup:
        assert views.VideoRatingView().post(request, "bad").status_code == 400
        lookup.assert_not_called()
