"""Shared constraints for provider IDs and files under configured roots."""

import os
import re
from pathlib import Path
from string import ascii_lowercase, digits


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
        # Only single validated components can be appended to this root.
        name = os.path.basename(part)
        if name != part:
            raise ValueError("Invalid file name")
        candidate = candidate / name

    normalized = os.path.normpath(candidate)
    prefix = os.path.join(str(base), "")
    if not normalized.startswith(prefix) or normalized == str(base):
        raise ValueError("Invalid file path")
    path = Path(normalized)
    # Paths may not cross links, including links within the same mount.
    current = base
    for name in path.relative_to(base).parts:
        current = current / name
        if current.is_symlink():
            raise ValueError("Linked files are not supported here")
    if path.resolve() != path:
        raise ValueError("Invalid file path")
    return path


# Fixed names preserve the existing case-insensitive thumbnail buckets.
_BUCKETS = {name: name for name in ascii_lowercase + digits + "_-"}


def thumbnail_parts(value):
    video = media_id(value)
    return "videos", _BUCKETS[video[0].lower()], f"{video}.jpg"


def video_thumbnail(root, value):
    """Only access the cache entry for the supplied video ID."""
    return child_path(root, *thumbnail_parts(value))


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
