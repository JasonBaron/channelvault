"""Short-lived, admin-only history. Never save raw task arguments or errors."""

import json
import logging
import re
import time
from functools import lru_cache

import redis
from common.src.env_settings import EnvironmentSettings
from common.src.es_connect import ElasticWrap
from requests.exceptions import RequestException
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
    "export": "Exporting index",
    "absent": "Index does not exist yet",
    "exported": "Exported index",
    "compress": "Creating ZIP archive",
    "backup": "Created index backup",
    "processed": "Processed records",
    "inventory": "Checking channel uploads",
    "coverage": "Verified files among listed uploads",
    "partial_inventory": "Partial inventory. See channel for details",
    "issue": "Metadata unavailable",
    "queue_error": "Could not add videos to the queue",
    "invalid_cookie": "Reindex stopped because cookies are invalid",
    "queued": "Added to queue",
    "blocked": "Queue paused for YouTube verification",
    "start": "Started",
    "resume": "Retry started",
    "retry": "Waiting to retry",
    "scan": "Checking subscription or URL",
    "subscribed": "Channel subscribed",
    "no_tabs": "No available upload tabs. Check scan depth and channel access",
    "manual_only": "Manual imports only. Automatic discovery skipped",
    "scan_failed": "Could not read channel uploads. Retry the scan",
    "channel_removed": "YouTube removed channel. Scans paused. Archive kept",
    "scanned": "Finished URL",
    "pacing": "Scheduled pause",
    "metadata": "Checking video metadata",
    "scan_backoff": "Provider busy. Waiting to retry",
    "scan_aborted": "Provider unavailable. Scan stopped. Retry later",
    "manual": "Download now requested",
    "queue_restored": "Restored download queue after restart",
    "restored": "Restored Download now after restart",
    "gone": "Video no longer pending",
    "excluded": "Skipped deleted video",
    "full": "Paused at saved-video limit",
    "capacity_unknown": "Channel capacity unavailable or busy",
    "fetch": "Preparing download",
    "transfer": "Transferring media",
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
    "paused": "Subscription scan paused",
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
    "gone": "skipped",
    "blocked": "skipped",
    "retry": "waiting",
    "done": "completed",
    "failed": "failed",
    "paused": "paused",
    "cancelled": "cancelled",
    "skipped": "skipped",
    "stop": "stopping",
    "interrupted": "failed",
    "scan_aborted": "failed",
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


INDEXES = {
    "config": "Settings",
    "video": "Videos",
    "channel": "Channels",
    "download": "Download queue",
    "playlist": "Playlists",
    "subtitle": "Subtitles",
    "comment": "Comments",
}
OUTCOMES = {
    "library": "Already in library",
    "pending": "Already queued",
    "ignored": "Previously ignored",
    "priority": "Prioritized",
    "empty": "No new videos queued",
    "added": "Added to queue",
    "ignore": "Marked ignored",
    "unknown": "No addition confirmed",
    "excluded": "Deleted · Do not download again",
    "limited": "Channel limit reached or unavailable",
}


def display_name(value):
    """Reject links and credential markers in media titles."""
    if not isinstance(value, str) or re.search(
        r"(?i)://|www\.|[?=]|token|secret|cookie|authorization|"
        r"password|bearer|[\x00-\x1f]",
        value,
    ):
        return ""
    return " ".join(value.split())[:120]


def extra(stage, index="", outcome="", media="", filename="", size=0, count=0):
    """Allow only known categories, outcomes and generated archive names."""
    fields = {}
    if index in INDEXES:
        fields["category"] = INDEXES[index]
    if stage == "scanned" and outcome in OUTCOMES:
        fields["outcome"] = OUTCOMES[outcome]
    if stage in ("scanned", "fetch") and (name := display_name(media)):
        fields["media"] = name
    if stage == "backup" and re.fullmatch(
        r"ta_backup-[0-9]{8}-(manual|auto)\.zip", filename
    ):
        fields["file"] = filename
        if type(size) is int and size >= 0:
            fields["bytes"] = size
    if (
        stage in ("exported", "backup", "scanned")
        and type(count) is int
        and count >= 0
    ):
        fields["count"] = count
    return fields


def _scan_label(stage, fields, tab, seconds):
    label = ""
    if stage == "scan" and tab in (
        "videos",
        "shorts",
        "streams",
        "playlist",
        "policy",
    ):
        fields["tab"] = tab.title()
        label += " · " + fields["tab"]
    if (
        stage in ("pacing", "scan_backoff", "scan_aborted")
        and type(seconds) is int
        and seconds > 0
    ):
        fields["seconds"] = seconds
        label += f" · {seconds}s"
    return label


def event(
    stage,
    item="",
    current=0,
    total=0,
    reason="",
    added=0,
    seconds=None,
    tab="",
    **details,
):
    """Only expose normalized IDs, counts and known descriptions."""
    fields = extra(stage, **details)
    label = STAGES[stage]
    label += _scan_label(stage, fields, tab, seconds)
    for value in ("category", "outcome", "media", "file"):
        if value in fields:
            label += " · " + fields[value]
    if "count" in fields:
        label += " · " + str(fields["count"])
    if "bytes" in fields:
        label += f" · {fields['bytes']/1048576:.1f} MiB"
    if isinstance(reason, str) and reason in REASONS and reason != label:
        label += " · " + reason
    if re.fullmatch(
        r"[\w-]{11}|UC[\w-]{22}|PL[\w-]{10,40}", str(item), re.ASCII
    ):
        fields["item"] = str(item)
        label += " · " + str(item)
    if stage == "queued" and type(added) is int:
        label += f" · {added}"
    if type(current) is int and type(total) is int and total > 0:
        fields.update(current=current, total=total)
        label += f" · {current}/{total}"
    return {"at": int(time.time()), "text": label, "stage": stage, **fields}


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


def _metadata_progress(key, current, total, flat):
    """Only keep the latest inner counter. Preserve the outer source step."""
    if (
        type(current) is not int
        or type(total) is not int
        or not 0 < current <= total
    ):
        return
    pipe = connection().pipeline()
    pipe.hset(
        key,
        mapping={
            "video": current,
            "video_total": total,
            "scan_mode": "Fast add" if flat else "Full metadata",
            "updated": int(time.time()),
        },
    )
    pipe.expire(key, LIFETIME)
    pipe.execute()


def _scan_fields(stage, entry, data, pipe, key):
    if stage in ("scan", "scanned"):
        data.update(video="", video_total="", scan_mode="", retry_at="")
    if stage == "scan_backoff":
        data.pop("percent")
        data["retry_at"] = entry["at"] + entry.get("seconds", 0)
        data.pop("detail")
        pipe.hincrby(key, "retry", 1)


def write(job, title, stage, **context):
    """Append and cap the log atomically, with expiry for evicted runs."""
    if not re.fullmatch(r"[a-zA-Z0-9_-]{1,64}", job):
        return
    key = ROOT + "run:" + job
    if stage == "metadata":
        _metadata_progress(key, **context)
        return
    entry = event(stage, **context)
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
    _scan_fields(stage, entry, data, pipe, key)
    if stage == "backup":
        data["result"] = entry["text"]
    if stage == "scanned" and context.get("outcome") in (
        "library",
        "ignored",
        "pending",
    ):
        pipe.hincrby(key, context["outcome"], 1)
    pipe.hset(key, mapping=data)
    if stage in (
        "issue",
        "queue_error",
        "invalid_cookie",
        "miss",
        "verify",
        "scan_failed",
        "channel_removed",
        "scan_aborted",
        "partial_inventory",
        "no_tabs",
    ):
        pipe.hset(key, "last_issue", entry["text"])
    if stage in (
        "issue",
        "queue_error",
        "invalid_cookie",
        "scan_failed",
        "channel_removed",
        "scan_aborted",
        "partial_inventory",
        "no_tabs",
    ):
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


def _video_id(entry):
    """Older events stored the ID only in the formatted message."""
    item = entry.get("item")
    if not item and entry.get("stage") in ("scan", "scanned"):
        item = entry["text"].partition(" · ")[2].partition(" · ")[0]
    if item and re.fullmatch(r"[a-zA-Z0-9_-]{11}", item):
        return item
    return None


def _local_titles(ids):
    """One bounded, best-effort lookup for the selected run only."""
    query = {
        "query": {"ids": {"values": sorted(ids)}},
        "_source": ["title"],
        "size": 2 * len(ids),
    }
    try:
        data, status = ElasticWrap("ta_video,ta_download/_search").get(
            query, timeout=1, print_error=False
        )
    except (RequestException, ValueError):
        return {}
    if status != 200:
        return {}
    titles = {}
    for hit in data.get("hits", {}).get("hits", []):
        item = hit["_id"]
        title = display_name(hit.get("_source", {}).get("title"))
        if title and (
            item not in titles or hit["_index"].startswith("ta_video")
        ):
            titles[item] = title
    return titles


def _add_titles(events):
    """Prefer recorded titles. Never rewrite Redis or infer past outcomes."""
    videos = [(key, e) for e in events if (key := _video_id(e))]
    titles = {key: e["media"] for key, e in videos if e.get("media")}
    missing = {key for key, _ in videos} - titles.keys()
    if missing:
        titles.update(_local_titles(missing))
    for key, entry in videos:
        if not entry.get("media") and key in titles:
            entry["item"] = key
            entry["media"] = titles[key]
            entry["text"] = entry["text"].replace(
                " · " + key, f" · {titles[key]} · {key}", 1
            )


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
    _add_titles(events)
    jobs = [row for row in result if row]
    return {"jobs": jobs, "events": events}


def interrupt_discoveries():
    """Older builds started indexing without a Celery pending record."""
    try:
        jobs = recent(None)["jobs"]
    except (redis.RedisError, OSError):
        LOGGER.warning("Cannot reconcile playlist job history")
        return
    for job in jobs:
        if (
            job.get("title") == TASK_CONFIG["index_playlists"]["title"]
            and job.get("status") == "active"
        ):
            record_id(job.get("id"), "index_playlists", "interrupted")
