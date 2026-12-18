"""Manual timeline jobs. Called under the shared processing runner lock."""

import logging
import time

from channel.src.policies import require
from stats.src import processing as queue
from stats.src import processing_trials as trials
from video.src import storyboard

LOG = logging.getLogger(__name__)


def allowed(data):
    require(
        data.get("previews", {}).get("enabled"),
        "Enable timeline previews first.",
    )
    require("cpu" in data["plan"]["devices"], "Enable CPU in Planner.")


def enqueue(video):
    with queue.state(False) as data:
        allowed(data)
    path = trials.source(video)
    key = storyboard.revision(video, path)
    entry = trials.describe(video, path)
    with queue.state() as data:
        allowed(data)
        jobs = data["previews"]["jobs"]
        if storyboard.complete(storyboard.root() / key):
            return "Already cached."
        if any(
            j["key"] == key and j["status"] in ("queued", "running")
            for j in jobs
        ):
            return "Preview already scheduled."
        jobs[:] = [j for j in jobs if j["key"] != key]
        if len(jobs) >= 150:
            old = next((j for j in jobs if j["status"] in queue.FINAL), None)
            require(old, "Preview queue full.")
            jobs.remove(old)
        queue.wake()
        jobs.append(
            dict(
                key=key,
                title=entry["title"],
                video=video,
                status="queued",
                message="",
            )
        )
    return "Preview queued."


def submit(cmd):
    action = cmd["action"]
    if action == "preview-add":
        return enqueue(cmd.get("video"))
    with queue.state() as data:
        previews = data.setdefault("previews", {"enabled": False, "jobs": []})
        jobs = previews["jobs"]
        if action == "previews":
            require(type(cmd.get("enabled")) is bool)
            previews["enabled"] = cmd["enabled"]
        elif action == "preview-remove":
            job = next((j for j in jobs if j["key"] == cmd.get("key")), None)
            require(job and job["status"] == "queued", "Job already started.")
            jobs.remove(job)
    return "Preview settings updated."


def claim():
    with queue.state() as data:
        previews = data.get("previews", {})
        jobs = previews.get("jobs", [])
        for job in jobs:
            if job["status"] == "running":
                job.update(
                    status="interrupted", message="Worker stopped. Requeue."
                )
        if (
            not previews.get("enabled")
            or data["paused"]
            or "cpu" not in data["plan"]["devices"]
            or not queue.open_now(data["plan"])
        ):
            return None
        for job in jobs:
            if job["status"] == "queued":
                job.update(status="running", started=int(time.time()))
                return job.copy()
    return None


def dispatch():
    job = claim()
    if not job:
        return
    try:
        msg = storyboard.generate(job["video"], job["key"])
        status = "complete"
    except Exception as exc:
        LOG.exception("Preview failed for %s", job["video"])
        status = "failed"
        msg = str(exc) if type(exc) is ValueError else "See worker log."
    with queue.state() as data:
        current = next(
            j for j in data["previews"]["jobs"] if j["key"] == job["key"]
        )
        current.update(
            status=status, message=msg[:140], finished=int(time.time())
        )
