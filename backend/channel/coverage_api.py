"""Administrator access to per-channel inventory snapshots."""

from uuid import uuid4

from channel.policy_api import get_channel
from channel.src import coverage
from channel.src.policies import InputError, check_channel
from common.src.ta_redis import RedisArchivist
from common.views_base import AdminOnly, ApiBaseView
from redis.exceptions import LockError
from requests import RequestException
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from task.src.task_manager import TaskManager
from task.tasks import channel_inventory


def active(job):
    if not job:
        return False
    status = TaskManager().get_task(job).get("status")
    return status not in ("SUCCESS", "FAILED", "FAILURE", "REVOKED")


def add_watched(rows):
    ids = [r["id"] for r in rows if r["state"] == "saved"]
    if not ids:
        return
    try:
        saved = coverage.lookup("ta_video", ids, ["player.watched"])
    except (RequestException, RuntimeError):
        return
    for row in rows:
        if row["id"] in saved:
            player = saved[row["id"]].get("player") or {}
            row["watched"] = bool(player.get("watched"))


class InventoryDownloadView(ApiBaseView):
    permission_classes = [IsAuthenticated, AdminOnly]

    def post(self, request, channel_id, video_id=None):
        from playlist.views import PlaylistMissingView

        try:
            check_channel(channel_id)
            page = int(request.query_params.get("page", "1"))
            if not 1 <= page <= 1000000:
                raise ValueError
        except ValueError:
            return Response({"error": "Invalid channel or page."}, status=400)
        mode = request.query_params.get("mode")
        state = request.query_params.get("state", "")
        snapshot = coverage.report(channel_id, state, page)
        entries = [
            {"youtube_id": r["id"]}
            for r in (snapshot or {}).get("rows", [])
            if r["state"] in ("unqueued", "queued")
        ]
        try:
            if video_id:
                return PlaylistMissingView.single(entries, video_id, mode)
            if mode == "selected":
                return PlaylistMissingView.batch(entries, request)
        except RequestException:
            return Response(
                {"error": "Could not check inventory."}, status=503
            )
        return Response({"error": "Select videos."}, status=400)


class CoverageView(ApiBaseView):
    permission_classes = [IsAuthenticated, AdminOnly]

    def get(self, request, channel_id):
        try:
            check_channel(channel_id)
            page = int(request.query_params.get("page", "1"))
            if not 1 <= page <= 1000000:
                raise ValueError
        except ValueError:
            return Response({"error": "Invalid channel or page."}, status=400)
        state = request.query_params.get("state", "")
        snapshot = coverage.report(channel_id, state, page)
        if snapshot and request.query_params.get("watch") == "1":
            add_watched(snapshot["rows"])
        job = coverage.current_job(channel_id)
        pending = bool(job and (not snapshot or snapshot["job"] != job))
        running = pending and active(job)
        return Response(
            {
                "snapshot": snapshot,
                "job": job,
                "running": running,
                "failed": pending and not running,
            }
        )

    def post(self, request, channel_id):
        try:
            doc = get_channel(channel_id)
        except InputError as exc:
            return Response({"error": exc.public_message}, status=400)
        channel = {
            key: doc.get(key)
            for key in ("channel_id", "channel_name", "channel_tabs")
        }
        key = coverage.job_key(channel_id)
        conn = RedisArchivist().conn
        try:
            with conn.lock(key + ":dispatch", timeout=15, blocking_timeout=1):
                job = conn.get(key)
                if not active(job):
                    job = str(uuid4())
                    conn.set(key, job, ex=7200)
                    try:
                        channel_inventory.apply_async(
                            args=[channel], task_id=job
                        )
                    except Exception:
                        conn.delete(key)
                        raise
        except LockError:
            return Response(
                {"error": "Inventory is starting. Refresh in a moment."},
                status=409,
            )
        return Response({"job": job}, status=202)
