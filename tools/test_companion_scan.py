"""Exercise promotion decisions with small Docker archives and Trivy reports."""

import hashlib
import io
import json
import runpy
import tarfile
from pathlib import Path

import pytest

WORKFLOWS = Path(__file__).resolve().parents[1] / ".github"


def image(root, service, findings=(), architecture="amd64"):
    config = json.dumps(
        {"os": "linux", "architecture": architecture, "service": service}
    ).encode()
    with tarfile.open(root / f"{service}.tar", "w") as bundle:
        for name, data in (
            ("manifest.json", b'[{"Config":"config.json"}]'),
            ("config.json", config),
        ):
            member = tarfile.TarInfo(name)
            member.size = len(data)
            bundle.addfile(member, io.BytesIO(data))
    digest = "sha256:" + hashlib.sha256(config).hexdigest()
    results = [{"Class": "os-pkgs", "Type": "alpine", "Vulnerabilities": findings}]
    if service == "archivist-es":
        results.append({"Class": "lang-pkgs", "Type": "jar"})
    report = {"Metadata": {"ImageID": digest}, "Results": results}
    path = root / f"{service}.json"
    path.write_text(json.dumps(report))
    return path


@pytest.fixture
def scan(tmp_path, monkeypatch):
    script = str(WORKFLOWS / "scan_companions.py")
    monkeypatch.syspath_prepend(str(WORKFLOWS))
    monkeypatch.chdir(tmp_path)
    image(tmp_path, "archivist-redis")
    image(tmp_path, "archivist-es")
    return lambda: runpy.run_path(script, run_name="__main__")


def test_high_matches_are_visible_and_preserve_the_report(tmp_path, scan, capsys):
    high = {"Severity": "HIGH", "VulnerabilityID": "CVE-1"}
    path = image(tmp_path, "archivist-redis", [high, {**high, "FixedVersion": "2"}])
    before = path.read_bytes()
    with pytest.raises(SystemExit, match="Redis Highs"):
        scan()
    summary = capsys.readouterr().out
    assert "| archivist-redis | 0 | 2 | 1 | 1 |" in summary
    assert "| archivist-es | 0 | 0 | 0 | 0 |" in summary
    assert path.read_bytes() == before


@pytest.mark.parametrize("service", ["archivist-redis", "archivist-es"])
def test_critical_without_patch_blocks_after_both_reports(tmp_path, scan, capsys, service):
    image(tmp_path, service, [{"Severity": "CRITICAL"}])
    with pytest.raises(SystemExit, match="block image promotion"):
        scan()
    summary = capsys.readouterr().out
    assert f"| {service} | 1 |" in summary
    assert summary.count("sha256:") == 2


@pytest.mark.parametrize("missing", ["os-pkgs", "lang-pkgs"])
def test_incomplete_elasticsearch_scan_blocks(tmp_path, scan, missing):
    path = tmp_path / "archivist-es.json"
    data = json.loads(path.read_text())
    data["Results"] = [r for r in data["Results"] if r["Class"] != missing]
    path.write_text(json.dumps(data))
    with pytest.raises(ValueError, match="coverage"):
        scan()


def test_swapped_scan_reports_block(tmp_path, scan):
    (tmp_path / "archivist-es.json").replace(tmp_path / "archivist-redis.json")
    with pytest.raises(ValueError, match="different image"):
        scan()


def test_wrong_platform_blocks_even_with_matching_report(tmp_path, scan):
    image(tmp_path, "archivist-redis", architecture="arm64")
    with pytest.raises(ValueError, match="Linux AMD64"):
        scan()


@pytest.mark.parametrize("suffix", ["json", "tar"])
def test_linked_scan_inputs_are_rejected(tmp_path, scan, suffix):
    path = tmp_path / f"archivist-redis.{suffix}"
    original = path.rename(tmp_path / "other")
    path.symlink_to(original)
    with pytest.raises(ValueError, match="local companion"):
        scan()


def test_elasticsearch_high_is_reported_for_review(tmp_path, scan, capsys):
    image(tmp_path, "archivist-es", [{"Severity": "HIGH", "VulnerabilityID": "CVE-1"}])
    scan()
    assert "| archivist-es | 0 | 1 | 1 | 0 |" in capsys.readouterr().out
