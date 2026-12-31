"""Inventory tests with synthetic tabs, real test files and no services."""

# flake8: noqa: E402
import os
from unittest.mock import MagicMock, patch

import django
import pytest

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()

from channel import coverage_api as api
from channel.src import coverage as cv
from rest_framework.test import APIRequestFactory, force_authenticate

CID = "UC" + "a" * 22
CHANNEL = {
    "channel_id": CID,
    "channel_tabs": ["videos"],
    "channel_name": "Sample",
}
IDS = [f"{i:011}" for i in range(10)]


def result(*ids):
    return {
        "channel_id": CID,
        "entries": [{"id": i, "title": "Video " + i} for i in ids],
    }


@pytest.fixture
def tabs():
    with patch.object(cv, "AppConfig"), patch.object(cv, "YtWrap") as wrap:
        yield wrap


def test_unlimited_flat_tabs_and_no_subscription_required(tabs):
    tabs.return_value.extract.side_effect = [
        (result(*IDS), None),
        (result(IDS[1]), None),
        (None, None),
    ]
    rows, issues = cv.uploads(CHANNEL, MagicMock())
    assert list(rows) == IDS and not issues
    for call in tabs.call_args_list:
        options = call.args[0]
        assert options["skip_download"] and options["extract_flat"]
        assert "playlist_items" not in options and "playlistend" not in options
    assert {
        call.args[0].split("/")[-1]
        for call in tabs.return_value.extract.call_args_list
    } == {"videos", "shorts", "streams"}


@pytest.mark.parametrize(
    "bad",
    [
        (None, "error"),
        ({"channel_id": "other", "entries": []}, None),
        ({**result(), "playlist_count": 10}, None),
        (result("bad-id"), None),
        ({"channel_id": CID, "entries": [None]}, None),
    ],
)
def test_partial_tab_hides_percent(tabs, bad):
    tabs.return_value.extract.side_effect = [
        (result(IDS[0]), None),
        bad,
        (None, None),
    ]
    with (
        patch.object(cv, "excluded_ids", return_value=set()),
        patch.object(cv, "lookup", return_value={}),
    ):
        snapshot = cv.scan(CHANNEL, MagicMock())
    assert snapshot["issues"] and snapshot["percent"] is None
    assert snapshot["counts"] == {"unqueued": 1}


def test_no_verified_listing(tabs):
    tabs.return_value.extract.return_value = (None, None)
    with pytest.raises(RuntimeError):
        cv.scan(CHANNEL, MagicMock())


def test_local_file_checks_and_exclusions(tabs, tmp_path, monkeypatch):
    monkeypatch.setattr(cv.EnvironmentSettings, "MEDIA_DIR", str(tmp_path))
    path = tmp_path / CID
    path.mkdir()
    (path / (IDS[0] + ".mp4")).write_bytes(b"media")
    (path / (IDS[2] + ".mp4")).touch()
    files = {
        v: {"media_url": f"{CID}/{v}.mp4", "channel": {"channel_id": CID}}
        for v in IDS[:3]
    }
    queue = {
        IDS[3]: {"status": "pending"},
        IDS[4]: {"status": "ignore"},
        IDS[5]: {"status": "pending", "message": "error"},
        IDS[6]: {"status": "pending"},
    }
    tabs.return_value.extract.side_effect = [
        (result(*IDS), None),
        (None, None),
        (None, None),
    ]
    with (
        patch.object(cv, "excluded_ids", return_value={IDS[6]}),
        patch.object(cv, "lookup", side_effect=[files, queue]),
    ):
        report = cv.scan(CHANNEL, MagicMock())
    assert report["counts"] == {
        "saved": 1,
        "missing_file": 2,
        "queued": 1,
        "ignored": 1,
        "error": 1,
        "excluded": 1,
        "unqueued": 3,
    }
    assert report["percent"] == 10 and report["total"] == 10
    assert cv.file_state(CID, IDS[1], files[IDS[0]]) == "unverified"


def test_unavailable_local_index_never_means_missing():
    with patch.object(cv, "ElasticWrap") as es:
        es.return_value.get.return_value = ({"_shards": {"failed": 1}}, 200)
        with pytest.raises(RuntimeError):
            cv.lookup("ta_video", IDS, [])


def test_snapshot_filters_pages_and_preserves_previous_scan(
    tmp_path, monkeypatch
):
    monkeypatch.setattr(cv.EnvironmentSettings, "CACHE_DIR", str(tmp_path))
    assert cv.report(CID, "", 1) is None
    cv.save(CID, {"rows": [{"state": "queued"}] * 26 + [{"state": "saved"}]})
    assert cv.report(CID, "queued", 2) == {
        "matches": 26,
        "rows": [{"state": "queued"}],
    }
    with pytest.raises(TypeError):
        cv.save(CID, {"rows": set()})
    assert cv.report(CID, "", 1)["matches"] == 27


def request(method, admin=True):
    req = getattr(APIRequestFactory(), method)("/")
    user = MagicMock(is_staff=admin)
    user.groups.filter.return_value.exists.return_value = False
    force_authenticate(req, user=user)
    return req


@pytest.mark.parametrize("method", ["get", "post"])
def test_admin_only(method):
    assert (
        api.CoverageView.as_view()(
            request(method, False), channel_id=CID
        ).status_code
        == 403
    )


def test_one_background_job_for_repeat_clicks():
    with (
        patch.object(api, "get_channel", return_value=CHANNEL),
        patch.object(api, "RedisArchivist") as redis,
        patch.object(api, "TaskManager") as manager,
        patch.object(api.channel_inventory, "apply_async") as send,
    ):
        conn = redis.return_value.conn
        conn.get.return_value = None
        view = api.CoverageView.as_view()
        response = view(request("post"), channel_id=CID)
        assert response.status_code == 202
        job = response.data["job"]
        conn.get.return_value = job
        manager.return_value.get_task.return_value = {"status": "PENDING"}
        assert view(request("post"), channel_id=CID).data == {"job": job}
        send.assert_called_once_with(args=[CHANNEL], task_id=job)


def test_logging_a_partial_listing_suppresses_percentage(tabs):
    def response(url):
        if url.endswith("/videos"):
            tabs.call_args.args[0]["logger"].warning("incomplete page")
            return result(*IDS), None
        return None, None

    tabs.return_value.extract.side_effect = response
    rows, issues = cv.uploads(CHANNEL, MagicMock())
    assert len(rows) == 10 and issues == [
        "The videos listing may be incomplete."
    ]


def test_skip_upcoming_and_restricted(tabs):
    data = result(*IDS)
    data["entries"][0]["live_status"] = "is_upcoming"
    data["entries"][1]["availability"] = "private"
    tabs.return_value.extract.side_effect = [
        (data, None),
        (None, None),
        (None, None),
    ]
    rows, issues = cv.uploads(CHANNEL, MagicMock())
    assert list(rows) == IDS[2:] and not issues


def test_running_and_interrupted_scans_keep_previous_result(
    tmp_path, monkeypatch
):
    monkeypatch.setattr(cv.EnvironmentSettings, "CACHE_DIR", str(tmp_path))
    cv.save(CID, {"job": "old", "rows": []})
    with (
        patch.object(cv, "current_job", return_value="new"),
        patch.object(api, "TaskManager") as manager,
    ):
        view = api.CoverageView.as_view()
        for status in ("PENDING", "FAILED"):
            manager.return_value.get_task.return_value = {"status": status}
            data = view(request("get"), channel_id=CID).data
            assert data["running"] == (status == "PENDING")
            assert data["failed"] == (status == "FAILED")
            assert data["snapshot"]["job"] == "old"


def test_background_scan_only_publishes_current_job(tmp_path, monkeypatch):
    monkeypatch.setattr(cv.EnvironmentSettings, "CACHE_DIR", str(tmp_path))
    task = api.channel_inventory
    with (
        patch("task.tasks.TaskManager"),
        patch("task.tasks.record"),
        patch.object(cv, "current_job", return_value="new"),
        patch.object(
            cv,
            "scan",
            return_value={"issues": [], "counts": {}, "rows": [], "total": 0},
        ),
    ):
        for job in ["old", "new"]:
            task.push_request(id=job)
            try:
                task.run(CHANNEL)
            finally:
                task.pop_request()
            snapshot = cv.report(CID, "", 1)
            if job == "old":
                assert snapshot is None
            else:
                assert snapshot["job"] == "new"


def test_live_watched_and_inventory_actions_stay_on_page():
    from playlist.views import PlaylistMissingView

    rows = [
        {"id": IDS[i], "state": state}
        for i, state in enumerate(["saved", "unqueued", "ignored"])
    ]
    with patch.object(
        cv, "lookup", return_value={IDS[0]: {"player": {"watched": True}}}
    ) as lookup:
        api.add_watched(rows)
        assert rows[0]["watched"]
        lookup.assert_called_once_with(
            "ta_video", [IDS[0]], ["player.watched"]
        )

    def selected(ids, admin=True):
        req = APIRequestFactory().post(
            "/?mode=selected&page=2&state=unqueued",
            {"ids": ids},
            format="json",
        )
        user = MagicMock(is_staff=admin)
        user.groups.filter.return_value.exists.return_value = False
        force_authenticate(req, user=user)
        return api.InventoryDownloadView.as_view()(req, channel_id=CID)

    with (
        patch.object(cv, "report", return_value={"rows": rows}) as report,
        patch.object(
            PlaylistMissingView,
            "availability",
            return_value={IDS[1]: "queued"},
        ) as check,
    ):
        assert selected([IDS[1]], False).status_code == 403
        assert selected([IDS[0]]).status_code == 400
        assert selected([IDS[2]]).status_code == 400
        assert selected([IDS[3]]).status_code == 400
        assert selected([IDS[1]]).status_code == 204
        report.assert_called_with(CID, "unqueued", 2)
        check.assert_called_once_with([{"youtube_id": IDS[1]}])


@pytest.mark.parametrize("page", ["0", "1000001", "one"])
def test_invalid_inventory_page_does_not_load_or_queue(page):
    with patch.object(cv, "report") as report:
        for view, method in (
            (api.InventoryDownloadView, "post"),
            (api.CoverageView, "get"),
        ):
            req = request(method)
            req.META["QUERY_STRING"] = f"page={page}"
            response = view.as_view()(req, channel_id=CID)
            assert response.status_code == 400
        report.assert_not_called()


def test_inventory_download_requires_current_availability():
    from playlist.views import PlaylistMissingView

    view = api.InventoryDownloadView.as_view()
    snapshot = {
        "rows": [
            {"state": "queued", "id": IDS[1]},
            {"state": "excluded", "id": IDS[2]},
        ]
    }
    with (
        patch.object(cv, "report", return_value=snapshot),
        patch.object(
            PlaylistMissingView, "single", side_effect=api.RequestException
        ) as submit,
    ):
        assert view(request("post"), channel_id=CID).status_code == 400
        req = request("post")
        req.META["QUERY_STRING"] = "mode=now"
        response = view(req, channel_id=CID, video_id=IDS[1])
        assert response.status_code == 503
        submit.assert_called_once_with([{"youtube_id": IDS[1]}], IDS[1], "now")


def test_watch_state_is_unknown_when_catalog_is_offline():
    snapshot = {"job": "old", "rows": [{"id": IDS[0], "state": "saved"}]}
    with (
        patch.object(cv, "report", return_value=snapshot),
        patch.object(cv, "current_job", return_value=None),
        patch.object(cv, "lookup", side_effect=RuntimeError) as lookup,
    ):
        req = request("get")
        req.META["QUERY_STRING"] = "watch=1"
        response = api.CoverageView.as_view()(req, channel_id=CID)
        assert response.status_code == 200
        assert "watched" not in response.data["snapshot"]["rows"][0]
        api.add_watched([{"id": IDS[1], "state": "unqueued"}])
        lookup.assert_called_once()


def test_inventory_dispatch_failure_releases_reservation():
    with (
        patch.object(api, "get_channel", return_value=CHANNEL),
        patch.object(api, "RedisArchivist") as redis,
        patch.object(
            api.channel_inventory,
            "apply_async",
            side_effect=OSError("offline"),
        ) as send,
    ):
        conn = redis.return_value.conn
        conn.get.return_value = None
        view = api.CoverageView.as_view()
        with pytest.raises(OSError, match="offline"):
            view(request("post"), channel_id=CID)
        conn.delete.assert_called_once_with(cv.job_key(CID))
        conn.lock.side_effect = api.LockError()
        assert view(request("post"), channel_id=CID).status_code == 409
        send.assert_called_once()
