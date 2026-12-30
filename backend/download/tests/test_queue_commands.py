"""Check the scope and durable ordering of edits made from Downloads."""

# flake8: noqa: E402
import os
from unittest.mock import Mock

import django
import pytest

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()
from download import views
from download.src import queue_interact, scheduled
from download.src.download_now import DownloadRun
from rest_framework.test import APIClient
from user.models import Account

pytestmark = pytest.mark.django_db
ROOT = "/api/download/"
VID = "11111111111"
NEXT = "22222222222"
FILTER = "?filter=pending&channel=creator&vid_type=streams"


@pytest.fixture
def queue(monkeypatch, settings):
    settings.TA_START = "0"
    client = APIClient()
    client.force_authenticate(Account(name="admin", is_staff=True))
    es = Mock()
    es.return_value.get.return_value = (
        {
            "_source": {
                "status": "pending",
                "channel_id": "creator",
                "youtube_id": VID,
            }
        },
        200,
    )
    es.return_value.post.return_value = ({}, 200)
    es.return_value.delete.return_value = ({}, 200)
    monkeypatch.setattr(queue_interact, "ElasticWrap", es)
    monkeypatch.setattr(views, "download_pending", Mock())
    monkeypatch.setattr(views, "extrac_dl", Mock())
    monkeypatch.setattr(views, "remember_request", Mock())
    monkeypatch.setattr(views.admission, "limits", lambda: {})
    monkeypatch.setattr(views.admission, "blocked", Mock(return_value=None))
    monkeypatch.setattr(views.admission, "excluded_ids", lambda: {"removed"})
    return client, es


def test_add_only_pending_inputs_in_request_order(queue):
    client, es = queue
    views.extrac_dl.delay.return_value.id = "scan"
    items = [
        {"youtube_id": x, "status": s}
        for x, s in [
            (VID, "pending"),
            ("hidden", "ignore-force"),
            (NEXT, "pending"),
        ]
    ]
    reply = client.post(
        ROOT + "?autostart=false&flat=true&force=false",
        {"data": items},
        format="json",
    )
    assert reply.data["task_id"] == "scan"
    views.extrac_dl.delay.assert_called_once_with(
        VID + " " + NEXT, auto_start=False, flat=True, force=False
    )
    views.download_pending.delay.assert_not_called()
    es.assert_not_called()


@pytest.mark.parametrize(
    "method,query",
    [
        ("patch", ""),
        ("delete", ""),
        ("patch", "?filter=typo"),
        ("delete", "?filter=pending&vid_type=other"),
    ],
)
def test_invalid_bulk_filter_never_broadens_to_every_video(
    queue, method, query
):
    client, es = queue
    result = getattr(client, method)(
        ROOT + query, {"status": "ignore"}, format="json"
    )
    assert result.status_code == 400
    es.assert_not_called()
    views.download_pending.delay.assert_not_called()


@pytest.mark.parametrize("failed", [True, False])
def test_priority_preserves_channel_type_error_scope_and_exclusions(
    queue, failed
):
    client, es = queue
    reply = client.patch(
        ROOT + FILTER + "&error=" + str(failed).lower(),
        {"status": "priority"},
        format="json",
    )
    assert reply.status_code == 204
    es.assert_called_once_with("ta_download/_update_by_query?refresh=true")
    payload = es.return_value.post.call_args.args[0]
    filters = payload["query"]["bool"]
    assert filters["must"][:3] == [
        {"term": {key: {"value": value}}}
        for key, value in (
            ("status", "pending"),
            ("channel_id", "creator"),
            ("vid_type", "streams"),
        )
    ]
    assert {"exists": {"field": "message"}} in filters[
        "must" if failed else "must_not"
    ]
    assert {"ids": {"values": ["removed"]}} in filters["must_not"]
    views.download_pending.delay.assert_called_once_with(auto_only=True)


def test_bulk_delete_only_retires_removed_positions(queue, monkeypatch):
    client, es = queue
    assert scheduled.edit([VID, NEXT], "top", 0)
    monkeypatch.setattr(
        scheduled.channel_order,
        "search",
        lambda query: {"hits": {"hits": [{"_id": NEXT}]}},
    )
    result = client.delete(ROOT + FILTER)
    assert result.status_code == 204
    es.assert_called_once_with("ta_download/_delete_by_query?refresh=true")
    data = es.return_value.post.call_args.kwargs["data"]
    assert data["query"]["bool"]["must"] == [
        {"term": {key: {"value": value}}}
        for key, value in (
            ("status", "pending"),
            ("channel_id", "creator"),
            ("vid_type", "streams"),
        )
    ]
    assert scheduled.read()["first"] == [NEXT]
    assert not scheduled.edit([VID], "top", 1)


@pytest.mark.parametrize("method", ["delete", "post"])
def test_single_removal_preserves_other_positions_and_active_run(
    queue, method
):
    client, es = queue
    assert scheduled.edit([VID, NEXT], "top", 0)
    run = DownloadRun()
    run.request("active")
    before = run.snapshot()
    reply = getattr(client, method)(
        ROOT + VID + "/", {"status": "ignore"}, format="json"
    )
    assert reply.status_code == (204 if method == "delete" else 200)
    assert scheduled.read()["first"] == [NEXT]
    assert run.snapshot() == before
    if method == "delete":
        es.assert_called_once_with("ta_download/_doc/" + VID)
        es.return_value.delete.assert_called_once_with(
            refresh=True, print_error=True
        )
    else:
        es.return_value.post.assert_called_once_with(
            data={"doc": {"status": "ignore"}}
        )


@pytest.mark.parametrize("status", ["now", "pending", "priority"])
def test_capacity_rejection_preserves_scheduled_position(queue, status):
    client, es = queue
    assert scheduled.edit([VID], "top", 0)
    views.admission.blocked.return_value = "Full"
    result = client.post(ROOT + VID + "/", {"status": status}, format="json")
    assert result.status_code == 409
    assert scheduled.read()["first"] == [VID]
    es.return_value.post.assert_not_called()
    views.download_pending.delay.assert_not_called()
    views.download_pending.apply_async.assert_not_called()


def test_viewer_cannot_edit_or_start_queue(queue):
    client, es = queue
    client.force_authenticate(Account(name="viewer", pk=1))
    assert client.delete(ROOT + FILTER).status_code == 403
    assert (
        client.post(
            ROOT + VID + "/", {"status": "priority"}, format="json"
        ).status_code
        == 403
    )
    es.assert_not_called()
    views.download_pending.delay.assert_not_called()
