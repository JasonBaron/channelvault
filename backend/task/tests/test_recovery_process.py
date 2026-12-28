"""Exercise durable leases across actual process exits without a live stack."""

import os
import subprocess
import sys
from pathlib import Path
from unittest.mock import patch


def test_lost_worker_and_second_restart(tmp_path):
    """Each invocation gets a new interpreter and the same private database."""
    backend = Path(__file__).resolve().parents[2]
    for phase, expected in (("worker", 17), ("startup", 18), ("resume", 0)):
        result = subprocess.run(
            [sys.executable, str(Path(__file__).resolve()), phase],
            cwd=tmp_path,
            env={
                **os.environ,
                "PYTHONPATH": str(backend),
                "TA_CACHE_DIR": str(tmp_path),
                "DJANGO_SETTINGS_MODULE": "config.settings",
            },
            timeout=40,
            check=False,
        )
        assert result.returncode == expected


def exercise(phase):
    import django

    django.setup()
    from django.db import connection
    from download.models import DownloadRunState
    from download.src.download_now import DownloadRun
    from playlist.src import discovery

    assert Path(connection.settings_dict["NAME"]).parent == Path.cwd()
    scope = {"auto_only": True, "policy_start": "22:00"}
    if phase == "worker":
        with connection.schema_editor() as schema:
            schema.create_model(DownloadRunState)
        run = DownloadRun("original")
        assert run.start(None, None, scope=scope)
        run.take("partial")
        DownloadRun().request("manual")
        discovery.reserve("channel", "old")
        assert discovery.claim("channel", "old")
        discovery.checkpoint("channel", "old", ids=["done", "next"], next=1)
        os._exit(17)

    previous = DownloadRun.snapshot()
    old = DownloadRun.snapshot(discovery.DISCOVERY)["channel"]["job"]
    with (
        patch("download.src.download_now.RedisArchivist"),
        patch("download.src.download_now.TaskRedis"),
        patch.object(discovery, "TaskRedis"),
    ):
        saved = DownloadRun.prepare_restart()
        job = discovery.prepare_restart()["channel"]
    if phase == "startup":
        os._exit(18)  # Crash after reserving, before sending tasks.

    assert not discovery.claim("channel", old)
    state = discovery.claim("channel", job)
    cursor = state["next"]
    assert state["ids"][cursor:] == ["next"]
    assert not DownloadRun(previous["job"]).start(
        None, None, scope=scope, recovered=True
    )
    current = DownloadRun(saved["job"])
    assert current.start(None, None, scope=scope, recovered=True)
    assert current.interrupted == "partial"
    assert current.take() == "manual"
    assert current.take() is None
    current.release()
    discovery.release("channel", job)
    assert not DownloadRun.snapshot()
    assert not DownloadRun.snapshot(discovery.DISCOVERY)


if __name__ == "__main__":
    exercise(sys.argv[1])
