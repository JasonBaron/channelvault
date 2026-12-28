"""Restart channel discovery from the last completed playlist."""

# flake8: noqa: E402
import os
from unittest.mock import MagicMock, patch

import django
import pytest

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()

from channel.src.index import YoutubeChannel
from download.src.download_now import DownloadRun
from playlist.src import discovery
from task import tasks
from task.src import job_log

pytestmark = pytest.mark.django_db


def worker(job):
    task = MagicMock()
    task.request.id = job
    task.is_stopped.return_value = False
    return task


def test_multiple_restarts_same_channel_and_concurrent_discovery():
    src = object.__new__(YoutubeChannel)
    src.youtube_id = "c"
    src.config = {}
    src.json_data = {"channel_name": "demo"}
    src.get_from_es = MagicMock()
    src.get_all_playlists = MagicMock()
    src.all_playlists = [(k, k) for k in ("one", "one", "two", "three")]
    src._index_single_playlist = MagicMock()
    task = tasks.index_channel_playlists.run.__func__

    def run(job):
        src.task = worker(job)
        task(src.task, "c")

    with (
        patch.object(tasks.index_channel_playlists, "apply_async") as send,
        patch.object(tasks, "TaskManager"),
        patch.object(tasks, "YoutubeChannel", return_value=src),
        patch.object(discovery, "TaskRedis"),
        patch(
            "channel.src.index.rand_sleep",
            side_effect=[SystemExit(), None, None],
        ),
    ):
        first = tasks.request_discovery("c")
        assert tasks.request_discovery("c") == first
        send.assert_called_once_with(args=["c"], task_id=first)
        other = tasks.request_discovery("d")
        with pytest.raises(SystemExit):
            run(first)
        pending = discovery.prepare_restart()
        current = discovery.prepare_restart()
        assert current["d"] != other
        for job in (first, pending["c"], current["c"], current["c"]):
            run(job)
        assert not discovery.claim("d", other)
        assert discovery.claim("d", current["d"])
        assert not discovery.claim("d", current["d"])
        discovery.release("d", other)
        assert "d" in DownloadRun.snapshot(discovery.DISCOVERY)
        discovery.release("d", current["d"])
        assert not discovery.prepare_restart()
    src.get_all_playlists.assert_called_once()
    assert [c.args[0] for c in src._index_single_playlist.call_args_list] == [
        "one",
        "two",
        "three",
    ]


def test_cancel_and_failed_publish():
    with (
        patch.object(
            tasks.index_channel_playlists,
            "apply_async",
            side_effect=ConnectionError,
        ),
        pytest.raises(ConnectionError),
    ):
        tasks.request_discovery("c")
    assert not discovery.prepare_restart()
    discovery.reserve("c", "job")
    with patch.object(discovery, "TaskRedis") as results:
        results.return_value.get_single.return_value = {"command": "STOP"}
        assert not discovery.prepare_restart()
    assert not discovery.claim("c", "job")


def test_stale_history_only_reconciles_active_discovery():
    entry = {
        "id": "old",
        "title": "Index channel playlists",
        "status": "active",
    }
    rows = [
        entry,
        dict(entry, status="completed"),
        dict(entry, title="Downloading"),
    ]
    with (
        patch.object(job_log, "recent", return_value={"jobs": rows}),
        patch.object(job_log, "record_id") as record,
    ):
        job_log.interrupt_discoveries()
    record.assert_called_once_with("old", "index_playlists", "interrupted")


def test_revoking_a_stale_delivery_does_not_cancel_replacement():
    discovery.reserve("c", "new")
    request = MagicMock()
    request.name = "index_playlists"
    request.args = ["c"]
    with patch.object(tasks, "record_id"):
        request.id = "old"
        tasks.record_revoke(request)
        with pytest.raises(RuntimeError, match="Lost ownership"):
            discovery.checkpoint("c", "old", next=3)
        assert discovery.claim("c", "new")
        request.id = "new"
        tasks.record_revoke(request)
    assert not discovery.prepare_restart()


def test_history_outage_does_not_prevent_startup(caplog):
    with patch.object(job_log, "recent", side_effect=OSError):
        job_log.interrupt_discoveries()
    assert "Cannot reconcile playlist job history" in caplog.text


@pytest.mark.parametrize("stopped", [True, False])
def test_stop_or_failed_lookup_allows_fresh_scan(stopped):
    discovery.reserve("c", "current")
    discovery.claim("c", "current")
    discovery.checkpoint("c", "current", ids=["one"])
    with patch.object(discovery, "TaskRedis") as results:
        results.return_value.get_single.return_value = {}
        job = discovery.prepare_restart()["c"]
    task = worker(job)
    task.is_stopped.return_value = stopped
    channel = object.__new__(YoutubeChannel)
    channel.task = task
    channel.youtube_id = "c"
    channel.get_from_es = MagicMock()
    channel.json_data = {"channel_name": "demo"}
    channel._notify_single_playlist = MagicMock()
    channel._index_single_playlist = MagicMock(side_effect=ConnectionError)
    execute = tasks.index_channel_playlists.run.__func__
    with (
        patch.object(tasks, "TaskManager"),
        patch.object(tasks, "YoutubeChannel", return_value=channel),
    ):
        if stopped:
            execute(task, "c")
            assert task.request.cv_stopped is True
            channel._index_single_playlist.assert_not_called()
        else:
            with pytest.raises(ConnectionError):
                execute(task, "c")
    assert not discovery.prepare_restart()
