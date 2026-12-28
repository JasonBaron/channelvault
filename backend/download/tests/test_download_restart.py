"""Recover interrupted downloads without replaying completed requests."""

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


def test_legacy_run_without_scope_only_restores_manual_requests(startup):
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


def queue_task(job):
    task = MagicMock()
    task.request.id = job
    task.is_stopped.return_value = False
    return task


def test_interrupted_background_run_resumes_once_with_original_filters(
    startup,
):
    args = {"auto_only": True, "policy_start": "23:00"}
    old = queue_task("original")
    run_task = tasks.download_pending.run.__func__
    worker = object.__new__(handler.VideoDownloader)
    worker.config = {}
    worker.task = old
    worker._post_process = MagicMock()
    worker._reset_auto = MagicMock()
    worker._already_archived = MagicMock(return_value=False)
    worker._get_next = MagicMock(
        side_effect=[
            {"youtube_id": vid, "channel_id": "C"}
            for vid in ("saved", "partial", "partial")
        ]
        + [None]
    )
    worker._download = MagicMock(side_effect=[True, SystemExit(), True])
    worker.run_followup = MagicMock(return_value=1)
    with (
        patch.object(tasks, "TaskManager"),
        patch.object(tasks.VerificationGate, "current", return_value=None),
        patch.object(tasks, "VideoDownloader", return_value=worker),
        patch.object(tasks, "record"),
        patch.object(handler, "download_window", return_value=None),
        patch.object(handler, "observe_window"),
        patch.object(handler, "rand_sleep"),
        patch.object(ta_startup.download_pending, "apply_async") as send,
    ):
        with pytest.raises(SystemExit):
            run_task(old, **args)
        assert DownloadRun().request("explicit") == "queued"
        one = DownloadRun.prepare_restart()
        two = DownloadRun.prepare_restart()
        assert one["job"] != two["job"]
        assert two["interrupted"] == "partial"
        ta_startup.Command()._resume_downloads(two)
        kwargs = send.call_args.kwargs["kwargs"]
        assert kwargs == dict(args, single_id=None, recovered=True)
        run_task(queue_task(one["job"]), **kwargs)
        worker.task = queue_task(two["job"])
        assert run_task(worker.task, **kwargs) == "downloaded 2 video(s)."
        run_task(worker.task, **kwargs)
        assert not DownloadRun.snapshot()
    worker.run_followup.assert_called_once_with("explicit")
    assert [
        c.args[0]["youtube_id"] for c in worker._download.call_args_list
    ] == ["saved", "partial", "partial"]
    worker._already_archived.assert_called_once()


def test_background_recovery_obeys_closed_window(startup):
    scope = {"auto_only": False, "policy_start": None}
    run = DownloadRun("queue")
    assert run.start(None, None, scope=scope)
    run.take("partial")
    restored = DownloadRun.prepare_restart()
    task = queue_task(restored["job"])
    worker = object.__new__(handler.VideoDownloader)
    worker.task = task
    worker._get_next = MagicMock()
    with (
        patch.object(tasks, "TaskManager"),
        patch.object(tasks.VerificationGate, "current", return_value=None),
        patch.object(tasks, "VideoDownloader", return_value=worker),
        patch.object(tasks, "record"),
        patch.object(handler, "download_window", return_value={"open": False}),
    ):
        tasks.download_pending.run.__func__(task, recovered=True, **scope)
    worker._get_next.assert_not_called()
    assert not DownloadRun.snapshot()


@pytest.mark.parametrize("command", ["STOP", "KILL"])
def test_scheduled_stop_is_final(startup, command):
    run = DownloadRun("queue")
    assert run.start(None, None, scope={"auto_only": True})
    run.take("partial")
    startup[1].get_single.return_value = {"command": command}
    assert not DownloadRun.prepare_restart()


@pytest.mark.parametrize("eligible", [True, False])
def test_recovery_rechecks_eligibility(eligible):
    worker = object.__new__(handler.VideoDownloader)
    worker.resume_candidate = "partial"
    worker.policy_start = "23:00"
    candidate = {"youtube_id": "partial"}
    with (
        patch.object(handler.policies, "read_book", return_value={}),
        patch.object(handler.policies, "blocked", return_value=["closed"]),
        patch.object(
            handler.policies,
            "windows",
            return_value={
                "allowed": {"start": "23:00"},
                "other": {"start": "05:00"},
            },
        ),
        patch.object(handler.scheduled, "read", return_value={"revision": 1}),
        patch.object(
            handler.scheduled, "next_item", return_value=False
        ) as next_item,
        patch.object(
            handler.channel_order,
            "pick",
            return_value=candidate if eligible else None,
        ) as pick,
    ):
        assert worker._get_next(True) == (candidate if eligible else False)
    query, ids, _ = pick.call_args.args
    assert ids == [{"ids": {"values": ["partial"]}}]
    assert {"terms": {"channel_id": ["allowed"]}} in query["bool"]["must"]
    assert {"terms": {"channel_id": ["closed"]}} in query["bool"]["must_not"]
    assert {"term": {"auto_start": {"value": True}}} in query["bool"]["must"]
    assert next_item.call_count == int(not eligible)


def test_scheduled_archive_move_before_restart():
    worker = object.__new__(handler.VideoDownloader)
    worker.task = MagicMock()
    worker.resume_candidate = "partial"
    worker._already_archived = MagicMock(return_value=True)
    worker._delete_from_pending = MagicMock()
    worker._download = MagicMock()
    with patch.object(handler, "record"):
        assert worker._run_selected({"youtube_id": "partial"}, None) == (
            1,
            0,
            0,
        )
    worker._download.assert_not_called()
    worker._delete_from_pending.assert_called_once_with("partial")


def test_archive_lookup_failure_does_not_repeat_transfer(tmp_path):
    path = tmp_path / "channel" / "video.mp4"
    path.parent.mkdir()
    path.write_bytes(b"done")
    worker = object.__new__(handler.VideoDownloader)
    worker.MEDIA_DIR = tmp_path
    worker.immediate = None
    worker.resume_candidate = "video"
    worker._download = MagicMock()
    item = {"youtube_id": "video", "channel_id": "channel"}
    with patch.object(handler, "ElasticWrap") as es:
        es.return_value.get.return_value = ({}, 503)
        with pytest.raises(RuntimeError, match="Unable to verify"):
            worker._run_selected(item, None)
    worker._download.assert_not_called()


def test_startup_republishes_both_jobs_after_initialization(
    startup, monkeypatch
):
    from playlist.src import discovery

    monkeypatch.delenv("CV_PLEX_PULL", raising=False)
    run = DownloadRun("old")
    scope = {"auto_only": True, "policy_start": None}
    assert run.start(None, None, scope=scope)
    run.take("partial")
    discovery.reserve("channel", "scan")
    command = ta_startup.Command()
    events = MagicMock()
    for method in (
        "_make_folders",
        "_clear_redis_keys",
        "_clear_dl_cache",
        "_version_check",
        "_index_setup",
        "_init_app_config",
        "_snapshot_check",
        "_create_default_schedules",
        "_update_schedule_tz",
        "_set_ta_startup_time",
    ):
        monkeypatch.setattr(command, method, getattr(events, method))
    with (
        patch.object(ta_startup.Command, "skip_migrations", True),
        patch.object(ta_startup, "TaskManager"),
        patch.object(ta_startup, "RedisArchivist"),
        patch.object(ta_startup, "interrupt_discoveries") as reconcile,
        patch.object(discovery, "TaskRedis") as results,
        patch.object(ta_startup.download_pending, "apply_async", events.queue),
        patch.object(
            ta_startup.index_channel_playlists, "apply_async", events.scan
        ),
    ):
        results.return_value.get_single.return_value = {}
        command.handle()
    reconcile.assert_called_once()
    events._clear_dl_cache.assert_called_once_with("partial")
    events.queue.assert_called_once_with(
        kwargs=dict(scope, single_id=None, recovered=True),
        task_id=DownloadRun.snapshot()["job"],
    )
    scan = DownloadRun.snapshot(discovery.DISCOVERY)["channel"]
    events.scan.assert_called_once_with(args=["channel"], task_id=scan["job"])
    assert [c[0] for c in events.mock_calls[-3:]] == [
        "_set_ta_startup_time",
        "queue",
        "scan",
    ]
