"""Compare Trivy to the config in the exact single-image docker save archive."""

import hashlib
import json
import sys
import tarfile


def verify_scan(archive, report, revision):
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
    if config["config"]["Labels"]["org.opencontainers.image.revision"] != revision:
        raise ValueError("Image revision does not match the workflow commit")
    if report["Metadata"]["ImageID"] != digest:
        raise ValueError("Trivy scanned a different image configuration")
    return digest


if __name__ == "__main__":
    with open(sys.argv[2], encoding="utf-8") as stream:
        print(verify_scan(sys.argv[1], json.load(stream), sys.argv[3]))
