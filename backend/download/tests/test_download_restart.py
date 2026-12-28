"""A deployment recovers only unfinished manual requests, in order."""

# flake8: noqa: E402
import os
from unittest.mock import MagicMock, patch

import django
import pytest

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()
from common.src.helper import clear_dl_cache
from config.management.commands import ta_startup
from download.src import download_now
from download.src import yt_dlp_handler as handler
from download.src.download_now import DownloadRun
from task import tasks

pytestmark = pytest.mark.django_db


@pytest.fixture
def startup():
    with (
        patch.object(download_now, "RedisArchivist") as cache,
        patch.object(download_now, "TaskRedis") as results,
    ):
        cache.return_value.get_message_dict.return_value = {}
        results.return_value.get_single.return_value = {}
        yield cache.return_value, results.return_value


def manual():
    run = DownloadRun()
    assert run.request("first") == "requested"
    assert run.start("first", None)
    for video in ("second", "third", "second"):
        assert DownloadRun().request(video) == "queued"
    return run


def test_restart_dispatch_and_stale_delivery(startup):
    old = manual()
    assert old.take() == "second"
    first = DownloadRun.prepare_restart()
    # A second restart before Celery picks up its reservation.
    next_run = DownloadRun.prepare_restart()
    assert first["job"] != next_run["job"]
    with patch.object(ta_startup.download_pending, "apply_async") as dispatch:
        ta_startup.Command()._resume_downloads(next_run)
    dispatch.assert_called_once_with(
        kwargs={"single_id": "second", "recovered": True},
        task_id=next_run["job"],
    )
    old.release()
    assert not old.start("first", None)
    assert not DownloadRun(first["job"]).start("second", None)
    current = DownloadRun(next_run["job"])
    assert current.start("second", None)
    assert current.positions() == {"third": 1}
    assert current.take(close=True) == "third"
    assert not current.take(close=True)
    assert not DownloadRun.prepare_restart()
    assert not current.start("second", None)


def test_system_exit_keeps_queue(startup):
    run = DownloadRun()
    run.request("first")
    DownloadRun().request("second")
    task = MagicMock()
    task.request.id = run.job
    with (
        patch.object(tasks, "_run_downloads", side_effect=SystemExit),
        pytest.raises(SystemExit),
    ):
        tasks.download_pending.run.__func__(task, single_id="first")
    restored = DownloadRun.prepare_restart()
    assert restored["active"] == "first"
    assert restored["waiting"] == ["second"]


@pytest.mark.parametrize("command", ["STOP", "KILL"])
def test_explicit_command_prevents_restart(startup, command):
    _, results = startup
    manual()
    results.get_single.return_value = {"command": command}
    assert not DownloadRun.prepare_restart()
    assert not DownloadRun.snapshot()


def test_no_regular_backlog_recovery(startup):
    run = DownloadRun("scheduled")
    assert run.start(None, None)
    run.take("ordinary")
    assert not DownloadRun.prepare_restart()
    assert run.start(None, None)
    run.take("ordinary")
    DownloadRun().request("selected")
    DownloadRun().request("later")
    restored = DownloadRun.prepare_restart()
    assert restored["active"] == "selected"
    assert restored["waiting"] == ["later"]


@pytest.mark.parametrize("single", [True, False])
def test_first_upgrade_imports_waiting_and_only_manual_active(startup, single):
    cache, _ = startup
    data = {
        "download:immediate": {
            "job": "old-job",
            "active": "active",
            "waiting": ["one", "two"],
        },
        "message:download:run:old": {
            "transfer": {"single": single, "video_id": "active"}
        },
    }
    cache.get_message_dict.side_effect = data.get
    state = DownloadRun.prepare_restart()
    expected = (["active"] if single else []) + ["one", "two"]
    assert [state["active"], *state["waiting"]] == expected
    cache.del_message.assert_called_once_with("download:immediate")


def test_verification_restart_preserves_gate_and_order(startup):
    run = manual()
    run.defer("gate", 2000000000, None)
    run.release()
    state = DownloadRun.prepare_restart()
    assert state["job"] == run.job
    with patch.object(ta_startup.download_pending, "apply_async") as dispatch:
        ta_startup.Command()._resume_downloads(state)
    opts = dispatch.call_args.kwargs
    assert opts["kwargs"]["resume"] == "gate"
    assert opts["countdown"] > 0
    assert not run.start("first", None)
    assert run.start("first", None, "gate")
    assert run.take() == "second"
    assert run.take() == "third"


def test_cleanup_keeps_only_interrupted_partial_streams(tmp_path):
    cache = tmp_path / "download"
    cache.mkdir()
    keep = {"first.mp4.part", "first.f137.mp4.part", "first.f251.webm.ytdl"}
    discard = {
        "first.mp4",
        "first.jpg",
        "first.mp4.part-Frag1",
        "first2.mp4.part",
        "other.mp4.part",
    }
    for name in keep | discard:
        (cache / name).write_bytes(b"test")
    assert clear_dl_cache(str(tmp_path), "first") == len(discard)
    assert {file.name for file in cache.iterdir()} == keep
    assert clear_dl_cache(str(tmp_path)) == len(keep)


@pytest.mark.parametrize("size", [4, 8])
def test_recovery_after_archive_move(tmp_path, size):
    path = tmp_path / "channel" / "video.mp4"
    path.parent.mkdir()
    path.write_bytes(b"done")
    worker = object.__new__(handler.VideoDownloader)
    worker.MEDIA_DIR = tmp_path
    worker.task = MagicMock()
    worker.task.is_stopped.return_value = False
    worker.recovering = True
    worker._delete_from_pending = MagicMock()
    worker._download = MagicMock(return_value=False)
    with (
        patch.object(handler, "PendingInteract") as pending,
        patch.object(handler, "ElasticWrap") as es,
        patch.object(handler, "DownloadPostProcess") as post,
        patch.object(handler, "record"),
    ):
        pending.return_value.get_item.return_value = (
            {
                "status": "pending",
                "youtube_id": "video",
                "channel_id": "channel",
            },
            200,
        )
        es.return_value.get.return_value = (
            {
                "_source": {
                    "media_url": "channel/video.mp4",
                    "media_size": size,
                }
            },
            200,
        )
        assert worker.run_one("video") == (size == 4)
    if size == 4:
        worker._download.assert_not_called()
        worker._delete_from_pending.assert_called_once_with("video")
        post.return_value.embed_metadata.assert_called_once_with(["video"])
    else:
        worker._download.assert_called_once()
        worker._delete_from_pending.assert_not_called()
