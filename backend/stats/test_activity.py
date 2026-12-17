"""Test dashboard calculations without a running cluster or real media."""

# flake8: noqa: E402

import os
from datetime import datetime
from unittest.mock import MagicMock, patch
from zoneinfo import ZoneInfo

import django

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()

import pytest
from rest_framework.test import APIRequestFactory, force_authenticate
from stats.src import activity
from stats.src.aggs import BiggestChannel, Download
from stats.views import StatActivity

ZONE = ZoneInfo("America/New_York")
NOW = datetime(2026, 12, 17, 13, 26, 17, tzinfo=ZONE)
WINDOW = {"start": "23:00", "end": "07:00", "open": False}


def request(admin):
    """Request the real view with the index and volume mocked."""
    req = APIRequestFactory().get("/api/stats/activity/")
    user = MagicMock(is_staff=admin, is_authenticated=True)
    user.groups.filter.return_value.exists.return_value = False
    force_authenticate(req, user=user)
    return StatActivity.as_view()(req)


def test_unauthenticated():
    req = APIRequestFactory().get("/api/stats/activity/")
    with patch("stats.views.library_activity") as query:
        assert StatActivity.as_view()(req).status_code in (401, 403)
        query.assert_not_called()


@pytest.mark.parametrize("admin", [False, True])
def test_activity(admin):
    key = (int(NOW.timestamp()) + 1 - 3600) * 1000
    day = {
        "key_as_string": "2026-12-17",
        "doc_count": 3,
        "bytes": {"value": 17},
    }
    hour = {"key": key, "doc_count": 1, "bytes": {"value": 7}}
    aggs = {
        "days": {"buckets": [day]},
        "recent": {"hours": {"buckets": [hour]}},
        "window": {"doc_count": 2},
    }
    with (
        patch.object(activity, "ElasticWrap") as es,
        patch.object(
            activity.timezone, "get_default_timezone", return_value=ZONE
        ),
        patch.object(activity.timezone, "localtime", return_value=NOW),
        patch.object(
            activity, "download_window", return_value=WINDOW
        ) as schedule,
        patch.object(
            activity,
            "volume_usage",
            return_value={"used": 7, "total": 10, "free": 3},
        ) as disk,
    ):
        es.return_value.get.return_value = ({"aggregations": aggs}, 200)
        response = request(admin)
        assert response.status_code == 200
        query = es.return_value.get.call_args.args[0]
        assert query["size"] == 0
        assert query["aggs"]["days"]["date_histogram"]["time_zone"] == str(
            ZONE
        )
        assert ("window" in query["aggs"]) == admin
        assert schedule.called == disk.called == admin
    data = response.data
    assert len(data["days"]) == 90
    assert len(data["hours"]) == 24
    assert data["days"][-1] == {
        "count": 3,
        "date": "2026-12-17",
        "media_size": 17,
    }
    assert data["hours"][-1]["date"] == str(key)
    assert data["hours"][-1]["count"] == 1
    assert sum(x["media_size"] for x in data["hours"]) == 7
    assert data["days"][0]["count"] == data["hours"][0]["count"] == 0
    assert data["window"] == ({**WINDOW, "count": 2} if admin else None)
    assert bool(data["volume"]) == admin


@pytest.mark.parametrize("month,day,hours", [(3, 8, 7), (11, 1, 9), (1, 1, 8)])
def test_overnight_boundaries(month, day, hours):
    now = datetime(2026, month, day, 12, tzinfo=ZONE)
    start, end = activity.window_bounds(now, WINDOW)
    assert end - start == hours * 3600
    assert datetime.fromtimestamp(start, ZONE).hour == 23
    assert datetime.fromtimestamp(end, ZONE).hour == 7


def test_failed_index_is_not_empty_activity():
    with patch.object(activity, "ElasticWrap") as es:
        es.return_value.get.return_value = ({"timed_out": True}, 200)
        assert request(False).status_code == 503


def test_unavailable_disk():
    with patch.object(activity, "disk_usage", side_effect=OSError):
        assert activity.volume_usage() is None


def test_rankings_do_not_share_order():
    by_size = BiggestChannel("media_size")
    by_count = BiggestChannel("doc_count")
    assert by_count.data is not by_size.data
    assert by_size.data["aggs"][by_size.name]["multi_terms"]["order"] == {
        "media_size": "desc"
    }


def test_attention_is_a_subset_of_pending():
    query = Download()
    aggs = {"status": [{"key": "pending", "doc_count": 9}]}
    with patch.object(
        query,
        "get",
        return_value={
            "status": {"buckets": aggs["status"]},
            "attention": {"doc_count": 2},
            "video_type": {"type_pending": {"buckets": []}},
        },
    ):
        assert query.process() == {"pending": 9, "attention": 2}
