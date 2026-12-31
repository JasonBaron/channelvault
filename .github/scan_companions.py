"""Review the exact companion images exercised by the installer."""

import json
import sys
from pathlib import Path

from verify_scan import scanned_config


def summarize(service, report, digest):
    results = report["Results"]
    if not any(r.get("Class") == "os-pkgs" for r in results):
        raise ValueError(f"{service} is missing OS coverage")
    if service == "archivist-es" and not any(r.get("Type") == "jar" for r in results):
        raise ValueError("Elasticsearch is missing Java coverage")

    matches = [v for r in results for v in r.get("Vulnerabilities") or []]
    high = [v for v in matches if v["Severity"] == "HIGH"]
    critical = sum(v["Severity"] == "CRITICAL" for v in matches)
    advisories = len({v["VulnerabilityID"] for v in high})
    fixes = sum(bool(v.get("FixedVersion")) for v in high)
    print(f"| {service} | {critical} | {len(high)} | {advisories} | {fixes} | `{digest}` |")
    return critical


def main(root):
    print("### Companion images tested by the installer\n")
    print("| Service | Critical | High | Distinct High | High with a fix | Config ID |")
    print("| --- | ---: | ---: | ---: | ---: | --- |")
    critical = 0
    for service in ("archivist-redis", "archivist-es"):
        report = json.loads((root / f"{service}.json").read_text())
        digest, _ = scanned_config(root / f"{service}.tar", report)
        critical += summarize(service, report, digest)
    print("\nReview the companion-scans artifact before release.")
    if critical:
        raise SystemExit("Critical companion findings block image promotion")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
