"""Admission checks shared by discovery, queue writers and transfers."""

import fcntl
import os
import stat
from contextlib import contextmanager, nullcontext
from pathlib import Path
from string import ascii_letters, digits

from channel.models import VideoExclusion
from channel.src import policies
from common.src.env_settings import EnvironmentSettings
from common.src.es_connect import ElasticWrap
from common.src.file_paths import child_path, media_id
from django.db import transaction
from requests.exceptions import RequestException

EXCLUDED = "Deleted · Do not download again"
FULL = "Saved-video limit reached"
UNAVAILABLE = "Could not verify the saved-video limit"


# Construct lock names from a fixed alphabet. Preserve case and punctuation
# so workers running different versions contend for the same lock.
_LOCK_CHARS = {char: char for char in ascii_letters + digits + "_-"}


def exclusions():
    return VideoExclusion.objects.filter(provider="youtube")


def excluded_ids(ids=None):
    values = exclusions().values_list("video_id", flat=True)
    if ids is None:
        return set(values)
    # Keep large playlist imports within the database parameter limit.
    excluded = set()
    for start in range(0, len(ids), 900):
        end = start + 900
        excluded.update(values.filter(video_id__in=ids[start:end]))
    return excluded


def remove_media(path, cid, vid, title):
    """Only an explicit, successful unlink creates an exclusion."""
    with transaction.atomic():
        VideoExclusion.objects.update_or_create(
            provider="youtube",
            video_id=vid,
            defaults={"channel_id": cid, "title": title or ""},
        )
        Path(path).unlink()


def limits():
    book = policies.read_book()
    return {
        cid: cap
        for cid in book["links"]
        if (cap := policies.effective(book, cid)["saved_limit"])
    }


@contextmanager
def lock(name, wait=True):
    # Workers share the persistent cache. The OS releases locks on exit,
    # even if a worker dies in the middle of a long download.
    filename = "".join(_LOCK_CHARS[char] for char in media_id(name))
    directory = child_path(EnvironmentSettings.CACHE_DIR, "channel-locks")
    directory.mkdir(mode=0o700, exist_ok=True)
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    parent = os.open(directory, flags)
    try:
        flags = os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK
        fd = os.open(filename, flags, 0o600, dir_fd=parent)
    finally:
        os.close(parent)
    with os.fdopen(fd, "r+b") as handle:
        info = os.fstat(handle.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            raise ValueError("Expected a regular lock file with one link")
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | (0 if wait else fcntl.LOCK_NB))
        except BlockingIOError:
            yield False
            return
        yield True


def count(cid, pending=False):
    index = "ta_download" if pending else "ta_video"
    field = "channel_id" if pending else "channel.channel_id"
    filters = [{"term": {field: cid}}]
    if pending:
        filters.append({"term": {"status": "pending"}})
    try:
        data, code = ElasticWrap(f"{index}/_count").get(
            data={"query": {"bool": {"filter": filters}}}
        )
    except RequestException:
        return None
    if code != 200 or data.get("_shards", {}).get("failed"):
        return None
    return data.get("count")


def capacity(cid, cap):
    saved = count(cid)
    queued = count(cid, pending=True)
    if saved is None or queued is None:
        return 0
    return max(0, cap - saved - queued)


def blocked(item, cap, reserve=False):
    vid = item["youtube_id"]
    if exclusions().filter(video_id=vid).exists():
        return EXCLUDED
    if cap:
        cid = item["channel_id"]
        saved = count(cid)
        if saved is None:
            return UNAVAILABLE
        if saved >= cap:
            return FULL
        if reserve and item.get("status") != "pending":
            queued = count(cid, pending=True)
            if queued is None:
                return UNAVAILABLE
            if saved + queued >= cap:
                return "All remaining places are reserved by pending videos"
    return ""


@contextmanager
def admit(rows):
    """Hold the capacity lock until the capped batch is visible."""
    caps = limits()
    capped = any(row.get("channel_id") in caps for row in rows)
    with lock("queue") if capped else nullcontext():
        remaining = {}
        seen = excluded_ids([row["youtube_id"] for row in rows])
        accepted = []
        for row in rows:
            vid = row["youtube_id"]
            if vid in seen:
                continue
            seen.add(vid)
            cid = row.get("channel_id")
            if cid in caps:
                if cid not in remaining:
                    remaining[cid] = capacity(cid, caps[cid])
                if remaining[cid] <= 0:
                    continue
                remaining[cid] -= 1
            accepted.append(row)
        yield accepted, capped


def annotate(rows):
    """Explain paused queue items without changing the stored failure state."""
    from channel.src.inventory import _buckets

    if not rows:
        return
    caps = limits()
    channels = list({r["channel_id"] for r in rows if r["channel_id"] in caps})
    saved = (
        _buckets("ta_video", "channel.channel_id", channels, {})
        if channels
        else {}
    )
    excluded = excluded_ids([r["youtube_id"] for r in rows])
    for row in rows:
        cid = row["channel_id"]
        if row["youtube_id"] in excluded:
            row["blocked_reason"] = EXCLUDED
        elif cid in caps:
            if saved is None:
                row["blocked_reason"] = UNAVAILABLE
            elif saved.get(cid, {}).get("doc_count", 0) >= caps[cid]:
                row["blocked_reason"] = FULL
