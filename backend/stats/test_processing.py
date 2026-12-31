"""Offline processing checks with disposable media and no service connections."""

# flake8: noqa: E402
import hashlib
import json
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
from channel.src.policies import BUILTINS, Conflict, InputError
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


@pytest.fixture(scope="module")
def synthetic_video(tmp_path_factory):
    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        pytest.skip("FFmpeg needed")
    folder = tmp_path_factory.mktemp("source")

    def supports(arg, feature):
        return feature in subprocess.check_output(
            ["ffmpeg", "-hide_banner", arg], text=True
        )

    if not (
        supports("-encoders", "libx265") and supports("-encoders", "libx264")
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
    return path


def test_real_sample_encode_without_vmaf(folder, synthetic_video):
    clip = trials.cut(synthetic_video, folder, 20)
    original = trials.probe(clip)["streams"][0]
    output = trials.encode(clip, 25, "cpu")
    video, audio = trials.probe(output)["streams"]
    assert video["codec_name"] == "hevc"
    assert audio["codec_name"] == "aac"
    assert int(video["nb_frames"]) == int(original["nb_frames"]) > 0
    assert 8 < float(video["duration"]) < 30


def test_synthetic(folder, synthetic_video):
    if "libvmaf" not in subprocess.check_output(
        ["ffmpeg", "-hide_banner", "-filters"], text=True
    ):
        pytest.skip("Missing VMAF filter")
    path = synthetic_video
    digest = hashlib.sha256(path.read_bytes()).digest()
    job = dict(video="a" * 11, fingerprint=[1], device="cpu", target=25)
    results = []
    with patch.object(trials, "source", return_value=path), patch.object(
        trials, "describe", return_value=job
    ):
        trials.trial(job, lambda rows: results.append(rows[-1]))
    assert len(results) == 3
    assert hashlib.sha256(path.read_bytes()).digest() == digest
    assert not list(folder.iterdir())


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


@pytest.mark.parametrize(
    "size,quality,passed",
    [
        (8500, 93, True),
        (8501, 94, False),
        (8000, 92.999, False),
        (8000, float("nan"), None),
    ],
)
def test_score_uses_both_thresholds_before_rounding(
    folder, size, quality, passed
):
    clip, output = folder / "sample.mp4", folder / "output.mp4"
    clip.write_bytes(bytes(10000))
    output.write_bytes(bytes(size))
    (folder / "score.json").write_text(
        json.dumps({"pooled_metrics": {"vmaf": {"mean": quality}}})
    )
    with patch.object(trials, "run"):
        if passed is None:
            with pytest.raises(InputError, match="Invalid VMAF"):
                trials.score(clip, output)
        else:
            row = trials.score(clip, output)
            assert row["passed"] is passed
            assert row["saved"] == (10000 - size) / 100


@pytest.mark.parametrize("change", ["before", "during", "none", "poor"])
def test_trial_protects_source_and_cleans_stages(folder, change, monkeypatch):
    path = folder / "original.mp4"
    path.write_bytes(b"original")
    monkeypatch.setattr(trials, "media_path", lambda video: path)
    monkeypatch.setattr(trials, "read_book", lambda: {"links": {}})
    index = Mock()
    index.get.return_value = ({"_source": {"title": "Test"}}, 200)
    monkeypatch.setattr(trials, "ElasticWrap", lambda url: index)
    job = dict(trials.describe("a" * 11), device="cpu", target=25)
    if change == "before":
        path.write_bytes(b"replaced")
    meta = {
        "format": {"duration": "100"},
        "streams": [
            dict(
                codec_type="video",
                codec_name="h264",
                width=1280,
                height=720,
                pix_fmt="yuv420p",
            ),
            dict(codec_type="audio", codec_name="aac"),
        ],
    }
    monkeypatch.setattr(trials, "probe", lambda clip: meta)
    monkeypatch.setattr(
        shutil, "disk_usage", lambda cache: Mock(free=3 * 1024**3)
    )
    offsets = []

    def cut(source, stage, offset):
        assert source == path and stage.parent == folder
        offsets.append(offset)
        clip = stage / "sample.mp4"
        clip.write_bytes(b"sample")
        return clip

    def report(rows):
        assert len(rows) == len(offsets)
        if change == "during" and len(rows) == 3:
            path.write_bytes(b"replaced")

    monkeypatch.setattr(trials, "cut", cut)
    monkeypatch.setattr(trials, "encode", lambda clip, target, device: clip)
    monkeypatch.setattr(
        trials,
        "score",
        lambda clip, output: {"passed": change != "poor" or offsets[-1] != 50},
    )
    if change in ("before", "during"):
        with pytest.raises(InputError, match="Source changed"):
            trials.trial(job, report)
        assert path.read_bytes() == b"replaced"
    else:
        expected = (
            "Keep original" if change == "poor" else "Review full-file test"
        )
        assert trials.trial(job, report) == expected
        assert path.read_bytes() == b"original"
    assert offsets == ([] if change == "before" else [20, 50, 80])
    assert list(folder.iterdir()) == [path]
