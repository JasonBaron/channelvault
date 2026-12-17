"""Admin reports from completed and unfinished queue attempts."""

from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

from django.db.models import Count, Q, Sum
from django.db.models.functions import TruncDate
from django.utils import timezone
from download.models import DownloadAttempt, DownloadWindow
from rest_framework.exceptions import NotFound

PAGE_SIZE = 25


def totals(rows):
    """Retries are a subset of attempts, never a fourth outcome."""
    return rows.aggregate(
        attempts=Count("pk"),
        saved=Count("pk", filter=Q(outcome="saved")),
        failed=Count("pk", filter=Q(outcome="failed")),
        unfinished=Count("pk", filter=Q(outcome="unfinished")),
        retries=Count("pk", filter=Q(retry=True)),
        media_size=Sum("media_size", default=0),
    )


def hourly(rows, start, end):
    """Real elapsed hours preserve both 1 AM intervals on fall-back nights."""
    first = int(start.timestamp())
    result = [
        {"date": str(t * 1000), "media_size": 0, "count": 0}
        for t in range(first, int(end.timestamp()), 3600)
    ]
    for stamp, size in rows.values_list("started", "media_size").iterator():
        index = (int(stamp.timestamp()) - first) // 3600
        if 0 <= index < len(result):
            result[index]["count"] += 1
            result[index]["media_size"] += size
    return result


def daily(rows, start, period):
    """Group by local calendar date and include days with no activity."""
    counts = {
        row["day"]: row
        for row in rows.annotate(day=TruncDate("started", tzinfo=start.tzinfo))
        .values("day")
        .annotate(count=Count("id"), size=Sum("media_size"))
    }
    result = []
    for index in range(period):
        day = start.date() + timedelta(days=index)
        row = counts.get(day, {})
        result.append(
            {
                "date": day.isoformat(),
                "count": row.get("count", 0),
                "media_size": row.get("size", 0),
            }
        )
    return result


def history_report(period, window, outcome, page):
    """Window -1 means latest observed, 0 means a calendar range."""
    windows = DownloadWindow.objects.order_by("-start", "-pk")
    recent = list(windows[:90])
    selected = None
    if window == -1 and recent:
        selected = recent[0]
    elif window > 0:
        selected = windows.filter(pk=window).first()
        if not selected:
            raise NotFound("Unknown download window.")
    zone = timezone.get_default_timezone()
    now = timezone.now()
    end = now.replace(microsecond=0) + timedelta(seconds=1)
    rows = DownloadAttempt.objects.all()
    if selected:
        start, end = selected.start, selected.end
        zone = ZoneInfo(selected.zone)
        rows = rows.filter(window=selected)
        period = 1
    elif period:
        day = now.astimezone(zone).date() - timedelta(days=period - 1)
        start = (
            end - timedelta(hours=24)
            if period == 1
            else datetime.combine(day, time.min, zone)
        )
        rows = rows.filter(started__gte=start, started__lt=end)
    summary = totals(rows)
    saved = rows.filter(outcome="saved")
    series = []
    if period == 1:
        series = hourly(saved, start, end)
    elif period:
        series = daily(saved, start, period)
    if outcome == "retries":
        rows = rows.filter(retry=True)
    elif outcome != "attempts":
        rows = rows.filter(outcome=outcome)
    offset = (page - 1) * PAGE_SIZE
    limit = offset + PAGE_SIZE
    return {
        "zone": str(zone),
        "windows": recent,
        "window": selected,
        "summary": summary,
        "series": series,
        "page_size": PAGE_SIZE,
        "items": rows.order_by("-started", "-pk")[offset:limit],
    }
