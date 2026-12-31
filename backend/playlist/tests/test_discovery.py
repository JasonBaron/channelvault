"""Explicit discovery keeps playlists even without a local video."""

# flake8: noqa: E402
import os
from unittest.mock import MagicMock, patch

import django
import pytest

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()
from channel.src.index import YoutubeChannel
from channel.views import ChannelApiView
from playlist.src.index import YoutubePlaylist
from rest_framework.test import APIRequestFactory, force_authenticate

CID = "UC" + "a" * 22


@pytest.mark.parametrize("background", [True, False])
def test_no_saved_members(background):
    playlist = object.__new__(YoutubePlaylist)
    playlist.json_data = {
        "playlist_entries": [{"downloaded": False}],
        "playlist_subscribed": False,
    }
    with (
        patch.object(playlist, "build_json"),
        patch.object(playlist, "upload_to_es") as save,
        patch.object(playlist, "sync_video_memberships") as sync,
        patch.object(playlist, "get_playlist_art"),
    ):
        assert playlist.update_playlist(skip_on_empty=background)
        assert save.call_count == (0 if background else 1)
        if background:
            sync.assert_not_called()
        else:
            sync.assert_called_once_with(set())
        assert not playlist.json_data["playlist_subscribed"]


def test_manual_discovery_uses_full_catalog():
    channel = object.__new__(YoutubeChannel)
    with patch("playlist.src.index.YoutubePlaylist") as playlist:
        channel._index_single_playlist("PLsample")
        playlist.return_value.update_playlist.assert_called_once_with()


@pytest.mark.parametrize("admin", [True, False])
def test_discover_without_changing_settings(admin):
    req = APIRequestFactory().post(
        "/", {"scan_playlists": True}, format="json"
    )
    user = MagicMock(is_staff=admin)
    user.groups.filter.return_value.exists.return_value = False
    force_authenticate(req, user=user)

    def load(view, channel_id):
        view.response = {"channel_id": channel_id}

    with (
        patch.object(ChannelApiView, "get_document", load),
        patch("channel.views.request_discovery") as launch,
        patch("channel.views.channel_overwrites") as edit,
        patch("channel.views.YoutubeChannel") as channel,
    ):
        launch.return_value = "demo"
        response = ChannelApiView.as_view()(req, channel_id=CID)
        edit.assert_not_called()
        channel.assert_not_called()
        if admin:
            assert response.status_code == 202 and response.data == {
                "task_id": "demo"
            }
            launch.assert_called_once_with(CID)
        else:
            assert response.status_code == 403
            launch.assert_not_called()


@pytest.mark.parametrize(
    "failure", ["sync_video_memberships", "get_playlist_art"]
)
def test_failed_refresh_does_not_publish_fresh_timestamp(failure):
    playlist = object.__new__(YoutubePlaylist)
    playlist.json_data = {
        "playlist_entries": [{"youtube_id": "item", "downloaded": True}],
        "playlist_last_refresh": 123456,
    }
    with (
        patch.object(playlist, "build_json"),
        patch.object(playlist, "upload_to_es") as save,
        patch.object(playlist, "sync_video_memberships"),
        patch.object(playlist, "get_playlist_art"),
    ):
        method = getattr(playlist, failure)
        method.side_effect = [RuntimeError("interrupted"), None]
        with pytest.raises(RuntimeError):
            playlist.update_playlist(skip_on_empty=True)
        save.assert_not_called()
        assert playlist.update_playlist(skip_on_empty=True)
        save.assert_called_once_with()
