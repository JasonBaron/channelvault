"""One selector for subscription discovery and the read-only preview."""

from datetime import datetime
from time import time
from zoneinfo import ZoneInfo

from channel.src.remote_query import get_last_channel_videos
from common.src.env_settings import EnvironmentSettings
from common.src.es_connect import IndexPaginate
from download.src.yt_dlp_base import YtWrap


def timestamp(value):
    try:
        return int(float(value))
    except (TypeError, ValueError, OverflowError):
        return 0


def date_timestamp(value, pattern):
    try:
        date = datetime.strptime(value, pattern)
        return int(
            date.replace(tzinfo=ZoneInfo(EnvironmentSettings.TZ)).timestamp()
        )
    except (ValueError, TypeError):
        return 0


def published(entry, local):
    # Older indexed videos can have a calendar date instead of epoch seconds.
    known = local.get("published")
    return (
        timestamp(known)
        or date_timestamp(known, "%Y-%m-%d")
        or date_timestamp(entry.get("upload_date"), "%Y%m%d")
        or timestamp(entry.get("timestamp"))
    )


def match_title(title, words):
    return any(
        s.strip().casefold() in title.casefold()
        for s in words.split(",")
        if s.strip()
    )


def access_reason(p, item):
    if item.get("live_status") in ("is_live", "is_upcoming"):
        return "Upcoming or live"
    access = item.get("availability")
    if access in ("private", "needs_auth"):
        return "Access required"
    if access in ("subscriber_only", "premium_only") and not p["members"]:
        return "Members only"
    return ""


def date_reason(p, when, now, cutoff):
    if (p["days"] or cutoff is not None) and not when:
        return "Unknown upload date"
    if cutoff is not None and when < cutoff:
        return "Before publication cutoff"
    if p["days"] and now - when > p["days"] * 86400:
        return "Outside date range"
    return ""


def reason(p, item, local, when, now, cutoff):
    if when > now:
        return "Upcoming or live"
    if issue := access_reason(p, item):
        return issue
    if p["skip_watched"] and (local.get("player") or {}).get("watched"):
        return "Already watched"
    if since := p.get("follow_since"):
        if skipped := content_reason(p, item, local):
            return skipped
        if not when:
            return "Upload time unavailable"
        if when <= since:
            return "Published before following"
    if issue := date_reason(p, when, now, cutoff):
        return issue
    return "" if p.get("follow_since") else content_reason(p, item, local)


def content_reason(p, item, local):
    title = item.get("title") or local.get("title") or ""
    if p["include"] and not match_title(title, p["include"]):
        return "Missing keyword"
    if match_title(title, p["exclude"]):
        return "Excluded keyword"
    seconds = timestamp(
        item.get("duration") or (local.get("player") or {}).get("duration")
    )
    if (p["minimum"] or p["maximum"]) and not seconds:
        return "Unknown duration"
    if (
        seconds < p["minimum"] * 60
        or p["maximum"]
        and seconds > p["maximum"] * 60
    ):
        return "Outside duration range"
    return ""


def newest_first(p, items, known):
    rows = []
    seen = set()
    for entry in items:
        key = entry.get("id")
        if not key or key in seen or not p.get(entry["vid_type"]):
            continue
        seen.add(key)
        local = known.get(key, {})
        when = published(entry, local)
        if p.get("follow_since") and not local:
            when = timestamp(entry.get("timestamp"))
        rows.append((when, entry, local))
    rows.sort(key=lambda entry: -entry[0])
    return rows


def count_occupied(known, channel):
    occupied = 0
    for row in known.values():
        owner = row.get("channel_id") or (row.get("channel") or {}).get(
            "channel_id"
        )
        if owner and channel and owner != channel:
            continue
        if row.get("_state") in ("Saved", "Queued"):
            occupied += 1
    return occupied


def choose(p, items, known, now=None, channel=None):
    now = int(time()) if now is None else now
    rows = newest_first(p, items, known)
    chosen = []
    report = []
    slots = 0
    cap = p.get("saved_limit", 0)
    window = min(filter(None, (cap, p["limit"])), default=0)
    occupied = count_occupied(known, channel) if cap else 0
    cutoff = None
    if p.get("published_from"):
        cutoff = date_timestamp(p["published_from"], "%Y-%m-%d")
    for when, item, local in rows:
        status = reason(p, item, local, when, now, cutoff)
        if not status and window and slots >= window:
            status = "Outside newest limit"
        if not status:
            slots += 1
            status = local.get("_state", "New")
            if local.get("_excluded"):
                status = "Deleted · Do not download again"
            elif status == "New":
                if cap and occupied + len(chosen) >= cap:
                    status = "Saved-video limit reached or reserved"
                else:
                    chosen.append(item)
        report.append(
            {
                "id": item["id"],
                "title": item.get("title") or item["id"],
                "reason": status,
                "date": when,
            }
        )
    return chosen, report


def discover(channel, queries, config, rules, known, stopped=lambda: False):
    items = []
    for kind, depth in queries:
        if stopped():
            return [], []
        if not rules[kind.value]:
            continue
        items.extend(
            get_last_channel_videos(
                channel,
                config,
                limit=depth,
                query_filter=kind,
                policy_scan=True,
            )
        )
    if rules["playlists"]:
        ids = playlist_members(channel, rules["playlists"])
        items = [item for item in items if item.get("id") in ids]
    if rules.get("follow_since"):
        items = confirm_upload_times(
            channel, items, known, rules, config, stopped
        )
    return choose(rules, items, known, channel=channel)


def confirm_upload_times(channel, items, known, rules, config, stopped):
    """Flat tabs round dates. Confirm new candidates before applying limits."""
    since = rules["follow_since"]
    checked = set()
    result = []
    for item in items:
        if stopped():
            return []
        key = item.get("id")
        if not key or key in checked:
            continue
        checked.add(key)
        if key in known:
            result.append(item)
            continue
        estimate = timestamp(item.get("timestamp")) or published(item, {})
        # A same-day relative date can predate the actual upload by hours.
        # Never accept an estimated time alone as proof of a new upload.
        when = estimate if estimate < since - 86400 else 0
        if (
            estimate
            and not when
            and not access_reason(rules, item)
            and not content_reason(rules, item, {})
        ):
            info, _ = YtWrap(
                {"skip_download": True, "simulate": True, "noplaylist": True},
                config,
            ).extract(f"https://www.youtube.com/watch?v={key}")
            if (
                info
                and info.get("id") == key
                and info.get("channel_id") == channel
            ):
                when = timestamp(info.get("timestamp"))
                item = {
                    **item,
                    **{
                        k: info[k]
                        for k in ("live_status", "availability")
                        if info.get(k)
                    },
                }
        result.append({**item, "timestamp": when})
    return result


def playlist_members(channel, names):
    """Match a channel's indexed playlists by exact name or source ID."""
    wanted = {
        word.strip().casefold() for word in names.split(",") if word.strip()
    }
    lists = IndexPaginate(
        "ta_playlist",
        {
            "query": {"match": {"playlist_channel_id": channel}},
            "_source": [
                "playlist_id",
                "playlist_channel_id",
                "playlist_name",
                "playlist_entries",
            ],
        },
    ).get_results()
    return {
        entry["youtube_id"]
        for row in lists
        if row.get("playlist_channel_id") == channel
        and (
            row["playlist_id"].casefold() in wanted
            or row["playlist_name"].casefold() in wanted
        )
        for entry in row.get("playlist_entries", [])
        if entry.get("youtube_id")
    }


def catalog(saved, pending, ignored, excluded=()):
    result = {
        row["youtube_id"]: {**row, "_state": state}
        for state, rows in (
            ("Ignored", ignored),
            ("Queued", pending),
            ("Saved", saved),
        )
        for row in rows
    }
    for vid in excluded:
        result.setdefault(vid, {})["_excluded"] = True
    return result


def protected(v, rule):
    player = v.get("player") or {}
    if v.get("pinned") or v.get("favorite") or player.get("progress"):
        return "Protected"
    if rule["protect"] and not player.get("watched"):
        return "Unwatched"
    return ""


def retention(rows, rule, archive, now=None):
    """Review only. No calls here can delete a file or modify a queue."""
    now = int(time()) if now is None else now
    mode, n = rule["mode"], rule["value"]
    ordered = sorted(
        rows,
        key=lambda v: (-timestamp(v.get("date_downloaded")), v["youtube_id"]),
    )
    report = []
    space = sum(
        timestamp(v.get("media_size")) for v in ordered if protected(v, rule)
    )
    for i, v in enumerate(ordered):
        player = v.get("player") or {}
        date = timestamp(v.get("date_downloaded"))
        size = timestamp(v.get("media_size"))
        watched = timestamp(player.get("watched_date"))
        if archive:
            status = "Archive protected"
        elif mode == "forever":
            status = "Keep"
        elif protection := protected(v, rule):
            status = protection
        elif mode == "watched" and not (player.get("watched") and watched):
            status = "No watch date"
        elif mode == "days" and not date or mode == "gb" and not size:
            status = "Missing metadata"
        elif (
            (mode == "days" and now - date >= n * 86400)
            or (mode == "watched" and now - watched >= n * 86400)
            or (mode == "count" and i >= n)
            or (mode == "gb" and space + size > n * 10**9)
        ):
            status = "Review"
        else:
            status = "Keep"
        if status != "Review" and not protected(v, rule):
            space += size
        report.append(
            {
                "id": v["youtube_id"],
                "title": v.get("title", ""),
                "reason": status,
                "size": size,
                "date": date,
            }
        )
    return report
