"""Worker deliveries and stop commands must respect the durable lease."""

# flake8: noqa: E402
import os
from types import SimpleNamespace
from unittest.mock import Mock, call

import django
import pytest

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()
from common.src import ta_redis
from download.src.download_now import DownloadRun
from playlist.src import discovery
from rest_framework.test import APIClient
from task import tasks, views
from task.src import task_manager
from user.models import Account

pytestmark = pytest.mark.django_db


@pytest.fixture
def broker(monkeypatch, settings):
    """Run the real Redis adapters against a per-test command store."""
    settings.TA_START = "0"
    values = {}

    def execute(command, key, *args):
        if command == "KEYS":
            return [k for k in values if k.startswith(key.rstrip("*"))]
        if command == "SET":
            values[key] = args[0]
            return True
        if command == "GET":
            return values.get(key)
        if command == "EXPIRE":
            return True
        raise AssertionError(command)

    conn = Mock(execute_command=execute)
    monkeypatch.setattr(ta_redis.redis, "from_url", lambda **kw: conn)
    monkeypatch.setattr(task_manager, "celery_app", Mock())
    for module in (views, task_manager, tasks):
        monkeypatch.setattr(module, "record_id", Mock())
    monkeypatch.setattr(tasks, "record", Mock())
    monkeypatch.setattr(tasks.VerificationGate, "current", lambda: None)
    client = APIClient()
    client.force_authenticate(Account(name="admin", is_staff=True))
    return client


def worker(job, name="download_pending"):
    return SimpleNamespace(
        name=name,
        request=SimpleNamespace(id=job, retries=0),
        is_stopped=lambda: False,
        send_progress=Mock(),
    )


@pytest.mark.parametrize("command", ["stop", "kill"])
def test_command_survives_worker_loss_and_preserves_other_jobs(
    broker, command
):
    manager = task_manager.TaskManager()
    run = DownloadRun()
    run.request("one")
    assert run.start("one", None)
    manager.init(worker(run.job))
    manager.init(worker("backup", "run_backup"))
    url = "/api/task/by-id/" + run.job + "/"
    assert broker.get(url).data["status"] == "PENDING"
    assert (
        broker.post(url, {"command": command}, format="json").status_code
        == 204
    )
    assert manager.get_task(run.job)["command"] == command.upper()
    assert manager.is_stopped(run.job) == (command == "stop")
    assert not DownloadRun.prepare_restart()
    assert not DownloadRun.snapshot()
    assert "command" not in manager.get_task("backup")
    revoke = task_manager.celery_app.control.revoke
    if command == "kill":
        revoke.assert_called_once_with(run.job, terminate=True)
    else:
        revoke.assert_not_called()


def test_pending_jobs_interrupted_once_and_completed_jobs_unchanged(broker):
    manager = task_manager.TaskManager()
    task = worker("lost")
    manager.init(task)
    ta_redis.TaskRedis().set_key(
        "saved",
        {
            "task_id": "saved",
            "name": task.name,
            "status": "SUCCESS",
            "result": "done",
        },
    )
    assert manager.is_pending(task)
    assert [r["task_id"] for r in manager.get_pending(task.name)] == ["lost"]
    manager.fail_pending()
    manager.fail_pending()
    assert manager.get_task("lost")["status"] == "FAILED"
    assert not manager.is_pending(task)
    assert manager.get_task("saved")["result"] == "done"
    task_manager.record_id.assert_called_once_with(
        "lost", task.name, "interrupted"
    )


@pytest.mark.parametrize("command", ["stop", "kill", "restart"])
def test_rejected_command_never_changes_backup(broker, command):
    manager = task_manager.TaskManager()
    manager.init(worker("backup", "run_backup"))
    old = manager.get_task("backup")
    result = broker.post(
        "/api/task/by-id/backup/", {"command": command}, format="json"
    )
    assert result.status_code == 400
    assert manager.get_task("backup") == old
    task_manager.celery_app.control.revoke.assert_not_called()


def test_disappearing_job_and_unstartable_actions(broker):
    path = "/api/task/by-id/expired/"
    assert broker.get(path).status_code == 404
    assert (
        broker.post(path, {"command": "kill"}, format="json").status_code
        == 404
    )
    assert broker.post("/api/task/by-name/manual_import/").status_code == 404
    assert broker.post("/api/task/by-name/missing/").status_code == 404
    task_manager.celery_app.tasks.get.assert_not_called()


def test_late_revocations_do_not_cancel_new_owners(broker):
    run = DownloadRun()
    run.request("one")
    assert run.start("one", None)
    discovery.reserve("creator", "old")
    restored = DownloadRun.prepare_restart()
    scan = discovery.prepare_restart()["creator"]
    tasks.record_revoke(SimpleNamespace(id=run.job, name="download_pending"))
    tasks.record_revoke(
        SimpleNamespace(id="old", name="index_playlists", args=["creator"])
    )
    assert DownloadRun.snapshot()["job"] == restored["job"]
    assert discovery.claim("creator", scan)
    tasks.record_revoke(
        SimpleNamespace(id=restored["job"], name="download_pending")
    )
    tasks.record_revoke(
        SimpleNamespace(id=scan, name="index_playlists", args=["creator"])
    )
    assert not DownloadRun.snapshot()
    assert not discovery.prepare_restart()


def test_worker_exits_between_items_then_only_remaining_items_resume(
    broker, monkeypatch
):
    run = DownloadRun()
    run.request("one")
    for video in ("two", "three", "two"):
        DownloadRun().request(video)
    downloader = Mock()
    monkeypatch.setattr(tasks, "VideoDownloader", lambda task: downloader)
    downloader.run_one.return_value = True
    downloader.run_followup.side_effect = [SystemExit(17)]
    dispatch = tasks.download_pending.run.__func__
    with pytest.raises(SystemExit):
        dispatch(worker(run.job), single_id="one")
    assert DownloadRun.snapshot()["active"] == "two"
    first = DownloadRun.prepare_restart()
    second = DownloadRun.prepare_restart()
    downloader.reset_mock()
    downloader.run_followup.side_effect = None
    downloader.run_followup.return_value = 1
    for job in (first["job"], second["job"], second["job"]):
        dispatch(worker(job), single_id="two", recovered=True)
    assert downloader.run_one.call_args_list == [call("two")]
    assert downloader.run_followup.call_args_list == [call("three")]
    downloader.run_queue.assert_not_called()
    assert not DownloadRun.snapshot()


def test_verification_backoff_survives_two_restarts_without_losing_fifo(
    broker, monkeypatch
):
    run = DownloadRun()
    run.request("paused")
    DownloadRun().request("next")
    task = worker(run.job)
    task.max_retries = 3
    task.retry = Mock(return_value=RuntimeError("retry requested"))
    gate = Mock(key="verify-window", now=100)
    gate.pause.return_value = 1900
    monkeypatch.setattr(tasks.VerificationGate, "current", lambda: gate)
    downloader = Mock(interrupted_id="paused")
    downloader.run_one.side_effect = tasks.VerificationRequired("paused")
    monkeypatch.setattr(tasks, "VideoDownloader", lambda task: downloader)
    dispatch = tasks.download_pending.run.__func__
    with pytest.raises(RuntimeError, match="retry requested"):
        dispatch(task, single_id="paused")
    assert task.retry.call_args.kwargs["countdown"] == 1800
    for _ in range(2):
        restored = DownloadRun.prepare_restart()
        assert restored["job"] == run.job
        assert restored["retry"] == {"key": "verify-window", "due": 1900}
        assert restored["waiting"] == ["next"]
    downloader.reset_mock()
    downloader.run_one.side_effect = None
    downloader.run_one.return_value = True
    downloader.run_followup.return_value = 1
    dispatch(task, single_id="paused", resume="stale", recovered=True)
    downloader.run_one.assert_not_called()
    assert DownloadRun.snapshot() == restored
    result = dispatch(
        task, single_id="paused", resume="verify-window", recovered=True
    )
    assert result == "downloaded 2 video(s)."
    downloader.run_one.assert_called_once_with("paused")
    downloader.run_followup.assert_called_once_with("next")
    assert not DownloadRun.snapshot()
