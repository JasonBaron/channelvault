"""Read-only dependency probes. Never return exception text to clients."""

import os
import sqlite3
import time
from contextlib import closing
from pathlib import Path

from common.src.env_settings import EnvironmentSettings as Env
from common.src.es_connect import ElasticWrap
from django.conf import settings
from redis import Redis
from redis.backoff import NoBackoff
from redis.retry import Retry


def heartbeat(role, **_):
    """Only supervised processes publish heartbeats for this container."""
    if directory := os.getenv("CV_RUNTIME_DIR"):
        (Path(directory) / role).touch()


def recent(role):
    directory = os.getenv("CV_RUNTIME_DIR")
    if not directory or (Path(directory) / "draining").exists():
        return False
    timestamp = (Path(directory) / role).stat().st_mtime
    age = time.time() - timestamp
    return 0 <= age < 30


def database():
    path = Path(settings.DATABASES["default"]["NAME"]).resolve()
    with closing(
        sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=0.5)
    ) as conn:
        return bool(
            conn.execute("SELECT 1 FROM django_migrations LIMIT 1").fetchone()
        )


def broker():
    with Redis.from_url(
        Env.REDIS_CON,
        socket_connect_timeout=1,
        socket_timeout=1,
        retry=Retry(NoBackoff(), 0),
    ) as client:
        return client.ping()


def catalog():
    data, status = ElasticWrap("ta_video/_count").get(
        data={"query": {"match_none": {}}}, timeout=1, print_error=False
    )
    shards = data["_shards"]
    return status == 200 and shards["successful"] == shards["total"] > 0


def storage(path):
    root = Path(path)
    if not root.is_dir() or not os.access(root, os.R_OK | os.W_OK | os.X_OK):
        return False
    # Bind mounts can share the parent's device, so ismount() is insufficient.
    if path in ("/youtube", "/cache") and Path("/.dockerenv").exists():
        with open("/proc/self/mountinfo", encoding="utf-8") as mounts:
            return any(line.split()[4] == path for line in mounts)
    return True


def checks():
    probes = {
        "worker": lambda: recent("worker"),
        "scheduler": lambda: recent("scheduler"),
        "database": database,
        "cache": lambda: storage(Env.CACHE_DIR),
        "media": lambda: storage(Env.MEDIA_DIR),
        "redis": broker,
        "catalog": catalog,
    }
    result = {}
    for name, probe in probes.items():
        try:
            result[name] = bool(probe())
        except Exception:  # pylint: disable=broad-exception-caught
            result[name] = False
    return result
