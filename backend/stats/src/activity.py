"""Library additions grouped by server calendar day and rolling hour."""

import logging
from datetime import datetime, time, timedelta
from shutil import disk_usage

from common.src.env_settings import EnvironmentSettings
from common.src.es_connect import ElasticWrap
from django.utils import timezone
from task.src.download_window import download_window

LOGGER = logging.getLogger(__name__)


def date_range(start, end):
    """The existing date_downloaded mapping uses epoch seconds."""
    return {
        "range": {
            "date_downloaded": {
                "format": "epoch_second",
                "gte": start,
                "lt": end,
            }
        }
    }


def volume_usage():
    """Capacity of the media filesystem, including non-library files."""
    try:
        usage = disk_usage(EnvironmentSettings.MEDIA_DIR)
    except OSError:
        LOGGER.warning("Cannot read media volume capacity", exc_info=True)
        return None
    return {"total": usage.total, "used": usage.used, "free": usage.free}


def window_bounds(now, window):
    """Most recent start through its scheduled end in local wall time."""
    start = datetime.combine(
        now.date(), time.fromisoformat(window["start"]), now.tzinfo
    )
    if start > now:
        start -= timedelta(days=1)
    end = datetime.combine(
        start.date(), time.fromisoformat(window["end"]), now.tzinfo
    )
    if end <= start:
        end += timedelta(days=1)
    return int(start.timestamp()), int(end.timestamp())


def histogram(**interval):
    """Only aggregate the fields shown on the chart."""
    return {
        "date_histogram": {"field": "date_downloaded", **interval},
        "aggs": {"bytes": {"sum": {"field": "media_size"}}},
    }


def points(buckets, keys, field):
    """Fill missing intervals including empty leading and trailing dates."""
    by_key = {row[field]: row for row in buckets}
    return [
        {
            "date": str(key),
            "count": by_key[key]["doc_count"] if key in by_key else 0,
            "media_size": (
                int(by_key[key]["bytes"]["value"]) if key in by_key else 0
            ),
        }
        for key in keys
    ]


def library_activity(admin):
    """One bounded search of the current index. No new event log."""
    zone = timezone.get_default_timezone()
    now = timezone.localtime(timezone=zone)
    end = int(now.timestamp()) + 1
    first_hour = end - 86400
    first_day = now.date() - timedelta(days=89)
    midnight = datetime.combine(first_day, time.min, zone)
    aggs = {
        "days": histogram(
            calendar_interval="day", time_zone=str(zone), format="yyyy-MM-dd"
        ),
        "recent": {
            "filter": date_range(first_hour, end),
            "aggs": {
                "hours": histogram(
                    fixed_interval="1h", offset=f"+{first_hour % 3600}s"
                )
            },
        },
    }
    window = download_window() if admin else None
    if window:
        start, stop = window_bounds(now, window)
        aggs["window"] = {"filter": date_range(start, stop)}
    data, status = ElasticWrap("ta_video/_search").get(
        {
            "size": 0,
            "track_total_hits": False,
            "query": date_range(int(midnight.timestamp()), end),
            "aggs": aggs,
        }
    )
    if (
        status != 200
        or data.get("timed_out")
        or data.get("_shards", {}).get("failed")
        or not data.get("aggregations")
    ):
        LOGGER.warning("Incomplete library activity query (HTTP %s)", status)
        return None
    result = data["aggregations"]
    if window:
        window = {**window, "count": result["window"]["doc_count"]}
    return {
        "zone": str(zone),
        "days": points(
            result["days"]["buckets"],
            [(first_day + timedelta(days=i)).isoformat() for i in range(90)],
            "key_as_string",
        ),
        # Date histogram bucket keys are always epoch milliseconds.
        "hours": points(
            result["recent"]["hours"]["buckets"],
            [stamp * 1000 for stamp in range(first_hour, end, 3600)],
            "key",
        ),
        "volume": volume_usage() if admin else None,
        "window": window,
    }
