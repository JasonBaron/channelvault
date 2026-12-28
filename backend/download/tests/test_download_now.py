"""An immediate download never opens the queue or changes its schedule."""

# flake8: noqa: E402
import os
from unittest.mock import MagicMock, patch

import django

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()

import pytest
from download import views
from download.src import download_now
from download.src import yt_dlp_handler as handler
from rest_framework.test import APIRequestFactory, force_authenticate
from task import tasks

pytestmark = pytest.mark.django_db

VID = "abcdefghijk"
ITEM = dict(
    youtube_id=VID, channel_id="abc", status="pending", vid_type="videos"
)


@pytest.fixture
def runs():
    """Use the real queue on the isolated Django test database."""
    return download_now.DownloadRun


@pytest.fixture
def api(runs):
    with (
        patch.object(views, "PendingInteract") as pending,
        patch.object(views, "download_pending") as task,
        patch.object(views.VerificationGate, "current") as gate,
    ):
        pending.return_value.get_item.return_value = (ITEM, 200)
        gate.return_value = None
        yield pending, task, runs, gate


def test_up_next_across_pages_in_worker_order(runs):
    run = runs("job")
    assert run.start(None, None)
    run.take("current")
    for vid in ("first", "ignored", VID, "removed", "last"):
        runs().request(vid)

    def item(vid, status="pending"):
        return dict(
            ITEM,
            youtube_id=vid,
            status=status,
            title=vid,
            channel_name="Example",
            channel_indexed=True,
            duration="12m",
            published=None,
            timestamp=1234,
            vid_thumb_url=None,
        )

    def page(view, request):
        view.response = {
            "data": [item("ordinary"), item(VID)],
            "paginate": {
                "page_size": 2,
                "page_from": 40,
                "current_page": 21,
                "last_page": 1500,
                "total_hits": 3000,
                "prev_pages": [],
                "next_pages": [],
                "max_hits": False,
                "params": "filter=pending",
            },
        }

    hits = [
        {"_index": "ta_download", "_source": row}
        for row in [item("last"), item("ignored", "ignore"), item("first")]
    ]
    with (
        patch.object(views.DownloadApiListView, "get_document_list", page),
        patch.object(views, "ElasticWrap") as es,
        patch.object(views.admission, "annotate"),
        patch.object(views, "download_window", return_value=None),
    ):
        es.return_value.get.return_value = ({"hits": {"hits": hits}}, 200)
        req = APIRequestFactory().get("/", {"filter": "pending", "page": 21})
        force_authenticate(req, user=MagicMock(is_staff=True))
        response = views.DownloadApiListView.as_view()(req)
        assert response.status_code == 200
        query = es.return_value.get.call_args.kwargs["data"]["query"]
        assert query["ids"]["values"] == [
            "first",
            "ignored",
            "removed",
            "last",
        ]
        result = response.data
        assert [row["youtube_id"] for row in result["data"]] == [
            "ordinary",
            VID,
        ]
        assert result["paginate"]["total_hits"] == 3000
        assert [
            (row["youtube_id"], row["now_position"])
            for row in result["up_next"]
        ] == [("first", 1), (VID, 2), ("last", 3)]
        assert result["data"][1]["now_position"] == 2
        assert run.take() == "first"


def test_up_next_uses_current_page_without_lookup(runs):
    with (
        patch.object(views, "ElasticWrap") as es,
        patch.object(views.admission, "annotate"),
    ):
        rows = [ITEM.copy()]
        assert not views.DownloadApiListView._up_next(rows)
        run = runs("job")
        run.start(None, None)
        run.take("active")
        runs().request(VID)
        assert views.DownloadApiListView._up_next(rows) == rows
        es.assert_not_called()
        assert run.take() == VID
        assert not views.DownloadApiListView._up_next(rows)


def test_partial_lookup_does_not_promote_second_video(runs):
    runs("job").start(None, None)
    runs("job").take("active")
    runs().request("first")
    runs().request(VID)
    with (
        patch.object(views, "ElasticWrap") as es,
        patch.object(views.admission, "annotate"),
    ):
        es.return_value.get.return_value = ({}, 503)
        rows = [ITEM.copy()]
        assert not views.DownloadApiListView._up_next(rows)
        assert rows[0]["now_position"] == 2


def edit_next(video, data, admin=True):
    request = APIRequestFactory().patch("/", data, format="json")
    user = MagicMock(is_staff=admin)
    user.groups.filter.return_value.exists.return_value = False
    force_authenticate(request, user=user)
    return views.DownloadApiView.as_view()(request, video_id=video)


def test_edit_waiting_survives_deployment(api):
    pending, task, runs, gate = api
    run = runs()
    run.request("active")
    assert run.start("active", None)
    for vid in ("first", "second", "third", "fourth"):
        runs().request(vid)
    assert (
        edit_next("third", {"action": "before", "anchor": "first"}).status_code
        == 204
    )
    assert run.positions() == {
        "third": 1,
        "first": 2,
        "second": 3,
        "fourth": 4,
    }
    assert (
        edit_next("first", {"action": "after", "anchor": "second"}).status_code
        == 204
    )
    assert edit_next("second", {"action": "remove"}).status_code == 204
    assert run.snapshot()["active"] == "active"
    assert run.positions() == {"third": 1, "first": 2, "fourth": 3}
    pending.assert_not_called()
    gate.assert_not_called()
    task.apply_async.assert_not_called()

    with (
        patch.object(download_now, "RedisArchivist"),
        patch.object(download_now, "TaskRedis"),
    ):
        restored = runs.prepare_restart()
    worker = runs(restored["job"])
    assert worker.start("active", None)
    assert runs().request("second") == "queued"
    assert [worker.take() for _ in range(4)] == [
        "third",
        "first",
        "fourth",
        "second",
    ]
    assert worker.take(close=True) is None


def test_remove_only_selection_leaves_scheduled_worker_and_queue(api):
    pending, _, runs, _ = api
    run = runs("scheduled")
    assert run.start(None, None)
    run.take("current")
    runs().request(VID)
    assert edit_next(VID, {"action": "remove"}).status_code == 204
    assert run.snapshot() == dict(
        job="scheduled", active="current", waiting=[], manual=False
    )
    pending.assert_not_called()
    assert run.take("normal") is None
    assert run.snapshot()["active"] == "normal"


def test_worker_wins_race_with_edit(api):
    _, _, runs, _ = api
    run = runs("job")
    run.start(None, None)
    for vid in ("first", "second", "third"):
        runs().request(vid)
    assert run.take() == "first"
    assert edit_next("first", {"action": "remove"}).status_code == 409
    assert (
        edit_next(
            "second", {"action": "before", "anchor": "first"}
        ).status_code
        == 409
    )
    assert (
        edit_next("third", {"action": "after", "anchor": "second"}).status_code
        == 409
    )
    assert run.positions() == {"second": 1, "third": 2}
    assert run.snapshot()["active"] == "first"


def test_edit_requires_admin_and_valid_action(api):
    _, _, runs, _ = api
    run = runs()
    run.request("active")
    run.request(VID)
    assert edit_next(VID, {"action": "remove"}, admin=False).status_code == 403
    for data in (
        {"action": "ignore"},
        {"action": "after"},
        {"action": "remove", "anchor": "test"},
    ):
        assert edit_next(VID, data).status_code == 400
    assert run.positions() == {VID: 1}


def request_now():
    req = APIRequestFactory().post("/", {"status": "now"}, format="json")
    force_authenticate(req, user=MagicMock(is_staff=True))
    return views.DownloadApiView.as_view()(req, video_id=VID)


def test_request_only_one(api):
    pending, task, _, _ = api
    response = request_now()
    assert response.status_code == 202
    assert response.data["status"] == "requested"
    task.apply_async.assert_called_once_with(
        kwargs={"single_id": VID}, task_id=response.data["task_id"]
    )
    assert request_now().data["status"] == "active"
    task.apply_async.assert_called_once()
    pending.return_value.update_status.assert_not_called()


def test_busy_joins_active_job_once(api):
    _, task, runs, _ = api
    run = runs("job")
    assert run.start(None, None)
    assert run.take("current") is None
    for _ in range(2):
        response = request_now()
        assert response.status_code == 202
        assert response.data["task_id"] == "job"
        assert response.data["status"] == "queued"
    task.apply_async.assert_not_called()
    assert run.positions() == {VID: 1}
    assert run.take(close=True) == VID
    assert request_now().data["status"] == "active"
    assert not run.take(close=True)
    assert request_now().data["status"] == "requested"
    run.release()
    assert request_now().data["status"] == "active"


def test_publish_failure_releases_reservation(api):
    _, task, _, _ = api
    task.apply_async.side_effect = ConnectionError()
    with pytest.raises(ConnectionError):
        request_now()
    task.apply_async.side_effect = None
    assert request_now().data["status"] == "requested"


@pytest.mark.parametrize("case", ["verify", "ignored", "missing"])
def test_unavailable(api, case):
    pending, task, _, gate = api
    if case == "verify":
        gate.return_value = MagicMock()
    if case == "ignored":
        pending.return_value.get_item.return_value = (
            dict(ITEM, status="ignore"),
            200,
        )
    if case == "missing":
        pending.return_value.get_item.return_value = ({}, 404)
    assert request_now().status_code == (404 if case == "missing" else 409)
    task.apply_async.assert_not_called()


@pytest.mark.parametrize("case", ["ok", "missing", "ignored", "failed"])
def test_worker(case):
    worker = object.__new__(handler.VideoDownloader)
    worker.task = MagicMock()
    worker.task.is_stopped.return_value = False
    worker._dl_single_vid = MagicMock(return_value=case != "failed")
    worker._notify = MagicMock()
    worker._delete_from_pending = MagicMock()
    worker.move_to_archive = MagicMock()
    with (
        patch.object(handler, "PendingInteract") as pending,
        patch.object(handler, "record"),
        patch.object(handler, "Attempt"),
        patch.object(handler, "index_new_video"),
        patch.object(handler, "download_window", return_value={"open": False}),
        patch.object(handler, "RedisQueue") as queue,
        patch.object(handler, "DownloadPostProcess") as post,
    ):
        item = dict(ITEM, status="ignore") if case == "ignored" else ITEM
        pending.return_value.get_item.return_value = (
            ({}, 404) if case == "missing" else (item, 200)
        )
        assert worker.run_one(VID) is (case == "ok")
        queue.assert_not_called()
        post.return_value.run.assert_not_called()
        if case in ("ok", "failed"):
            worker._dl_single_vid.assert_called_once_with(VID, "abc")
        else:
            worker._dl_single_vid.assert_not_called()
        if case == "ok":
            worker._delete_from_pending.assert_called_once_with(VID)
            post.return_value.embed_metadata.assert_called_once_with([VID])
            post.return_value.get_comments.assert_called_once_with([VID])
        else:
            worker._delete_from_pending.assert_not_called()


def test_manual_chain_keeps_closed_queue_asleep(runs):
    run = runs()
    assert run.request("first") == "requested"
    task = MagicMock()
    task.request.id = run.job
    task.is_stopped.return_value = False
    worker = object.__new__(handler.VideoDownloader)
    worker.task = task
    calls = []

    def transfer(video):
        calls.append(video)
        if video == "first":
            for vid in [VID, "last", VID]:
                assert runs().request(vid) == "queued"
            assert run.positions() == {VID: 1, "last": 2}
        return video != VID

    worker.run_one = transfer
    worker.run_queue = MagicMock()
    with (
        patch.object(tasks, "TaskManager"),
        patch.object(tasks.VerificationGate, "current", return_value=None),
        patch.object(tasks, "VideoDownloader", return_value=worker),
        patch.object(tasks, "record"),
        patch.object(handler, "record"),
    ):
        result = tasks.download_pending.run.__func__(task, single_id="first")
    assert calls == ["first", VID, "last"]
    assert result == "downloaded 2 video(s)."
    worker.run_queue.assert_not_called()
    assert runs().request("new") == "requested"


def test_immediate_preempts_scheduled_even_during_pacing(runs):
    worker = object.__new__(handler.VideoDownloader)
    worker.task = MagicMock()
    worker.task.is_stopped.return_value = False
    worker.config = {}
    worker.immediate = runs("owner")
    assert worker.immediate.start(None, None)
    assert not runs("other").start(None, None)
    first = dict(ITEM, youtube_id="first")
    second = dict(ITEM, youtube_id="second")
    worker._get_next = MagicMock(side_effect=[first, second, second, None])
    worker._reset_auto = MagicMock()
    worker._post_process = MagicMock()
    calls = []

    def scheduled(item, observed):
        calls.append(item["youtube_id"])
        if item == first:
            runs().request(VID)
        return True

    worker._download = scheduled
    worker.run_one = lambda vid: calls.append(vid) or True

    def pace(config):
        if "late" not in calls:
            runs().request("late")

    with (
        patch.object(handler, "download_window", return_value=None),
        patch.object(handler, "observe_window"),
        patch.object(handler, "record"),
        patch.object(handler, "rand_sleep", side_effect=pace),
    ):
        assert worker.run_queue() == (4, 0)
    assert calls == ["first", VID, "late", "second"]


@patch.object(handler, "record")
def test_stream_progress(record):
    """Expose real stream metrics without logging every progress packet."""
    from common.serializers import NotificationSerializer

    worker = object.__new__(handler.VideoDownloader)
    worker.task = MagicMock()
    worker.transfer = dict(
        video_id=VID, title="Volume", channel="TEACH", single=True
    )
    worker.transfer_start = handler.monotonic()
    worker.transfer["steps"] = {}
    worker.transferring = False
    worker._progress_hook({"downloaded_bytes": 32})
    first = worker.task.send_progress.call_args.kwargs
    assert first["progress"] is False and "total" not in first["transfer"]
    worker._progress_hook(
        dict(
            downloaded_bytes=32,
            total_bytes_estimate=64,
            speed=8.5,
            eta=4,
            url="secret",
        )
    )
    sample = worker.task.send_progress.call_args.kwargs
    payload = dict(
        id="run",
        title="Downloading",
        group="download:run",
        api_stop=True,
        api_start=True,
        level="info",
        messages=["Volume"],
        **sample,
    )
    data = NotificationSerializer(payload).data
    assert data["transfer"] == dict(
        worker.transfer,
        phase="transfer",
        downloaded=32,
        total=64,
        estimated=True,
        speed=8.5,
        eta=4,
    )
    assert data["progress"] == 0.5 and "secret" not in str(data)
    worker._progress_hook(
        {"status": "finished", "total_bytes": 64, "downloaded_bytes": 64}
    )
    assert (
        worker.task.send_progress.call_args.kwargs["transfer"]["phase"]
        == "processing"
    )
    record.assert_called_once_with(worker.task, "transfer", item=VID)
    del payload["transfer"]
    assert "transfer" not in NotificationSerializer(payload).data


def test_scheduled_moves_are_distinct_from_up_next(runs):
    from download.src import scheduled

    run = runs("job")
    assert run.start(None, None)
    run.take("active")
    runs().request("requested")
    assert not scheduled.edit(["active"], "top", 0)
    assert not scheduled.edit(["requested"], "bottom", 0)
    assert scheduled.edit(["a", "b", "c"], "top", 0)
    assert not scheduled.edit(["c"], "up", 0)
    assert scheduled.edit(["c"], "up", 1)
    assert scheduled.read()["first"] == ["a", "c", "b"]
    assert scheduled.edit(["a"], "down", 2)
    assert scheduled.read()["first"] == ["c", "a", "b"]
    assert scheduled.edit(["a", "b"], "bottom", 3)
    assert scheduled.edit(["b"], "up", 4)
    assert scheduled.read()["last"] == ["b", "a"]
    assert runs().positions() == {"requested": 1}
    run.release()
    assert scheduled.read()["first"] == ["c"]
    scheduled.discard("c")
    assert not scheduled.read()["first"]
    assert scheduled.edit(["b"], "up", 6)
    assert scheduled.read()["last"] == ["a"]
    assert scheduled.edit(["a"], "auto", 7)
    assert not scheduled.sort(scheduled.read())


def test_scheduled_selection_preserves_window_and_auto_filters():
    from download.src import scheduled

    state = {"first": ["a", "b"], "last": ["c"]}
    query = {
        "bool": {
            "must_not": [{"terms": {"channel_id": ["closed"]}}],
            "must": [{"term": {"auto_start": True}}],
        }
    }
    sort = scheduled.sort(state)
    ranks = sort[0]["_script"]["script"]["params"]["ranks"]
    assert ranks == {"a": -2, "b": -1, "c": 1}
    with (
        patch.object(scheduled.channel_order, "pick") as pick,
        patch.object(scheduled.channel_order, "next_item") as normal,
    ):
        pick.side_effect = ["b", None, None, "c"]
        normal.side_effect = ["middle", False]
        assert scheduled.next_item(query, {}, state) == "b"
        normal.assert_not_called()
        assert scheduled.next_item(query, {}, state) == "middle"
        assert normal.call_args.args[0]["bool"] == {
            "filter": [query],
            "must_not": [{"ids": {"values": ["c"]}}],
        }
        assert scheduled.next_item(query, {}, state) == "c"
        pick.assert_called_with(query, [{"ids": {"values": ["c"]}}], sort)
        assert all(call.args[0] == query for call in pick.call_args_list)


def test_scheduled_view_rejects_stale_and_ineligible():
    def send(ids, admin=True):
        req = APIRequestFactory().post(
            "/", {"action": "top", "ids": ids, "revision": 0}, format="json"
        )
        user = MagicMock(is_staff=admin)
        user.groups.filter.return_value.exists.return_value = False
        force_authenticate(req, user=user)
        return views.ScheduledOrderView.as_view()(req).status_code

    with patch.object(views.scheduled.channel_order, "search") as search:
        search.return_value = {"hits": {"hits": [{"_id": VID}]}}
        assert send([VID], False) == 403
        assert send([VID, VID]) == 400
        assert send([VID, "00000000000"]) == 409
        assert send([VID]) == 204
        assert send([VID]) == 409
        filters = search.call_args.args[0]["query"]["bool"]
        assert {"term": {"status": "pending"}} in filters["filter"]
        assert {"exists": {"field": "message"}} in filters["must_not"]


def test_waiting_group_moves_are_atomic(runs):
    run = runs("job")
    assert run.start(None, None)
    run.take("active")
    for vid in ["a", "b", "c", "d"]:
        runs().request(vid)
    assert run.edit_group(["b", "d"], "top")
    assert list(run.positions()) == ["b", "d", "a", "c"]
    assert run.edit_group(["d", "a"], "bottom")
    assert not run.edit_group(["a", "d"], "remove")
    assert not run.edit_group(["active", "c"], "remove")
    assert list(run.positions()) == ["b", "c", "d", "a"]
    assert run.edit_group(["b", "a"], "remove")
    assert list(run.positions()) == ["c", "d"]
    assert run.snapshot()["active"] == "active"


def test_bulk_queue_clear_retires_positions():
    from download.src import scheduled

    scheduled.edit(["a", "b"], "top", 0)
    scheduled.edit(["c"], "bottom", 1)
    with patch.object(
        scheduled.channel_order,
        "search",
        return_value={"hits": {"hits": [{"_id": "b"}]}},
    ):
        scheduled.prune()
    assert scheduled.read() == {"first": ["b"], "last": [], "revision": 3}


@pytest.mark.parametrize(
    "action,expected",
    [
        ("up", "bcaedf"),
        ("down", "adbcfe"),
    ],
)
def test_waiting_steps_preserve_selected_runs(runs, action, expected):
    run = runs("job")
    assert run.start(None, None)
    run.take("active")
    for vid in "abcdef":
        runs().request(vid)
    assert run.edit_group(list("bce"), action)
    assert list(run.positions()) == list(expected)
    assert run.snapshot()["active"] == "active"


def test_waiting_step_skips_hidden_and_rejects_stale_snapshot(runs):
    run = runs("job")
    assert run.start(None, None)
    run.take("active")
    for vid in "abxc":
        runs().request(vid)
    snap = list(run.positions())
    assert run.edit_group(["c"], "up", snap, set("abc"))
    assert list(run.positions()) == list("acxb")
    assert not run.edit_group(["c"], "up", snap, set("abc"))
    assert not run.edit_group(["x"], "up", visible=set("abc"))
    assert list(run.positions()) == list("acxb")


def test_scheduled_steps_cross_groups_preserving_order():
    from download.src import scheduled

    assert scheduled.edit(list("abcd"), "top", 0)
    assert scheduled.edit(list("efgh"), "bottom", 1)
    assert scheduled.edit(list("bcijefh"), "up", 2)
    assert scheduled.read() == dict(
        first=list("bcadij"), last=list("hg"), revision=3
    )
    assert not scheduled.edit(list("ij"), "down", 2)
    assert scheduled.edit(list("bijefh"), "down", 3)
    assert scheduled.read() == dict(
        first=list("cbad"), last=list("efgh"), revision=4
    )


def test_bulk_step_endpoints(runs):
    ids = [str(i) * 11 for i in range(4)]
    run = runs("job")
    assert run.start(None, None)
    run.take("active")
    for vid in ids:
        runs().request(vid)

    def send(method, videos, **extra):
        req = method(
            "/", dict(ids=videos, action="up", **extra), format="json"
        )
        force_authenticate(req, user=MagicMock(is_staff=True))
        return views.ScheduledOrderView.as_view()(req).status_code

    factory = APIRequestFactory()
    visible = {vid: {} for vid in ids if vid != ids[1]}

    def fill(positions, rows):
        rows.update(visible)
        return True

    with patch.object(
        views.DownloadApiListView, "_load_missing", side_effect=fill
    ):
        assert send(factory.patch, ids[2:]) == 204
        assert list(run.positions()) == [ids[2], ids[1], ids[3], ids[0]]
        assert send(factory.patch, [VID, VID]) == 400
        assert send(factory.patch, [ids[1]]) == 409
    with patch.object(
        views.DownloadApiListView, "_load_missing", return_value=False
    ):
        assert send(factory.patch, ids[2:]) == 503
    with patch.object(views.scheduled.channel_order, "search") as search:
        batch = [VID, "55555555555"]
        search.return_value = {"hits": {"hits": [{"_id": v} for v in batch]}}
        assert send(factory.post, batch, revision=0) == 204
        assert views.scheduled.read()["first"] == batch
        assert send(factory.post, batch, revision=0) == 409
