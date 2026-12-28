"""Regression checks for exporting legacy comparison clips inside the app."""

import io
import tempfile
from pathlib import Path

import pytest

from tools.compare_hevc import container_trial_name, export_trial_clip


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
        copy_trial_clip("channelvault", "cv-trial-demo", dest)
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


def test_container_trial_syntax():
    assert container_trial_name("/tmp/cv-trial-demo/") == "cv-trial-demo"
    assert container_trial_name("/home/user/cv-trial-demo") is None
    assert container_trial_name("cv-trial-demo") is None
    with pytest.raises(SystemExit, match="Invalid trial folder"):
        container_trial_name("/tmp/cv-trial-demo bad")


def test_trial_copy_rejects_paths(tmp_path):
    from tools.compare_hevc import copy_trial_clip

    with pytest.raises(SystemExit, match="Invalid trial folder"):
        copy_trial_clip("channelvault", "other/folder", tmp_path / "1-original.mp4")


@pytest.mark.parametrize("container", [True, False])
def test_save_only_selects_clip_source(tmp_path, monkeypatch, container):
    import os
    import sys
    from types import SimpleNamespace
    from unittest.mock import Mock

    from tools import compare_hevc as tool

    cache = tmp_path / "cache"
    for name in tool.TRIAL_CLIPS:
        (tmp_path / name).write_bytes(b"local")
    source = "/tmp/cv-trial-demo" if container else str(tmp_path)
    monkeypatch.setattr(
        sys, "argv", ["compare_hevc.py", source, "--cache", str(cache), "--save-only"]
    )
    monkeypatch.setattr(tool, "call", Mock(return_value="sha256:" + "a" * 64))
    monkeypatch.setattr(
        tool.shutil, "disk_usage", Mock(return_value=SimpleNamespace(free=2**31))
    )

    def copy(app, folder, destination):
        assert folder == "cv-trial-demo"
        destination.write_bytes(b"container")

    export = Mock(side_effect=copy)
    monkeypatch.setattr(tool, "copy_trial_clip", export)
    mask = os.umask(0o077)
    try:
        tool.host()
    finally:
        os.umask(mask)
    assert export.call_count == (3 if container else 0)
    saved = sorted(cache.glob("*/clips/*.mp4"))
    assert [clip.name for clip in saved] == list(tool.TRIAL_CLIPS)
    expected = b"container" if container else b"local"
    assert all(clip.read_bytes() == expected for clip in saved)
