"""Offline media tests. All files live in temporary directories."""

# flake8: noqa: E402
import os
import shutil
import subprocess
from pathlib import Path
from unittest.mock import MagicMock, patch

import django
import pytest

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()

from common.src.env_settings import EnvironmentSettings as Env
from download.src.yt_dlp_handler import VideoDownloader
from rest_framework.test import APIRequestFactory, force_authenticate
from stats.media_view import MediaAuditView
from stats.src import media_audit as audit
from stats.tasks import audit_library
from video.audio import AudioExportView, media_path
from video.src.media_streams import MediaStreamExtractor


@pytest.fixture
def library(tmp_path, monkeypatch):
    root = tmp_path / "media"
    (root / "channel").mkdir(parents=True)
    cache = tmp_path / "cache"
    cache.mkdir()
    monkeypatch.setattr(Env, "MEDIA_DIR", str(root))
    monkeypatch.setattr(Env, "CACHE_DIR", str(cache))
    return root / "channel"


def test_audit(library):
    for name, value in [
        ("A", b"one"),
        ("B", b"one"),
        ("C", b"two"),
        ("D", b"four"),
    ]:
        (library / f"{name}.mp4").write_bytes(value)
    (library / "alias.mp4").symlink_to(library / "A.mp4")
    (library / "test.vtt").write_bytes(b"one")
    (library / "linked.mp4").write_bytes(b"one")
    os.link(library / "linked.mp4", library / "second.mp4")
    with patch.object(audit, "digest", wraps=audit.digest) as hashed:
        result = audit.scan(library.parent)
    assert hashed.call_count == 3
    assert result["extra"] == 1 and result["bytes"] == 3
    assert result["linked"] == 1 and result["skipped"] == 1
    assert result["examples"][0]["paths"] == ["channel/A.mp4", "channel/B.mp4"]
    assert result["largest"][0]["size"] == 4
    assert len(list(library.iterdir())) == 8


def test_compression_sample(library):
    raw = b"quiet" * 800000
    file = library / "sample.mp4"
    file.write_bytes(raw)
    row = audit.scan(library.parent)["largest"][0]
    assert row["sample"] == 3 * 1024**2
    assert 0 < row["compressed"] < row["sample"]
    assert file.read_bytes() == raw


def test_changed_file(library):
    file = library / "file.mp4"
    file.write_bytes(b"one")
    before = audit.identity(file.stat())
    file.write_bytes(b"updated")
    assert audit.digest(file, before) is None


def test_worker(library):
    task = MagicMock()
    assert audit.status()["status"] == "idle"
    queued = audit.enqueue(task)
    assert audit.enqueue(task) == queued
    task.delay.assert_called_once()
    audit_library.run("stale")
    assert audit.status()["status"] == "queued"
    audit_library.run(queued["job"])
    assert audit.status()["report"]["files"] == 0
    audit.record("running", "lost")
    assert audit.status()["status"] == "interrupted"
    with audit.audit_lock():
        assert audit.status()["status"] == "running"


def test_queue_failure(library):
    task = MagicMock()
    task.delay.side_effect = RuntimeError
    with pytest.raises(RuntimeError):
        audit.enqueue(task)
    assert audit.status()["status"] == "failed"


def request(admin):
    req = APIRequestFactory().post("/")
    user = MagicMock(is_staff=admin)
    user.groups.filter.return_value.exists.return_value = False
    force_authenticate(req, user=user)
    return req


def test_permissions():
    for req in (request(False), APIRequestFactory().post("/")):
        assert MediaAuditView.as_view()(req).status_code == 403
    assert (
        AudioExportView.as_view()(request(False), video_id="abc").status_code
        == 403
    )


def document(name="abc"):
    return {
        "_source": {
            "channel": {"channel_id": "channel"},
            "media_url": f"channel/{name}.mp4",
        }
    }, 200


def test_media_paths(library):
    file = library / "abc.mp4"
    file.symlink_to(library.parent.parent / "outside")
    with patch("video.audio.ElasticWrap.get", return_value=document()):
        assert media_path("abc") is None
    with patch(
        "video.audio.ElasticWrap.get", return_value=document("../test")
    ):
        assert media_path("abc") is None


def test_isolated_override():
    downloader = object.__new__(VideoDownloader)
    audio = "ba[ext=m4a][acodec^=mp4a]"
    downloader.channel_overwrites = {"a": {"download_format": audio}}
    opts = {"format": "bv*+ba/b"}
    first = opts.copy()
    downloader._set_overwrites(first, "a")
    downloader._set_overwrites(opts, "b")
    assert first["format"] == audio and opts["format"] == "bv*+ba/b"


def ffmpeg(*args):
    return subprocess.check_output(["ffmpeg", "-v", "error", *args])


def decoded(file):
    return ffmpeg("-i", str(file), "-map", "0:a:0", "-f", "s16le", "-")


@pytest.mark.skipif(
    not shutil.which("ffmpeg") or not shutil.which("ffprobe"),
    reason="Needs FFmpeg",
)
@pytest.mark.parametrize("codec,ext", [("aac", "m4a"), ("libopus", "opus")])
def test_export(library, codec, ext):
    source = library / "abc.mp4"
    ffmpeg(
        "-f",
        "lavfi",
        "-i",
        "color=s=32x32:d=1",
        "-f",
        "lavfi",
        "-i",
        "sine=duration=1:sample_rate=48000",
        "-c:v",
        "mpeg4",
        "-c:a",
        codec,
        str(source),
    )
    original = source.read_bytes()
    with patch("video.audio.ElasticWrap.get", return_value=document()):
        response = AudioExportView.as_view()(request(True), video_id="abc")
    assert response.status_code == 200
    output = library.parent / ("test." + ext)
    output.write_bytes(b"".join(response.streaming_content))
    response.close()

    def packet_hash(file):
        return ffmpeg(
            "-i", str(file), "-map", "0:a:0", "-c", "copy", "-f", "hash", "-"
        )

    assert packet_hash(source) == packet_hash(output)
    # Ogg discards Opus tail padding. Compare the full 1 s mono tone.
    assert len(decoded(output)) >= 96000
    assert decoded(output)[:96000] == decoded(source)[:96000]
    assert source.read_bytes() == original
    assert [
        s["type"] for s in MediaStreamExtractor(str(output)).extract_metadata()
    ] == ["audio"]
    assert not list(Path(Env.CACHE_DIR).iterdir())


def test_api_round_trip(library):
    with patch(
        "stats.media_view.audit_library.delay", side_effect=audit_library.run
    ):
        response = MediaAuditView.as_view()(request(True))
    assert response.status_code == 202
    req = APIRequestFactory().get("/")
    force_authenticate(req, user=MagicMock(is_staff=True))
    result = MediaAuditView.as_view()(req)
    assert result.data["status"] == "complete"


def test_export_limit(library):
    file = library / "abc.mp4"
    file.write_bytes(b"original")

    def fake(args, **kwargs):
        Path(args[-1]).write_bytes(b"12345")

    with patch("video.audio.ElasticWrap.get", return_value=document()), patch(
        "video.audio.first_audio", return_value=("m4a", "audio/mp4")
    ), patch("video.audio.MAX_BYTES", 4), patch(
        "video.audio.subprocess.run", side_effect=fake
    ):
        response = AudioExportView.as_view()(request(True), video_id="abc")
    assert response.status_code == 422
    assert file.read_bytes() == b"original"
    assert not list(Path(Env.CACHE_DIR).iterdir())


@pytest.mark.skipif(
    not shutil.which("ffmpeg") or not shutil.which("ffprobe"),
    reason="Needs FFmpeg",
)
def test_queue_audio_format(library):
    """Exercise yt-dlp on an offline AAC fixture with the queue layout."""
    import yt_dlp

    source = library.parent / "fixture.m4a"
    ffmpeg("-f", "lavfi", "-i", "sine=duration=1", "-c:a", "aac", str(source))
    example = dict(
        id="example",
        title="Quiet",
        extractor="local",
        extractor_key="Local",
        webpage_url="https://example.invalid/file",
        formats=[
            dict(
                format_id="140",
                url=source.as_uri(),
                ext="m4a",
                vcodec="none",
                acodec="mp4a.40.2",
            )
        ],
    )
    downloader = object.__new__(VideoDownloader)
    downloader.CACHE_DIR = Env.CACHE_DIR
    downloader.config = {"downloads": {"add_metadata": True}}
    downloader.channel_overwrites = {
        "channel": {"download_format": "ba[ext=m4a][acodec^=mp4a]"}
    }
    downloader._build_obs_basic()
    downloader._build_obs_postprocessors()
    opts = downloader.obs.copy()
    downloader._set_overwrites(opts, "channel")
    # Local files are enabled only in this test fixture.
    opts.update(
        enable_file_urls=True,
        quiet=True,
        check_formats="selected",
        progress_hooks=[],
    )
    with yt_dlp.YoutubeDL(opts) as ydl:
        ydl.process_ie_result(example, download=True)
    cache_file = Path(Env.CACHE_DIR) / "download" / "example.mp4"
    streams = MediaStreamExtractor(str(cache_file)).extract_metadata()
    assert [(s["type"], s["codec"]) for s in streams] == [("audio", "aac")]
