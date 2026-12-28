"""One durable playlist discovery per channel, including queued work."""

from uuid import uuid4

from common.src.ta_redis import TaskRedis
from download.src.download_now import DownloadRun

# The existing cache database keeps the download lease and ordering in 1, 2.
DISCOVERY = 3


def reserve(channel, job):
    """Coalesce simultaneous requests before sending anything to Celery."""

    def create(rows):
        if channel in rows:
            return rows[channel]["job"]
        rows[channel] = {"job": job, "reserved": True, "next": 0}
        return job

    return DownloadRun._update(create, DISCOVERY)


def claim(channel, job):
    def start(rows):
        row = rows.get(channel)
        if row and row["job"] == job and row.pop("reserved", False):
            return row.copy()
        return None

    return DownloadRun._update(start, DISCOVERY)


def checkpoint(channel, job, **changes):
    def update(rows):
        row = rows.get(channel)
        if not row or row["job"] != job or row.get("reserved"):
            raise RuntimeError("Lost ownership of playlist discovery")
        row.update(changes)

    DownloadRun._update(update, DISCOVERY)


def release(channel, job):
    def finish(rows):
        if rows.get(channel, {}).get("job") == job:
            del rows[channel]

    DownloadRun._update(finish, DISCOVERY)


def prepare_restart():
    """Invalidate prior deliveries before publishing the replacement jobs."""
    snapshot = DownloadRun.snapshot(DISCOVERY)
    if not snapshot:
        return {}
    results = TaskRedis()
    stopped = {
        channel
        for channel, row in snapshot.items()
        if results.get_single(row["job"]).get("command") in ("STOP", "KILL")
    }

    def restore(rows):
        if rows != snapshot:
            raise RuntimeError("Playlist discovery changed during startup")
        for channel in stopped:
            del rows[channel]
        for row in rows.values():
            row.update(job=str(uuid4()), reserved=True)
        return {channel: row["job"] for channel, row in rows.items()}

    return DownloadRun._update(restore, DISCOVERY)
