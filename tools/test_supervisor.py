"""Exercise the supervisor with disposable real child processes."""

import os
import signal
import subprocess
import sys
import time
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
    assert (
        sup.run(
            {
                "worker": [sys.executable, "-c", "import time;time.sleep(15)"],
                "web": [sys.executable, "-c", "raise SystemExit(8)"],
            }
        )
        == 1
    )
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
