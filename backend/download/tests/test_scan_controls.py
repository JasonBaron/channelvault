"""Durable full scans, admin commands and video scheduling boundaries."""

# flake8: noqa: E402
import os
from unittest.mock import Mock, patch

import django
import pytest

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()

from django.urls import reverse
from download.src import scan_state as state
from download.src import subscriptions
from rest_framework.test import APIClient
from task import tasks
from user.models import Account

pytestmark = pytest.mark.django_db


@pytest.fixture
def admin(settings):
    settings.TA_START = "100"
    client = APIClient()
    client.force_authenticate(
        Account.objects.create(name="admin", is_staff=True)
    )
    return client


@pytest.fixture
def manager(monkeypatch):
    mgr = Mock()
    mgr.get_task.return_value = {}
    mgr.is_pending.return_value = False
    mgr.is_stopped.return_value = False
    monkeypatch.setattr(tasks, "TaskManager", lambda: mgr)
    monkeypatch.setattr(tasks, "RedisArchivist", Mock())
    monkeypatch.setattr(tasks, "record", Mock())
    monkeypatch.setattr(state, "record_id", Mock())
    return mgr


def deliver(job, **kwargs):
    task = tasks.update_subscribed
    task.push_request(id=job)
    try:
        return task.run(**kwargs)
    finally:
        task.pop_request()


def command(client, action, job="active"):
    return client.post(
        reverse("api-subscription-scan"),
        {"action": action, "job": job},
        format="json",
    )


def test_only_admin_can_view_or_control_scan(admin):
    path = reverse("api-subscription-scan")
    assert admin.get(path).json() == {"phase": "idle"}
    state.ScanProgress.claim("active", False)
    viewer = APIClient()
    assert viewer.get(path).status_code in (401, 403)
    viewer.force_authenticate(Account.objects.create(name="viewer"))
    assert viewer.get(path).status_code == 403
    assert command(viewer, "pause").status_code == 403
    assert command(admin, "cancel").status_code == 400
    assert command(admin, "pause", "previous").status_code == 409
    assert admin.get(path).json()["phase"] == "running"


def test_pause_during_channel_then_resume_playlists_outside_window(
    admin, manager, monkeypatch
):
    settings = dict(
        auto_start=True,
        channel_size=4,
        shorts_channel_size=3,
        live_channel_size=0,
        playlist_size=4,
    )
    monkeypatch.setattr(
        subscriptions,
        "AppConfig",
        lambda: Mock(config={"subscriptions": settings}),
    )
    monkeypatch.setattr(
        subscriptions,
        "get_channels",
        lambda **kwargs: [
            {"channel_id": "creator", "channel_tabs": ["videos", "shorts"]}
        ],
    )
    monkeypatch.setattr(
        subscriptions,
        "get_playlists",
        lambda **kwargs: [{"playlist_id": "list"}],
    )
    from download.src import queue

    for name in (
        "get_download",
        "get_indexed",
        "get_channels",
        "_group_policies",
    ):
        monkeypatch.setattr(queue.PendingList, name, Mock())
    monkeypatch.setattr(queue, "record", Mock())
    monkeypatch.setattr(queue, "AppConfig", Mock())
    monkeypatch.setattr(queue, "rand_sleep", Mock())
    seen = []

    def process(worker, entry, idx, total):
        seen.append((entry["url"], str(entry["vid_type"])))
        if len(seen) == 1:
            assert command(admin, "pause").json()["phase"] == "pausing"
            assert command(admin, "resume").status_code == 409

    def write(worker, *args):
        worker.added += 1

    monkeypatch.setattr(queue.PendingList, "_process_entry", process)
    monkeypatch.setattr(queue.PendingList, "_queue_result", write)
    with (
        patch.object(
            tasks, "download_window", return_value={"open": False}
        ) as window,
        patch.object(tasks.download_pending, "delay") as media,
        patch.object(tasks.update_subscribed, "apply_async") as dispatch,
    ):
        assert deliver("active") == "Subscription scan paused."
        assert state.current() == {
            "job": "active",
            "phase": "paused",
            "completed": 1,
            "added": 1,
        }
        assert "paused" in deliver("scheduled")
        state.recover(manager, dispatch)
        dispatch.assert_not_called()
        assert seen == [("creator", "videos")]
        response = command(admin, "resume")
        assert response.json()["phase"] == "queued"
        assert command(admin, "resume").status_code == 409
        job = response.json()["job"]
        dispatch.assert_called_once_with(
            task_id=job, kwargs={"continuation": True}
        )
        assert "Found 3" in deliver(job, **dispatch.call_args.kwargs["kwargs"])
        assert seen[:2] == [("creator", "videos"), ("creator", "shorts")]
        assert len(seen) == 3 and seen[-1][0] == "list"
        assert state.current() == {"phase": "idle"}
        deliver(job, continuation=True)
        assert len(seen) == 3
        window.assert_called_once()
        media.assert_not_called()


def test_restart_replaces_old_delivery_and_keeps_completed_keys(manager):
    first = state.ScanProgress.claim("old", False)
    first.save("channel:b:videos", 4)
    dispatch = Mock()
    state.recover(manager, dispatch)
    job = dispatch.call_args.kwargs["task_id"]
    assert job != "old"
    assert not state.ScanProgress.claim("old", True)
    assert not state.ScanProgress.claim("schedule", False)
    with pytest.raises(state.ScanPaused):
        first.save("channel:stale:videos", 9)
    resumed = state.ScanProgress.claim(job, True)
    assert resumed.done == {"channel:b:videos"}
    assert resumed.row.added == 4
    assert not state.ScanProgress.claim(job, True)
    state.cancel("old")
    assert state.current()["phase"] == "running"
    state.cancel(job)
    assert state.current() == {"phase": "idle"}


@pytest.mark.parametrize("stop", ["STOP", "KILL"])
def test_restart_honors_stop(manager, stop):
    state.ScanProgress.claim("old", False)
    manager.get_task.return_value = {"command": stop}
    dispatch = Mock()
    state.recover(manager, dispatch)
    dispatch.assert_not_called()
    assert state.current() == {"phase": "idle"}


def test_restart_mid_pause_and_dispatch_failure_allow_retry(manager, admin):
    state.ScanProgress.claim("active", False)
    assert state.pause("active")
    dispatch = Mock()
    state.recover(manager, dispatch)
    dispatch.assert_not_called()
    assert state.current()["phase"] == "paused"
    with patch.object(
        tasks.update_subscribed,
        "apply_async",
        side_effect=OSError("private detail"),
    ):
        response = command(admin, "resume")
    assert response.status_code == 503
    assert b"private" not in response.content
    assert state.current()["phase"] == "paused"
    job = state.current()["job"]
    assert state.resume(job, dispatch)
    manager.is_pending.return_value = True
    deliver(state.current()["job"], continuation=True)
    assert state.current()["phase"] == "paused"


def test_worker_error_does_not_disable_the_next_scan(manager):
    with patch.object(tasks, "SubscriptionScanner", side_effect=ValueError):
        with pytest.raises(ValueError):
            deliver("failed")
    assert state.current() == {"phase": "idle"}
    scan = state.ScanProgress.claim("replacement", False)
    assert state.pause("replacement")
    scan.failed()
    assert state.current()["phase"] == "paused"


def test_startup_without_broker_keeps_checkpoint_for_operator(manager):
    scan = state.ScanProgress.claim("old", False)
    scan.save("channel:one:videos", 3)
    state.recover(manager, Mock(side_effect=OSError))
    assert state.current()["phase"] == "paused"
    assert state.current()["added"] == 3


def test_pause_wins_at_completion_boundary():
    scan = state.ScanProgress.claim("finishing", False)
    scan.save("playlist:p:unknown", 1)
    assert state.pause("finishing")
    with pytest.raises(state.ScanPaused):
        scan.finish()
    assert state.current()["phase"] == "paused"
    assert state.current()["completed"] == 1


def test_throttled_run_fails_without_starting_media_or_losing_next_run(
    manager,
):
    from download.src import scan_pacing

    with (
        patch.object(tasks, "SubscriptionScanner") as scanner,
        patch.object(tasks.download_pending, "delay") as media,
    ):
        scanner.return_value.scan.side_effect = (
            scan_pacing.ScanUnavailableError("Scan stopped")
        )
        with pytest.raises(scan_pacing.ScanUnavailableError):
            deliver("failed")
        media.assert_not_called()
        assert scan_pacing.active.get() is None
        assert state.current() == {"phase": "idle"}
        assert state.ScanProgress.claim("next", False)
