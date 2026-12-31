"""Exercise archive file handoff and manual import recovery."""

import errno
import os
import shutil
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

import django
import pytest

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()

from appsettings.src.manual import (  # noqa: E402
    ImportFolderScanner,
    ManualImport,
)
from common.src import archive  # noqa: E402
from download.src.yt_dlp_handler import VideoDownloader  # noqa: E402
from video.src.meta_embed import IndexFromEmbed  # noqa: E402


@pytest.fixture
def files(tmp_path, monkeypatch):
    source = tmp_path / "cache.mp4"
    target = tmp_path / "library.mp4"
    source.write_bytes(b"new video")
    target.write_bytes(b"old video")
    rename = os.replace

    def different_mount(path, dest):
        if Path(path) == source:
            raise OSError(errno.EXDEV, "Cross-device move")
        return rename(path, dest)

    monkeypatch.setattr(os, "replace", different_mount)
    return source, target


@pytest.mark.parametrize("failure", ["full", "corrupt", "changed", "stop"])
def test_failed_copy_preserves_files(files, failure):
    source, target = files

    def interrupted(reader, writer, **kwargs):
        assert target.read_bytes() == b"old video"
        if failure == "full":
            writer.write(b"new")
            raise OSError(errno.ENOSPC, "No space")
        if failure == "stop":
            raise SystemExit
        if failure == "changed":
            writer.write(reader.read())
            source.write_bytes(b"changed source")
        else:
            writer.write(b"bad video")

    with patch.object(shutil, "copyfileobj", interrupted), pytest.raises(
        (ValueError, OSError, SystemExit)
    ):
        archive.archive_file(source, target)
    assert source.exists() and target.read_bytes() == b"old video"
    assert not list(source.parent.glob(".cv-archive-*"))
    data = source.read_bytes()
    archive.archive_file(source, target)
    assert not source.exists() and target.read_bytes() == data


def test_killed_copy_only_leaves_hidden_stage(files):
    source, target = files
    code = """
import errno, os, sys
from pathlib import Path
from common.src import archive
def die(reader, writer, **kwargs):
    writer.write(reader.read(3))
    writer.flush()
    os._exit(7)
def cross_mount(*args):
    raise OSError(errno.EXDEV, "Cross-device move")
archive.os.replace = cross_mount
archive.shutil.copyfileobj = die
archive.archive_file(Path(sys.argv[1]), Path(sys.argv[2]))
"""
    process = subprocess.run(
        [sys.executable, "-c", code, source, target],
        cwd=Path(archive.__file__).resolve().parents[2],
        timeout=10,
        check=False,
    )
    assert process.returncode == 7
    assert source.read_bytes() == b"new video"
    assert target.read_bytes() == b"old video"
    [stage] = source.parent.glob(".cv-archive-*.part")
    assert stage.read_bytes() == b"new"
    archive.archive_file(source, target)
    assert target.read_bytes() == b"new video"
    assert stage.exists()  # Never clean another process's files.


def test_target_changed_while_copying(files):
    source, target = files

    def concurrent(reader, writer, **kwargs):
        writer.write(reader.read())
        target.write_bytes(b"external edit")

    with patch.object(shutil, "copyfileobj", concurrent), pytest.raises(
        ValueError, match="destination changed"
    ):
        archive.archive_file(source, target)
    assert source.exists() and target.read_bytes() == b"external edit"


def test_reject_symlinks_and_preserve_rename_errors(tmp_path):
    source = tmp_path / "source"
    dest = tmp_path / "dest"
    source.write_bytes(b"clip")
    dest.symlink_to(source)
    for pair in ((source, dest), (dest, source)):
        with pytest.raises(ValueError):
            archive.archive_file(*pair)
    dest.unlink()
    with patch.object(
        os, "replace", side_effect=PermissionError
    ), pytest.raises(PermissionError):
        archive.archive_file(source, dest)
    assert source.exists() and not dest.exists()


def test_download_and_embedded_import(tmp_path):
    downloader = object.__new__(VideoDownloader)
    downloader.MEDIA_DIR = tmp_path / "media"
    downloader.CACHE_DIR = tmp_path
    cache = tmp_path / "download"
    cache.mkdir()
    src = cache / "video.mp4"
    src.write_bytes(b"new video")
    data = {
        "youtube_id": "video",
        "channel": {"channel_id": "channel"},
        "media_url": "channel/other.mp4",
    }
    with pytest.raises(ValueError):
        downloader.move_to_archive(data)
    data["media_url"] = "channel/video.mp4"
    downloader.move_to_archive(data)
    target = downloader.MEDIA_DIR / data["media_url"]
    assert target.read_bytes() == b"new video"
    embed = IndexFromEmbed(str(target))
    embed.VIDEOS_BASE = downloader.MEDIA_DIR
    embed.archive_video(SimpleNamespace(json_data=data, youtube_id="video"))
    assert target.read_bytes() == b"new video"


def test_manual_import_with_subtitle(tmp_path, monkeypatch):
    from common.src.env_settings import EnvironmentSettings

    monkeypatch.setattr(EnvironmentSettings, "MEDIA_DIR", str(tmp_path))
    src = tmp_path / "input.mp4"
    sub = tmp_path / "input.en.vtt"
    src.write_bytes(b"video")
    sub.write_bytes(b"subtitle")
    current = {"media": str(src), "subtitle": [str(sub)], "video_id": "video"}
    importer = ManualImport(current, {}, False, False)
    importer._move_to_archive(
        {
            "channel": {"channel_id": "channel"},
            "media_url": "channel/video.mp4",
        }
    )
    assert (tmp_path / "channel/video.mp4").read_bytes() == b"video"
    assert (tmp_path / "channel/video.en.vtt").read_bytes() == b"subtitle"


def test_conversion_keeps_original_until_archived(tmp_path):
    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        pytest.skip("ffmpeg and ffprobe required")
    original = tmp_path / "clip.mkv"
    subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            "color=s=64x64:d=1",
            "-c:v",
            "mpeg4",
            str(original),
        ],
        check=True,
    )
    before = original.read_bytes()
    current = {"media": str(original)}
    scanner = ImportFolderScanner()

    def finish(video, config):
        assert original.read_bytes() == before
        archive.archive_file(video["media"], tmp_path / "final.mp4")
        return True

    for outcome in [False, OSError("failed move")]:
        with patch.object(scanner, "_run_import", side_effect=[outcome]):
            if outcome is False:
                scanner._import_video(current, {})
            else:
                with pytest.raises(OSError):
                    scanner._import_video(current, {})
        assert original.read_bytes() == before
        assert not list(tmp_path.glob(".cv-import-*"))
    with patch.object(scanner, "_run_import", finish):
        scanner._import_video(current, {})
    assert not original.exists() and (tmp_path / "final.mp4").is_file()


def test_real_mount_interruption_and_playback(tmp_path):
    """Linux CI can cross from runner storage to its private tmpfs."""
    shared = Path("/dev/shm")
    if not shared.is_dir() or not os.access(shared, os.W_OK):
        pytest.skip("Needs writable tmpfs")
    if shared.stat().st_dev == tmp_path.stat().st_dev:
        pytest.skip("Needs two mounts")
    if not shutil.which("ffmpeg"):
        pytest.skip("Needs ffmpeg")
    with TemporaryDirectory(dir=shared) as folder:
        source = tmp_path / "incoming.mp4"
        target = Path(folder) / "saved.mp4"
        for path, color in [(source, "red"), (target, "blue")]:
            subprocess.run(
                [
                    "ffmpeg",
                    "-v",
                    "error",
                    "-f",
                    "lavfi",
                    "-i",
                    f"color=c={color}:s=160x90:d=2",
                    "-c:v",
                    "mpeg4",
                    str(path),
                ],
                check=True,
                timeout=30,
            )
        _check_interruption(source, target)


def _check_interruption(source, target):
    old, new = target.read_bytes(), source.read_bytes()
    assert old != new
    code = """
import os, signal, sys
from common.src import archive
def stop(reader, writer, **kwargs):
    writer.write(reader.read(512))
    writer.flush()
    os.kill(os.getpid(), signal.SIGKILL)
archive.shutil.copyfileobj = stop
archive.archive_file(sys.argv[1], sys.argv[2])
"""
    process = subprocess.run(
        [sys.executable, "-c", code, source, target],
        cwd=Path(archive.__file__).resolve().parents[2],
        timeout=10,
        check=False,
    )
    assert process.returncode == -9
    assert source.read_bytes() == new
    for expected in [old, new]:
        if expected == new:
            archive.archive_file(source, target)
        assert target.read_bytes() == expected
        subprocess.run(
            [
                "ffmpeg",
                "-v",
                "error",
                "-xerror",
                "-i",
                str(target),
                "-f",
                "null",
                "-",
            ],
            check=True,
            timeout=30,
        )
    assert not source.exists()
