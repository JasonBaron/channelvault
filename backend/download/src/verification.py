"""Bound a YouTube verification pause to one scheduled download window."""

from math import ceil
from zoneinfo import ZoneInfo

from common.src.ta_redis import RedisArchivist
from django.utils import timezone
from task.src.download_window import download_window, window_bounds

DELAY = 30 * 60
HOLD = "next-window"
USED = "resumed"


class VerificationRequired(ConnectionError):
    """A provider challenge, distinct from a network or private video error."""


class VerificationGate:
    """One reservation shared by queue launches. Never sleep in a worker."""

    def __init__(self, window):
        now = timezone.localtime(timezone=ZoneInfo(window["zone"]))
        start, self.end = window_bounds(now, window)
        self.now = now.timestamp()
        self.ttl = max(1, ceil(self.end - self.now))
        cache = RedisArchivist()
        self.db = cache.conn
        self.key = (
            f"{cache.NAME_SPACE}download:verification:{start}:{self.end}"
        )

    @classmethod
    def current(cls):
        window = download_window()
        if window and window["open"]:
            return cls(window)
        return None

    def pause(self, task_id, can_retry):
        """A second challenge or insufficient time ends this window."""
        due = ceil(self.now) + DELAY
        if (
            can_retry
            and due < self.end
            and self.db.set(self.key, f"{task_id}|{due}", nx=True, ex=self.ttl)
        ):
            return due
        self.db.set(self.key, HOLD, ex=self.ttl)
        return None

    def admit(self, task_id, resume, stopped=False):
        """Reject duplicate, early or stale Celery deliveries."""
        if not resume:
            return self.db.get(self.key) in (None, USED)
        if resume != self.key:
            return False

        def claim(pipe):
            value = pipe.get(self.key)
            if not value or not value.startswith(f"{task_id}|"):
                return False
            due = int(value.split("|")[1])
            if self.now < due or self.now >= self.end:
                return False
            pipe.multi()
            pipe.set(self.key, HOLD if stopped else USED, ex=self.ttl)
            return not stopped

        return self.db.transaction(claim, self.key, value_from_callable=True)

    def status(self):
        value = self.db.get(self.key)
        if value in (None, USED):
            return None
        if value == HOLD:
            return {"retry_at": None}
        return {"retry_at": int(value.split("|")[1])}
