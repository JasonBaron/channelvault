"""Overview must never promote the whole queue or subscribe a channel."""

import os
from unittest.mock import MagicMock, patch

import django
import pytest

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()

from django.urls import resolve  # noqa: E402
from download import views  # noqa: E402
from download.src.queue import PendingList  # noqa: E402
from rest_framework.test import (  # noqa: E402
    APIRequestFactory,
    force_authenticate,
)
from task import tasks  # noqa: E402

pytestmark = pytest.mark.django_db
VID = "-XaiF34Sbas"
ITEM = {"youtube_id": VID, "status": "pending", "channel_id": "creator"}
ABSENT = ({"found": False}, 404)


def submit(vid=VID, admin=True):
    url = f"/api/download/{vid}/now/"
    req = APIRequestFactory().post(url)
    user = MagicMock(is_staff=admin, is_superuser=admin)
    user.groups.filter.return_value.exists.return_value = False
    force_authenticate(req, user=user)
    match = resolve(url)
    return match.func(req, **match.kwargs)


@pytest.fixture
def queue():
    with (
        patch.object(views.ElasticWrap, "get", return_value=ABSENT) as get,
        patch.object(views.extrac_dl, "delay") as extract,
        patch.object(views.download_pending, "apply_async") as start,
        patch.object(views.VerificationGate, "current", return_value=None),
        patch.object(views.admission, "limits", return_value={}),
    ):
        extract.return_value.id = "job"
        yield get, extract, start


def test_request_one_video_then_promote_only_that_video(queue):
    _, extract, start = queue
    result = submit()
    assert result.status_code == 202 and result.data["task_id"] == "job"
    extract.assert_called_once_with(
        [{"type": "video", "url": VID, "vid_type": None}],
        auto_start=False,
        immediate=True,
    )
    start.assert_not_called()
    with (
        patch.object(tasks, "PendingList") as pending,
        patch.object(tasks, "TaskManager"),
        patch.object(tasks, "record"),
        patch.object(
            views.PendingInteract, "get_item", return_value=(ITEM, 200)
        ),
    ):
        pending.return_value.parse_url_list.return_value = 1
        args, kwargs = extract.call_args
        tasks.extrac_dl.run(*args, **kwargs)
        assert start.call_args.kwargs["kwargs"] == {"single_id": VID}
        start.reset_mock()
        pending.return_value.parse_url_list.return_value = 0
        tasks.extrac_dl.run(*args, **kwargs)
        start.assert_not_called()


def test_existing_pending_uses_immediate_lane(queue):
    get, extract, start = queue
    get.side_effect = [ABSENT, ({"_source": ITEM}, 200)]
    result = submit()
    assert result.status_code == 202
    start.assert_called_once_with(
        kwargs={"single_id": VID}, task_id=result.data["task_id"]
    )
    extract.assert_not_called()


@pytest.mark.parametrize(
    "reads,status",
    [
        ([({}, 200)], 409),
        ([({}, 404)], 503),
        ([({}, 503)], 503),
        ([ABSENT, ({}, 503)], 503),
        ([ABSENT, ({"_source": dict(ITEM, status="ignore")}, 200)], 409),
        ([ABSENT, ({"_source": dict(ITEM, youtube_id="other")}, 200)], 409),
        ([views.RequestException()], 503),
    ],
)
def test_unconfirmed_or_ineligible_video_stays_untouched(queue, reads, status):
    get, extract, start = queue
    get.side_effect = reads
    assert submit().status_code == status
    extract.assert_not_called()
    start.assert_not_called()


def test_access_and_exclusions(queue):
    get, extract, start = queue
    assert submit(admin=False).status_code == 403
    assert submit("UC" + "a" * 22).status_code == 400
    get.assert_not_called()
    with patch.object(views.admission, "excluded_ids", return_value={VID}):
        assert submit().status_code == 409
    with patch.object(
        views.admission, "blocked", return_value="Limit reached"
    ):
        get.side_effect = [ABSENT, ({"_source": ITEM}, 200)]
        assert submit().data["error"] == "Limit reached"
    extract.assert_not_called()
    start.assert_not_called()


@pytest.mark.parametrize("state", ["is_live", "is_upcoming"])
def test_unfinished_broadcast_is_not_admitted(state):
    queue_item = object.__new__(PendingList)
    assert (
        queue_item._parse_entry(VID, {"id": VID, "live_status": state}) is None
    )
    assert (
        queue_item._extract_vid_type({"live_status": "was_live"}) == "streams"
    )


def test_repeat_submissions_share_one_worker_and_preserve_order(queue):
    get, extract, start = queue
    ids = [VID, VID, "testvideo02", "testvideo02"]
    get.side_effect = [
        read
        for key in ids
        for read in (ABSENT, ({"_source": dict(ITEM, youtube_id=key)}, 200))
    ]
    results = [submit(key) for key in ids]
    assert [result.data["status"] for result in results] == [
        "requested",
        "active",
        "queued",
        "queued",
    ]
    assert len({result.data["task_id"] for result in results}) == 1
    start.assert_called_once()
    extract.assert_not_called()
