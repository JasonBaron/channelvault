"""Compare Trivy to the config in the exact single-image docker save archive."""

import hashlib
import json
import os
from pathlib import Path
import tarfile


def scanned_config(archive, report):
    # Docker may identify an image by its index. Trivy uses the config digest.
    with tarfile.open(archive, "r:") as bundle:
        entries = json.load(bundle.extractfile("manifest.json"))
        if len(entries) != 1:
            raise ValueError("Expected a single image in the scan archive")
        member = bundle.getmember(entries[0]["Config"])
        if not member.isfile() or member.size > 16 * 1024 * 1024:
            raise ValueError("Invalid image configuration")
        raw = bundle.extractfile(member).read()
    digest = "sha256:" + hashlib.sha256(raw).hexdigest()
    config = json.loads(raw)
    if config["os"] != "linux" or config["architecture"] != "amd64":
        raise ValueError("Expected a Linux AMD64 image")
    if report["Metadata"]["ImageID"] != digest:
        raise ValueError("Trivy scanned a different image configuration")
    return digest, config


def verify_scan(archive, report, revision):
    digest, config = scanned_config(archive, report)
    if config["config"]["Labels"]["org.opencontainers.image.revision"] != revision:
        raise ValueError("Image revision does not match the workflow commit")
    return digest


if __name__ == "__main__":
    # Both inputs are created by the same job in its runner-owned directory.
    root = Path(os.environ["RUNNER_TEMP"])
    archive = root / "image.tar"
    report = root / "report.json"
    if archive.is_symlink() or report.is_symlink():
        raise ValueError("Expected local scan artifacts")
    with report.open(encoding="utf-8") as stream:
        print(verify_scan(archive, json.load(stream), os.environ["GITHUB_SHA"]))
