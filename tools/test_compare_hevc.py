"""Regression checks for exporting legacy comparison clips inside the app."""

import io
import tempfile
from pathlib import Path

import pytest

from tools.compare_hevc import export_trial_clip


@pytest.fixture
def trial():
    with tempfile.TemporaryDirectory(prefix="cv-trial-") as path:
        yield Path(path)


def test_export_regular_clip(trial):
    clip = trial / "1-original.mp4"
    clip.write_bytes(b"trial")
    output = io.BytesIO()
    export_trial_clip(trial.name, clip.name, output)
    assert output.getvalue() == b"trial"


@pytest.mark.parametrize("case", ["link", "hardlink", "writable", "empty", "oversize"])
def test_reject_unsafe_clip(trial, case):
    clip = trial / "1-original.mp4"
    source = trial / "source"
    source.write_bytes(b"trial")
    if case == "link":
        clip.symlink_to(source)
    elif case == "hardlink":
        clip.hardlink_to(source)
    elif case == "writable":
        source.rename(clip)
        trial.chmod(0o770)
    elif case == "oversize":
        with clip.open("wb") as stream:
            stream.truncate(128 * 1024**2)
    else:
        clip.touch()
    output = io.BytesIO()
    with pytest.raises((OSError, SystemExit)):
        export_trial_clip(trial.name, clip.name, output)
    assert not output.getvalue()


def test_trial_request_uses_pinned_container(tmp_path):
    from unittest.mock import patch

    from tools.compare_hevc import copy_trial_clip

    dest = tmp_path / "1-original.mp4"
    with patch("tools.compare_hevc.call", return_value="a" * 64), patch(
        "tools.compare_hevc.sp.run"
    ) as run:
        copy_trial_clip("channelvault", Path("/tmp/cv-trial-demo"), dest)
    args = run.call_args.args[0]
    assert args[args.index("--") + 1] == "a" * 64
    assert run.call_args.kwargs["env"]["CV_TRIAL_FOLDER"] == "cv-trial-demo"
    assert run.call_args.kwargs["env"]["CV_TRIAL_CLIP"] == dest.name


def test_trial_read_requires_child_name(trial):
    with pytest.raises(SystemExit, match="Invalid trial folder"):
        export_trial_clip(str(trial), "1-original.mp4", io.BytesIO())


def test_export_cli_uses_selected_clip(trial, monkeypatch):
    import runpy
    import sys

    clip = trial / "2-original.mp4"
    clip.write_bytes(b"second")
    out = io.TextIOWrapper(io.BytesIO())
    monkeypatch.setattr(sys, "stdout", out)
    monkeypatch.setattr(sys, "argv", ["compare_hevc.py", "--export-trial"])
    monkeypatch.setenv("CV_TRIAL_FOLDER", trial.name)
    monkeypatch.setenv("CV_TRIAL_CLIP", clip.name)
    runpy.run_path(
        str(Path(__file__).with_name("compare_hevc.py")), run_name="__main__"
    )
    assert out.buffer.getvalue() == b"second"
