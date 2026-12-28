"""Check release helper inputs without running Docker or a real server."""

import gzip
import hashlib
import io
import json
import runpy
import sys
from pathlib import Path
from unittest.mock import patch

import pytest

from tools import build_channel_catalog as catalog

ROOT = Path(__file__).resolve().parents[1]
SCAN = ROOT / ".github" / "scan_summary.py"
IMAGE = "sha256:" + "a" * 64


@pytest.mark.parametrize("value", ["", "latest", "sha256:abc", "--help", IMAGE + " "])
def test_scan_rejects_invalid_image_ids(monkeypatch, value):
    monkeypatch.setattr(sys, "argv", ["scan_summary.py", "--image", value])
    with patch("subprocess.run") as run, pytest.raises(SystemExit) as error:
        runpy.run_path(str(SCAN), run_name="__main__")
    assert error.value.code == 2
    run.assert_not_called()


def test_scan_uses_local_image_id():
    with patch("subprocess.run") as run:
        runpy.run_path(str(SCAN))["verify_pip"](IMAGE)
    assert run.call_count == 2
    for call in run.call_args_list:
        command = call.args[0]
        assert "--pull=never" in command
        assert command[-4:] == ["--", IMAGE, "-IB", "-"]


def test_scan_summary_uses_runner_artifact(tmp_path, monkeypatch):
    report = json.dumps({"Results": [{"Class": "os-pkgs"}, {"Type": "python-pkg"}]})
    previous = tmp_path / "previous"
    previous.mkdir()
    (previous / "report.json").write_text(report)
    summary = tmp_path / "summary"
    monkeypatch.setenv("RUNNER_TEMP", str(tmp_path))
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary))
    monkeypatch.setattr(sys, "stdin", io.StringIO(report))
    monkeypatch.setattr(
        sys, "argv", ["scan_summary.py", "--image", IMAGE, "--previous", "--summary"]
    )
    runpy.run_path(str(SCAN), run_name="__main__")
    assert "0 added, 0 removed" in summary.read_text()


def test_catalog_only_parses_verified_data(monkeypatch, capsys):
    data = gzip.compress(
        (
            "channel\tcategory_cc\tsubscribers_cc\n"
            + "".join(f"UC{i:022d}\tMusic\t{i}\n" for i in range(10000))
        ).encode()
    )
    with pytest.raises(ValueError, match="Unexpected source"):
        catalog.build(io.BytesIO(data))
    monkeypatch.setattr(catalog, "SHA256", hashlib.sha256(data).hexdigest())
    catalog.build(io.BytesIO(data))
    rows = capsys.readouterr().out.splitlines()
    assert len(rows) == 10000
    assert rows[0] == f"UC{9999:022d}\tMusic"


@pytest.mark.parametrize("host", [None, "0.0.0.0"])
def test_listener_default_and_container_setting(monkeypatch, host):
    if host:
        monkeypatch.setenv("TA_BIND_HOST", host)
    else:
        monkeypatch.delenv("TA_BIND_HOST", raising=False)
    with patch("uvicorn.run") as run:
        runpy.run_path(
            str(ROOT / "docker_assets/backend_start.py"), run_name="__main__"
        )
    assert run.call_args.kwargs["host"] == (host or "127.0.0.1")
