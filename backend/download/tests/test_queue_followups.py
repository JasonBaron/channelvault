"""Verify how a resumed download batch hands off to playlist and media jobs."""

# flake8: noqa: E402
import os
from unittest.mock import MagicMock, call, patch

import django
import pytest

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()

from download.src import yt_dlp_handler as handler


@pytest.fixture
def batch(monkeypatch):
    """Use a separate queue for every kind of follow-up work."""
    worker = object.__new__(handler.DownloadPostProcess)
    worker.config = {"downloads": {"add_metadata": True}}
    worker.task = MagicMock()
    worker.queues = {
        key: MagicMock()
        for key in (
            worker.VIDEO_QUEUE,
            worker.CHANNEL_QUEUE,
            worker.PLAYLIST_QUEUE,
            worker.PLAYLIST_QUICK,
        )
    }
    worker.queues[worker.VIDEO_QUEUE].get_all.return_value = ["one", "two"]
    monkeypatch.setattr(handler, "RedisQueue", worker.queues.__getitem__)
    monkeypatch.setattr(handler, "record", MagicMock())
    return worker


def test_policy_wakeup_processes_queued_videos_without_running_deletions(
    batch,
):
    """A partial run must not run retention or fetch an unrelated playlist."""
    full = batch.queues[batch.PLAYLIST_QUEUE]
    quick = batch.queues[batch.PLAYLIST_QUICK]
    channels = batch.queues[batch.CHANNEL_QUEUE]
    channels.get_next.side_effect = [
        ("missing", 1),
        ("creator", 2),
        (None, None),
    ]
    full.get_all.return_value = ["sub", "creator-list"]
    full.max_score.return_value = 2
    full.get_next.side_effect = [("sub", 1), ("creator-list", 2), (None, None)]
    quick.max_score.return_value = 2
    quick.get_next.side_effect = [("deleted", 1), ("other", 2), (None, None)]
    playlists = {
        key: MagicMock() for key in ["sub", "creator-list", "deleted", "other"]
    }
    playlists["sub"].json_data = None
    playlists["deleted"].json_data = None
    playlists["creator-list"].json_data = {
        "playlist_channel": "Creator",
        "playlist_name": "Series",
    }
    creator = MagicMock(all_playlists=[("creator-list", "Series")])
    creator.get_overwrites.return_value = {"index_playlists": True}
    with (
        patch.object(batch, "auto_delete_all") as global_cleanup,
        patch.object(batch, "auto_delete_overwrites") as channel_cleanup,
        patch.object(
            handler, "get_playlists", return_value=[{"playlist_id": "sub"}]
        ),
        patch.object(
            handler, "YoutubePlaylist", side_effect=playlists.__getitem__
        ),
        patch.object(
            handler,
            "YoutubeChannel",
            side_effect=[MagicMock(json_data=None), creator],
        ),
        patch.object(handler, "IndexPaginate") as search,
        patch.object(handler, "CommentList") as comments,
        patch.object(handler, "YoutubeVideo") as videos,
    ):
        search.return_value.get_results.return_value = [
            {"playlist_id": "other"}
        ]
        batch.run(cleanup=False)
    global_cleanup.assert_not_called()
    channel_cleanup.assert_not_called()
    assert full.add_list.call_args_list == [
        call(["sub"]),
        call(["creator-list"]),
    ]
    playlists["creator-list"].update_playlist.assert_called_once_with(
        skip_on_empty=True
    )
    query = search.call_args.args[1]["query"]["bool"]
    assert query["must_not"] == [
        {"terms": {"playlist_id": ["sub", "creator-list"]}}
    ]
    assert query["must"] == [
        {"terms": {"playlist_entries.youtube_id": ["one", "two"]}}
    ]
    quick.add_list.assert_called_once_with(["other"])
    playlists["deleted"].match_local.assert_not_called()
    playlists["other"].match_local.assert_called_once_with()
    comments.return_value.add.assert_called_once_with(video_ids=["one", "two"])
    comments.return_value.index.assert_called_once_with()
    assert videos.call_args_list == [call("one"), call("two")]
    assert videos.return_value.embed_metadata.call_count == 2
    batch.queues[batch.VIDEO_QUEUE].clear.assert_called_once_with()


def test_interrupted_followup_keeps_video_queue_for_next_pass(batch):
    with (
        patch.object(batch, "refresh_playlist"),
        patch.object(batch, "match_videos"),
        patch.object(handler, "CommentList") as comments,
        patch.object(handler, "YoutubeVideo") as video,
    ):
        comments.return_value.index.side_effect = [SystemExit(), None]
        with pytest.raises(SystemExit):
            batch.run(cleanup=False)
        batch.queues[batch.VIDEO_QUEUE].clear.assert_not_called()
        video.assert_not_called()
        batch.run(cleanup=False)
        assert video.call_args_list == [call("one"), call("two")]
        batch.queues[batch.VIDEO_QUEUE].clear.assert_called_once_with()


def test_cleanup_protects_archived_channels_and_ignores_only_removed_items(
    batch,
):
    """Only the confirmed eligible row should be removed and suppressed."""
    batch.config["downloads"]["autodelete_days"] = 2
    batch.now = 864000
    batch.channel_overwrites = {
        "custom": {"autodelete_days": 1},
        "off": {"autodelete_days": None},
    }
    rows = [
        {"youtube_id": "orphan"},
        {"youtube_id": "protected", "channel": {"channel_id": "archive"}},
        {
            "youtube_id": "expired",
            "channel": {"channel_id": "normal"},
            "vid_type": "videos",
        },
    ]
    with (
        patch.object(handler, "IndexPaginate") as search,
        patch.object(
            handler.policies,
            "read_book",
            return_value={"links": {"archive": {"archive": True}}},
        ),
        patch.object(handler, "YoutubeVideo") as video,
        patch.object(handler, "PendingList") as pending,
    ):
        search.return_value.get_results.side_effect = [rows, []]
        batch.auto_delete_all()
        batch.auto_delete_overwrites()
    general, custom = [
        c.args[1]["query"]["bool"] for c in search.call_args_list
    ]
    assert {"term": {"player.watched": True}} in general["must"]
    assert {"range": {"player.watched_date": {"lte": "691200"}}} in general[
        "must"
    ]
    assert general["must_not"] == [
        {"exists": {"field": "channel.channel_overwrites.autodelete_days"}}
    ]
    assert {"term": {"channel.channel_id": {"value": "custom"}}} in custom[
        "must"
    ]
    assert {"range": {"player.watched_date": {"lte": "777600"}}} in custom[
        "must"
    ]
    video.assert_called_once_with("expired")
    video.return_value.delete_media_file.assert_called_once_with()
    assert [row["url"] for row in pending.call_args.kwargs["youtube_ids"]] == [
        "expired"
    ]
    pending.return_value.parse_url_list.assert_called_once_with(
        status="ignore"
    )


def test_recent_subscription_still_matches_new_downloads_locally(batch):
    batch.config["subscriptions"] = {"playlist_refresh_hours": 2}
    batch._channel_playlists = MagicMock(return_value=[["sub", "sub"]])
    full = batch.queues[batch.PLAYLIST_QUEUE]
    quick = batch.queues[batch.PLAYLIST_QUICK]
    full.get_all.return_value = []
    full.get_next.return_value = (None, None)
    quick.get_next.side_effect = [("sub", 1), (None, None)]
    quick.max_score.return_value = 1
    meta = {
        "playlist_id": "sub",
        "playlist_last_refresh": 10000,
        "playlist_active": True,
        "playlist_subscribed": True,
    }
    with (
        patch.object(handler, "get_playlists", return_value=[meta]),
        patch("playlist.src.refresh.time", return_value=10005),
        patch("playlist.src.refresh.ElasticWrap") as api,
        patch.object(handler, "IndexPaginate") as search,
        patch.object(handler, "YoutubePlaylist") as playlist,
        patch.object(handler, "rand_sleep") as delay,
    ):
        api.return_value.get.return_value = (
            {"hits": {"hits": [{"_source": meta}]}},
            200,
        )
        search.return_value.get_results.return_value = [{"playlist_id": "sub"}]
        batch.refresh_playlist()
        batch.match_videos()
    full.add_list.assert_called_once_with([])
    assert search.call_args.args[1]["query"]["bool"]["must_not"] == [
        {"terms": {"playlist_id": []}}
    ]
    quick.add_list.assert_called_once_with(["sub"])
    playlist.return_value.match_local.assert_called_once()
    playlist.return_value.update_playlist.assert_not_called()
    delay.assert_not_called()


def test_discovery_keeps_completed_channels_when_next_lookup_fails(batch):
    def channels():
        yield ["sub", "first", "first"]
        yield ["first", "second"]
        raise ConnectionError("failed channel")

    batch._channel_playlists = channels
    with (
        patch.object(
            handler, "get_playlists", return_value=[{"playlist_id": "sub"}]
        ),
        pytest.raises(ConnectionError, match="failed channel"),
    ):
        batch.add_playlists_to_refresh()
    assert batch.queues[batch.PLAYLIST_QUEUE].add_list.call_args_list == [
        call(["sub"]),
        call(["first"]),
        call(["second"]),
    ]


def test_failed_metadata_never_marks_a_video_complete_or_clears_backlog(batch):
    queue = batch.queues[batch.VIDEO_QUEUE]
    with patch.object(handler, "YoutubeVideo") as video:
        video.return_value.embed_metadata.side_effect = [None, OSError("full")]
        with pytest.raises(OSError, match="full"):
            batch.embed_metadata()
    assert video.call_args_list == [call("one"), call("two")]
    assert handler.record.call_args_list == [
        call(batch.task, "embedding", item="one", current=1, total=2),
        call(batch.task, "embed", item="one", current=1, total=2),
        call(batch.task, "embedding", item="two", current=2, total=2),
    ]
    batch.task.send_progress.assert_called_once()
    assert batch.task.send_progress.call_args.kwargs["progress"] == 0.5
    queue.clear.assert_not_called()


def test_noninteractive_playlist_refresh_continues_past_missing_records(batch):
    batch.task = None
    full = batch.queues[batch.PLAYLIST_QUEUE]
    quick = batch.queues[batch.PLAYLIST_QUICK]
    for queue in (full, quick):
        queue.max_score.return_value = 2
        queue.get_next.side_effect = [("gone", 1), ("valid", 2), (None, 0)]
    gone, valid = MagicMock(json_data=None), MagicMock(
        json_data={"id": "valid"}
    )
    with (
        patch.object(batch, "add_playlists_to_refresh"),
        patch.object(
            handler,
            "YoutubePlaylist",
            side_effect={"gone": gone, "valid": valid}.__getitem__,
        ),
        patch.object(handler, "rand_sleep") as sleep,
    ):
        batch.refresh_playlist()
        batch.match_videos()
    valid.update_playlist.assert_called_once_with(skip_on_empty=True)
    gone.match_local.assert_not_called()
    valid.match_local.assert_called_once()
    sleep.assert_not_called()


def test_scheduled_cleanup_limits_channel_rules_and_preserves_unwatched(batch):
    batch.config["downloads"]["autodelete_days"] = 0
    batch.now = 1_000_000
    batch.channel_overwrites = {
        "disabled": {"autodelete_days": None},
        "inherited": {"index_playlists": True},
        "enabled": {"autodelete_days": 2},
    }
    with patch.object(handler, "IndexPaginate") as query:
        query.return_value.get_results.return_value = []
        batch.auto_delete_all()
        query.assert_not_called()
        batch.auto_delete_overwrites()
    query.assert_called_once()
    name, data = query.call_args.args
    assert name == "ta_video"
    conditions = data["query"]["bool"]["must"]
    assert {"term": {"channel.channel_id": {"value": "enabled"}}} in conditions
    assert {"term": {"player.watched": True}} in conditions
    assert {"range": {"player.watched_date": {"lte": "827200"}}} in conditions


@pytest.mark.parametrize("failure", [RuntimeError, TimeoutError])
def test_bad_playlist_does_not_stop_remaining_refreshes(batch, failure):
    queue = batch.queues[batch.PLAYLIST_QUEUE]
    queue.max_score.return_value = 3
    queue.get_next.side_effect = [
        ("bad", 1),
        ("next", 2),
        ("last", 3),
        (None, 0),
        ("bad", 1),
        (None, 0),
    ]
    items = {
        title: MagicMock(
            json_data={"playlist_name": title, "playlist_channel": "Owner"}
        )
        for title in ("bad", "next", "last")
    }
    items["bad"].update_playlist.side_effect = [
        failure("private details"),
        True,
    ]
    with (
        patch.object(batch, "add_playlists_to_refresh"),
        patch.object(
            handler, "YoutubePlaylist", side_effect=items.__getitem__
        ),
        patch.object(handler, "rand_sleep"),
    ):
        batch.refresh_playlist()
        for item in items.values():
            item.update_playlist.assert_called_once_with(skip_on_empty=True)
        messages = str(batch.task.send_progress.call_args_list)
        assert "private details" not in messages
        assert "bad: skip failed playlist import" in messages
        batch.refresh_playlist()
        assert items["bad"].update_playlist.call_count == 2
