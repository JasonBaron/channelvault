"""Pace metadata extractions within one subscription worker only."""

import random
import re
import time
from contextlib import contextmanager
from contextvars import ContextVar
from email.utils import parsedate_to_datetime
from math import ceil

from task.src.job_log import ROOT, connection, record
from yt_dlp.networking.exceptions import RequestError
from yt_dlp.utils import DownloadError, ExtractorError

active = ContextVar("subscription_pacer", default=None)
TRANSIENT = re.compile(
    r"\bhttp(?: error|/\d(?:\.\d)?)?[: ]+(?:408|429|500|502|503|504)\b"
    r"|too many requests|too much traffic|rate[ -]limit|timed out"
    r"|connection reset|this content isn['’]t available, try again later"
    r"|temporary failure in name resolution|service unavailable",
    re.I,
)
RETRIES = (5, 15, 45)
MAX_WAIT = 300
COOLDOWN = ROOT + "subscription-cooldown"


class ScanUnavailableError(RuntimeError):
    """Public failure message. Never include extractor text or a URL."""


class ScanStopped(Exception):
    """A Stop command arrived during an extraction delay."""


def retry_after(header):
    """Parse both HTTP delay forms. Never shorten a provider's wait."""
    if not header:
        return 0
    try:
        value = str(header).strip()
        if value.isdecimal():
            return min(int(value), 2**31 - 1)
        return max(
            0, ceil(parsedate_to_datetime(value).timestamp() - time.time())
        )
    except (TypeError, ValueError, OverflowError, OSError):
        return 0


def requested_wait(message):
    """yt-dlp sometimes only exposes the provider's text."""
    found = re.search(
        r"\b(?:retry[ -]after|retry in|try again (?:in|after)|please wait)"
        r"[: ]+([0-9]{1,9})(?:\s*(hours?|hrs?|h|minutes?|mins?|m|"
        r"seconds?|secs?|s))?\b",
        message,
        re.I,
    )
    if not found:
        return 0
    unit = (found[2] or "s").lower()[0]
    return int(found[1]) * {"h": 3600, "m": 60, "s": 1}[unit]


def _response_wait(error):
    response = getattr(error, "response", None) or error
    headers = getattr(response, "headers", None) or {}
    value = headers.get("Retry-After") or headers.get("retry-after")
    return retry_after(value)


def backoff(error):
    """Honor the longest delay in a wrapped provider error."""
    seen = set()
    transient = False
    wait = 0
    while error is not None and id(error) not in seen:
        seen.add(id(error))
        message = str(error)
        if "not a bot" in message.lower():
            return None
        status = getattr(error, "status", None) or getattr(error, "code", 0)
        transient |= status in (408, 429, 500, 502, 503, 504)
        transient |= bool(TRANSIENT.search(message)) or isinstance(
            error, (TimeoutError, ConnectionResetError)
        )
        wait = max(wait, requested_wait(message), _response_wait(error))
        info = getattr(error, "exc_info", None)
        error = (
            getattr(error, "cause", None)
            or error.__cause__
            or (info and info[1])
            or error.__context__
        )
    return wait if transient or wait else None


@contextmanager
def subscription_requests(task, progress=None):
    """Propagate the policy to nested channel, playlist and video lookups."""
    token = active.set(ScanPacer(task, progress))
    try:
        yield
    finally:
        active.reset(token)


class ScanPacer:
    """Serial requests with a one-second floor and bounded provider retries."""

    def __init__(self, task, progress):
        self.task = task
        self.progress = progress
        self.interval = 1
        self.next_request = None
        self.last_report = None

    def report(self, current, total, flat):
        """Refresh long sources without storing a log entry for every ID."""
        now = time.monotonic()
        if (
            current == 1
            or current == total
            or self.last_report is None
            or now - self.last_report >= 2
        ):
            record(
                self.task, "metadata", current=current, total=total, flat=flat
            )
            self.last_report = now

    def _restore_wait(self):
        """Resuming or restarting cannot shorten a provider cooldown."""
        delay = ceil(connection().pttl(COOLDOWN) / 1000)
        self.next_request = 0
        if delay > MAX_WAIT:
            self.abort(delay)
        if delay > 0:
            record(self.task, "scan_backoff", seconds=delay)
            self.next_request = time.monotonic() + delay

    def wait(self):
        """Keep even a long Retry-After interruptible."""
        if self.next_request is None:
            self._restore_wait()
        while True:
            if self.task.is_stopped():
                raise ScanStopped
            if self.progress:
                self.progress.check()
            remaining = self.next_request - time.monotonic()
            if remaining <= 0:
                return
            time.sleep(min(remaining, 1))

    def extract(self, request):
        """Retry transient failures, never verification challenges."""
        attempt = 0
        while True:
            self.wait()
            try:
                result = request()
            except (
                DownloadError,
                ExtractorError,
                RequestError,
                TimeoutError,
                ConnectionResetError,
            ) as exc:
                delay = backoff(exc)
                if delay is None:
                    self.next_request = time.monotonic() + self.interval
                    raise
                self.slow_down(attempt, delay)
                attempt += 1
            else:
                self.next_request = time.monotonic() + self.interval
                self.interval = max(1, self.interval // 2)
                return result

    def abort(self, delay):
        """Store only a safe reason and any remaining provider wait."""
        record(self.task, "scan_aborted", seconds=delay)
        raise ScanUnavailableError(
            "Metadata provider unavailable. Scan stopped. Retry later."
        ) from None

    def slow_down(self, attempt, delay):
        """Fail visibly instead of silently skipping the source."""
        if attempt >= len(RETRIES) or delay > MAX_WAIT:
            if delay:
                connection().set(COOLDOWN, "1", ex=delay)
            self.abort(delay)
        self.interval = max(self.interval, RETRIES[attempt])
        # Positive jitter spreads retries without undercutting Retry-After.
        floor = max(delay, self.interval)
        seconds = min(
            MAX_WAIT, floor + random.randint(0, max(1, self.interval // 2))
        )
        connection().set(COOLDOWN, "1", ex=seconds)
        record(
            self.task,
            "scan_backoff",
            seconds=seconds,
            current=attempt + 1,
            total=len(RETRIES),
        )
        self.next_request = time.monotonic() + seconds
