"""Review the exact companion images exercised by the installer."""

import json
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
    return critical > 0 or (service == "archivist-redis" and bool(high))


def main():
    print("### Companion images tested by the installer\n")
    print("| Service | Critical | High | Distinct High | High with a fix | Config ID |")
    print("| --- | ---: | ---: | ---: | ---: | --- |")
    blocked = False
    for service in ("archivist-redis", "archivist-es"):
        archive = Path(f"{service}.tar")
        evidence = Path(f"{service}.json")
        if archive.is_symlink() or evidence.is_symlink():
            raise ValueError("Expected local companion scan artifacts")
        report = json.loads(evidence.read_text(encoding="utf-8"))
        digest, _ = scanned_config(archive, report)
        blocked |= summarize(service, report, digest)
    print("\nReview the companion-scans artifact before release.")
    if blocked:
        raise SystemExit("Critical findings or Redis Highs block image promotion")


if __name__ == "__main__":
    main()
