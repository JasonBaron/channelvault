"""Inspect NVIDIA devices. Only tests and queued trials encode."""

import hashlib
import json
import logging
import re
import subprocess
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from common.src.env_settings import EnvironmentSettings as Env
from stats.src import processing_trials as trials

LOG = logging.getLogger(__name__)


def failure(exc):
    if isinstance(exc, subprocess.TimeoutExpired):
        return "Encoder timed out. Retry when the GPU is idle."
    error = str(getattr(exc, "stderr", "")).lower()
    if "required nvenc api" in error:
        return (
            "Encoder requires a newer NVENC API. Check the image and driver."
        )
    if "libnvidia-encode" in error:
        return "Missing NVENC library. Enable the video driver capability."
    if "libcuda" in error:
        return "CUDA library missing. Enable the compute driver capability."
    if "unknown encoder" in error:
        return "This FFmpeg build lacks HEVC NVENC."
    return "HEVC test failed. Check the driver, GPU load and session limits."


def parse(line):
    fields = [x.strip() for x in line.split(",")]
    if len(fields) != 6 or not re.fullmatch("GPU-[0-9a-fA-F-]+", fields[0]):
        return None
    uid, name, driver, load, free, total = fields
    return dict(
        id=uid,
        name=name,
        driver=driver,
        load=int(load) if load.isdigit() else None,
        memory=f"{free} / {total} MiB free",
        status="untested",
        detail="Run the encoder check to confirm HEVC support.",
    )


def discover():
    try:
        lines = subprocess.check_output(
            [
                "nvidia-smi",
                "--query-gpu=uuid,name,driver_version,"
                "utilization.gpu,memory.free,memory.total",
                "--format=csv,noheader,nounits",
            ],
            timeout=3,
            stderr=subprocess.PIPE,
            text=True,
        )
    except FileNotFoundError:
        return (
            [],
            "NVIDIA tools unavailable. Check GPU access and utility.",
        )
    except subprocess.TimeoutExpired:
        return (
            [],
            "NVIDIA detection timed out. Saved selections are unchanged.",
        )
    except (OSError, subprocess.SubprocessError, UnicodeError) as exc:
        if "nvml" in str(getattr(exc, "stderr", "")).lower():
            return (
                [],
                "NVML failed. Check container GPU access and the host driver.",
            )
        return (
            [],
            "NVIDIA detection failed. Check nvidia-smi inside the worker.",
        )
    rows = [parse(line) for line in lines.splitlines() if line.strip()]
    if not rows:
        return [], "No NVIDIA devices were reported by the container."
    cards = {d["id"]: d for d in rows if d}
    warning = (
        "Incomplete NVIDIA device list." if len(cards) != len(rows) else ""
    )
    return list(cards.values()), warning


def cache_path(card):
    binary = Path(trials.gpu_binary())
    try:
        stamp = binary.stat().st_mtime_ns
    except OSError:
        stamp = 0
    key = (card["id"], card["driver"], str(binary), stamp, "hevc-p5-v1")
    name = hashlib.sha256(json.dumps(key).encode()).hexdigest()
    return Path(Env.CACHE_DIR) / f"nvenc-{name}.json"


def cached(card):
    try:
        result = json.loads(cache_path(card).read_text())
        if result["status"] not in ("passed", "failed"):
            return
        ttl = 1800 if result["status"] == "passed" else 120
        if 0 <= time.time() - result["checked"] < ttl:
            card.update(
                {k: result[k] for k in ("status", "checked", "detail")}
            )
    except (OSError, KeyError, ValueError, TypeError):
        return


def check(card):
    uid = card["id"]
    try:
        trials.run(
            [
                trials.gpu_binary(),
                "-nostdin",
                "-v",
                "error",
                "-xerror",
                "-f",
                "lavfi",
                "-i",
                "color=c=blue:size=640x360:rate=24",
                "-frames:v",
                "24",
                "-an",
                *trials.encoder(uid),
                "-b:v",
                "1M",
                "-maxrate",
                "1500k",
                "-bufsize",
                "2M",
                "-f",
                "null",
                "-",
            ],
            Env.CACHE_DIR,
            uid,
            limit=8,
        )
        status, detail = "passed", "HEVC test passed"
    except (OSError, subprocess.SubprocessError) as exc:
        status, detail = "failed", failure(exc)
        LOG.warning("NVENC %s: %s", uid, detail)
    result = dict(status=status, detail=detail, checked=int(time.time()))
    card.update(result)
    path = cache_path(card)
    try:
        with tempfile.TemporaryDirectory(dir=path.parent) as tmp:
            temp = Path(tmp) / "status"
            temp.write_text(json.dumps(result))
            temp.replace(path)
    except OSError:
        LOG.warning("Unable to cache NVENC result for %s", uid)


def inspect(selected=(), force=False):
    cards, warning = discover()
    for card in cards:
        cached(card)
    tests = [
        d
        for d in cards
        if force or (d["id"] in selected and d["status"] == "untested")
    ]
    if tests:
        with ThreadPoolExecutor(max_workers=2) as pool:
            list(pool.map(check, tests))
    cpu = dict(id="cpu", name="CPU", memory=None, load=None)
    return dict(devices=[cpu, *cards], gpu_warning=warning)


def ready(selected):
    if not any(uid != "cpu" for uid in selected):
        return ["cpu"]
    return [
        d["id"]
        for d in inspect(selected)["devices"]
        if d["id"] == "cpu" or d["status"] == "passed"
    ]
