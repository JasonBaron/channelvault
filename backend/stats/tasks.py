"""On-demand admin reports, independent of scheduled downloads."""

from pathlib import Path

from celery import shared_task
from common.src.env_settings import EnvironmentSettings
from stats.src import media_audit as audit


@shared_task(name="channelvault.media_audit", ignore_result=True)
def audit_library(job):
    """A stopped worker releases the lock, allowing a new scan."""
    with audit.audit_lock(wait=True) as acquired:
        state = audit.snapshot()
        if (
            not acquired
            or state.get("job") != job
            or state["status"] != "queued"
        ):
            return
        audit.record("running", job)
        try:
            details = audit.scan(Path(EnvironmentSettings.MEDIA_DIR))
            audit.record("complete", job, report=details)
        except Exception:
            audit.record("failed", job)
            raise


@shared_task(name="channelvault.processing", ignore_result=True)
def process_media():
    """Start a bounded wave of user-approved media jobs."""
    from stats.src.processing import dispatch

    dispatch()
