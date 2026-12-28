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
    export_trial_clip(str(trial), clip.name, output)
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
        export_trial_clip(str(trial), clip.name, output)
    assert not output.getvalue()
