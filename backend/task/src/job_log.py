"""Short-lived, admin-only history. Never save raw task arguments or errors."""

import json
import logging
import re
import time
from functools import lru_cache

import redis
from common.src.env_settings import EnvironmentSettings
from task.src.task_config import TASK_CONFIG

LOGGER = logging.getLogger(__name__)
ROOT = EnvironmentSettings.REDIS_NAME_SPACE + "job-history:"
RECENT = ROOT + "recent"
LIFETIME = 7 * 86400
LIMIT = 200
EVENTS = 2000
STAGES = {
    "recent": "Collecting recently added items",
    "outdated": "Finding outdated metadata",
    "video": "Refreshing video",
    "channel": "Refreshing channel",
    "playlist": "Refreshing playlist",
    "processed": "Processed records",
    "issue": "Metadata unavailable",
    "queue_error": "Could not add videos to the queue",
    "invalid_cookie": "Reindex stopped because cookies are invalid",
    "queued": "Added to queue",
    "blocked": "Queue paused for YouTube verification",
    "start": "Started",
    "resume": "Retry started",
    "retry": "Waiting to retry",
    "scan": "Checking subscription or URL",
    "scanned": "Finished URL",
    "fetch": "Downloading video",
    "index": "Indexing video",
    "archive": "Moving file to the library",
    "saved": "Saved video",
    "embed": "Finished metadata step",
    "embedding": "Embedding metadata",
    "playlists": "Refreshing playlists",
    "matching": "Matching videos to playlists",
    "comments": "Checking comments",
    "cleanup": "Checking retention rules",
    "interrupted": "Interrupted by worker restart",
    "verify": "YouTube verification requested",
    "miss": "Download failed",
    "stop": "Stop requested",
    "cancelled": "Stopped",
    "done": "Completed",
    "failed": "Task failed",
    "skipped": "Another run is already in progress",
}
REASONS = {
    "Private video",
    "Membership required",
    "Verification required",
    "Sign-in required",
    "Unavailable",
    "Timed out",
    "Format unavailable",
    "Download failed",
    "Connection failed",
    "Archive move failed",
    "Indexing failed",
    "YouTube verification required",
}
STATES = {
    "blocked": "skipped",
    "retry": "waiting",
    "done": "completed",
    "failed": "failed",
    "cancelled": "cancelled",
    "skipped": "skipped",
    "stop": "stopping",
    "interrupted": "failed",
}


@lru_cache(maxsize=1)
def connection():
    """Reuse one short-timeout client per process."""
    return redis.from_url(
        EnvironmentSettings.REDIS_CON,
        decode_responses=True,
        socket_timeout=0.5,
        socket_connect_timeout=0.5,
    )


def event(stage, item="", current=0, total=0, reason="", added=0):
    """Only expose normalized IDs, counts and known descriptions."""
    label = STAGES[stage]
    if isinstance(reason, str) and reason in REASONS and reason != label:
        label += " · " + reason
    if re.fullmatch(
        r"[\w-]{11}|UC[\w-]{22}|PL[\w-]{10,40}", str(item), re.ASCII
    ):
        label += " · " + str(item)
    if stage == "queued" and type(added) is int:
        label += f" · {added}"
    if type(current) is int and type(total) is int and total > 0:
        label += f" · {current}/{total}"
    return {"at": int(time.time()), "text": label, "stage": stage}


def record(task, stage, **context):
    """Record milestones, never per-packet download callbacks."""
    job = getattr(getattr(task, "request", None), "id", None)
    record_id(job, getattr(task, "name", None), stage, **context)


def record_id(job, name, stage, **context):
    """Ignore unknown tasks and keep worker execution independent of Redis."""
    if (
        not isinstance(job, str)
        or not isinstance(name, str)
        or name not in TASK_CONFIG
        or stage not in STAGES
    ):
        return
    try:
        write(job, TASK_CONFIG[name]["title"], stage, **context)
    except (redis.RedisError, OSError, TypeError, ValueError):
        LOGGER.warning("Job history unavailable for %s", name)


def percentage(stage, current=0, total=0, **_):
    """Only show measurable phase progress."""
    if stage == "done":
        return 100
    if type(current) is not int or type(total) is not int or total <= 0:
        return ""
    if stage in ("scan", "embedding", "video", "channel", "playlist"):
        current -= 1
    return min(100, max(0, 100 * current // total))


def write(job, title, stage, **context):
    """Append and cap the log atomically, with expiry for evicted runs."""
    if not re.fullmatch(r"[a-zA-Z0-9_-]{1,64}", job):
        return
    entry = event(stage, **context)
    key = ROOT + "run:" + job
    log = key + ":events"
    data = {
        "id": job,
        "title": title,
        "updated": entry["at"],
        "percent": percentage(stage, **context),
        "status": STATES.get(stage, "active"),
        "detail": entry["text"],
    }
    pipe = connection().pipeline()
    pipe.hsetnx(key, "started", entry["at"])
    pipe.hset(key, mapping=data)
    if stage in ("issue", "queue_error", "invalid_cookie", "miss", "verify"):
        pipe.hset(key, "last_issue", entry["text"])
    if stage in ("issue", "queue_error", "invalid_cookie"):
        pipe.hincrby(key, "issues", 1)
    if stage == "queued" and type(context.get("added")) is int:
        pipe.hincrby(key, "added", context["added"])
    if stage in ("miss", "saved", "retry", "embed", "scanned"):
        pipe.hincrby(key, stage, 1)
    pipe.hincrby(key, "event_count", 1)
    pipe.rpush(log, json.dumps(entry))
    pipe.ltrim(log, -EVENTS, -1)
    pipe.expire(key, LIFETIME)
    pipe.expire(log, LIFETIME)
    pipe.zadd(RECENT, {job: time.time()})
    pipe.zremrangebyrank(RECENT, 0, -LIMIT - 1)
    pipe.expire(RECENT, LIFETIME)
    pipe.execute()


def recent(selected):
    """Fetch summaries and at most one bounded event log."""
    client = connection()
    ids = client.zrevrange(RECENT, 0, LIMIT - 1)
    pipe = client.pipeline(transaction=False)
    for job in ids:
        pipe.hgetall(ROOT + "run:" + job)
    if selected in ids:
        pipe.lrange(ROOT + "run:" + selected + ":events", 0, -1)
    result = pipe.execute()
    events = (
        [json.loads(row) for row in result.pop()] if selected in ids else []
    )
    jobs = [row for row in result if row]
    return {"jobs": jobs, "events": events}
