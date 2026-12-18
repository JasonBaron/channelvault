"""Read library files only. Keep a bounded snapshot in the app cache."""

import fcntl
import hashlib
import json
import os
import stat
import tempfile
import time
import zlib
from collections import defaultdict
from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4

from common.src.env_settings import EnvironmentSettings as Env


def identity(info):
    return (
        info.st_dev,
        info.st_ino,
        info.st_size,
        info.st_mtime_ns,
        info.st_ctime_ns,
    )


def digest(path, expected):
    with path.open("rb") as media:
        if identity(os.fstat(media.fileno())) != expected:
            return None
        result = hashlib.file_digest(media, "sha256").hexdigest()
        if identity(os.fstat(media.fileno())) == expected:
            return result
    return None


def inventory(root, report):
    sizes = defaultdict(list)
    seen = set()
    for folder in root.iterdir():
        if folder.is_symlink() or not folder.is_dir():
            continue
        for file in folder.iterdir():
            if file.suffix.lower() != ".mp4":
                continue
            try:
                info = file.lstat()
            except OSError:
                report["skipped"] += 1
                continue
            if not stat.S_ISREG(info.st_mode) or info.st_size == 0:
                report["skipped"] += 1
                continue
            key = identity(info)
            if key[:2] in seen:
                continue
            seen.add(key[:2])
            report["files"] += 1
            report["size"] += info.st_size
            report["largest"] = sorted(
                report["largest"]
                + [dict(path=str(file.relative_to(root)), size=info.st_size)],
                key=lambda row: -row["size"],
            )[:5]
            if info.st_nlink > 1:
                report["linked"] += 1
                continue
            sizes[info.st_size].append((file, key))
    return sizes


def match_files(root, candidates, report):
    matches = defaultdict(list)
    for file, expected in candidates:
        try:
            value = digest(file, expected)
        except OSError:
            value = None
        if value:
            matches[value].append(str(file.relative_to(root)))
        else:
            report["skipped"] += 1
    for paths in matches.values():
        if len(paths) > 1:
            yield sorted(paths)


def sample_compression(path, size):
    """Measure samples only, never extrapolate to the library."""
    chunk = 1024**2
    offsets = (
        [0] if size <= 3 * chunk else [0, (size - chunk) // 2, size - chunk]
    )
    total = compressed = 0
    if path.is_symlink() or path.parent.is_symlink():
        return {}
    with path.open("rb") as source:
        for offset in offsets:
            source.seek(offset)
            data = source.read(size if len(offsets) == 1 else chunk)
            total += len(data)
            compressed += len(zlib.compress(data))
    return {"sample": total, "compressed": compressed}


def scan(root):
    report = dict(
        files=0,
        size=0,
        linked=0,
        skipped=0,
        largest=[],
        groups=0,
        extra=0,
        bytes=0,
        examples=[],
    )
    sizes = inventory(root, report)
    for row in report["largest"]:
        try:
            row.update(sample_compression(root / row["path"], row["size"]))
        except OSError:
            report["skipped"] += 1
    for size in sorted(sizes, reverse=True):
        if len(sizes[size]) < 2:
            continue
        for paths in match_files(root, sizes[size], report):
            report["groups"] += 1
            report["extra"] += len(paths) - 1
            report["bytes"] += (len(paths) - 1) * size
            if len(report["examples"]) < 20:
                report["examples"].append(
                    dict(paths=paths[:5], copies=len(paths), size=size)
                )
    return report


def snapshot():
    try:
        data = json.loads(
            (Path(Env.CACHE_DIR) / "media-audit.json").read_text()
        )
    except FileNotFoundError:
        return {"status": "idle"}
    return data


def record(status, job, **extra):
    data = dict(status=status, job=job, time=int(time.time()), **extra)
    with tempfile.TemporaryDirectory(dir=Env.CACHE_DIR) as tmp:
        path = Path(tmp) / "snapshot"
        path.write_text(json.dumps(data))
        path.replace(Path(Env.CACHE_DIR) / "media-audit.json")
    return data


@contextmanager
def audit_lock(wait=False):
    with (Path(Env.CACHE_DIR) / "media-audit.lock").open("a") as handle:
        try:
            flags = fcntl.LOCK_EX if wait else fcntl.LOCK_EX | fcntl.LOCK_NB
            fcntl.flock(handle, flags)
        except BlockingIOError:
            yield False
            return
        yield True


def status():
    data = snapshot()
    if data["status"] in ("running", "queued"):
        with audit_lock() as acquired:
            if acquired:
                data = snapshot()
                if data["status"] == "running" or (
                    data["status"] == "queued"
                    and time.time() - data["time"] > 600
                ):
                    return {"status": "interrupted"}
    return data


def enqueue(task):
    with audit_lock() as acquired:
        data = snapshot()
        if not acquired or (
            data["status"] == "queued" and time.time() - data["time"] < 600
        ):
            return data
        job = uuid4().hex
        data = record("queued", job)
    try:
        task.delay(job)
    except Exception:
        with audit_lock() as acquired:
            if acquired and snapshot().get("job") == job:
                record("failed", job)
        raise
    return data
