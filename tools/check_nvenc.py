"""Check container GPU access and exercise HEVC/AAC trials with temporary media.

Run via python manage.py shell with stdin. Use a disposable container
and temporary cache. No video library or external API is needed.
"""

import hashlib
import os
import subprocess
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from stats.src import hardware
from stats.src import processing_trials as trials


def sessions():
    lines = subprocess.check_output(
        [
            "nvidia-smi",
            "--query-gpu=uuid,encoder.stats.sessionCount",
            "--format=csv,noheader,nounits",
        ],
        text=True,
        timeout=4,
    )
    return {
        uid: int(n)
        for uid, n in (line.split(", ") for line in lines.splitlines())
        if n.isdigit()
    }


def test_card(parent, source, uid):
    folder = parent / uid
    folder.mkdir()
    clip = trials.cut(source, folder, 1)
    output = trials.encode(clip, 25, uid)
    score = trials.score(clip, output)
    video = trials.probe(output)["streams"][0]
    return uid, video["nb_frames"], score


def main():
    expected = set(
        filter(None, os.environ.get("CV_CHECK_UUIDS", "").split(","))
    )
    info = hardware.inspect(force=True)
    cards = info["devices"][1:]
    if not cards or info["gpu_warning"]:
        raise SystemExit(info["gpu_warning"] or "No GPUs")
    ids = {d["id"] for d in cards}
    if expected and ids != expected:
        raise SystemExit("Unexpected GPU list")
    for card in cards:
        print(
            card["name"],
            card["id"],
            card["driver"],
            card["detail"],
            flush=True,
        )
        if card["status"] != "passed":
            raise SystemExit("Encoder check failed")
    if not ids.issubset(hardware.ready(ids)):
        raise SystemExit("Worker detection failed")
    with tempfile.TemporaryDirectory() as tmp:
        parent = Path(tmp)
        source = parent / "source.mp4"
        subprocess.run(
            [
                "ffmpeg",
                "-nostdin",
                "-v",
                "error",
                "-f",
                "lavfi",
                "-i",
                "testsrc2=size=1280x720:rate=30",
                "-f",
                "lavfi",
                "-i",
                "sine=frequency=330",
                "-t",
                "13",
                "-c:v",
                "libx264",
                "-g",
                "30",
                "-threads",
                "2",
                "-preset",
                "ultrafast",
                "-pix_fmt",
                "yuv420p",
                "-c:a",
                "aac",
                str(source),
            ],
            check=True,
            timeout=90,
        )
        digest = hashlib.sha256(source.read_bytes()).digest()
        before = sessions()
        active = set()
        with ThreadPoolExecutor(max_workers=min(2, len(cards))) as pool:
            tasks = [
                pool.submit(test_card, parent, source, card["id"])
                for card in cards
            ]
            while any(not future.done() for future in tasks):
                active.update(
                    uid
                    for uid, n in sessions().items()
                    if n > before.get(uid, 0)
                )
                time.sleep(0.08)
            for future in tasks:
                uid, frames, result = future.result()
                print(uid, frames, "frames HEVC + AAC", result)
        if digest != hashlib.sha256(source.read_bytes()).digest():
            raise SystemExit("Source changed")
        if not ids.issubset(active):
            raise SystemExit(
                "Could not confirm a new NVENC session on every card"
            )
        print(
            "PASS: actual sessions on all selected GPUs, streams validated, VMAF measured, source unchanged."
        )


main()
