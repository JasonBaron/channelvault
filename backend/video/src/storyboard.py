"""Timeline tiles adapted from Tube Archivist's storyboard and WebVTT views.

Playback reads the published files only. Generation runs under the single
processing runner lock. The media file is never opened for writing.
"""

import hashlib
import json
import math
import re
import shutil
import tempfile
from pathlib import Path

from channel.src.policies import require
from common.src.env_settings import EnvironmentSettings as Env
from PIL import Image
from stats.src import processing_trials as trials

WIDTH, HEIGHT, GRID = 160, 90, 15
BUDGET = 256 * 1024**2
RECIPE = "tiles-v1"
ID = re.compile(r"[A-Za-z0-9_-]{11}")
FILES = ("tiles.jpg", "track.vtt")


def root():
    return Path(Env.CACHE_DIR) / "timeline-v1"


def revision(video, path):
    """Fingerprint the current local copy and recipe without hashing media."""
    info = path.stat()
    key = (
        RECIPE,
        "local",
        "youtube",
        video,
        path.parent.name,
        info.st_size,
        info.st_mtime_ns,
        info.st_ino,
    )
    return hashlib.sha256(json.dumps(key).encode()).hexdigest()


def complete(folder):
    return (
        not folder.parent.is_symlink()
        and not folder.is_symlink()
        and all(
            not (folder / f).is_symlink()
            and (folder / f).is_file()
            and (folder / f).stat().st_size
            for f in FILES
        )
    )


def available(video, channel):
    """Never interrupt playback if optional processing state is unavailable."""
    try:
        if not ID.fullmatch(video) or not re.fullmatch(r"[\w-]+", channel):
            return None
        state = Path(Env.CACHE_DIR) / "processing-v1.json"
        if root().is_symlink() or not root().is_dir() or not state.is_file():
            return None
        settings = json.loads(state.read_text()).get("previews", {})
        if not settings.get("enabled"):
            return None
        path = Path(Env.MEDIA_DIR) / channel / f"{video}.mp4"
        if path.parent.is_symlink() or path.is_symlink() or not path.is_file():
            return None
        key = revision(video, path)
        if complete(root() / key):
            return key
    except (OSError, ValueError, TypeError, AttributeError):
        return None
    return None


def timestamp(ms):
    minutes, ms = divmod(ms, 60000)
    hours, minutes = divmod(minutes, 60)
    return f"{hours:02}:{minutes:02}:{ms // 1000:02}.{ms % 1000:03}"


def cues(duration, step, url):
    lines = ["WEBVTT", ""]
    for n, start in enumerate(range(0, duration, step)):
        end = min(start + step, duration)
        x, y = n % GRID * WIDTH, n // GRID * HEIGHT
        lines.extend(
            [
                f"{timestamp(start)} --> {timestamp(end)}",
                f"{url}#xywh={x},{y},{WIDTH},{HEIGHT}",
                "",
            ]
        )
    return "\n".join(lines) + "\n"


def render(path, folder, step):
    # Keyframes keep long-form processing bounded. Pad sparse final cues.
    filters = (
        f"fps=1000/{step}:start_time=0:round=up,"
        f"scale={WIDTH}:{HEIGHT}:force_original_aspect_ratio=decrease,"
        f"pad={WIDTH}:{HEIGHT}:(ow-iw)/2:(oh-ih)/2,setsar=1,"
        f"tpad=stop_mode=clone:stop={GRID**2},tile={GRID}x{GRID}"
    )
    trials.run(
        [
            *trials.FF,
            "-skip_frame",
            "nokey",
            *trials.READ,
            "-i",
            path,
            "-map",
            "0:V:0",
            "-an",
            "-sn",
            "-vf",
            filters,
            "-frames:v",
            "1",
            "-q:v",
            "5",
            "-threads",
            "1",
            "tiles.jpg",
        ],
        folder,
        limit=180,
    )
    with Image.open(folder / "tiles.jpg") as img:
        require(img.size == (WIDTH * GRID, HEIGHT * GRID), "Bad preview size.")
        img.load()


def size(folder):
    return sum((folder / f).stat().st_size for f in FILES)


def make_room(incoming):
    """Evict only our own complete cache entries, oldest published first."""
    require(incoming <= BUDGET, "Preview exceeds the cache budget.")
    candidates = [
        p
        for p in root().iterdir()
        if re.fullmatch("[a-f0-9]{64}", p.name)
        and not p.is_symlink()
        and p.is_dir()
        and complete(p)
    ]
    total = sum(map(size, candidates)) + incoming
    for old in sorted(candidates, key=lambda p: p.stat().st_mtime_ns):
        if total <= BUDGET:
            break
        total -= size(old)
        for name in FILES:
            (old / name).unlink()
        old.rmdir()


def generate(video, key):
    path = trials.source(video)
    require(key == revision(video, path), "File changed. Queue it again.")
    dest = root() / key
    if complete(dest):
        return "Already cached."
    require(not root().is_symlink(), "Invalid cache path.")
    root().mkdir(exist_ok=True)
    require(
        shutil.disk_usage(root()).free > 64 * 1024**2, "Cache nearly full."
    )
    meta = trials.probe(path)
    require(
        any(stream.get("codec_type") == "video" for stream in meta["streams"]),
        "No video stream.",
    )
    seconds = float(meta["format"]["duration"])
    require(math.isfinite(seconds) and seconds > 0, "Missing video duration.")
    duration = max(1, round(seconds * 1000))
    step = max(3000, math.ceil(duration / GRID**2))
    url = f"/api/video/{video}/preview/{key}/tiles.jpg"
    with tempfile.TemporaryDirectory(dir=root()) as tmp:
        folder = Path(tmp)
        render(path, folder, step)
        (folder / "track.vtt").write_text(cues(duration, step, url))
        require(
            key == revision(video, trials.source(video)),
            "File changed. Queue it again.",
        )
        if dest.exists():
            require(
                dest.is_dir() and not dest.is_symlink(), "Bad cache entry."
            )
            for name in FILES:
                (dest / name).unlink(missing_ok=True)
            dest.rmdir()
        make_room(size(folder))
        folder.rename(dest)
    return f"{math.ceil(duration / step)} previews ready."
