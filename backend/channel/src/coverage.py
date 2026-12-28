"""On-demand snapshots of accessible channel uploads. Never enqueue media."""

import json
import os
import re
import stat
from collections import Counter
from tempfile import NamedTemporaryFile

from appsettings.src.config import AppConfig
from channel.src.admission import excluded_ids
from channel.src.policies import check_channel
from common.src.env_settings import EnvironmentSettings
from common.src.es_connect import ElasticWrap
from common.src.file_paths import child_path, indexed_video
from common.src.ta_redis import RedisArchivist
from django.utils import timezone
from download.src.yt_dlp_base import YtWrap
from video.src.constants import VideoTypeEnum


class ScanLog:
    """Continuation failures can leave only the first pages."""

    incomplete = False

    def debug(self, message):
        pass

    def warning(self, message):
        self.incomplete = True

    def error(self, message):
        self.incomplete = True


def uploads(channel, progress):
    """Probe all three tabs independently of subscription settings."""
    cid = channel["channel_id"]
    check_channel(cid)
    config = AppConfig().config
    found = {}
    issues = []
    read = 0
    for tab in VideoTypeEnum.values_known():
        progress(f"Reading {tab}")
        log = ScanLog()
        options = {
            "extract_flat": True,
            "skip_download": True,
            "ignoreerrors": False,
            "logger": log,
        }
        url = f"https://www.youtube.com/channel/{cid}/{tab}"
        result, error = YtWrap(options, config).extract(url)
        # YtWrap returns (None, None) for a nonexistent tab.
        if (
            result is None
            and error is None
            and tab not in (channel.get("channel_tabs") or [])
        ):
            continue
        if (
            not result
            or result.get("channel_id") != cid
            or result.get("entries") is None
        ):
            issues.append(f"Could not verify the {tab} tab.")
            continue

        read += 1
        entries = result["entries"]
        expected = (result.get("playlist_count"), result.get("n_entries"))
        if (
            error
            or log.incomplete
            or any(isinstance(n, int) and n != len(entries) for n in expected)
        ):
            issues.append(f"The {tab} listing may be incomplete.")
        invalid = 0
        for item in entries:
            if (
                not isinstance(item, dict)
                or not isinstance(item.get("id"), str)
                or not re.fullmatch(r"[A-Za-z0-9_-]{11}", item["id"])
                or item.get("channel_id") not in (None, cid)
            ):
                invalid += 1
                continue
            if item.get("live_status") in (
                "is_live",
                "is_upcoming",
            ) or item.get("availability") in (
                "private",
                "needs_auth",
                "subscriber_only",
                "premium_only",
            ):
                continue
            vid = item["id"]
            found.setdefault(
                vid,
                {
                    "id": vid,
                    "title": (item.get("title") or vid)[:500],
                    "tab": tab,
                },
            )
        if invalid:
            issues.append(
                f"Could not identify {invalid} entries on the {tab} tab."
            )
    if not read:
        raise RuntimeError("No channel upload listings could be verified.")
    return found, issues


def lookup(index, ids, fields):
    """Check a bounded set of IDs. A failed lookup never means zero hits."""
    body = {
        "size": len(ids),
        "_source": fields,
        "query": {"ids": {"values": ids}},
    }
    result, code = ElasticWrap(f"{index}/_search").get(
        data=body, print_error=False
    )
    if (
        code != 200
        or result.get("timed_out")
        or result.get("_shards", {}).get("failed")
    ):
        raise RuntimeError("Could not verify the library and queue.")
    return {hit["_id"]: hit["_source"] for hit in result["hits"]["hits"]}


def file_state(cid, vid, source):
    if source.get("channel", {}).get("channel_id") != cid or not os.path.isdir(
        EnvironmentSettings.MEDIA_DIR
    ):
        return "unverified"
    try:
        path = indexed_video(EnvironmentSettings.MEDIA_DIR, source, vid)
        info = path.stat()
    except FileNotFoundError:
        return "missing_file"
    except (ValueError, OSError):
        return "unverified"
    if not stat.S_ISREG(info.st_mode):
        return "unverified"
    return "saved" if info.st_size else "missing_file"


def classify(cid, rows, progress):
    ids = list(rows)
    excluded = excluded_ids(ids)
    for offset in range(0, len(ids), 500):
        end = offset + 500
        batch = ids[offset:end]
        progress(f"Checking files and queue · {offset} of {len(ids)} checked")
        saved = lookup("ta_video", batch, ["media_url", "channel.channel_id"])
        queue = lookup("ta_download", batch, ["status", "message"])
        for vid in batch:
            if vid in saved:
                state = file_state(cid, vid, saved[vid])
            elif vid in excluded:
                state = "excluded"
            elif vid not in queue:
                state = "unqueued"
            elif queue[vid].get("status") == "ignore":
                state = "ignored"
            elif queue[vid].get("status") == "pending":
                state = "error" if queue[vid].get("message") else "queued"
            else:
                state = "unverified"
            rows[vid]["state"] = state
    return Counter(row["state"] for row in rows.values())


def scan(channel, progress):
    rows, issues = uploads(channel, progress)
    counts = classify(channel["channel_id"], rows, progress)
    if counts["unverified"]:
        issues.append(
            "Some local files or queue records could not be verified."
        )
    total = len(rows)
    percent = None
    if total and not issues:
        percent = round(100 * counts["saved"] / total, 1)
        # A large channel can round to 100% despite missing uploads.
        if counts["saved"] < total:
            percent = min(percent, 99.9)
    return {
        "checked": timezone.now().isoformat(),
        "issues": issues,
        "counts": dict(counts),
        "total": total,
        "percent": percent,
        "rows": list(rows.values()),
    }


def job_key(cid):
    return EnvironmentSettings.REDIS_NAME_SPACE + "channel-inventory:" + cid


def current_job(cid):
    return RedisArchivist().conn.get(job_key(cid))


def snapshot_path(cid):
    check_channel(cid)
    return child_path(
        EnvironmentSettings.CACHE_DIR, "channel-inventory", f"{cid}.json"
    )


def save(cid, snapshot):
    """Keep the previous result until its replacement is fully written."""
    path = snapshot_path(cid)
    path.parent.mkdir(exist_ok=True, parents=True)
    temp = NamedTemporaryFile(
        mode="w", encoding="utf-8", dir=path.parent, delete=False
    )
    try:
        with temp:
            json.dump(snapshot, temp, ensure_ascii=False)
        os.replace(temp.name, path)
    finally:
        if os.path.exists(temp.name):
            os.unlink(temp.name)


def report(cid, state, page):
    try:
        with snapshot_path(cid).open(encoding="utf-8") as file:
            snapshot = json.load(file)
    except FileNotFoundError:
        return None
    rows = snapshot.pop("rows")
    if state:
        rows = [row for row in rows if row["state"] == state]
    start = (page - 1) * 25
    end = start + 25
    return {**snapshot, "matches": len(rows), "rows": rows[start:end]}
