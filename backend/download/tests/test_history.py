"""Queue history integration tests using the Django test database."""

# flake8: noqa: E402

import os
from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock, patch
from zoneinfo import ZoneInfo

import django

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()

import pytest
from django.db import OperationalError
from download.models import DownloadAttempt, DownloadWindow
from download.src import history
from download.src import yt_dlp_handler as handler
from rest_framework.test import APIRequestFactory, force_authenticate
from stats.views import StatHistory

pytestmark = pytest.mark.django_db
ITEM = {
    "youtube_id": "abc",
    "title": "A quiet night",
    "channel_name": "Ocean sounds",
    "channel_id": "xyz",
    "vid_type": "videos",
}
WINDOW = {
    "zone": "America/New_York",
    "start": "23:00",
    "end": "07:00",
    "open": True,
}


def report(admin=True, **params):
    req = APIRequestFactory().get("/api/stats/history/", params)
    user = MagicMock(is_staff=admin, is_authenticated=True)
    user.groups.filter.return_value.exists.return_value = False
    force_authenticate(req, user=user)
    return StatHistory.as_view()(req)


def test_access_and_invalid_requests():
    assert report(admin=False).status_code == 403
    assert report(period=8).status_code == 400
    assert report(page=0).status_code == 400
    assert report(outcome="unknown").status_code == 400
    assert report(window=42).status_code == 404


def test_empty_history_and_empty_window():
    assert report(window=-1).data["window"] is None
    now = datetime(2026, 12, 17, 1, tzinfo=ZoneInfo(WINDOW["zone"]))
    with patch.object(history.timezone, "localtime", return_value=now):
        first = history.observe_window(WINDOW)
        assert first.pk == history.observe_window(WINDOW).pk
    data = report(window=-1).data
    assert data["window"]["id"] == first.pk
    assert len(data["series"]) == 8
    assert data["summary"]["attempts"] == 0
    assert data["items"] == []


@pytest.mark.parametrize(
    "month,day,hours", [(3, 8, 7), (11, 1, 9), (12, 17, 8)]
)
def test_window_overrun_and_rescheduling(month, day, hours):
    zone = ZoneInfo(WINDOW["zone"])
    now = datetime(2026, month, day, 6, 59, tzinfo=zone)
    with patch.object(history.timezone, "localtime", return_value=now):
        window = history.observe_window(WINDOW)
        other = history.observe_window({**WINDOW, "end": "08:00"}, window)
    assert other.pk != window.pk
    started = now.astimezone(timezone.utc)
    DownloadAttempt.objects.create(
        media_id="abc",
        title="Waves",
        window=window,
        started=started,
        finished=started + timedelta(minutes=30),
        outcome="saved",
        media_size=77,
    )
    DownloadAttempt.objects.create(
        media_id="abc", window=other, started=started
    )
    data = report(window=window.pk).data
    assert data["summary"]["saved"] == 1
    assert data["summary"]["attempts"] == 1
    assert len(data["series"]) == hours
    assert data["series"][-1]["media_size"] == 77


@pytest.fixture
def worker():
    obj = object.__new__(handler.VideoDownloader)
    obj.task = MagicMock()
    obj.task.is_stopped.return_value = False
    obj.obs = {"writethumbnail": False}
    obj.config = {}
    obj.channel_overwrites = {}
    obj._get_next = MagicMock(side_effect=[ITEM, False])
    obj._notify = MagicMock()
    obj._reset_auto = MagicMock()
    obj._delete_from_pending = MagicMock()
    obj.move_to_archive = MagicMock()
    obj._handle_error = MagicMock()
    with (
        patch.object(handler, "download_window", return_value=None),
        patch.object(
            handler, "index_new_video", return_value={"media_size": 1234}
        ),
        patch.object(handler, "RedisQueue"),
        patch.object(handler, "DownloadPostProcess"),
        patch.object(handler, "YtWrap") as yt,
    ):
        yt.return_value.download.return_value = (True, True)
        obj.yt = yt.return_value
        yield obj


def test_saved_before_cleanup(worker):
    worker._delete_from_pending.side_effect = RuntimeError("queue cleanup")
    with pytest.raises(RuntimeError):
        worker.run_queue()
    assert DownloadAttempt.objects.get().outcome == "saved"
    data = report().data
    assert data["summary"]["media_size"] == 1234
    assert data["series"][-1]["count"] == 1


def test_archive_error_propagates(worker):
    worker.move_to_archive.side_effect = OSError("unavailable")
    with pytest.raises(OSError):
        worker.run_queue()
    assert DownloadAttempt.objects.get().reason == "Archive move failed"
    assert report().data["summary"]["failed"] == 1


def test_handled_error_and_successful_retry(worker):
    worker.yt.download.return_value = (False, "Private video. token=SECRET")
    assert worker.run_queue() == (0, 1)
    worker._get_next.side_effect = [ITEM, False]
    worker.yt.download.return_value = (True, True)
    assert worker.run_queue() == (1, 0)
    result = report(outcome="failed").data
    assert len(result["items"]) == 1
    assert result["items"][0]["reason"] == "Private video"
    assert "SECRET" not in str(result)
    assert result["summary"] == dict(
        attempts=2, saved=1, failed=1, retries=1, media_size=1234, unfinished=0
    )
    assert report(outcome="retries").data["items"][0]["outcome"] == "saved"


def test_downloader_connection_error(worker):
    worker.yt.download.side_effect = ConnectionError("example")
    with pytest.raises(ConnectionError):
        worker.run_queue()
    assert report().data["summary"]["failed"] == 1


def test_failed_history_write_does_not_block_download(worker):
    with patch.object(
        DownloadAttempt.objects, "create", side_effect=OperationalError()
    ):
        assert worker.run_queue() == (1, 0)
    worker._delete_from_pending.assert_called_once()
    assert not DownloadAttempt.objects.exists()


def test_unfinished_is_not_failed():
    history.Attempt(ITEM, None)
    data = report(period=1).data
    assert data["summary"]["unfinished"] == 1
    assert data["summary"]["failed"] == 0
    assert len(data["series"]) == 24


def test_idempotent_finish_and_pagination():
    for i in range(27):
        attempt = history.Attempt({**ITEM, "youtube_id": str(i)}, None)
        attempt.finish(size=10)
        attempt.finish(reason="Unexpected failure")
    data = report(page=2, period=0).data
    assert len(data["items"]) == 2
    assert data["summary"]["media_size"] == 270
    assert not DownloadWindow.objects.exists()
    assert report(period=90).data["series"][-1]["count"] == 27


def test_verification_leaves_video_pending(worker):
    from download.src.verification import VerificationRequired

    worker.yt.download.side_effect = VerificationRequired("sensitive details")
    with pytest.raises(VerificationRequired):
        worker.run_queue()
    worker._handle_error.assert_not_called()
    worker._delete_from_pending.assert_not_called()
    assert (
        DownloadAttempt.objects.get().reason == "YouTube verification required"
    )


@pytest.mark.parametrize(
    "message,reason",
    [
        ("This video is private", "Private video"),
        ("Private video. Sign in", "Private video"),
        ("Join this channel to get access", "Membership required"),
        ("Only available to this channel's members", "Membership required"),
        ("Members-only content", "Membership required"),
    ],
)
def test_access_failure_held_until_explicit_retry(worker, message, reason):
    del worker._handle_error
    worker.yt.download.return_value = (False, message + " private-detail")
    with patch.object(handler, "ElasticWrap") as elastic:
        elastic.return_value.post.return_value = ({}, 200)
        assert worker.run_queue() == (0, 1)
    assert worker.skipped_ids == {"abc"}
    assert DownloadAttempt.objects.get().reason == reason
    elastic.assert_called_once_with("ta_download/_update/abc?refresh=wait_for")
    elastic.return_value.post.assert_called_once_with(
        data={"doc": {"message": reason, "auto_start": False}}
    )


def test_timeout_is_not_an_access_denial(worker):
    del worker._handle_error
    worker.yt.download.return_value = (False, "connection timed out")
    with patch.object(handler, "ElasticWrap") as elastic:
        elastic.return_value.post.return_value = ({}, 200)
        assert worker.run_queue() == (0, 1)
    elastic.assert_called_once_with("ta_download/_update/abc")
    elastic.return_value.post.assert_called_once_with(
        data={"doc": {"message": "connection timed out"}}
    )
    assert DownloadAttempt.objects.get().reason == "Timed out"
