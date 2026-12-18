"""Build offline suggestions from the verified YouNiverse release."""

import csv
import gzip
import hashlib
import re
import sys
from pathlib import Path

SHA256 = "bdc74b72880f000a8b452f69e586c14be89061feb9d0219628e7bc40b9662634"


def build(path):
    if hashlib.sha256(path.read_bytes()).hexdigest() != SHA256:
        raise ValueError("Unexpected source. Review new datasets first.")
    rows = {}
    with gzip.open(path, "rt", encoding="utf-8") as source:
        for row in csv.DictReader(source, delimiter="\t"):
            channel = row["channel"]
            category = row["category_cc"]
            if (
                re.fullmatch(r"UC[\w-]{22}", channel, re.ASCII)
                and category
                and row["subscribers_cc"].isdigit()
            ):
                rows[channel] = (int(row["subscribers_cc"]), category)
    ordered = sorted(rows, key=lambda cid: (-rows[cid][0], cid))
    if len(ordered) < 10000:
        raise ValueError("Incomplete catalog")
    for channel in ordered[:10000]:
        print(channel, rows[channel][1], sep="\t")


if __name__ == "__main__":
    build(Path(sys.argv[1]))
