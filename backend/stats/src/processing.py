"""Single-host processing queue. The scheduler only starts approved jobs."""

import fcntl
import json
import logging
import os
import re
import subprocess
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4

from appsettings import features
from channel.src.policies import Conflict, require
from common.src.env_settings import EnvironmentSettings as Env
from django.db import close_old_connections
from django.utils import timezone
from django_celery_beat.models import IntervalSchedule, PeriodicTask
from stats.src import hardware
from stats.src import processing_trials as trials
from stats.src.processing_groups import DEFAULTS, GROUPS
from task.src.download_window import is_open

LOG = logging.getLogger(__name__)
TASK = "channelvault.processing"
FINAL = ("complete", "failed", "interrupted")


def defaults():
    return dict(
        revision=0,
        paused=False,
        jobs=[],
        plan=dict(
            enabled=False,
            start="23:00",
            end="07:00",
            days=list(range(7)),
            devices=["cpu"],
            parallel=1,
            groups=dict(DEFAULTS),
        ),
    )


def validate(plan, hardware, profiles):
    require(isinstance(plan, dict) and set(plan) == set(defaults()["plan"]))
    for key in ("start", "end"):
        require(
            isinstance(plan[key], str)
            and re.fullmatch(
                r"(?:[01]\d|2[0-3]):[0-5]\d", plan[key], re.ASCII
            ),
            "Use HH:MM.",
        )
    require(
        type(plan["enabled"]) is bool and plan["start"] != plan["end"],
        "Choose different start and end times.",
    )
    days = plan["days"]
    require(
        isinstance(days, list)
        and days
        and all(type(d) is int and 0 <= d < 7 for d in days)
        and len(set(days)) == len(days),
        "Choose start days.",
    )
    ids = plan["devices"]
    require(
        isinstance(ids, list)
        and ids
        and all(isinstance(d, str) and d in hardware for d in ids)
        and len(ids) == len(set(ids)),
        "Choose available devices.",
    )
    require(
        type(plan["parallel"]) is int
        and 1 <= plan["parallel"] <= min(3, len(ids)),
        "Choose up to three jobs, one per selected device.",
    )
    groups = plan["groups"]
    require(
        isinstance(groups, dict)
        and groups.keys() <= GROUPS.keys()
        and all(
            isinstance(x, str) and (not x or x in profiles)
            for x in groups.values()
        ),
        "Check group profiles.",
    )


def active(plan, now):
    if not plan["enabled"]:
        return True
    clock = now.strftime("%H:%M")
    previous = plan["start"] > plan["end"] and clock < plan["end"]
    return (now.weekday() - previous) % 7 in plan["days"] and is_open(
        plan, clock
    )


def open_now(plan):
    return active(
        plan, timezone.localtime(timezone=timezone.get_default_timezone())
    )


@contextmanager
def lock(name, blocking=True):
    with (Path(Env.CACHE_DIR) / ("processing-" + name + ".lock")).open(
        "a"
    ) as f:
        try:
            fcntl.flock(f, fcntl.LOCK_EX | (0 if blocking else fcntl.LOCK_NB))
        except BlockingIOError:
            yield False
            return
        yield True


@contextmanager
def state(write=True):
    path = Path(Env.CACHE_DIR) / "processing-v1.json"
    with lock("state"):
        data = json.loads(path.read_text()) if path.exists() else defaults()
        yield data
        if write:
            with tempfile.TemporaryDirectory(dir=Env.CACHE_DIR) as folder:
                tmp = Path(folder) / "state"
                tmp.write_text(json.dumps(data, allow_nan=False))
                tmp.replace(path)


def add(data, entry, target, device):
    require(type(target) is int and target in (15, 25, 35))
    require(
        device == "auto" or device in data["plan"]["devices"],
        "Choose an enabled encoder.",
    )
    jobs = data["jobs"]
    for job in jobs:
        if (
            job["video"],
            job["fingerprint"],
            job["target"],
            job["choice"],
        ) == (entry["video"], entry["fingerprint"], target, device):
            require(
                job["status"] in ("failed", "interrupted"),
                "This trial is already queued or complete.",
            )
    if len(jobs) >= 150:
        old = next((j for j in jobs if j["status"] in FINAL), None)
        require(old, "Queue full.")
        jobs.remove(old)
    jobs.append(
        dict(
            **entry,
            id=uuid4().hex,
            choice=device,
            target=target,
            status="queued",
            cuts=[],
            device=None,
            created=int(time.time()),
            message=""
        )
    )


def control(data, cmd):
    action = cmd["action"]
    if action == "pause":
        require(type(cmd.get("paused")) is bool)
        data["paused"] = cmd["paused"]
        return
    job = next((j for j in data["jobs"] if j["id"] == cmd.get("id")), None)
    require(job is not None, "Job no longer available.")
    require(
        job["status"] in ("queued", "held"), "Only waiting jobs can change."
    )
    if action == "cancel":
        data["jobs"].remove(job)
    else:
        require(action in ("hold", "resume"))
        job["status"] = "held" if action == "hold" else "queued"


def wake():
    # Beat also recovers work after worker or broker restarts.
    interval = IntervalSchedule.objects.filter(
        every=60, period="seconds"
    ).first() or IntervalSchedule.objects.create(every=60, period="seconds")
    PeriodicTask.objects.get_or_create(
        name=TASK,
        defaults={"task": TASK, "interval": interval, "expire_seconds": 55},
    )


def submit(cmd, hardware, profiles):
    require(isinstance(cmd, dict) and isinstance(cmd.get("action"), str))
    action = cmd["action"]
    if action not in ("pause", "save"):
        require(features.enabled(features.TRIALS), "Trials are disabled.")
    if action == "add":
        entry = trials.describe(cmd.get("video"))
        wake()
    with state() as data:
        if action == "save":
            if cmd.get("revision") != data["revision"]:
                raise Conflict
            validate(cmd.get("plan"), hardware, profiles)
            data.update(plan=cmd["plan"], revision=data["revision"] + 1)
        elif action == "add":
            add(data, entry, cmd.get("target"), cmd.get("device"))
        else:
            control(data, cmd)


def allocate(data, available):
    waiting = [j for j in data["jobs"] if j["status"] == "queued"]
    plan = data["plan"]
    free = [d for d in plan["devices"] if d in available]
    batch = []
    for job in waiting:
        if len(batch) >= plan["parallel"] or not free:
            break
        choice = job["choice"]
        if choice == "auto":
            choice = free[0]
        if choice in free:
            free.remove(choice)
            job.update(
                device=choice, status="running", started=int(time.time())
            )
            batch.append(job.copy())
    return batch


def mark(job, **updates):
    with state() as data:
        record = next(j for j in data["jobs"] if j["id"] == job["id"])
        record.update(**updates)


def execute(job):
    close_old_connections()
    try:
        msg = trials.trial(job, lambda cuts: mark(job, cuts=cuts))
        status = "complete"
    except Exception as exc:
        LOG.exception("Processing trial failed for job %s", job["id"])
        status = "failed"
        msg = "Trial failed. Check the worker log."
        if isinstance(exc, subprocess.TimeoutExpired):
            msg = "Sample exceeded its time limit."
        elif isinstance(exc, subprocess.CalledProcessError):
            msg = "FFmpeg failed. Check encoder access, driver and libvmaf."
            if job["device"] != "cpu" and "hevc_nvenc" in exc.cmd:
                msg = hardware.failure(exc)
        elif type(exc) is ValueError:
            msg = str(exc)[:140]
    finally:
        close_old_connections()
    mark(job, status=status, message=msg, finished=int(time.time()))


def pending(jobs):
    return any(j["status"] in ("running", "queued") for j in jobs)


def dispatch_plex():
    if os.getenv("CV_PLEX_PULL") == "1":
        from video.src.plex_playback import scheduled_pull

        scheduled_pull()
    if os.getenv("CV_PLEX_PUSH"):
        from playlist.src.plex_push import scheduled_push

        scheduled_push()


def dispatch():
    with lock("runner", False) as acquired:
        if not acquired:
            return
        dispatch_plex()
        from stats.src import previews

        with state(False) as data:
            trials_waiting = features.enabled(features.TRIALS) and pending(
                data["jobs"]
            )
            preview_waiting = pending(data.get("previews", {}).get("jobs", []))
        if not trials_waiting:
            if preview_waiting:
                previews.dispatch()
            return
        with state(False) as snapshot:
            selected = snapshot["plan"]["devices"]
            waiting = [j for j in snapshot["jobs"] if j["status"] == "queued"]
            selected = [
                uid
                for uid in selected
                if any(j["choice"] in ("auto", uid) for j in waiting)
            ]
            can_start = not snapshot["paused"] and open_now(snapshot["plan"])
        ids = hardware.ready(selected) if can_start and selected else []
        with state() as data:
            for job in data["jobs"]:
                if job["status"] == "running":
                    job.update(
                        status="interrupted",
                        message="Worker stopped. Review and requeue.",
                    )
            if data["paused"] or not open_now(data["plan"]):
                return
            batch = (
                allocate(data, ids)
                if features.enabled(features.TRIALS)
                else []
            )
        if batch:
            with ThreadPoolExecutor(max_workers=len(batch)) as pool:
                list(pool.map(execute, batch))
        elif preview_waiting:
            previews.dispatch()
