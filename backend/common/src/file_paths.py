"""Shared constraints for provider IDs and files under configured roots."""

import os
import re
from pathlib import Path


def media_id(value: str) -> str:
    """Allow YouTube and local playlist IDs, never path separators."""
    if not isinstance(value, str) or not re.fullmatch(
        r"[A-Za-z0-9_-]{1,200}", value
    ):
        raise ValueError("Invalid media identifier")
    return value


def child_path(root, *parts: str) -> Path:
    """Reject ambiguous names and symbolic links below a trusted mount."""
    base = Path(root).resolve()
    candidate = base
    for part in parts:
        if not isinstance(part, str) or not re.fullmatch(
            r"[A-Za-z0-9_@+-][A-Za-z0-9_.@+-]{0,254}", part
        ):
            raise ValueError("Invalid file name")
        candidate = candidate / part
        if candidate.is_symlink():
            raise ValueError("Linked files are not supported here")
    real = os.path.realpath(candidate)
    if not real.startswith(os.path.join(str(base), "")) or real == str(base):
        raise ValueError("Invalid file path")
    return Path(real)


def video_path(root, channel, video):
    """Construct local MP4 paths from two independent identifiers."""
    return child_path(root, media_id(channel), f"{media_id(video)}.mp4")


def indexed_video(root, source, video):
    """A stale or mismatched media_url cannot select another file."""
    channel = source.get("channel", {}).get("channel_id")
    path = video_path(root, channel, video)
    if source.get("media_url") != f"{channel}/{video}.mp4":
        raise ValueError("Media path does not match the indexed video")
    return path
