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
    worker.skipped_ids = {"failed"}
    worker.paused_channels = {"paused"}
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
    excluded = query["bool"]["must_not"]
    assert {"terms": {"channel_id": ["closed", "paused"]}} in excluded
    assert {"ids": {"values": ["failed"]}} in excluded
    assert {"term": {"auto_start": {"value": True}}} in query["bool"]["must"]
    assert next_item.call_count == int(not eligible)
    if not eligible:
        assert worker.resume_candidate is None
        assert next_item.call_args.args[0] == query


def test_removed_window_does_not_resume_or_start_another_download():
    worker = object.__new__(handler.VideoDownloader)
    worker.policy_start = "23:00"
    worker.resume_candidate = "partial"
    with (
        patch.object(
            handler.policies, "read_book", return_value={"links": {}}
        ),
        patch.object(handler.channel_order, "pick") as pick,
        patch.object(handler.scheduled, "next_item") as next_item,
    ):
        assert worker._get_next(True) is False
        pick.assert_not_called()
        next_item.assert_not_called()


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


def test_restart_rejects_changed_queue_snapshot(startup):
    """A new API request between the startup read and write must survive."""
    run = manual()
    startup[1].get_single.side_effect = lambda job: {
        "status": DownloadRun().request("new")
    }
    with pytest.raises(RuntimeError, match="changed during startup"):
        DownloadRun.prepare_restart()
    assert run.positions() == {"second": 1, "third": 2, "new": 3}


def test_stale_worker_cannot_consume_or_suspend_recovered_queue(startup):
    old = manual()
    state = DownloadRun.prepare_restart()
    with pytest.raises(RuntimeError, match="lost ownership"):
        old.take(close=True)
    assert old.defer("late", 1, "first") == []
    assert old.release(cancel=True) == []
    current = DownloadRun(state["job"])
    assert not current.start("wrong", None, recovered=True)
    assert current.snapshot() == state
    assert current.start("first", None, recovered=True)
    assert not current.start("first", None, recovered=True)
    assert current.take() == "second"
    assert current.take() == "third"
    assert current.take(close=True) is None
    assert DownloadRun.prepare_restart() is None


def test_scheduled_retry_keeps_interrupted_manual_request_first(startup):
    scope = {"auto_only": True, "policy_start": "23:00"}
    old = DownloadRun("original")
    assert old.start(None, None, scope=scope)
    old.take("scheduled")
    for vid in ("manual", "second", "second"):
        assert DownloadRun().request(vid) == "queued"
    assert old.take() == "manual"
    old.defer("verify", 1, "manual")
    restored = DownloadRun.prepare_restart()
    with patch.object(ta_startup.download_pending, "apply_async") as send:
        ta_startup.Command()._resume_downloads(restored)
    assert send.call_args.kwargs["countdown"] == 0
    assert send.call_args.kwargs["kwargs"] == dict(
        scope, single_id=None, recovered=True, resume="verify"
    )
    run = DownloadRun(restored["job"])
    assert not run.start(None, None, "verify", scope={}, recovered=True)
    assert not run.start(None, None, "expired", scope=scope, recovered=True)
    assert run.start(None, None, "verify", scope=scope, recovered=True)
    assert run.take() == "manual"
    assert run.take() == "second"
    assert run.take("scheduled") is None
    assert run.snapshot()["active"] == "scheduled"


@pytest.mark.parametrize("published", [False, True])
def test_crash_either_side_of_archive_publish(
    startup, tmp_path, monkeypatch, published
):
    """Replay actual file publication with the queue and catalog at crash time."""
    monkeypatch.delenv("CV_PLEX_PUSH", raising=False)
    run = manual()
    media = tmp_path / "library"
    (media / "channel").mkdir(parents=True)
    cache = tmp_path / "download"
    cache.mkdir()
    source = cache / "first.mp4"
    target = media / "channel" / "first.mp4"
    item = {
        "youtube_id": "first",
        "channel_id": "channel",
        "vid_type": "videos",
        "status": "pending",
    }
    index = {
        **item,
        "channel": {"channel_id": "channel"},
        "media_url": "channel/first.mp4",
        "media_size": 4,
    }

    def transfer(vid, channel):
        source.write_bytes(b"done")
        return True

    worker = object.__new__(handler.VideoDownloader)
    worker.MEDIA_DIR = media
    worker.CACHE_DIR = tmp_path
    worker.task = MagicMock()
    worker.task.is_stopped.return_value = False
    worker._dl_single_vid = MagicMock(side_effect=transfer)
    with (
        patch.object(handler, "Attempt"),
        patch.object(handler, "record"),
        patch.object(handler.scheduled, "discard"),
        patch.object(handler, "index_new_video", return_value=index) as save,
        patch.object(handler, "PendingInteract") as pending,
        patch.object(handler, "DownloadPostProcess") as post,
        patch.object(handler, "ElasticWrap") as es,
        patch.object(handler.admission, "limits", return_value={}),
    ):
        pending.return_value.get_item.return_value = (item, 200)
        es.return_value.get.return_value = ({"_source": index}, 200)
        es.return_value.delete.return_value = ({}, 200)
        boundary = "_delete_from_pending" if published else "move_to_archive"
        with (
            patch.object(worker, boundary, side_effect=SystemExit),
            pytest.raises(SystemExit),
        ):
            worker.run_one("first")
        assert target.exists() == published
        es.return_value.delete.assert_not_called()
        post.assert_not_called()
        state = DownloadRun.prepare_restart()
        assert state["job"] != run.job
        clear_dl_cache(str(tmp_path), state["active"])
        current = DownloadRun(state["job"])
        assert current.start("first", None, recovered=True)
        worker.recovering = True
        assert worker.run_one("first")
        assert target.read_bytes() == b"done"
        assert not source.exists()
        assert (
            worker._dl_single_vid.call_count
            == save.call_count
            == (1 if published else 2)
        )
        es.return_value.delete.assert_called_once()
        post.return_value.get_comments.assert_called_once_with(["first"])
        assert current.take() == "second"


def test_worker_preserves_resume_and_format_options_on_retry(tmp_path):
    config = {
        "downloads": {
            "format": "best",
            "format_sort": "res, fps",
            "limit_speed": 64,
            "throttledratelimit": 10,
            "add_metadata": True,
        }
    }
    with (
        patch.object(handler, "AppConfig") as settings,
        patch.object(
            handler,
            "get_channel_overwrites",
            return_value={"legacy": {"download_format": "legacy"}},
        ),
        patch.object(handler.VideoDownloader, "CACHE_DIR", str(tmp_path)),
        patch.object(handler.policies, "read_book", return_value={}),
        patch.object(
            handler.policies,
            "effective",
            side_effect=[
                {"format": "specific"},
                {"format": ""},
                {"format": ""},
            ],
        ),
        patch.object(handler, "YtWrap") as yt,
        patch.object(handler, "ElasticWrap") as es,
    ):
        settings.return_value.config = config
        worker = handler.VideoDownloader()
        yt.return_value.download.side_effect = [
            (False, "timeout"),
            (True, ""),
            (True, ""),
        ]
        es.return_value.post.return_value = ({}, 200)
        assert not worker._dl_single_vid("one", "specific")
        es.return_value.post.assert_called_once_with(
            data={"doc": {"message": "timeout"}}
        )
        assert worker._dl_single_vid("two", "legacy")
        assert worker._dl_single_vid("three", "default")
    options = [call.args[0] for call in yt.call_args_list]
    assert [opts["format"] for opts in options] == [
        "specific",
        "legacy",
        "best",
    ]
    for opts in options:
        assert opts["continuedl"] and opts["noplaylist"]
        assert opts["format_sort"] == ["res", "fps"]
        assert opts["ratelimit"] == 65536
        assert opts["throttledratelimit"] == 10240
        assert opts["outtmpl"] == str(tmp_path / "download" / "%(id)s.mp4")


def test_reordered_queue_reselects_before_touching_partial_file():
    """A selection made before a reorder must not consume the recovery slot."""
    worker = object.__new__(handler.VideoDownloader)
    worker.order_revision = 7
    worker.resume_candidate = "partial"
    worker.immediate = MagicMock()
    worker._already_archived = MagicMock()
    worker._download = MagicMock()
    with patch.object(handler.scheduled, "read", return_value={"revision": 8}):
        assert worker._run_selected({"youtube_id": "partial"}, None) == (
            0,
            0,
            0,
        )
    worker.immediate.take.assert_not_called()
    worker._already_archived.assert_not_called()
    worker._download.assert_not_called()
    assert worker.resume_candidate == "partial"


@pytest.mark.parametrize("closed", [[], ["asleep"]])
def test_end_of_window_preserves_other_channels_auto_start(closed):
    worker = object.__new__(handler.VideoDownloader)
    with (
        patch.object(handler.policies, "read_book", return_value={}),
        patch.object(handler.policies, "blocked", return_value=closed),
        patch.object(handler, "ElasticWrap") as es,
    ):
        es.return_value.post.return_value = ({"updated": 2}, 200)
        worker.policy_start = "23:00"
        worker._reset_auto()
        es.assert_not_called()
        worker.policy_start = None
        worker._reset_auto()
    es.assert_called_once_with("ta_download/_update_by_query")
    query = es.return_value.post.call_args.kwargs["data"]["query"]
    auto = {"term": {"auto_start": {"value": True}}}
    if closed:
        assert query["bool"]["must"] == [auto]
        assert query["bool"]["must_not"] == [{"terms": {"channel_id": closed}}]
    else:
        assert query == auto


def test_no_cleanup_on_empty_or_completed_policy_wakeup():
    worker = object.__new__(handler.VideoDownloader)
    worker.task = MagicMock()
    worker.policy_start = "23:00"
    with patch.object(handler, "DownloadPostProcess") as followup:
        worker._post_process(0, 0)
        followup.assert_not_called()
        worker._post_process(1, 0)
        followup.return_value.run.assert_called_once_with(cleanup=False)


@pytest.mark.parametrize("why", ["stop", "window", "channel"])
def test_pause_before_transfer_keeps_next_video_pending(why):
    worker = object.__new__(handler.VideoDownloader)
    worker.task = queue_task("batch")
    worker.config = {}
    worker._get_next = MagicMock(
        side_effect=[
            {"youtube_id": key, "channel_id": key} for key in ("first", "next")
        ]
    )
    worker._download = MagicMock(return_value=True)
    worker._post_process = MagicMock()
    worker._reset_auto = MagicMock()
    worker._window_closed = MagicMock(side_effect=[False, why == "channel"])
    window = {"open": True}

    def pause(_):
        if why == "stop":
            worker.task.is_stopped.return_value = True
        if why == "window":
            window["open"] = False

    with (
        patch.object(
            handler,
            "download_window",
            side_effect=[window, window, window, {"open": False}],
        ),
        patch.object(handler, "observe_window", return_value="observed"),
        patch.object(handler, "rand_sleep", side_effect=pause),
    ):
        assert worker.run_queue(auto_only=True) == (1, 0)
    assert worker._get_next.call_count == 2
    worker._download.assert_called_once_with(
        {"youtube_id": "first", "channel_id": "first"}, "observed"
    )
    worker._reset_auto.assert_not_called()
    worker._post_process.assert_called_once_with(1, 0)


def test_stop_during_explicit_lookup_never_starts_transfer():
    worker = object.__new__(handler.VideoDownloader)
    worker.task = queue_task("manual")
    worker._download = MagicMock()

    def lookup():
        worker.task.is_stopped.return_value = True
        return {"status": "pending", "youtube_id": "waiting"}, 200

    with patch.object(handler, "PendingInteract") as pending:
        pending.return_value.get_item.side_effect = lookup
        assert worker.run_one("waiting") is False
    worker._download.assert_not_called()


def test_application_defaults_do_not_force_format_limits_or_metadata():
    with (
        patch.object(handler, "AppConfig") as settings,
        patch.object(handler, "get_channel_overwrites", return_value={}),
    ):
        settings.return_value.config = {
            "downloads": dict(
                format=None,
                format_sort=None,
                limit_speed=None,
                throttledratelimit=None,
                add_metadata=False,
            )
        }
        worker = handler.VideoDownloader()
    assert worker.obs["postprocessors"] == []
    assert worker.obs["continuedl"] and worker.obs["noplaylist"]
    assert set(worker.obs).isdisjoint(
        {"format", "format_sort", "ratelimit", "throttledratelimit"}
    )
