"""Render Trivy findings without editing the report or lowering severities."""

import argparse
import json
import subprocess
from collections import Counter
from pathlib import Path

PIP_COPY = ("python-pkg", "CVE-2025-47273", "setuptools", "70.3.0")


def read_report(path):
    results = json.loads(path.read_text())["Results"]
    if not (
        any(r.get("Class") == "os-pkgs" for r in results)
        and any(r.get("Type") == "python-pkg" for r in results)
    ):
        raise ValueError("Missing OS or Python coverage")
    rows = []
    for result in results:
        for item in result.get("Vulnerabilities") or []:
            identity = (
                result["Type"],
                item["VulnerabilityID"],
                item["PkgName"],
                item["InstalledVersion"],
            )
            rows.append((identity, item["Severity"], item.get("FixedVersion") or ""))
    return rows


def verify_pip(image):
    for python in ("/usr/local/bin/python", "/opt/venv/bin/python"):
        subprocess.run(
            [
                "docker",
                "run",
                "--rm",
                "-i",
                "--platform",
                "linux/amd64",
                "--network",
                "none",
                "--read-only",
                "--cap-drop",
                "ALL",
                "--security-opt",
                "no-new-privileges",
                "--entrypoint",
                python,
                image,
                "-IB",
                "-",
            ],
            text=True,
            input=PROBE,
            check=True,
        )


def compare(rows, previous):
    def keys(report):
        return {
            (key, level, fixed)
            for key, level, fixed in report
            if level in ("CRITICAL", "HIGH")
        }

    if not previous:
        return "No previous successful scan artifact available for comparison."
    try:
        old = keys(read_report(previous))
    except (OSError, ValueError, KeyError, TypeError):
        return "Previous scan unreadable. Comparison unavailable."
    new = keys(rows)
    return (
        f"Critical and High findings compared with the previous scan: "
        f"{len(new - old)} added, {len(old - new)} removed. "
        "A version, severity or fix change counts as a removal and an addition."
    )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("report", type=Path)
    parser.add_argument("--image", required=True)
    parser.add_argument("--previous", type=Path)
    parser.add_argument("--summary", type=Path)
    args = parser.parse_args()
    rows = read_report(args.report)
    counts = Counter(level for _, level, _ in rows)
    high = [r for r in rows if r[1] == "HIGH"]
    checked = [r for r in high if r[0] == PIP_COPY]
    missing = sum(not fixed for key, _, fixed in high if key != PIP_COPY)
    available = len(high) - len(checked) - missing
    lines = [
        "### Trivy image scan",
        "",
        " | ".join(
            f"{level.title()} {counts[level]}"
            for level in ("CRITICAL", "HIGH", "MEDIUM", "LOW", "UNKNOWN")
        ),
        "",
        compare(rows, args.previous),
        "",
    ]
    blocked = bool(counts["CRITICAL"])
    if len(checked) > 1:
        blocked = True
        lines.append("**Blocked.** Multiple setuptools matches require review.")
    elif checked:
        try:
            verify_pip(args.image)
        except (OSError, subprocess.CalledProcessError):
            blocked = True
            lines.append(
                "**Blocked.** Could not verify CVE-2025-47273 in both Python environments."
            )
        else:
            lines.append(
                f"High findings with affected code absent in both checks: {len(checked)}. "
                "CVE-2025-47273 is listed by pip for bundled pkg_resources. "
                "Both Python environments lack setuptools.package_index."
            )
    lines.extend(
        [
            "",
            f"Other High findings: {available} with a listed fix, "
            f"{missing} without a listed fix. Raw findings retained.",
        ]
    )
    if counts["CRITICAL"]:
        lines.append("**Blocked.** Critical findings require review.")
    if not args.summary:
        for key, level, fixed in rows:
            if level == "CRITICAL" or (
                level == "HIGH" and fixed and (key != PIP_COPY or blocked)
            ):
                print(level, *key[1:], fixed or "no fix listed")
    summary = "\n".join(lines) + "\n"
    print(summary)
    if args.summary:
        with args.summary.open("a") as stream:
            stream.write(summary)
        if available or missing:
            print(
                f"::warning::Review {available + missing} High findings "
                f"({available} with a listed fix, {missing} without)."
            )
    if blocked:
        raise SystemExit("Scan blocked image promotion.")


PROBE = r"""
import importlib.util
import json
import pathlib
import pip
import sys

vendor = pathlib.Path(pip.__file__).parent / "_vendor"
bom = json.loads((vendor / "bom.cdx.json").read_text())
if not any(c.get("purl") == "pkg:pypi/setuptools@70.3.0" for c in bom["components"]):
    sys.exit("Setuptools inventory changed. Review CVE-2025-47273.")
if not (vendor / "pkg_resources" / "__init__.py").is_file():
    sys.exit("Unexpected pip layout. Review CVE-2025-47273.")
for module in ("setuptools", "pip._vendor.setuptools"):
    if importlib.util.find_spec(module) is not None:
        sys.exit(f"Found {module} in {sys.executable}. Review CVE-2025-47273.")
for root in ("/usr/local/lib", "/opt/venv", "/app", "/usr/lib"):
    if any(pathlib.Path(root).rglob("package_index.*")):
        sys.exit(f"Found package_index under {root}. Review CVE-2025-47273.")
print(sys.executable, pip.__version__, "vendored pkg_resources only")
"""

if __name__ == "__main__":
    main()
