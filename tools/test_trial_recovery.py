"""Verify trial recovery using synthetic samples and a stand-in encoder."""

import json
import os
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from tools import compare_hevc as tool


@pytest.fixture
def clips(tmp_path, monkeypatch):
    inputs = tmp_path / "inputs"
    inputs.mkdir()
    for name in tool.TRIAL_CLIPS:
        (inputs / name).write_bytes(name.encode())
    monkeypatch.chdir(tmp_path)
    return inputs


@pytest.fixture
def trial(clips, monkeypatch):
    def probe(path):
        return [
            {
                "index": 0,
                "codec_type": "video",
                "codec_name": "h264" if path.parent == clips else "hevc",
                "pix_fmt": "yuv420p",
                "disposition": {"attached_pic": 0},
                "duration": "1.5",
                "width": 640,
                "height": 360,
                "nb_frames": "3",
            },
            {"codec_type": "audio"},
        ]

    monkeypatch.setattr(tool, "probe", probe)

    def encode(*args, timeout):
        assert args[args.index("-c:a") + 1] == "copy"
        assert args[args.index("-tag:v") + 1] == "hvc1"
        args[-1].write_bytes(b"output")

    def score(out, src, vf):
        assert out.read_bytes() == b"output" and "libvmaf" in vf
        Path("quality.json").write_text(
            json.dumps(
                {"frames": [{"metrics": {"vmaf": v}} for v in [99, 81, 90]]}
            )
        )

    return SimpleNamespace(
        inputs=clips,
        encode=Mock(side_effect=encode),
        score=Mock(side_effect=score),
    )


def test_cpu_trial_only_rebuilds_changed_or_incomplete_clips(trial):
    tool.bench("cpu", trial)
    rows = json.loads(Path("metrics.json").read_text())["cpu"]
    assert len(rows) == 3
    assert all(row["p05"] == 81 and row["vmaf"] == 90 for row in rows)
    tool.bench("cpu", trial)
    assert trial.encode.call_count == 3
    for file in [
        Path("cpu-2.mp4"),
        Path("cpu-2.json"),
        trial.inputs / "2-original.mp4",
    ]:
        file.write_bytes(b"changed")
        trial.encode.reset_mock()
        tool.bench("cpu", trial)
        assert trial.encode.call_count == 1
        assert trial.encode.call_args.args[-1].name == "cpu-2.mp4"


@pytest.mark.parametrize("mode", ["nvenc", "vaapi"])
def test_comparison_rejects_results_for_different_inputs(
    trial, mode, monkeypatch, capsys
):
    monkeypatch.setattr(tool, "FF", list(tool.FF))
    root = Path.cwd()
    runs = {}
    for kind in ("cpu", mode):
        folder = root / kind
        folder.mkdir()
        monkeypatch.chdir(folder)
        tool.bench(kind, trial)
        runs[kind] = folder
    tool.summarize(root, runs)
    assert "90.00" in capsys.readouterr().out
    assert trial.encode.call_count == 12
    data = json.loads(Path("metrics.json").read_text())
    next(iter(data.values()))[2]["sha256"] = "unrelated"
    Path("metrics.json").write_text(json.dumps(data))
    with pytest.raises(SystemExit, match="Input clips differ"):
        tool.summarize(root, runs)


@pytest.mark.parametrize(
    "fault", ["incomplete", "frames", "audio", "duration", "format", "poster"]
)
def test_failed_validation_preserves_previous_result(
    trial, monkeypatch, fault
):
    source = trial.inputs / "1-original.mp4"
    output = Path("cpu-1.mp4")
    output.write_bytes(b"last good copy")
    original = tool.probe

    def probe(path):
        streams = original(path)
        if path == source:
            if fault == "format":
                streams[0]["pix_fmt"] = "yuv420p10le"
            if fault == "poster":
                streams[0]["disposition"]["attached_pic"] = 1
        elif fault == "audio":
            streams.pop()
        elif fault == "frames":
            streams[0]["nb_frames"] = "2"
        elif fault == "duration":
            streams[0]["duration"] = "2.5"
        return streams

    monkeypatch.setattr(tool, "probe", probe)
    if fault == "incomplete":
        trial.score.side_effect = lambda *args: Path(
            "quality.json"
        ).write_text('{"frames":[]}')
    with pytest.raises(
        SystemExit, match="Expected H.264|Stream or duration|Incomplete VMAF"
    ):
        tool.checkpoint(source, "cpu", 1, trial)
    assert output.read_bytes() == b"last good copy"
    assert not output.with_suffix(".json").exists()
    assert source.read_bytes() == source.name.encode()


def test_cut_uses_video_stream_and_skips_cover(clips, monkeypatch):
    video = {
        "index": 2,
        "codec_type": "video",
        "codec_name": "h264",
        "disposition": {"attached_pic": 0},
        "duration": 100,
        "pix_fmt": "yuv420p",
    }
    monkeypatch.setattr(
        tool,
        "probe",
        lambda path: [dict(video, disposition={"attached_pic": 1}), video],
    )
    monkeypatch.setattr(tool, "call", Mock())
    tool.bench("cut")
    commands = [c.args for c in tool.call.call_args_list]
    assert [args[args.index("-ss") + 1] for args in commands] == [20, 50, 80]
    assert all(args[args.index("-map") + 1] == "0:2" for args in commands)
    video["color_transfer"] = "smpte2084"
    with pytest.raises(SystemExit, match="SDR"):
        tool.cut()
    assert tool.call.call_count == 3


def test_hardware_preflight_and_isolated_scoring(clips, monkeypatch):
    monkeypatch.setattr(tool, "call", Mock())
    monkeypatch.setattr(tool, "FF", list(tool.FF))
    engine = tool.Engine(clips, ("scorer",), "GPU-selected")
    tool.bench("test", engine)
    command = tool.call.call_args
    assert command.kwargs["env"]["CUDA_VISIBLE_DEVICES"] == "GPU-selected"
    assert "hevc_nvenc" in command.args
    tool.bench("va-test", engine)
    assert "hevc_vaapi" in tool.call.call_args.args
    engine.score(Path("trial.mp4"), clips / "1-original.mp4", "filter")
    command = tool.call.call_args.args
    assert command[0] == "scorer"
    assert (
        Path("/out/trial.mp4") in command
        and Path("/clips/1-original.mp4") in command
    )


@pytest.mark.parametrize("failed", [True, False])
def test_host_deduplicates_device_and_retains_inputs_on_failure(
    clips, monkeypatch, failed
):
    cache = clips.parent / "cache"
    monkeypatch.setattr(
        sys,
        "argv",
        ["compare", str(clips), "--cache", str(cache), "--gpu", "2", "2"],
    )
    monkeypatch.setattr(
        tool.shutil, "disk_usage", lambda path: SimpleNamespace(free=2**31)
    )
    monkeypatch.setattr(
        tool,
        "call",
        lambda cmd, *args: (
            "2, GPU-selected, model, driver"
            if cmd == "nvidia-smi"
            else "sha256:" + "1" * 64
        ),
    )
    monkeypatch.setattr(tool.platform, "processor", lambda: "test cpu")
    monkeypatch.setattr(tool.platform, "platform", lambda: "test os")

    def launch(cmd, **kw):
        assert cmd[cmd.index("--network") + 1] == "none"
        assert "--read-only" in cmd and any(
            s.endswith("dst=/clips,readonly") for s in cmd
        )
        if cmd[-1] != "cpu":
            assert "device=GPU-selected" in cmd
        if failed:
            raise tool.sp.CalledProcessError(1, cmd)

    monkeypatch.setattr(tool.sp, "run", Mock(side_effect=launch))
    monkeypatch.setattr(tool, "summarize", Mock())
    mask = os.umask(0o077)
    try:
        if failed:
            with pytest.raises(SystemExit, match="No requested device passed"):
                tool.host()
            tool.summarize.assert_not_called()
        else:
            tool.host()
            assert [c.args[0][-1] for c in tool.sp.run.call_args_list] == [
                "test",
                "cpu",
                "nvenc",
            ]
            assert set(tool.summarize.call_args.args[1]) == {"cpu", "gpu2"}
    finally:
        os.umask(mask)
    assert len(list(cache.glob("*/clips/*.mp4"))) == 3
