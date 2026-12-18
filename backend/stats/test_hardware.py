"""GPU checks without NVIDIA hardware, media or external services."""

# flake8: noqa: E402
import os
import subprocess
from unittest.mock import patch

import django
import pytest

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()
from stats.src import hardware as hw
from stats.src import processing as queue

CARDS = "GPU-ab12, A, 580, 13, 800, 900\n" "GPU-cd34, B, 580, N/A, 320, 400\n"


@pytest.mark.parametrize(
    "error,expected",
    [
        (FileNotFoundError(), "tools unavailable"),
        (subprocess.TimeoutExpired("nvidia-smi", 3), "timed out"),
        (
            subprocess.CalledProcessError(1, "nvidia-smi", stderr="NVML"),
            "NVML failed",
        ),
    ],
)
def test_no_gpu(error, expected):
    with patch.object(hw.subprocess, "check_output", side_effect=error):
        report = hw.inspect(force=True)
        assert expected in report["gpu_warning"]
        assert hw.ready(["cpu"]) == ["cpu"]
        assert len(report["devices"]) == 1


def test_incomplete():
    with patch.object(hw.subprocess, "check_output", return_value=CARDS + "?"):
        report = hw.inspect()
        assert report["gpu_warning"]
        assert report["devices"][2]["load"] is None


def test_one_bad_card(tmp_path, monkeypatch):
    def run(cmd, cwd, uid, limit):
        assert "hevc_nvenc" in cmd
        if uid == "GPU-cd34":
            raise subprocess.CalledProcessError(
                1, cmd, stderr="required nvenc api"
            )

    monkeypatch.setattr(hw.Env, "CACHE_DIR", tmp_path)
    ids = ["GPU-ab12", "GPU-cd34"]
    with patch.object(
        hw.subprocess, "check_output", return_value=CARDS
    ), patch.object(hw.trials, "run", side_effect=run) as encode, patch.object(
        hw.time, "time", return_value=1000
    ) as clock:
        assert hw.inspect()["devices"][1]["status"] == "untested"
        encode.assert_not_called()
        ready = hw.ready(ids)
        assert ready == ["cpu", ids[0]]
        assert "NVENC API" in hw.inspect()["devices"][2]["detail"]
        assert hw.ready(ids) == ready
        assert encode.call_count == 2
        data = dict(
            plan=dict(devices=ids, parallel=2),
            jobs=[dict(choice=uid, status="queued") for uid in ids],
        )
        assert len(queue.allocate(data, ready)) == 1
        assert data["jobs"][1]["status"] == "queued"
        clock.return_value = 1121
        assert hw.ready(ids) == ready
        assert encode.call_count == 3
        hw.inspect(force=True)
        assert encode.call_count == 5
        clock.return_value = 3000
        assert hw.inspect()["devices"][1]["status"] == "untested"
