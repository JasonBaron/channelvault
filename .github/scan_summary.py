"""Render Trivy findings without editing the report or lowering severities."""

import argparse
import json
import os
import re
import subprocess
import sys
from collections import Counter, defaultdict
from pathlib import Path

PIP_COPY = ("python-pkg", "CVE-2025-47273", "setuptools", "70.3.0")


def read_report(stream):
    results = json.load(stream)["Results"]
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


def image_id(value):
    if not re.fullmatch(r"sha256:[a-f0-9]{64}", value):
        raise argparse.ArgumentTypeError("Expected a full local Docker image ID")
    return value


def verify_pip(image):
    image = image_id(image)
    for python in ("/usr/local/bin/python", "/opt/venv/bin/python"):
        subprocess.run(
            [
                "docker",
                "run",
                "--rm",
                "--pull=never",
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
                "--",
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
        # Only compare the artifact downloaded by the workflow.
        baseline = Path(os.environ["RUNNER_TEMP"]) / "previous" / "report.json"
        if baseline.is_symlink() or baseline.parent.is_symlink():
            raise ValueError("Unexpected link in baseline path")
        with baseline.open(encoding="utf-8") as stream:
            old = keys(read_report(stream))
    except (OSError, ValueError, KeyError, TypeError):
        return "Previous scan unreadable. Comparison unavailable."
    new = keys(rows)
    return (
        f"Critical and High findings compared with the previous scan: "
        f"{len(new - old)} added, {len(old - new)} removed. "
        "A version, severity or fix change counts as a removal and an addition."
    )


def review_table(rows, verified):
    """Keep raw counts while grouping packages that need the same review."""
    groups = defaultdict(list)
    advisories = set()
    for key, level, fixed in rows:
        if level not in ("CRITICAL", "HIGH"):
            continue
        ecosystem, advisory, package, version = key
        advisories.add(advisory)
        action = "No listed fix"
        if fixed:
            action = f"Update to {fixed}"
        if verified and key == PIP_COPY and level == "HIGH":
            action = "Affected module absent in both probes"
        groups[level, advisory, ecosystem, action].append(f"{package}@{version}")
    if not groups:
        return []

    def cell(value):
        # Package metadata must not inject markup or additional rows.
        return "`" + re.sub(r"[^a-zA-Z0-9@.,: +_~/=-]", "?", value) + "`"

    lines = [
        "",
        f"Distinct Critical and High advisories: {len(advisories)}",
        "",
        "Severity | Advisory | Source | Packages | Disposition",
        "--- | --- | --- | --- | ---",
    ]
    for (level, advisory, source, action), packages in sorted(groups.items()):
        names = ", ".join(cell(item) for item in sorted(set(packages)))
        lines.append(
            f"{level} | {cell(advisory)} | {cell(source)} | {names} | {cell(action)}"
        )
    return lines


def main():
    parser = argparse.ArgumentParser(description="Read Trivy JSON from stdin.")
    parser.add_argument("--image", type=image_id, required=True)
    parser.add_argument("--previous", action="store_true")
    parser.add_argument("--summary", action="store_true")
    args = parser.parse_args()
    rows = read_report(sys.stdin)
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
    verified = False
    blocked = bool(counts["CRITICAL"] or available)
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
            verified = True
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
    lines.extend(review_table(rows, verified))
    if counts["CRITICAL"]:
        lines.append("**Blocked.** Critical findings require review.")
    if available:
        lines.append("**Blocked.** Update High findings with a listed fix.")
    if not args.summary:
        for key, level, fixed in rows:
            if level == "CRITICAL" or (
                level == "HIGH" and fixed and (key != PIP_COPY or not verified)
            ):
                print(level, *key[1:], fixed or "no fix listed")
    summary = "\n".join(lines) + "\n"
    print(summary)
    if args.summary:
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as stream:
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
