"""Exercise timeline scheduling and delivery without a live media library."""

# flake8: noqa: E402
import math
import os
import shutil
import subprocess
from types import SimpleNamespace
from unittest.mock import Mock, patch

import django
import pytest

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()

from common.src.env_settings import EnvironmentSettings as Env
from rest_framework.test import APIRequestFactory, force_authenticate
from stats.src import previews
from stats.src import processing as queue
from stats.src import processing_trials as trials
from video.preview_view import PreviewView
from video.src import storyboard as tiles

VIDEO = "sample12345"
CHANNEL = "UCdemo"
ADD = dict(action="preview-add", video=VIDEO)


@pytest.fixture
def media(tmp_path, monkeypatch):
    monkeypatch.setattr(Env, "CACHE_DIR", str(tmp_path))
    monkeypatch.setattr(Env, "MEDIA_DIR", str(tmp_path / "yt"))
    path = tmp_path / "yt" / CHANNEL / f"{VIDEO}.mp4"
    path.parent.mkdir(parents=True)
    path.write_bytes(b"demo")
    monkeypatch.setattr(trials, "source", lambda video: path)
    monkeypatch.setattr(
        trials, "describe", lambda video, path: {"title": "Demo"}
    )
    monkeypatch.setattr(queue, "wake", Mock())
    monkeypatch.setattr("video.preview_view.media_path", lambda video: path)
    return path


def toggle(enabled):
    previews.submit(dict(action="previews", enabled=enabled))


def test_wait_and_cancel(media):
    with pytest.raises(ValueError):
        previews.submit(ADD)
    queue.wake.assert_not_called()
    toggle(True)
    assert previews.submit(ADD) == "Preview queued."
    assert previews.submit(ADD) == "Preview already scheduled."
    queue.wake.assert_called_once()
    with queue.state() as data:
        data["paused"] = True
        data["jobs"].append(dict(status="complete", title="Trial"))
    assert not previews.claim()
    with queue.state() as data:
        data["paused"] = False
        data["plan"]["devices"] = ["GPU-A"]
    assert not previews.claim()
    with queue.state() as data:
        data["plan"]["devices"] = ["cpu"]
    with patch.object(queue, "open_now", return_value=False):
        assert not previews.claim()
    toggle(False)
    assert not previews.claim()
    previews.submit(
        dict(action="preview-remove", key=tiles.revision(VIDEO, media))
    )
    with queue.state(False) as data:
        assert not data["previews"]["jobs"]
        assert data["jobs"] == [dict(status="complete", title="Trial")]


def test_changed_file_and_retry(media):
    toggle(True)
    previews.submit(ADD)
    media.write_bytes(b"changed")
    with patch.object(tiles, "render") as render:
        queue.dispatch()
        render.assert_not_called()
    with queue.state(False) as data:
        assert data["previews"]["jobs"][0]["status"] == "failed"
    assert not tiles.available(VIDEO, CHANNEL)
    previews.submit(ADD)
    assert previews.claim()["status"] == "running"
    assert not previews.claim()
    with queue.state(False) as data:
        assert data["previews"]["jobs"][-1]["status"] == "interrupted"
    assert previews.submit(ADD) == "Preview queued."


def fetch(key, filename, authenticated=True):
    request = APIRequestFactory().get("/")
    if authenticated:
        force_authenticate(
            request, user=SimpleNamespace(is_authenticated=True)
        )
    return PreviewView.as_view()(
        request, video_id=VIDEO, key=key, filename=filename
    )


def test_cached_access_and_expiry(media):
    toggle(True)
    key = tiles.revision(VIDEO, media)
    folder = tiles.root() / key
    folder.mkdir(parents=True)
    (folder / "track.vtt").write_bytes(b"WEBVTT")
    assert not tiles.available(VIDEO, CHANNEL)
    (folder / "tiles.jpg").write_bytes(b"demo")
    with patch.object(tiles, "generate") as generate:
        for name in tiles.FILES:
            assert fetch(key, name, False).status_code in (401, 403)
            assert fetch("incorrect", name).status_code == 404
            r = fetch(key, name)
            assert r.status_code == 200
            assert r["Cache-Control"] == "private, no-store"
            r.close()
        assert fetch(key, "other.jpg").status_code == 404
        assert previews.submit(ADD) == "Already cached."
        generate.assert_not_called()
    toggle(False)
    assert fetch(key, "track.vtt").status_code == 404
    toggle(True)
    media.write_bytes(b"replacement")
    assert fetch(key, "tiles.jpg").status_code == 404
    unrelated = tiles.root() / "unrelated"
    unrelated.touch()
    with patch.object(tiles, "BUDGET", 10):
        tiles.make_room(5)
    assert not folder.exists() and unrelated.exists()


def test_long_timeline():
    duration = 8 * 3600000 + 77
    text = tiles.cues(
        duration, math.ceil(duration / tiles.GRID**2), "/tiles.jpg"
    )
    assert text.count("#xywh=") == 225
    assert "08:00:00.077" in text
    assert "#xywh=2240,1260,160,90" in text


@pytest.mark.skipif(
    not all(map(shutil.which, ["ffmpeg", "ffprobe"])), reason="FFmpeg required"
)
def test_generate_once(media):
    subprocess.run(
        [
            "ffmpeg",
            "-nostdin",
            "-v",
            "error",
            "-y",
            "-f",
            "lavfi",
            "-i",
            "testsrc2=size=320x180:rate=12",
            "-t",
            "8",
            "-c:v",
            "mpeg4",
            "-g",
            "12",
            "-threads",
            "1",
            str(media),
        ],
        check=True,
        timeout=20,
    )
    before = media.read_bytes()
    toggle(True)
    previews.submit(ADD)
    with patch.object(tiles, "render", wraps=tiles.render) as render:
        queue.dispatch()
        queue.dispatch()
        render.assert_called_once()
    key = tiles.available(VIDEO, CHANNEL)
    assert key and key == tiles.revision(VIDEO, media)
    assert tiles.generate(VIDEO, key) == "Already cached."
    track = (tiles.root() / key / "track.vtt").read_text()
    assert track.count("#xywh=") == 3
    assert "00:00:08.000" in track
    assert media.read_bytes() == before
