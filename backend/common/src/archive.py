"""Publish complete media across cache and library mounts."""

import errno
import hashlib
import os
import shutil
import stat
from pathlib import Path
from tempfile import NamedTemporaryFile


def identity(path):
    """Detect a replaced or modified source before consuming it."""
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or not info.st_size:
        raise ValueError("Expected a nonempty regular file")
    return (
        info.st_dev,
        info.st_ino,
        info.st_size,
        info.st_mtime_ns,
        info.st_ctime_ns,
    )


def _digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").digest()


def _destination(path):
    try:
        return identity(path)
    except FileNotFoundError:
        return None


def archive_file(source, destination):
    """Stage cross-mount copies beside the target."""
    source = Path(source)
    target = Path(destination)
    original = identity(source)
    previous = _destination(target)
    if previous and previous[:2] == original[:2]:
        return

    target.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.replace(source, target)
        return
    except OSError as exc:
        if exc.errno != errno.EXDEV:
            raise

    with NamedTemporaryFile(
        dir=target.parent, prefix=".cv-archive-", suffix=".part", delete=False
    ) as handle:
        staged = Path(handle.name)
    try:
        _copy_verified(source, staged, original)
        if _destination(target) != previous:
            raise ValueError("Archive destination changed during copy")
        os.replace(staged, target)
        # Persist the new name before releasing the only other copy.
        directory = os.open(target.parent, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)
        if identity(source) != original:
            raise ValueError("Archive source changed after publication")
        source.unlink()
    finally:
        staged.unlink(missing_ok=True)


def _copy_verified(source, staged, original):
    with source.open("rb") as reader, staged.open("wb") as writer:
        shutil.copyfileobj(reader, writer, length=1024 * 1024)
        writer.flush()
        os.fchmod(writer.fileno(), os.fstat(reader.fileno()).st_mode & 0o777)
        os.fsync(writer.fileno())
    if staged.stat().st_size != original[2] or _digest(source) != _digest(
        staged
    ):
        raise ValueError("Archive copy verification failed")
    if identity(source) != original:
        raise ValueError("Archive source changed during copy")
