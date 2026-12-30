"""Reap only registered scratch objects left behind by dead processes."""

import fcntl
import json
import logging
import os
import re
import stat
from contextlib import contextmanager
from pathlib import Path
from tempfile import NamedTemporaryFile, TemporaryDirectory

from common.src.env_settings import EnvironmentSettings as Env
from common.src.file_paths import child_path, media_id

_LOG = logging.getLogger(__name__)
_FILES = {"embed", "archive"}
_FOLDERS = {
    "backup": {"archive.zip"},
    "audio": {"audio.m4a", "audio.opus"},
    "cut": {"sample.mp4", "output.mp4", "score.json"},
    "import": {"converted.mp4"},
}


@contextmanager
def track(path, kind):
    """Keep a locked record until the producer finishes with the stage."""
    path = Path(path)
    info = path.lstat()
    with NamedTemporaryFile(
        dir=Env.CACHE_DIR, prefix=".cv-stage-", suffix=".json"
    ) as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)
        handle.write(
            json.dumps(
                [kind, str(path.absolute()), info.st_dev, info.st_ino]
            ).encode()
        )
        handle.flush()
        yield


@contextmanager
def stage_file(parent, kind):
    if kind not in _FILES:
        raise ValueError("Unknown staging file")
    with NamedTemporaryFile(
        dir=parent, prefix=f".cv-{kind}-", suffix=".part", delete=False
    ) as tmp:
        path = Path(tmp.name)
    try:
        with track(path, kind):
            yield path
    finally:
        path.unlink(missing_ok=True)


@contextmanager
def stage_folder(parent, kind):
    if kind not in _FOLDERS:
        raise ValueError("Unknown staging folder")
    with TemporaryDirectory(dir=parent, prefix=f".cv-{kind}-") as directory:
        path = Path(directory)
        with track(path, kind):
            yield path


def validate(kind, path):
    suffix = r"\.part" if kind in _FILES else ""
    if not re.fullmatch(
        rf"\.cv-{re.escape(kind)}-[a-z0-9_]{{8}}{suffix}", path.name
    ):
        raise ValueError("Invalid staging name")
    cache = Path(Env.CACHE_DIR).resolve()
    if kind in ("audio", "cut"):
        parent = cache
    elif kind in ("import", "backup"):
        parent = child_path(cache, kind)
    elif kind == "embed" and path.parent == cache / "download":
        parent = child_path(cache, "download")
    elif kind in _FILES:
        parent = child_path(Env.MEDIA_DIR, media_id(path.parent.name))
    else:
        raise ValueError("Invalid staging type")
    if path.parent != parent:
        raise ValueError("Invalid staging root")


def regular(info):
    return stat.S_ISREG(info.st_mode) and info.st_nlink == 1


def known_file(kind, name):
    if kind == "backup" and re.fullmatch(
        r"es_[A-Za-z0-9_-]+-[0-9]{8}-[0-9]+\.json", name
    ):
        return True
    return name in _FOLDERS[kind]


def discard(kind, path, device, inode):
    validate(kind, path)
    try:
        info = path.lstat()
    except FileNotFoundError:
        return
    if (info.st_dev, info.st_ino) != (device, inode):
        raise ValueError("Replaced staging path")
    if kind in _FILES and regular(info):
        path.unlink()
        return
    if kind not in _FOLDERS or not stat.S_ISDIR(info.st_mode):
        raise ValueError("Unsafe staging object")
    children = list(path.iterdir())
    if any(
        not known_file(kind, p.name) or not regular(p.lstat())
        for p in children
    ):
        raise ValueError("Unrecognized contents")
    for child in children:
        child.unlink()
    path.rmdir()


def reap(receipt):
    if not regular(receipt.lstat()):
        return False
    with os.fdopen(
        os.open(receipt, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb"
    ) as handle:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if not os.path.samestat(os.fstat(handle.fileno()), receipt.lstat()):
            return False
        kind, name, device, inode = json.loads(handle.read(4096))
        discard(kind, Path(name), device, inode)
        receipt.unlink()
        return True


def sweep():
    """Skip active, replaced, malformed or inaccessible staging records."""
    removed = skipped = 0
    try:
        for receipt in Path(Env.CACHE_DIR).glob(".cv-stage-????????.json"):
            try:
                removed += int(reap(receipt))
            except (BlockingIOError, FileNotFoundError):
                continue
            except (ValueError, TypeError, OSError):
                skipped += 1
    except (ValueError, OSError):
        _LOG.warning("Staging registry unavailable")
    if skipped:
        _LOG.warning("Retained %d unverified staging records", skipped)
    return removed
