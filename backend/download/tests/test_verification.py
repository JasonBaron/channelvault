"""Queue pauses use no real network, Redis, sleep or Celery broker."""

# flake8: noqa: E402
import os
from datetime import datetime, timedelta
from unittest.mock import MagicMock, patch
from zoneinfo import ZoneInfo

import django
import pytest

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()
from celery.exceptions import Retry
from download.src import download_now
from download.src import verification as v
from download.src import yt_dlp_base as base
from task import tasks

WINDOW = {
    "start": "23:00",
    "end": "07:00",
    "zone": "America/New_York",
    "open": True,
}


class Cache:
    def __init__(self):
        self.data = {}

    def get(self, key):
        return self.data.get(key)

    def set(self, key, value, ex, nx=False):
        assert ex > 0
        if nx and key in self.data:
            return False
        self.data[key] = value
        return True

    def delete(self, key):
        self.data.pop(key, None)

    def multi(self):
        pass

    def transaction(self, fn, *keys, **kwargs):
        return fn(self)


@pytest.fixture
def clock():
    with (
        patch.object(v, "RedisArchivist") as redis,
        patch.object(v, "download_window", return_value=WINDOW),
        patch.object(v.timezone, "localtime") as local,
    ):
        redis.return_value.NAME_SPACE = "test:"
        redis.return_value.conn = Cache()
        local.return_value = datetime(
            2026, 12, 22, 5, 14, 13, tzinfo=ZoneInfo(WINDOW["zone"])
        )
        yield local


@pytest.mark.parametrize("stage", ["download", "extract"])
def test_verification_distinct_from_private_and_network(stage):
    client = base.YtWrap({})
    with patch.object(base.yt_dlp, "YoutubeDL") as mock:
        api = mock.return_value.__enter__.return_value
        call = api.download if stage == "download" else api.extract_info
        call.side_effect = base.yt_dlp.utils.DownloadError(
            "Sign in to confirm you’re NOT A BOT"
        )
        with pytest.raises(v.VerificationRequired):
            getattr(client, stage)("video")
        call.side_effect = base.yt_dlp.utils.DownloadError(
            "Private video. Sign in"
        )
        assert "Private video" in getattr(client, stage)("video")[1]
        call.side_effect = base.yt_dlp.utils.DownloadError(
            "Temporary failure in name resolution"
        )
        with pytest.raises(ConnectionError, match="lost the internet"):
            getattr(client, stage)("video")


def test_one_retry_per_window(clock):
    gate = v.VerificationGate.current()
    assert gate.admit("task", None)
    due = gate.pause("task", True)
    assert due == gate.now + 1800 and gate.status() == {"retry_at": due}
    assert not gate.admit("manual", None)
    assert not gate.admit("task", gate.key)
    clock.return_value += timedelta(minutes=30)
    gate = v.VerificationGate.current()
    assert not gate.admit("other", gate.key)
    assert gate.admit("task", gate.key)
    assert not gate.admit("task", gate.key)
    assert gate.status() is None
    assert gate.pause("task", True) is None
    assert gate.status() == {"retry_at": None}
    assert not gate.admit("another", None)
    clock.return_value += timedelta(days=1)
    new = v.VerificationGate.current()
    assert not new.admit("task", gate.key)
    assert new.admit("new", None)


@pytest.mark.parametrize("day,hour,minute", [(22, 6, 30), (22, 6, 55)])
def test_no_retry_at_or_after_close(clock, day, hour, minute):
    clock.return_value = clock.return_value.replace(
        day=day, hour=hour, minute=minute, second=0
    )
    gate = v.VerificationGate.current()
    assert gate.pause("task", True) is None
    assert gate.status() == {"retry_at": None}


def test_retry_crosses_midnight_without_changing_window(clock):
    clock.return_value = clock.return_value.replace(hour=23, minute=50)
    gate = v.VerificationGate.current()
    assert gate.pause("task", True)
    clock.return_value += timedelta(minutes=30)
    assert v.VerificationGate.current().admit("task", gate.key)


@pytest.fixture
def task(clock, db):
    with (
        patch.object(tasks, "TaskManager") as manager,
        patch.object(tasks, "VideoDownloader") as downloader,
    ):
        manager.return_value.is_pending.return_value = False
        obj = MagicMock()
        obj.max_retries = 3
        obj.request.id = "job"
        obj.is_stopped.return_value = False
        obj.request.retries = 0
        obj.retry.side_effect = Retry()
        worker = downloader.return_value
        worker.interrupted_id = None
        worker.run_queue.side_effect = v.VerificationRequired()
        yield obj, worker


def run(obj, **kwargs):
    if kwargs.get("single_id") and not kwargs.get("resume"):
        run_state = download_now.DownloadRun()
        run_state.request(kwargs["single_id"])
        obj.request.id = run_state.job
        for video in kwargs.get("followups", []):
            run_state.request(video)
    return tasks.download_pending.run.__func__(obj, **kwargs)


def test_task_resumes_once_with_original_scope(clock, task):
    obj, worker = task
    with pytest.raises(Retry):
        run(obj, auto_only=True, policy_start="23:00")
    opts = obj.retry.call_args.kwargs
    assert opts["countdown"] == 1800
    args = opts["kwargs"]
    assert args["auto_only"] and args["policy_start"] == "23:00"
    run(obj)
    assert worker.run_queue.call_count == 1
    clock.return_value += timedelta(minutes=30)
    with pytest.raises(v.VerificationRequired, match="next window"):
        run(obj, **args)
    obj.retry.assert_called_once()
    assert worker.policy_start == "23:00"
    worker.run_queue.assert_called_with(auto_only=True)
    run(obj)
    assert worker.run_queue.call_count == 2


def test_no_retry_when_stopped(task):
    obj, _ = task
    obj.is_stopped.return_value = True
    with pytest.raises(v.VerificationRequired):
        run(obj)
    obj.retry.assert_not_called()


@pytest.mark.parametrize(
    "window", [None, {**WINDOW, "open": False}, {**WINDOW, "end": "06:00"}]
)
def test_no_late_launch_after_schedule_change(task, clock, window):
    obj, worker = task
    with pytest.raises(Retry):
        run(obj)
    clock.return_value += timedelta(minutes=30)
    with patch.object(v, "download_window", return_value=window):
        run(obj, **obj.retry.call_args.kwargs["kwargs"])
    worker.run_queue.assert_called_once()


def test_network_errors_remain_separate(task):
    obj, worker = task
    worker.run_queue.side_effect = ConnectionError("network")
    with pytest.raises(ConnectionError, match="network"):
        run(obj)
    obj.retry.assert_not_called()


def test_stopped_retry_never_launches(task, clock):
    obj, worker = task
    with pytest.raises(Retry):
        run(obj)
    obj.is_stopped.return_value = True
    clock.return_value += timedelta(minutes=30)
    run(obj, **obj.retry.call_args.kwargs["kwargs"])
    worker.run_queue.assert_called_once()
    assert v.VerificationGate.current().status() == {"retry_at": None}


def test_second_challenge_blocks_wakeup(task, clock):
    obj, worker = task
    with pytest.raises(Retry):
        run(obj)
    gate = v.VerificationGate.current()
    assert gate.pause("other", True) is None
    clock.return_value += timedelta(minutes=30)
    run(obj, **obj.retry.call_args.kwargs["kwargs"])
    worker.run_queue.assert_called_once()


def test_retry_success_preserves_normal_queue_behavior(task, clock):
    obj, worker = task
    with pytest.raises(Retry):
        run(obj)
    clock.return_value += timedelta(minutes=30)
    worker.run_queue.side_effect = None
    worker.run_queue.return_value = (1, 0)
    assert (
        run(obj, **obj.retry.call_args.kwargs["kwargs"])
        == "downloaded 1 video(s)."
    )
    obj.retry.assert_called_once()
    assert v.VerificationGate.current().status() is None


def test_manual_verification_retry_stays_scoped(task):
    obj, worker = task
    worker.run_one.side_effect = v.VerificationRequired()
    with pytest.raises(Retry):
        run(obj, single_id="abcdefghijk")
    assert obj.retry.call_args.kwargs["kwargs"]["single_id"] == "abcdefghijk"
    worker.run_queue.assert_not_called()


@pytest.mark.parametrize("manual", [True, False])
def test_challenge_keeps_followups_in_order(task, clock, manual):
    obj, worker = task
    opts = {"single_id": "first"} if manual else {}
    worker.run_one.return_value = True
    worker.run_queue.side_effect = None
    worker.run_queue.return_value = (1, 0)

    def challenge(video):
        worker.interrupted_id = video
        raise v.VerificationRequired()

    worker.run_followup.side_effect = challenge
    with pytest.raises(Retry):
        run(obj, **opts, followups=["second", "last"])
    retry = obj.retry.call_args.kwargs["kwargs"]
    assert retry.get("single_id") == ("second" if manual else None)
    assert retry["followups"] == (["last"] if manual else ["second", "last"])
    clock.return_value += timedelta(minutes=30)
    worker.run_followup.side_effect = None
    worker.run_followup.return_value = 1
    run(obj, **retry)
    worker.run_followup.assert_called_with("last")
    if manual:
        worker.run_one.assert_called_with("second")
        worker.run_queue.assert_not_called()


def test_stop_does_not_start_followups(task):
    obj, worker = task
    worker.run_one.return_value = True
    obj.is_stopped.return_value = True
    run(obj, single_id="first", followups=["second"])
    worker.run_followup.assert_not_called()
    assert download_now.DownloadRun().positions() == {}
