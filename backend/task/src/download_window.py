"""Daily window for starting queue items, in the scheduler's time zone."""

import re
from datetime import datetime, time, timedelta

from django.utils import timezone
from task.models import CustomPeriodicTask


def validate_window(window, schedule):
    """Require one daily trigger matching the opening time."""
    if not isinstance(window, dict) or set(window) != {"start", "end"}:
        raise ValueError("Expected start and end times.")
    for field in ("start", "end"):
        value = window[field]
        if not isinstance(value, str) or not re.fullmatch(
            r"([01][0-9]|2[0-3]):[0-5][0-9]", value
        ):
            raise ValueError("Use HH:MM in 24-hour time.")
    if window["start"] == window["end"]:
        raise ValueError("Start and end must differ.")
    hour, minute = map(int, window["start"].split(":"))
    if schedule != f"{minute} {hour} *":
        raise ValueError("The daily trigger must match the window start.")


def is_open(window, now):
    """Inclusive start and exclusive end, including across midnight."""
    start, end = window["start"], window["end"]
    if start < end:
        return start <= now < end
    return now >= start or now < end


def download_window():
    """Read the persisted policy for each new item, never interrupt a file."""
    config = (
        CustomPeriodicTask.objects.filter(
            name="download_pending", enabled=True
        )
        .values_list("task_config", flat=True)
        .first()
    )
    window = (config or {}).get("window")
    if not window:
        return None
    zone = timezone.get_default_timezone()
    now = timezone.localtime(timezone=zone).strftime("%H:%M")
    return {**window, "zone": str(zone), "open": is_open(window, now)}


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
