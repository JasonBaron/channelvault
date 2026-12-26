"""Only admin-visible, bounded and explicitly selected job events."""

# flake8: noqa: E402
import os
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import django

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()

import redis
from rest_framework.test import APIRequestFactory, force_authenticate
from task.src import job_log as log
from task.views import JobLogView


def test_event():
    """Keep IDs and progress but never include raw input."""
    row = log.event(
        "miss", item="https://test.invalid/?token=abc", reason="token=abc"
    )
    assert row["text"] == "Download failed"
    assert "Private video" in log.event("miss", reason="Private video")["text"]
    assert "PtcQaVbjyIM" in log.event("saved", item="PtcQaVbjyIM")["text"]
    assert log.percentage("embedding", 2, 4) == 25
    assert log.percentage("embed", 2, 4) == 50
    assert log.percentage("done") == 100
    assert log.percentage("fetch") == ""


@patch.object(log, "connection")
def test_limits(connection):
    """Append, trim, expire, keep worker operational on an outage."""
    task = SimpleNamespace(
        request=SimpleNamespace(id="test-1"), name="download_pending"
    )
    log.record(task, "saved", item="PtcQaVbjyIM")
    key = log.ROOT + "run:test-1"
    pipe = connection.return_value.pipeline.return_value
    pipe.hincrby.assert_any_call(key, "saved", 1)
    pipe.hincrby.assert_any_call(key, "event_count", 1)
    pipe.ltrim.assert_called_once_with(key + ":events", -2000, -1)
    pipe.zremrangebyrank.assert_called_once_with(log.RECENT, 0, -201)
    pipe.expire.assert_any_call(key, 604800)
    pipe.expire.assert_any_call(key + ":events", 604800)
    connection.side_effect = redis.ConnectionError()
    log.record(task, "start")


@patch.object(log, "connection")
def test_selected(connection):
    """No arbitrary Redis key selection."""
    client = connection.return_value
    client.zrevrange.return_value = ["known"]
    pipe = client.pipeline.return_value
    pipe.execute.return_value = [{"id": "known"}]
    assert log.recent("other")["events"] == []
    pipe.lrange.assert_not_called()
    pipe.execute.return_value = [{"id": "known"}, ['{"text":"Started"}']]
    assert log.recent("known")["events"] == [{"text": "Started"}]


@patch("task.views.recent")
def test_admin_only(recent):
    """Reject non-admin access before looking up events."""
    req = APIRequestFactory().get("/api/task/history/?job=chosen")
    user = MagicMock(is_authenticated=True, is_staff=False)
    user.groups.filter.return_value.exists.return_value = False
    force_authenticate(req, user=user)
    assert JobLogView.as_view()(req).status_code == 403
    recent.assert_not_called()
    user.is_staff = True
    recent.return_value = {"jobs": [], "events": []}
    assert JobLogView.as_view()(req).status_code == 200
    recent.assert_called_once_with("chosen")


@patch.object(log, "connection")
def test_issue_and_queue_summary(connection):
    """Keep a searchable reason after later steps replace the detail."""
    pipe = connection.return_value.pipeline.return_value
    key = log.ROOT + "run:demo"
    log.record_id("demo", "update_subscribed", "issue", item="PtcQaVbjyIM")
    log.record_id("demo", "update_subscribed", "queued", added=8)
    log.record_id("demo", "update_subscribed", "done")
    pipe.hincrby.assert_any_call(key, "issues", 1)
    pipe.hincrby.assert_any_call(key, "added", 8)
    pipe.hset.assert_any_call(
        key, "last_issue", "Metadata unavailable · PtcQaVbjyIM"
    )


def test_progress_and_redaction():
    """Reindex progress reflects completed items before the active one."""
    assert log.percentage("video", 3, 5) == 40
    assert log.percentage("processed", 3, 5) == 60
    assert log.event("channel", item="private.url")["text"] == (
        "Refreshing channel"
    )
    assert (
        "secret"
        not in log.event("queued", added="secret", current="secret", total=1)[
            "text"
        ]
    )


@patch("task.views.recent", side_effect=redis.ConnectionError("secret"))
def test_history_unavailable(_recent):
    """Return a generic response without details of the connection."""
    req = APIRequestFactory().get("/api/task/history/")
    force_authenticate(
        req, user=MagicMock(is_authenticated=True, is_staff=True)
    )
    response = JobLogView.as_view()(req)
    assert response.status_code == 503
    assert "secret" not in str(response.data)
