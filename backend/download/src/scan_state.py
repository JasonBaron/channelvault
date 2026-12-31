"""Checkpoint full subscription scans between channel tabs and playlists."""

from uuid import uuid4

from download.models import SubscriptionScan
from kombu.exceptions import OperationalError
from task.src.job_log import record_id


class ScanPaused(Exception):
    """The operator paused this run or another worker took ownership."""


def current():
    """Return only control information, never subscription identifiers."""
    row = SubscriptionScan.objects.filter(pk=1).first()
    if not row:
        return {"phase": "idle"}
    return {
        "phase": row.phase,
        "job": row.job,
        "completed": len(row.completed),
        "added": row.added,
    }


def cancel(job):
    """A revoked scan must not come back on restart."""
    SubscriptionScan.objects.filter(pk=1, job=job).delete()


def pause(job):
    """Allow the current catalog write to finish."""
    return SubscriptionScan.objects.filter(
        pk=1, job=job, phase="running"
    ).update(phase="pausing")


def resume(job, dispatch, phase="paused"):
    """Reserve a fresh worker before publishing. Reject repeated requests."""
    new_job = str(uuid4())
    changed = SubscriptionScan.objects.filter(
        pk=1, job=job, phase=phase
    ).update(phase="queued", job=new_job)
    if not changed:
        return False
    try:
        dispatch(task_id=new_job, kwargs={"continuation": True})
    except (OperationalError, OSError):
        release_reservation(new_job)
        raise
    return True


def release_reservation(job):
    """Keep progress available for a retry if the worker cannot start."""
    SubscriptionScan.objects.filter(pk=1, job=job, phase="queued").update(
        phase="paused"
    )


def recover(manager, dispatch):
    """After startup cleanup, respect durable pauses and explicit stops."""
    row = SubscriptionScan.objects.filter(pk=1).first()
    if not row or row.phase == "paused":
        return
    command = (manager.get_task(row.job) or {}).get("command")
    if command in ("STOP", "KILL"):
        row.delete()
        return
    if row.phase == "pausing":
        row.phase = "paused"
        row.save(update_fields=["phase"])
        record_id(row.job, "update_subscribed", "paused")
        return
    try:
        resume(row.job, dispatch, row.phase)
    except (OperationalError, OSError):
        # The reservation is now paused. Allow startup and manual retry.
        record_id(row.job, "update_subscribed", "paused")


class ScanProgress:
    """Use stable source keys, since subscriptions can reorder on restart."""

    def __init__(self, row):
        self.row = row
        self.owned = SubscriptionScan.objects.filter(pk=1, job=row.job)
        self.done = set(row.completed)
        self.partial = False

    @classmethod
    def claim(cls, job, continuation):
        """Only the reserved delivery may resume an existing checkpoint."""
        if continuation:
            rows = SubscriptionScan.objects.filter(pk=1, job=job)
            if rows.filter(phase="queued").update(phase="running"):
                return cls(rows.get())
            return None
        row, created = SubscriptionScan.objects.get_or_create(
            pk=1, defaults={"job": job, "phase": "running"}
        )
        return cls(row) if created else None

    def finish(self):
        """Do not discard a pause racing with completion."""
        deleted, _ = self.owned.filter(phase="running").delete()
        if not deleted:
            self.check()

    def failed(self):
        """A failed provider must not disable future scheduled scans."""
        self.owned.filter(phase="pausing").update(phase="paused")
        self.owned.filter(phase="running").delete()

    def yielding(self):
        """Stop collecting, but flush accepted items before acknowledging."""
        self.partial = not self.owned.filter(phase="running").exists()
        return self.partial

    def check(self):
        """Yield between requests, never in the middle of admitting results."""
        if not self.owned.filter(phase="running").exists():
            self.owned.filter(phase="pausing").update(phase="paused")
            raise ScanPaused

    def save(self, key, added):
        """Only mark an entry after its queue writes have returned."""
        if not self.partial:
            self.done.add(key)
        self.row.added += added
        if not self.owned.update(
            completed=sorted(self.done), added=self.row.added
        ):
            raise ScanPaused
        self.check()
