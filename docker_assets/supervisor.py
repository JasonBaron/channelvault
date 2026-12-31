"""Supervise the three service parents under tini. Never signal pool children."""

import os
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

WARM_SECONDS = 45
COLD_SECONDS = 10
# Keep the hourly django-celery-beat workaround for upstream issue 894.
RECYCLE_SECONDS = 3600


def commands():
    level = "DEBUG" if os.getenv("DJANGO_DEBUG") else "INFO"
    return {
        "worker": [
            "celery",
            "-A",
            "task.celery",
            "worker",
            "--loglevel",
            level,
            "--concurrency",
            "4",
            "--max-tasks-per-child",
            "5",
            "--max-memory-per-child",
            "150000",
        ],
        "web": [sys.executable, "backend_start.py"],
        "beat": [
            "celery",
            "-A",
            "task",
            "beat",
            "--loglevel",
            level,
            "--scheduler",
            "task.scheduler:Scheduler",
        ],
    }


def wait_all(children, seconds):
    deadline = time.monotonic() + seconds
    for child in children.values():
        try:
            child.wait(timeout=max(0, deadline - time.monotonic()))
        except subprocess.TimeoutExpired:
            pass
    return {k: p for k, p in children.items() if p.poll() is None}


def drain(children):
    """Give active jobs a shared warm deadline, even if one parent hangs."""
    for role in ("beat", "web", "worker"):
        if role in children:
            children[role].terminate()
    pending = wait_all(children, WARM_SECONDS)
    if not pending:
        return 0
    print("Shutdown deadline exceeded:", *pending, flush=True)
    if "worker" in pending:
        pending["worker"].send_signal(signal.SIGQUIT)
    for child in wait_all(pending, COLD_SECONDS).values():
        child.kill()
    wait_all(pending, 3)
    return 1


class Supervisor:
    """Fail the container if any essential service exits unexpectedly."""

    def __init__(self, directory):
        self.directory = Path(directory)
        self.stopping = False
        self.children = {}

    def stop(self, *_):
        self.stopping = True

    def launch(self, role, command):
        self.children[role] = subprocess.Popen(
            command,
            env={**os.environ, "CV_RUNTIME_DIR": str(self.directory)},
        )

    def monitor(self, services):
        recycle = time.monotonic() + RECYCLE_SECONDS
        while not self.stopping:
            for role, child in self.children.items():
                if child.poll() is not None:
                    print(f"{role} exited with {child.returncode}", flush=True)
                    return 1
            if time.monotonic() >= recycle:
                beat = self.children["beat"]
                beat.terminate()
                if wait_all({"beat": beat}, COLD_SECONDS):
                    beat.kill()
                    beat.wait(timeout=3)
                if not self.stopping:
                    self.launch("beat", services["beat"])
                recycle = time.monotonic() + RECYCLE_SECONDS
            time.sleep(0.2)
        return 0

    def run(self, services):
        try:
            for role, command in services.items():
                if self.stopping:
                    break
                self.launch(role, command)
            result = self.monitor(services)
        finally:
            try:
                (self.directory / "draining").touch()
            finally:
                forced = drain(self.children)
        return result or forced


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="cv-run-") as runtime:
        supervisor = Supervisor(runtime)
        signal.signal(signal.SIGTERM, supervisor.stop)
        signal.signal(signal.SIGINT, supervisor.stop)
        sys.exit(supervisor.run(commands()))
