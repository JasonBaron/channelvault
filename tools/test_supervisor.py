"""Exercise the supervisor with disposable real child processes."""

import os
import signal
import subprocess
import sys
import time
from threading import Timer
from pathlib import Path
from unittest.mock import Mock

import pytest

from docker_assets import supervisor as svc


def test_drains_parent_on_term(tmp_path):
    code = """
import signal,sys
from docker_assets.supervisor import Supervisor
sup=Supervisor(sys.argv[1])
signal.signal(signal.SIGTERM,sup.stop)
signal.signal(signal.SIGINT,sup.stop)
sys.exit(sup.run({key:[sys.executable,'-c',sys.argv[2],key]
                    for key in ('worker','web','beat')}))
"""
    child = """
import os,signal,sys,time
from pathlib import Path
root=Path(os.environ["CV_RUNTIME_DIR"])
def finish(*args):
    time.sleep(0.1)
    (root/(sys.argv[1]+'.done')).touch()
    sys.exit(0)
signal.signal(signal.SIGTERM,finish)
(root/sys.argv[1]).touch()
signal.pause()
"""
    with subprocess.Popen(
        [sys.executable, "-c", code, str(tmp_path), child],
        cwd=Path(__file__).resolve().parents[1],
        start_new_session=True,
    ) as proc:
        try:
            until = time.monotonic() + 10
            while len(list(tmp_path.iterdir())) < 3:
                assert proc.poll() is None and time.monotonic() < until
                time.sleep(0.05)
            proc.terminate()
            assert proc.wait(timeout=5) == 0
            assert (tmp_path / "draining").exists()
            assert len(list(tmp_path.glob("*.done"))) == 3
        finally:
            if proc.poll() is None:
                os.killpg(proc.pid, signal.SIGKILL)


def test_failure_stops_siblings(tmp_path):
    sup = svc.Supervisor(tmp_path)
    # Break the monitor loop even if a regression ignores the dead child.
    deadline = Timer(10, sup.stop)
    deadline.start()
    try:
        result = sup.run(
            {
                "worker": [sys.executable, "-c", "import time;time.sleep(15)"],
                "web": [sys.executable, "-c", "raise SystemExit(8)"],
            }
        )
        assert not sup.stopping, "Supervisor ignored a dead child for 10 seconds"
        assert result == 1
    finally:
        deadline.cancel()
        deadline.join()
    assert all(p.poll() is not None for p in sup.children.values())


def test_forced_shutdown(monkeypatch):
    worker = Mock()
    worker.wait.side_effect = subprocess.TimeoutExpired("worker", 0)
    worker.poll.return_value = None
    monkeypatch.setattr(svc, "WARM_SECONDS", 0)
    assert svc.drain({"worker": worker}) == 1
    worker.terminate.assert_called_once()
    worker.send_signal.assert_called_once_with(signal.SIGQUIT)
    worker.kill.assert_called_once()


def test_recycle_no_respawn_on_shutdown(tmp_path, monkeypatch):
    sup = svc.Supervisor(tmp_path)
    beat = Mock()
    beat.poll.side_effect = [None, 0]
    beat.terminate.side_effect = sup.stop
    sup.children["beat"] = beat
    monkeypatch.setattr(svc, "RECYCLE_SECONDS", 0)
    assert sup.monitor(svc.commands()) == 0
    assert sup.children["beat"] is beat


def test_partial_launch_drains(tmp_path):
    sup = svc.Supervisor(tmp_path)
    with pytest.raises(FileNotFoundError):
        sup.run(
            {
                "worker": [sys.executable, "-c", "import time;time.sleep(15)"],
                "web": [str(tmp_path / "missing")],
            }
        )
    assert sup.children["worker"].poll() is not None


def test_real_celery_job_finishes_during_shutdown(tmp_path, monkeypatch):
    """Use a local memory broker so this test cannot consume a real queue."""
    child = """
import os,time
from pathlib import Path
from celery import Celery
from celery.signals import worker_ready

root=Path(os.environ["CV_RUNTIME_DIR"])
app=Celery("drain_test",broker="memory://")

@app.task(name="test_job",ignore_result=True)
def job():
    (root/"started").touch()
    for _ in range(120):
        if (root/"draining").exists():
            time.sleep(0.3)
            (root/"finished").touch()
            return
        time.sleep(0.05)
    raise RuntimeError("No shutdown notice")

@worker_ready.connect
def ready(**kwargs):
    job.delay()

"""
    (tmp_path / "drain_test.py").write_text(child)
    monkeypatch.chdir(tmp_path)
    command = [
        sys.executable,
        "-m",
        "celery",
        "-A",
        "drain_test:app",
        "worker",
        "--pool=prefork",
        "--concurrency=1",
        "--without-gossip",
        "--without-mingle",
        "--loglevel=WARNING",
    ]
    monkeypatch.delenv("DJANGO_SETTINGS_MODULE", raising=False)
    monkeypatch.delenv("CELERY_BROKER_URL", raising=False)
    monkeypatch.delenv("CELERY_BROKER_WRITE_URL", raising=False)
    monkeypatch.delenv("CELERY_BROKER_READ_URL", raising=False)
    monkeypatch.delenv("CELERY_RESULT_BACKEND", raising=False)
    monkeypatch.setattr(svc, "WARM_SECONDS", 12)
    sup = svc.Supervisor(tmp_path)

    def wait_for_job(_):
        deadline = time.monotonic() + 15
        while not (tmp_path / "started").exists():
            assert (
                time.monotonic() < deadline
                and sup.children["worker"].poll() is None
            )
            time.sleep(0.1)
        sup.stop()
        return 0

    monkeypatch.setattr(sup, "monitor", wait_for_job)
    assert sup.run({"worker": command}) == 0
    assert (tmp_path / "finished").exists()


def test_recycle_reaps_stuck_beat(tmp_path, monkeypatch):
    sup = svc.Supervisor(tmp_path)
    beat = Mock()
    beat.poll.return_value = None
    sup.children["beat"] = beat
    launch = Mock(side_effect=sup.stop)
    monkeypatch.setattr(sup, "launch", launch)
    monkeypatch.setattr(svc, "RECYCLE_SECONDS", 0)
    assert sup.monitor(svc.commands()) == 0
    beat.kill.assert_called_once()
    launch.assert_called_once_with("beat", svc.commands()["beat"])


def test_stop_before_launch(tmp_path):
    sup = svc.Supervisor(tmp_path)
    sup.stop()
    assert sup.run({"web": ["never-run"]}) == 0
    assert not sup.children
