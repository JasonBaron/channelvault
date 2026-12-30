"""Record queue attempts without depending on mutable queue documents."""

import logging
from datetime import datetime
from zoneinfo import ZoneInfo

from django.db import DatabaseError
from django.utils import timezone
from download.models import DownloadAttempt, DownloadWindow
from download.src.verification import VerificationRequired
from task.src.download_window import window_bounds

LOGGER = logging.getLogger(__name__)


def observe_window(window, previous=None):
    """Capture the policy at admission, even for an empty queue."""
    if not window or not window.get("start"):
        return None
    zone = ZoneInfo(window["zone"])
    now = timezone.localtime(timezone=zone)
    start, end = window_bounds(now, window)
    start = datetime.fromtimestamp(start, zone)
    end = datetime.fromtimestamp(end, zone)
    if previous and (
        previous.start == start
        and previous.end == end
        and previous.zone == str(zone)
    ):
        return previous
    try:
        record, _ = DownloadWindow.objects.get_or_create(
            start=start, end=end, zone=str(zone)
        )
        return record
    except DatabaseError:
        LOGGER.exception("Could not record the download window")
        return None


def failure_reason(message):
    """Do not persist downloader logs, remote URLs or credentials."""
    text = str(message).lower()
    reasons = (
        ("private video", "Private video"),
        ("video is private", "Private video"),
        ("channel's members", "Membership required"),
        ("channel’s members", "Membership required"),
        ("membership required", "Membership required"),
        ("members-only", "Membership required"),
        ("members only", "Membership required"),
        ("join this channel", "Membership required"),
        ("not a bot", "Verification required"),
        ("sign in", "Sign-in required"),
        ("unavailable", "Unavailable"),
        ("timed out", "Timed out"),
        ("requested format", "Format unavailable"),
    )
    return next((v for k, v in reasons if k in text), "Download failed")


class Attempt:
    """Record a terminal outcome once and preserve worker exceptions."""

    def __init__(self, item, window):
        self.record = None
        self.stage = "Download failed"
        try:
            media_id = item["youtube_id"]
            previous = (
                DownloadAttempt.objects.filter(
                    provider="youtube", media_id=media_id
                )
                .order_by("-id")
                .values_list("outcome", flat=True)
                .first()
            )
            self.record = DownloadAttempt.objects.create(
                window=window,
                media_id=media_id,
                title=(item.get("title") or media_id)[:512],
                channel=(item.get("channel_name") or "")[:256],
                retry=previous == "failed",
            )
        except DatabaseError:
            LOGGER.exception("Could not start download history record")

    def finish(self, reason="", size=0):
        """A history outage must not prevent archiving or queue cleanup."""
        if not self.record:
            return
        try:
            DownloadAttempt.objects.filter(
                pk=self.record.pk, finished__isnull=True
            ).update(
                finished=timezone.now(),
                outcome="failed" if reason else "saved",
                reason=reason,
                media_size=size or 0,
            )
        except DatabaseError:
            LOGGER.exception("Could not finish download history record")

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, traceback):
        if isinstance(exc, Exception):
            reason = self.stage
            if isinstance(exc, VerificationRequired):
                reason = "YouTube verification required"
            elif isinstance(exc, ConnectionError):
                reason = "Connection failed"
            self.finish(reason=reason)
        return False
