"""Report beat progress only after a successful scheduler tick."""

from common.src.readiness import heartbeat
from django_celery_beat.schedulers import DatabaseScheduler


class Scheduler(DatabaseScheduler):
    """Use the stock database scheduler and observe its event loop."""

    def tick(self, *args, **kwargs):
        delay = super().tick(*args, **kwargs)
        heartbeat("scheduler")
        return delay
