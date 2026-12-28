"""Save metadata to a validated sibling so interruptions preserve the MP4."""

import json
import os
import shutil
import stat
import subprocess
from contextlib import contextmanager
from tempfile import NamedTemporaryFile

from mutagen.mp4 import MP4


def _streams(path):
    """Compare media tracks, ignoring the artwork track we may add."""
    result = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "stream=codec_type,codec_name,duration_ts,nb_frames,time_base"
            ":stream_disposition=attached_pic",
            "-of",
            "json",
            str(path),
        ],
        capture_output=True,
        check=True,
        timeout=90,
    )
    streams = [
        stream
        for stream in json.loads(result.stdout)["streams"]
        if not stream["disposition"]["attached_pic"]
    ]
    if not streams or result.stderr:
        raise ValueError("Cannot verify MP4 tracks")
    return streams


def _identity(info):
    return (
        info.st_dev,
        info.st_ino,
        info.st_size,
        info.st_mtime_ns,
        info.st_ctime_ns,
    )


@contextmanager
def edit_mp4(path):
    """Replace only after saving both artwork and text and reopening."""
    original = path.lstat()
    if not stat.S_ISREG(original.st_mode):
        raise ValueError("Expected a regular MP4")
    before = _streams(path)
    with NamedTemporaryFile(
        dir=path.parent, prefix=".cv-embed-", suffix=".part", delete=False
    ) as tmp:
        staged = tmp.name
    try:
        shutil.copy2(path, staged)
        video = MP4(staged)
        yield video
        video.save()
        if MP4(staged).tags != video.tags or _streams(staged) != before:
            raise ValueError("MP4 verification failed")
        with open(staged, "rb") as handle:
            copied = os.fstat(handle.fileno())
            if (copied.st_uid, copied.st_gid) != (
                original.st_uid,
                original.st_gid,
            ):
                os.fchown(handle.fileno(), original.st_uid, original.st_gid)
            os.fsync(handle.fileno())
        if _identity(original) != _identity(path.lstat()):
            raise ValueError("Media changed during embedding")
        os.replace(staged, path)
    finally:
        if os.path.exists(staged):
            os.unlink(staged)
