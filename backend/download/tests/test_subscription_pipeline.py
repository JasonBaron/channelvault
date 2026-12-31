"""Exercise subscription selection from user input to queue submission."""

# flake8: noqa: E402
import os
from unittest.mock import Mock, call, patch

import django
import pytest

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()

from download.src import subscriptions as sub

CHANNEL = "UC" + "a" * 22
PLAYLIST = "PL" + "b" * 32
VIDEO = "c" * 11


@pytest.fixture
def task(monkeypatch):
    settings = dict(
        auto_start=True,
        extract_flat=True,
        channel_size=8,
        live_channel_size=0,
        shorts_channel_size=3,
        playlist_size=25,
    )
    monkeypatch.setattr(
        sub, "AppConfig", lambda: Mock(config={"subscriptions": settings})
    )
    monkeypatch.setattr(sub, "record", Mock())
    worker = Mock()
    worker.is_stopped.return_value = False
    return worker


def test_resolve_mixed_input_and_notify(task):
    handler = sub.SubscriptionHandler(f"{CHANNEL} {VIDEO} {PLAYLIST}", task)
    with (
        patch.object(sub, "YoutubeVideo") as video,
        patch.object(sub, "YoutubeChannel") as channel,
        patch.object(sub, "YoutubePlaylist") as playlist,
    ):
        video.return_value.channel_id = CHANNEL
        handler.subscribe()
    assert handler.channel_ids == {CHANNEL}
    video.assert_called_once_with(VIDEO)
    video.return_value.process_youtube_meta.assert_called_once()
    channel.return_value.change_subscribe.assert_called_with(
        new_subscribe_state=True
    )
    playlist.assert_called_once_with(PLAYLIST)
    playlist.return_value.change_subscribe.assert_called_once_with(
        new_subscribe_state=True
    )
    assert [
        c.kwargs["progress"] for c in task.send_progress.call_args_list[1:]
    ] == [1 / 3, 2 / 3, 1]


@pytest.mark.parametrize(
    "url,kind", [(PLAYLIST, "channel"), (CHANNEL, "playlist")]
)
def test_wrong_subscription_type_has_no_side_effects(url, kind):
    with (
        patch.object(sub, "YoutubeChannel") as channel,
        patch.object(sub, "YoutubePlaylist") as playlist,
    ):
        with pytest.raises(TypeError, match=f"expected {kind}"):
            sub.SubscriptionHandler(url).subscribe(expected_type=kind)
    channel.assert_not_called()
    playlist.assert_not_called()


@pytest.mark.parametrize("stopped", [True, False])
def test_scheduled_channel_then_playlist_scan(task, stopped):
    channels = [
        {
            "channel_id": CHANNEL,
            "channel_tabs": ["videos", "shorts", "streams"],
            "channel_overwrites": {"subscriptions_channel_size": 4},
        }
    ]
    task.is_stopped.return_value = stopped
    with (
        patch.object(sub, "get_channels", return_value=channels),
        patch.object(
            sub, "get_playlists", return_value=[{"playlist_id": PLAYLIST}]
        ) as playlists,
        patch.object(sub, "PendingList") as queue,
    ):
        queue.return_value.parse_url_list.side_effect = [2, 5]
        assert sub.SubscriptionScanner(task).scan() == (2 if stopped else 7)
    first = queue.call_args_list[0].kwargs
    assert first["auto_start"] and first["flat"]
    assert [
        (str(e["vid_type"]), e["limit"]) for e in first["youtube_ids"]
    ] == [("videos", 4), ("shorts", 3)]
    if stopped:
        playlists.assert_not_called()
        return
    playlists.assert_called_once_with(
        subscribed_only=True, source=["playlist_id"]
    )
    queue.assert_called_with(
        youtube_ids=[
            dict(
                type="playlist",
                url=PLAYLIST,
                vid_type=sub.VideoTypeEnum.UNKNOWN,
                limit=25,
            )
        ],
        task=task,
        flat=True,
        auto_start=True,
    )


def test_explicit_selection_probes_only_selected_empty_tabs(task):
    channels = [
        {"channel_id": cid, "channel_tabs": []} for cid in ["other", CHANNEL]
    ]
    with (
        patch.object(sub, "get_channels", return_value=channels),
        patch.object(sub, "YoutubeChannel") as channel,
        patch.object(sub, "PendingList") as queue,
    ):
        channel.return_value.get_channel_tabs.return_value = ["shorts"]
        queue.return_value.parse_url_list.return_value = 1
        assert sub.ChannelSubscription(task).find_missing([CHANNEL]) == 1
        channel.assert_called_once_with(CHANNEL)
        assert not queue.call_args.kwargs["auto_start"]
        assert queue.call_args.kwargs["youtube_ids"][0]["limit"] == 3
        assert queue.return_value.channel_scan is True


@pytest.mark.parametrize("stop", [False, True])
def test_empty_or_interrupted_discovery_cannot_start_backlog(task, stop):
    task.is_stopped.return_value = stop
    with (
        patch.object(
            sub,
            "get_channels",
            return_value=[{"channel_id": CHANNEL, "channel_tabs": []}],
        ),
        patch.object(sub, "get_playlists", return_value=[]),
        patch.object(sub, "YoutubeChannel") as channel,
        patch.object(sub, "PendingList") as queue,
    ):
        channel.return_value.get_channel_tabs.return_value = ["streams"]
        assert sub.ChannelSubscription(task).find_missing([]) == 0
        assert sub.SubscriptionScanner(task).scan() == 0
        queue.assert_not_called()
        assert channel.call_count == int(not stop)
        if not stop:
            assert (
                call(task, "no_tabs", item=CHANNEL)
                in sub.record.call_args_list
            )


def test_unknown_input_type_never_subscribes():
    with patch.object(sub, "YoutubeChannel") as channel:
        with pytest.raises(ValueError, match="failed to subscribe"):
            sub.SubscriptionHandler("").subscribe_type(
                {"url": "unexpected", "type": "unknown"}, False
            )
        channel.assert_not_called()


def test_scan_without_task_does_not_start_playlist_job(task):
    with (
        patch.object(sub, "ChannelSubscription") as channels,
        patch.object(sub, "PlaylistSubscription") as playlists,
    ):
        channels.return_value.find_missing.return_value = 3
        assert sub.SubscriptionScanner().scan() == 3
        playlists.assert_not_called()


@pytest.mark.parametrize(
    "setting,expected", [(None, True), (False, False), (True, True)]
)
def test_new_install_fast_add_preserves_explicit_choice(
    task, setting, expected
):
    from appsettings.src.config import AppConfig

    assert AppConfig.CONFIG_DEFAULTS["subscriptions"]["extract_flat"] is True
    settings = sub.AppConfig().config["subscriptions"]
    if setting is None:
        settings.pop("extract_flat")
    else:
        settings["extract_flat"] = setting
    with (
        patch.object(
            sub,
            "get_channels",
            return_value=[{"channel_id": CHANNEL, "channel_tabs": ["videos"]}],
        ),
        patch.object(
            sub, "get_playlists", return_value=[{"playlist_id": PLAYLIST}]
        ),
        patch.object(sub, "PendingList") as pending,
    ):
        pending.return_value.parse_url_list.return_value = 0
        sub.SubscriptionScanner(task).scan()
        assert [c.kwargs["flat"] for c in pending.call_args_list] == [
            expected,
            expected,
        ]
