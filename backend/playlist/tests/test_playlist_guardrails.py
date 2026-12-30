"""Refuse uncertain playlist downloads, exports and implicit media deletion."""

# flake8: noqa: E402
import os
from types import SimpleNamespace
from unittest.mock import Mock, patch

import django
import pytest

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()

from playlist import views
from requests import Timeout

VIDEO = "abcdefghijk"


@pytest.fixture
def missing():
    view = views.PlaylistMissingView()
    view.get_document = Mock()
    view.status_code = 200
    view.response = {
        "playlist_type": "regular",
        "playlist_entries": [{"youtube_id": VIDEO}],
    }
    return view


@pytest.mark.parametrize(
    "status,expected", [(404, 404), (500, 503), (200, 503)]
)
def test_catalog_failure_prevents_dispatch(missing, status, expected):
    missing.response = {}
    missing.status_code = status
    with patch.object(views.extrac_dl, "delay") as dispatch:
        assert missing.get(None, "PL", VIDEO).status_code == expected
        assert missing.post(None, "PL", VIDEO).status_code == expected
        dispatch.assert_not_called()


def test_timeout_during_poll_and_enqueue_never_dispatches(missing):
    missing.get_document.side_effect = Timeout
    with patch.object(views.extrac_dl, "delay") as dispatch:
        assert missing.get(None, "PL").status_code == 405
        assert missing.get(None, "PL", VIDEO).status_code == 503
        assert missing.post(None, "PL").status_code == 503
        dispatch.assert_not_called()


@pytest.mark.parametrize("state", [None, {VIDEO: "queued"}])
def test_now_request_stops_when_queue_cannot_be_verified(missing, state):
    request = SimpleNamespace(query_params={"mode": "now"})
    with patch.object(
        views.PlaylistMissingView, "availability", return_value=state
    ), patch(
        "download.src.queue_interact.PendingInteract"
    ) as pending, patch.object(
        views.extrac_dl, "delay"
    ) as dispatch, patch(
        "download.views.request_download"
    ) as start:
        pending.return_value.get_item.return_value = {}, 503
        assert missing.post(request, "PL", VIDEO).status_code == 503
        start.assert_not_called()
        dispatch.assert_not_called()


@pytest.mark.parametrize(
    "mode,data",
    [
        ("now", {}),
        ("selected", None),
        ("selected", {"ids": [VIDEO, None]}),
        ("selected", {"ids": VIDEO}),
    ],
)
def test_invalid_selection_does_not_fall_back_to_entire_playlist(
    missing, mode, data
):
    request = SimpleNamespace(query_params={"mode": mode}, data=data)
    with patch.object(
        views.PlaylistMissingView, "availability"
    ) as lookup, patch.object(views.extrac_dl, "delay") as dispatch:
        assert missing.post(request, "PL").status_code == 400
        lookup.assert_not_called()
        dispatch.assert_not_called()


@pytest.mark.parametrize(
    "change",
    [
        {"_index": "ta_download_v2_other"},
        {"_id": "different"},
        {"error": "read failed"},
        {"found": 1},
        {"_source": None},
        {"_source": {"status": "unknown"}},
    ],
)
def test_malformed_sync_hit_cannot_publish_a_partial_selection(change):
    expected = {"_index": "ta_download", "_id": VIDEO}
    hit = {
        **expected,
        "found": True,
        "_source": {"status": "pending"},
        **change,
    }
    states = {VIDEO: "missing"}
    paths = {}
    assert not views.apply_hit(expected, hit, states, {}, paths)
    assert states == {VIDEO: "missing"}
    assert not paths


@pytest.mark.parametrize(
    "delete", [{}, {"delete_videos": "false"}, {"delete_videos": "true"}]
)
def test_deleting_playlist_preserves_files_unless_explicit(delete):
    with patch.object(views, "YoutubePlaylist") as playlist:
        result = views.PlaylistApiView().delete(
            SimpleNamespace(query_params=delete), "PL"
        )
        assert result.status_code == 204
        target = playlist.return_value
        if delete.get("delete_videos") == "true":
            target.delete_videos_playlist.assert_called_once_with()
            target.delete_metadata.assert_not_called()
        else:
            target.delete_metadata.assert_called_once_with()
            target.delete_videos_playlist.assert_not_called()


def test_bulk_subscribe_queues_one_ordered_playlist_job():
    view = views.PlaylistApiListView()
    request = SimpleNamespace(data={"data": []})
    with patch.object(views.subscribe_to, "delay") as dispatch:
        assert view.post(request).status_code == 400
        dispatch.assert_not_called()
        dispatch.return_value.id = "job"
        request.data["data"] = [
            {"playlist_id": pid, "playlist_subscribed": True}
            for pid in ("PLone", "PLtwo")
        ]
        response = view.post(request)
        assert response.data["task_id"] == "job"
        dispatch.assert_called_once_with(
            "PLone PLtwo", expected_type="playlist"
        )
