"""Read the current Linux container counters without a Docker socket."""

import time
from pathlib import Path


def number(path, field=None):
    """Unsupported counters stay unavailable, including unlimited memory."""
    try:
        text = Path(path).read_text(encoding="ascii")
        if field:
            text = dict(line.split() for line in text.splitlines())[field]
        return int(text)
    except (OSError, ValueError, KeyError):
        return None


def bytes_sent():
    """Include all non-loopback interfaces in this network namespace."""
    try:
        rows = Path("/proc/net/dev").read_text(encoding="ascii").splitlines()
        return sum(
            int(row.split(":")[1].split()[8])
            for row in rows[2:]
            if row.partition(":")[0].strip() != "lo"
        )
    except (OSError, ValueError, IndexError):
        return None


def snapshot():
    return {
        "seconds": time.monotonic(),
        "cpu_us": number("/sys/fs/cgroup/cpu.stat", "usage_usec"),
        "memory": number("/sys/fs/cgroup/memory.current"),
        "limit": number("/sys/fs/cgroup/memory.max"),
        "sent": bytes_sent(),
    }
