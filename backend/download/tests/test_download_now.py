"""An immediate download never opens the queue or changes its schedule."""

# flake8: noqa: E402
import os
from unittest.mock import MagicMock, patch

import django

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()

import pytest
from download import views
from download.src import yt_dlp_handler as handler
from rest_framework.test import APIRequestFactory, force_authenticate

pytestmark = pytest.mark.django_db

VID = "abcdefghijk"
ITEM = dict(
    youtube_id=VID, channel_id="abc", status="pending", vid_type="videos"
)


@pytest.fixture
def api():
    with (
        patch.object(views, "PendingInteract") as pending,
        patch.object(views, "download_pending") as task,
        patch.object(views, "TaskManager") as manager,
        patch.object(views.VerificationGate, "current") as gate,
    ):
        pending.return_value.get_item.return_value = (ITEM, 200)
        task.delay.return_value.id = "job"
        manager.return_value.get_pending.return_value = False
        gate.return_value = None
        yield pending, task, manager, gate


def request_now():
    req = APIRequestFactory().post("/", {"status": "now"}, format="json")
    force_authenticate(req, user=MagicMock(is_staff=True))
    return views.DownloadApiView.as_view()(req, video_id=VID)


def test_request_only_one(api):
    pending, task, _, _ = api
    response = request_now()
    assert response.status_code == 202
    assert response.data["task_id"] == "job"
    task.delay.assert_called_once_with(single_id=VID)
    pending.return_value.update_status.assert_not_called()


@pytest.mark.parametrize("case", ["busy", "verify", "ignored", "missing"])
def test_unavailable(api, case):
    pending, task, manager, gate = api
    if case == "busy":
        manager.return_value.get_pending.return_value = True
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
    task.delay.assert_not_called()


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
