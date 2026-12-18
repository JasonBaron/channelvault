"""Preserve yt-dlp chapter metadata and fractional playback boundaries."""

from math import isfinite


def _seconds(value):
    if isinstance(value, bool):
        return None
    try:
        seconds = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return seconds if isfinite(seconds) else None


def normalize_chapters(rows, duration=None):
    """Return ordered, non-overlapping cues without mutating source data."""
    if not isinstance(rows, list):
        return []

    limit = _seconds(duration)
    by_start = {}
    for row in rows:
        if not isinstance(row, dict):
            continue
        start = _seconds(row.get("start_time"))
        end = _seconds(row.get("end_time"))
        if start is None or end is None:
            continue
        start = max(0.0, start)
        if limit and limit > 0:
            end = min(limit, end)
        if start >= end:
            continue

        title = row.get("title")
        by_start.setdefault(
            start,
            {
                "start_time": start,
                "end_time": end,
                "title": title.strip() if isinstance(title, str) else "",
            },
        )

    chapters = [by_start[start] for start in sorted(by_start)]
    for current, following in zip(chapters, chapters[1:]):
        current["end_time"] = min(current["end_time"], following["start_time"])
    return chapters
