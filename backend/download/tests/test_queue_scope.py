"""Keep queue filters and manual retries scoped to the intended items."""

# flake8: noqa: E402
import os
from contextlib import nullcontext
from types import SimpleNamespace
from unittest.mock import Mock, patch

import django
import pytest

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()

from download import views
from requests import Timeout


@pytest.fixture
def item():
    return dict(
        channel_id="owner",
        channel_indexed=True,
        channel_name="Channel",
        duration="2:00",
        published=None,
        status="pending",
        timestamp=12,
        title="Session",
        vid_thumb_url=None,
        vid_type="streams",
        youtube_id="abcdefghijk",
    )


@pytest.mark.parametrize(
    "error,operator", [("true", "must"), ("false", "must_not")]
)
def test_error_filter_preserves_channel_type_and_search(item, error, operator):
    request = SimpleNamespace(
        query_params={
            "filter": "pending",
            "channel": "owner",
            "vid_type": "streams",
            "q": "Session",
            "error": error,
        }
    )
    view = views.DownloadApiListView()
    view.get_document_list = Mock()
    view.response = {
        "data": (
            [item]
            if error == "false"
            else [{**item, "message": "Access denied"}]
        ),
        "paginate": dict(
            page_size=10,
            page_from=0,
            prev_pages=[],
            current_page=1,
            max_hits=False,
            params="",
            last_page=1,
            next_pages=[],
            total_hits=1,
        ),
    }
    with patch.object(
        views.scheduled, "read", return_value={"first": [], "last": []}
    ), patch.object(
        views, "download_window", return_value={"open": True}
    ), patch.object(
        views, "VerificationGate"
    ) as gate, patch.object(
        views, "subscribed_videos", side_effect=lambda ids: ids
    ) as priority, patch.object(
        view, "_up_next", return_value=[]
    ):
        gate.return_value.status.return_value = {"paused": True}
        response = view.get(request)
    clauses = view.data["query"]["bool"]["must"]
    assert {
        k: v["value"]
        for clause in clauses
        for k, v in clause.get("term", {}).items()
    } == {"status": "pending", "channel_id": "owner", "vid_type": "streams"}
    assert {"match_phrase_prefix": {"title": "Session"}} in clauses
    assert {"bool": {operator: [{"exists": {"field": "message"}}]}} in clauses
    assert response.data["verification"] == {"paused": True}
    priority.assert_called_once_with(
        [] if error == "true" else [item["youtube_id"]]
    )
    assert bool(response.data["data"][0].get("playlist_priority")) == (
        error == "false"
    )


def test_off_page_timeout_never_promotes_another_request(item):
    with patch.object(views, "DownloadRun") as run, patch.object(
        views, "ElasticWrap"
    ) as catalog, patch.object(views.admission, "annotate"):
        run.return_value.positions.return_value = {
            "first": 1,
            item["youtube_id"]: 2,
        }
        catalog.return_value.get.side_effect = Timeout
        assert views.DownloadApiListView._up_next([item]) == []
        assert item["now_position"] == 2


@pytest.mark.parametrize(
    "allowed,priority", [(False, True), (True, True), (True, False)]
)
def test_requeue_ignored_requires_admission_before_changes(
    item, allowed, priority
):
    item["status"] = "ignore"
    request = SimpleNamespace(
        data={"status": "priority" if priority else "pending"}
    )
    decision = ([item] if allowed else [], [])
    with patch.object(views, "PendingInteract") as pending, patch.object(
        views, "admission"
    ) as policy, patch.object(
        views.scheduled, "discard"
    ) as discard, patch.object(
        views, "remember_request"
    ) as remember, patch.object(
        views.download_pending, "delay"
    ) as start:
        pending.return_value.get_item.return_value = item, 200
        policy.blocked.return_value = None
        policy.admit.return_value = nullcontext(decision)
        response = views.DownloadApiView().post(request, item["youtube_id"])
        policy.admit.assert_called_once_with([item])
        if allowed:
            assert response.status_code == 200
            pending.return_value.update_status.assert_called_once_with()
            discard.assert_called_once_with(item["youtube_id"])
        else:
            assert response.status_code == 409
            pending.return_value.update_status.assert_not_called()
            discard.assert_not_called()
        if priority and allowed:
            remember.assert_called_once_with(item["youtube_id"])
            start.assert_called_once_with(auto_only=True)
        else:
            remember.assert_not_called()
            start.assert_not_called()


def test_ignore_force_never_starts_download(item):
    with patch.object(views.extrac_dl, "delay") as extract, patch.object(
        views.download_pending, "delay"
    ) as start:
        request = SimpleNamespace(data={"status": "ignore-force"})
        response = views.DownloadApiView().post(request, item["youtube_id"])
        assert response.status_code == 200
        extract.assert_called_once_with(item["youtube_id"], status="ignore")
        start.assert_not_called()


def test_queue_detail_distinguishes_absent_and_held_items(item):
    view = views.DownloadApiView()
    view.get_document = Mock()
    assert view.get(None, item["youtube_id"]).status_code == 404
    view.status_code = 200
    view.response = {**item, "message": "Access denied", "auto_start": False}
    assert view.get(None, item["youtube_id"]).data == view.response


@pytest.mark.parametrize("status", ["pending", "ignore"])
def test_channel_counts_are_scoped_to_active_tab(status):
    view = views.DownloadAggsApiView()
    view.get_aggs = Mock()
    counts = {
        "doc_count_error_upper_bound": 0,
        "sum_other_doc_count": 0,
        "buckets": [
            {
                "key": ["Name", "owner"],
                "key_as_string": "Name|owner",
                "doc_count": 2,
            }
        ],
    }
    view.response = {"channel_downloads": counts}
    response = view.get(SimpleNamespace(query_params={"filter": status}))
    assert view.data["query"] == {"term": {"status": {"value": status}}}
    assert response.data == counts
