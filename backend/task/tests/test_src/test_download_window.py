"""Window boundaries, opt-in scheduling and priority preservation."""

# flake8: noqa: E402

import os
from unittest.mock import MagicMock, patch

import django

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()

import pytest
from download.src import yt_dlp_handler as handler
from rest_framework.test import APIRequestFactory, force_authenticate
from task.src.download_window import download_window, is_open, validate_window
from task.views import ScheduleView

NIGHT = {"start": "23:00", "end": "07:00"}


@pytest.mark.parametrize(
    "time,expected",
    [
        ("22:59", False),
        ("23:00", True),
        ("00:00", True),
        ("06:59", True),
        ("07:00", False),
    ],
)
def test_overnight(time, expected):
    assert is_open(NIGHT, time) is expected


def test_day_window():
    window = {"start": "08:10", "end": "17:30"}
    validate_window(window, "10 8 *")
    assert is_open(window, "08:10")
    assert not is_open(window, "17:30")


@pytest.mark.parametrize(
    "window,cron",
    [
        (NIGHT, "0 16 *"),
        (NIGHT, None),
        (NIGHT, "0 23 1"),
        ({"start": "23:00", "end": "23:00"}, "0 23 *"),
        ({"start": "23:00", "end": "25:00"}, "0 23 *"),
        ({"start": "23:00", "end": None}, "0 23 *"),
        ({}, "0 23 *"),
    ],
)
def test_invalid_window(window, cron):
    with pytest.raises(ValueError):
        validate_window(window, cron)


def test_closed_queue_preserves_priority():
    worker = object.__new__(handler.VideoDownloader)
    worker._get_next = MagicMock()
    worker._reset_auto = MagicMock()
    with patch.object(
        handler, "download_window", return_value={"open": False}
    ):
        assert worker.run_queue(auto_only=True) == (0, 0)
    worker._get_next.assert_not_called()
    worker._reset_auto.assert_not_called()


def test_worker_rechecks_after_sleep():
    worker = object.__new__(handler.VideoDownloader)
    worker.task = MagicMock()
    worker.task.is_stopped.return_value = False
    worker.config = {}
    item = {"youtube_id": "abc", "channel_id": "xyz", "vid_type": "videos"}
    worker._get_next = MagicMock(return_value=item)
    worker._notify = MagicMock()
    worker._dl_single_vid = MagicMock(return_value=True)
    worker.move_to_archive = MagicMock()
    worker._delete_from_pending = MagicMock()
    worker._reset_auto = MagicMock()
    with (
        patch.object(
            handler,
            "download_window",
            side_effect=[{"open": True}, {"open": True}, {"open": False}],
        ),
        patch.object(handler, "rand_sleep"),
        patch.object(handler, "Attempt"),
        patch.object(handler, "index_new_video"),
        patch.object(handler, "RedisQueue"),
        patch.object(handler, "DownloadPostProcess") as post,
    ):
        assert worker.run_queue() == (1, 0)
    worker._dl_single_vid.assert_called_once()
    worker._reset_auto.assert_not_called()
    post.return_value.run.assert_called_once()


@pytest.mark.django_db
def test_schedule_round_trip():
    """Updating and removing a daily window needs no schema changes."""
    factory = APIRequestFactory()

    def save(data):
        req = factory.post("/", data, format="json")
        force_authenticate(req, user=MagicMock(is_staff=True))
        return ScheduleView.as_view()(req, task_name="download_pending")

    assert download_window() is None
    data = {"schedule": "0 23 *", "config": {"window": NIGHT}}
    result = save(data)
    assert result.status_code == 200
    assert result.data["config"]["window"] == NIGHT
    assert download_window()["start"] == "23:00"
    assert save({**data, "schedule": "0 4 *"}).status_code == 400
    assert download_window()["end"] == "07:00"
    assert save({"schedule": "0 16 *"}).status_code == 200
    assert download_window() is None
