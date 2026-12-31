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


def test_verify_runner_image_archive(tmp_path, monkeypatch, capsys):
    import tarfile

    revision = "a" * 40
    config = json.dumps(
        {
            "os": "linux",
            "architecture": "amd64",
            "config": {"Labels": {"org.opencontainers.image.revision": revision}},
        }
    ).encode()
    digest = "sha256:" + hashlib.sha256(config).hexdigest()
    with tarfile.open(tmp_path / "image.tar", "w") as archive:
        for name, data in [
            ("manifest.json", b'[{"Config":"config.json"}]'),
            ("config.json", config),
        ]:
            member = tarfile.TarInfo(name)
            member.size = len(data)
            archive.addfile(member, io.BytesIO(data))
    (tmp_path / "report.json").write_text(json.dumps({"Metadata": {"ImageID": digest}}))
    monkeypatch.setenv("RUNNER_TEMP", str(tmp_path))
    monkeypatch.setenv("GITHUB_SHA", revision)
    script = str(SCAN.with_name("verify_scan.py"))
    runpy.run_path(script, run_name="__main__")
    assert capsys.readouterr().out.strip() == digest
    monkeypatch.setenv("GITHUB_SHA", "b" * 40)
    with pytest.raises(ValueError, match="revision"):
        runpy.run_path(script, run_name="__main__")


def test_scan_blocks_critical_and_verifies_bundled_copy(monkeypatch):
    summary = runpy.run_path(str(SCAN))
    _, package_id, package, installed = summary["PIP_COPY"]
    findings = [
        {
            "VulnerabilityID": package_id,
            "PkgName": package,
            "InstalledVersion": installed,
            "Severity": "HIGH",
        },
        {
            "VulnerabilityID": "test",
            "PkgName": "sample",
            "InstalledVersion": "1",
            "Severity": "CRITICAL",
        },
    ]
    report = {
        "Results": [
            {"Class": "os-pkgs"},
            {"Type": "python-pkg", "Vulnerabilities": findings},
        ]
    }
    monkeypatch.setattr(sys, "argv", ["scan_summary.py", "--image", IMAGE])
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps(report)))
    with patch("subprocess.run") as run, pytest.raises(SystemExit, match="blocked"):
        summary["main"]()
    assert run.call_count == 2


def test_catalog_cli_reads_stdin(monkeypatch):
    monkeypatch.setattr(sys, "argv", ["build_channel_catalog.py"])
    monkeypatch.setattr(sys, "stdin", io.TextIOWrapper(io.BytesIO(b"unverified")))
    with pytest.raises(ValueError, match="Unexpected source"):
        runpy.run_path(catalog.__file__, run_name="__main__")
    monkeypatch.setattr(sys, "argv", ["build_channel_catalog.py", "channels.gz"])
    with pytest.raises(SystemExit, match="Usage"):
        runpy.run_path(catalog.__file__, run_name="__main__")


def test_reject_linked_artifacts(tmp_path, monkeypatch):
    monkeypatch.setenv("RUNNER_TEMP", str(tmp_path))
    (tmp_path / "image.tar").symlink_to(tmp_path / "missing")
    with pytest.raises(ValueError, match="Expected local"):
        runpy.run_path(str(SCAN.with_name("verify_scan.py")), run_name="__main__")
    (tmp_path / "previous").symlink_to(tmp_path, target_is_directory=True)
    compare = runpy.run_path(str(SCAN))["compare"]
    assert "unreadable" in compare([], True)


def test_review_table_groups_only_matching_dispositions():
    render = runpy.run_path(str(SCAN))["review_table"]
    rows = [
        (("debian", "CVE-1", "liba", "1"), "HIGH", ""),
        (("debian", "CVE-1", "libb", "1"), "HIGH", ""),
        (("debian", "CVE-1", "libc", "1"), "HIGH", "2"),
        (("python-pkg", "CVE-2", "pkg|\n<script>", "1"), "CRITICAL", ""),
        (("debian", "CVE-3", "other", "1"), "MEDIUM", ""),
    ]
    table = render(rows, False)
    assert "Distinct Critical and High advisories: 2" in table
    assert any(
        "`liba@1`, `libb@1`" in line and "No listed fix" in line for line in table
    )
    assert any("libc@1" in line and "Update to 2" in line for line in table)
    assert any(line.startswith("CRITICAL |") for line in table)
    assert all(
        "CVE-3" not in line and "<" not in line and "\n" not in line for line in table
    )
    assert render(rows[-1:], False) == []


def test_review_table_requires_verified_pip_match():
    summary = runpy.run_path(str(SCAN))
    render = summary["review_table"]
    row = (summary["PIP_COPY"], "HIGH", "78.1.1")
    assert "Update to 78.1.1" in render([row], False)[-1]
    assert "Affected module absent" in render([row], True)[-1]
    critical = (row[0], "CRITICAL", row[2])
    assert "Update to 78.1.1" in render([critical], True)[-1]


def test_channelvault_listener_settings():
    with patch.dict(
        "os.environ", {"CV_BIND_HOST": "127.0.0.2", "CV_PORT": "8001"}, clear=True
    ), patch("uvicorn.run") as run:
        runpy.run_path(
            str(ROOT / "docker_assets/backend_start.py"), run_name="__main__"
        )
    assert run.call_args.kwargs["host"] == "127.0.0.2"
    assert run.call_args.kwargs["port"] == 8001


@pytest.mark.parametrize("kind", ["debian", "python-pkg"])
@pytest.mark.parametrize("fixed", ["", "1.1"])
def test_patchable_high_stops_promotion(kind, fixed, tmp_path, monkeypatch):
    report = [
        {"Class": "os-pkgs", "Type": "debian"},
        {"Type": "python-pkg"},
    ]
    report[int(kind == "python-pkg")]["Vulnerabilities"] = [
        {
            "VulnerabilityID": "sample",
            "PkgName": "sample",
            "InstalledVersion": "1",
            "Severity": "HIGH",
            "FixedVersion": fixed,
        }
    ]
    output = tmp_path / "summary"
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(output))
    monkeypatch.setattr(sys, "argv", ["scan_summary.py", "--image", IMAGE, "--summary"])
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps({"Results": report})))
    main = runpy.run_path(str(SCAN))["main"]
    if fixed:
        with pytest.raises(SystemExit, match="blocked"):
            main()
        assert "Update to 1.1" in output.read_text()
    else:
        main()
        assert "1 without a listed fix" in output.read_text()
    assert "High 1" in output.read_text()


@pytest.mark.parametrize("failure", [False, True])
def test_metadata_exception_requires_both_checks(monkeypatch, failure):
    scan = runpy.run_path(str(SCAN))
    kind, advisory, package, version = scan["PIP_COPY"]
    report = [
        {"Class": "os-pkgs"},
        {
            "Type": kind,
            "Vulnerabilities": [
                {
                    "VulnerabilityID": advisory,
                    "PkgName": package,
                    "InstalledVersion": version,
                    "Severity": "HIGH",
                    "FixedVersion": "78.1.1",
                }
            ],
        },
    ]
    monkeypatch.setattr(sys, "argv", ["scan_summary.py", "--image", IMAGE])
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps({"Results": report})))
    with patch(
        "subprocess.run", side_effect=[None, OSError() if failure else None]
    ) as run:
        if failure:
            with pytest.raises(SystemExit, match="blocked"):
                scan["main"]()
        else:
            scan["main"]()
    assert run.call_count == 2
