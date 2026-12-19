"""Offline processing checks with disposable media and no service connections."""

# flake8: noqa: E402
import hashlib
import os
import shutil
import subprocess
from datetime import datetime
from unittest.mock import Mock, patch

import django
import pytest

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()
from appsettings import features
from channel.src.policies import BUILTINS, Conflict
from common.src.env_settings import EnvironmentSettings as Env
from django_celery_beat.models import PeriodicTask
from rest_framework.test import APIRequestFactory, force_authenticate
from stats.processing_view import ProcessingView
from stats.src import processing as q
from stats.src import processing_trials as trials
from stats.src.processing_groups import catalog, suggest


@pytest.fixture
def folder(tmp_path, monkeypatch):
    monkeypatch.setattr(Env, "CACHE_DIR", str(tmp_path))
    return tmp_path


def test_catalog():
    db = catalog()
    assert len(db) == 10000
    cid = next(k[1] for k, v in db.items() if v == "Gaming")
    v = {"channel": {"channel_id": cid}}
    assert suggest(v)[0] == "Gaming"
    assert suggest(v, "external")[0] == "Other"
    v.update(category=["Education"])
    assert suggest(v)[0] == "Education"
    v.update(tags=["PoDcAsT"])
    assert suggest(v) == ("Talk", "Tag")
    v.update(tags=["podcast", "gaming"])
    assert suggest(v)[0] == "Other"


def test_days():
    p = dict(q.defaults()["plan"], enabled=True, days=[0])
    assert q.active(p, datetime(2026, 12, 14, 23))
    assert q.active(p, datetime(2026, 12, 15, 6, 59))
    assert not q.active(p, datetime(2026, 12, 15, 7))
    assert not q.active(p, datetime(2026, 12, 14, 1))
    with pytest.raises(ValueError):
        q.validate(dict(p, parallel=2), ["cpu"], BUILTINS)


def test_no_anonymous_access():
    res = ProcessingView.as_view()(APIRequestFactory().get("/"))
    assert res.status_code in (401, 403)


def test_save(folder):
    p = q.defaults()["plan"]
    cmd = dict(action="save", revision=0, plan=p)
    q.submit(cmd, ["cpu"], BUILTINS)
    with pytest.raises(Conflict):
        q.submit(cmd, ["cpu"], BUILTINS)
    with q.state(False) as data:
        assert data["revision"] == 1


def test_capacity():
    d = q.defaults()
    d["plan"].update(devices=["gpu", "cpu"], parallel=2)
    entry = dict(video="v", fingerprint=[1])
    for n in (15, 25, 35):
        q.add(d, entry, n, "auto")
    with pytest.raises(ValueError):
        q.add(d, entry, 15, "auto")
    batch = q.allocate(d, ["cpu", "gpu"])
    assert [x["device"] for x in batch] == ["gpu", "cpu"]
    assert d["jobs"][2]["status"] == "queued"


@pytest.mark.django_db
def test_schedule(folder):
    enable_trials()
    with patch.object(
        trials, "describe", return_value=dict(video="v", fingerprint=[1])
    ):
        q.submit(
            dict(action="add", target=25, device="cpu"), ["cpu"], BUILTINS
        )
    assert PeriodicTask.objects.get(name=q.TASK).enabled
    with patch.object(trials, "trial", return_value="Keep original") as runner:
        q.submit(dict(action="pause", paused=True), ["cpu"], BUILTINS)
        q.dispatch()
        runner.assert_not_called()
        q.submit(dict(action="pause", paused=False), ["cpu"], BUILTINS)
        with patch.object(q, "open_now", return_value=False):
            q.dispatch()
        runner.assert_not_called()
        q.dispatch()
        q.dispatch()
        runner.assert_called_once()
    with q.state(False) as data:
        assert data["jobs"][0]["status"] == "complete"


def test_archive(folder):
    path = folder / "video.mp4"
    path.write_bytes(b"original")
    with patch.object(trials, "media_path", return_value=path), patch.object(
        trials,
        "read_book",
        return_value={"links": {folder.name: {"archive": True}}},
    ), pytest.raises(ValueError, match="protected"):
        trials.source("a" * 11)


@pytest.mark.skipif(
    not shutil.which("ffmpeg") or not shutil.which("ffprobe"),
    reason="FFmpeg needed",
)
def test_synthetic(folder):
    def supports(arg, feature):
        return feature in subprocess.check_output(
            ["ffmpeg", "-hide_banner", arg], text=True
        )

    if not (
        supports("-filters", "libvmaf")
        and supports("-encoders", "libx265")
        and supports("-encoders", "libx264")
    ):
        pytest.skip("Missing test codecs")
    path = folder / "generated.mp4"
    subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            "testsrc2=size=320x180:rate=15",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=300",
            "-t",
            "65",
            "-c:v",
            "libx264",
            "-g",
            "30",
            "-c:a",
            "aac",
            str(path),
        ],
        check=True,
    )
    digest = hashlib.sha256(path.read_bytes()).digest()
    job = dict(video="a" * 11, fingerprint=[1], device="cpu", target=25)
    results = []
    with patch.object(trials, "source", return_value=path), patch.object(
        trials, "describe", return_value=job
    ):
        trials.trial(job, lambda rows: results.append(rows[-1]))
    assert len(results) == 3
    assert hashlib.sha256(path.read_bytes()).digest() == digest
    assert list(folder.iterdir()) == [path]


@pytest.mark.django_db
def test_admin_api(folder):
    from unittest.mock import MagicMock

    from rest_framework.test import force_authenticate

    def post(cmd):
        req = APIRequestFactory().post("/", cmd, format="json")
        force_authenticate(req, user=MagicMock(is_superuser=True))
        return ProcessingView.as_view()(req)

    with patch("stats.processing_view.process_media.apply_async"):
        cmd = dict(action="save", plan=q.defaults()["plan"], revision=0)
        assert post(cmd).status_code == 200
        assert post(cmd).status_code == 409
        enable_trials()
        assert post(dict(action="add", video="../etc")).status_code == 400
        assert post(dict(action="pause", paused="false")).status_code == 400
        assert post(dict(action="pause", paused=True)).status_code == 200
    with q.state(False) as data:
        assert data["paused"]


def test_hold_and_missing_gpu(folder):
    d = q.defaults()
    d["plan"]["devices"] = ["GPU-1", "cpu"]
    q.add(d, dict(video="a", fingerprint=[1]), 25, "GPU-1")
    assert not q.allocate(d, ["cpu"])
    row = d["jobs"][0]
    q.control(d, dict(action="hold", id=row["id"]))
    assert not q.allocate(d, ["GPU-1"])
    q.control(d, dict(action="resume", id=row["id"]))
    assert q.allocate(d, ["GPU-1"])[0]["device"] == "GPU-1"
    with pytest.raises(ValueError):
        q.control(d, dict(action="cancel", id=row["id"]))


def enable_trials():
    marker = features.marker(features.TRIALS)
    marker.parent.mkdir(exist_ok=True)
    marker.touch()
    return marker


def test_hidden_trials(folder):
    view = ProcessingView.as_view()
    client = APIRequestFactory()
    admin = Mock(is_authenticated=True, is_staff=True)
    with q.state() as data:
        q.add(data, dict(video="a", fingerprint=[1]), 25, "auto")
        data["previews"] = {"enabled": True, "jobs": [{"status": "queued"}]}
    with patch(
        "stats.processing_view.read_book", return_value={"profiles": {}}
    ), patch.object(q.hardware, "inspect", return_value={"devices": []}):
        marker = enable_trials()
        assert not features.enabled(features.TAKEOUT)
        for expected in (True, False):
            request = client.get("/")
            force_authenticate(request, user=admin)
            response = view(request)
            assert response.data["trials_enabled"] is expected
            assert bool(response.data["jobs"]) is expected
            assert response.data["previews"]["enabled"]
            marker.unlink(missing_ok=True)
    for action in ("add", "hold", "resume", "cancel"):
        request = client.post("/", {"action": action}, format="json")
        force_authenticate(request, user=admin)
        assert view(request).status_code == 404
        with pytest.raises(ValueError, match="disabled"):
            q.submit({"action": action}, ["cpu"], BUILTINS)
    with patch("stats.src.previews.dispatch") as preview, patch.object(
        q, "execute"
    ) as run:
        q.dispatch()
        preview.assert_called_once()
        run.assert_not_called()
    with q.state(False) as data:
        assert data["jobs"][0]["status"] == "queued"


def test_interrupted_work(folder):
    enable_trials()
    with q.state() as d:
        q.add(d, dict(video="a", fingerprint=[1]), 25, "auto")
        q.allocate(d, ["cpu"])
    with q.lock("runner"), patch.object(trials, "trial") as run:
        q.dispatch()
        run.assert_not_called()
    q.dispatch()
    with q.state(False) as d:
        assert d["jobs"][0]["status"] == "interrupted"


def test_trial_with_embedded_cover():
    video = dict(
        codec_type="video",
        codec_name="h264",
        pix_fmt="yuv420p",
        width=1920,
        height=1080,
    )
    cover = dict(
        codec_type="video", codec_name="mjpeg", disposition={"attached_pic": 1}
    )
    audio = dict(codec_type="audio", codec_name="aac")
    meta = dict(streams=[cover, video, audio], format=dict(duration="120"))
    assert trials.eligible(meta) == 120
    for tracks in (
        [cover, audio],
        [video, video, audio],
        [video, audio, audio],
        [dict(cover, disposition={}), video, audio],
    ):
        with pytest.raises(ValueError):
            trials.eligible(dict(meta, streams=tracks))
