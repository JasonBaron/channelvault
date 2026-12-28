"""Stale edit requests must never select an unrelated video."""

import os
from types import SimpleNamespace
from unittest.mock import patch

import django
import pytest

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()

from playlist import views  # noqa: E402
from playlist.src.index import YoutubePlaylist  # noqa: E402


@pytest.mark.parametrize("action", ["remove", "top", "bottom", "up", "down"])
@pytest.mark.parametrize("ids", [[], ["first", "last"]])
def test_unknown_video_rejected_without_writes(action, ids):
    playlist = object.__new__(YoutubePlaylist)
    playlist.json_data = {
        "playlist_entries": [{"youtube_id": vid} for vid in ids]
    }
    view = object.__new__(views.PlaylistCustomApiView)
    view.response = {"playlist_type": "custom"}
    request = SimpleNamespace(
        data={"video_id": "gone", "action": action}, user=SimpleNamespace(id=1)
    )
    with (
        patch.object(view, "get_document"),
        patch.object(views, "UserConfig"),
        patch.object(views, "YoutubePlaylist", return_value=playlist),
        patch.object(playlist, "get_from_es"),
        patch.object(playlist, "upload_to_es") as save,
        patch.object(playlist, "remove_playlist_from_video") as detach,
        patch.object(playlist, "set_playlist_thumbnail") as thumbnail,
    ):
        response = view.post(request, "PLsample")
    assert response.status_code == 404
    assert response.data["error"] == "playlist entry not found"
    assert playlist.json_data == {
        "playlist_entries": [{"youtube_id": vid} for vid in ids]
    }
    save.assert_not_called()
    detach.assert_not_called()
    thumbnail.assert_not_called()


def test_remove_first_entry_twice():
    playlist = object.__new__(YoutubePlaylist)
    playlist.json_data = {
        "playlist_entries": [{"youtube_id": "first"}, {"youtube_id": "last"}]
    }
    with (
        patch.object(playlist, "get_from_es"),
        patch.object(playlist, "upload_to_es") as save,
        patch.object(playlist, "remove_playlist_from_video") as detach,
        patch.object(playlist, "set_playlist_thumbnail"),
    ):
        assert playlist.move_video("first", "remove")
        assert not playlist.move_video("first", "remove")
        assert playlist.json_data["playlist_entries"] == [
            {"youtube_id": "last", "idx": 0}
        ]
        playlist.json_data = None
        assert not playlist.move_video("last", "remove")
    save.assert_called_once()
    detach.assert_called_once_with("first")
