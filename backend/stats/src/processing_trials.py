"""Bounded, disposable HEVC trials. No writes to the media tree."""

import json
import math
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

from channel.src.policies import archived, read_book, require
from common.src.env_settings import EnvironmentSettings as Env
from common.src.es_connect import ElasticWrap
from video.audio import media_path

READ = ["-protocol_whitelist", "file", "-f", "mov"]
FF = [
    "ffmpeg",
    "-nostdin",
    "-n",
    "-v",
    "error",
    "-xerror",
    "-filter_threads",
    "1",
    "-threads",
    "2",
]
MIB = 1024**2


def devices():
    found = [dict(id="cpu", name="CPU", load=None, memory=None)]
    try:
        lines = subprocess.check_output(
            [
                "nvidia-smi",
                "--query-gpu=uuid,name,utilization.gpu,"
                "memory.free,memory.total",
                "--format=csv,noheader,nounits",
            ],
            timeout=3,
            stderr=subprocess.DEVNULL,
            text=True,
        )
    except (OSError, subprocess.SubprocessError):
        return found
    for row in lines.splitlines():
        fields = [x.strip() for x in row.split(",")]
        if len(fields) != 5 or not re.fullmatch(
            "GPU-[0-9a-fA-F-]+", fields[0]
        ):
            continue
        uid, name, load, free, total = fields
        found.append(
            dict(
                id=uid,
                name=name,
                load=int(load) if load.isdigit() else None,
                memory=f"{free} / {total} MiB free",
            )
        )
    return found


def run(args, folder, device="cpu", limit=90):
    env = os.environ.copy()
    if device != "cpu":
        env["CUDA_VISIBLE_DEVICES"] = device
    return subprocess.run(
        [str(x) for x in args],
        check=True,
        capture_output=True,
        timeout=limit,
        cwd=folder,
        env=env,
        text=True,
    ).stdout


def probe(path):
    args = [
        "ffprobe",
        "-v",
        "error",
        *READ,
        "-show_entries",
        "stream=codec_type,codec_name,width,height,pix_fmt,"
        "color_transfer,duration,nb_frames:format=duration",
        "-of",
        "json",
        path,
    ]
    return json.loads(run(args, path.parent, limit=15))


def source(video):
    require(
        isinstance(video, str) and re.fullmatch(r"[A-Za-z0-9_-]{11}", video),
        "Invalid video ID.",
    )
    path = media_path(video)
    require(
        path and path.stat().st_nlink == 1, "Missing or linked media file."
    )
    book = read_book()
    cid = path.parent.name
    require(
        not archived(book, cid)
        and book["links"].get(cid, {}).get("profile") != "archive",
        "Channel is protected.",
    )
    return path


def describe(video, path=None):
    path = path or source(video)
    doc, code = ElasticWrap(f"ta_video/_doc/{video}").get()
    require(code == 200, "Video unavailable.")
    info = path.stat()
    return dict(
        video=video,
        title=doc["_source"]["title"][:160],
        fingerprint=[path.parent.name, info.st_size, info.st_mtime_ns],
    )


def eligible(meta):
    tracks = meta["streams"]
    video = [x for x in tracks if x["codec_type"] == "video"]
    audio = [x for x in tracks if x["codec_type"] == "audio"]
    require(
        len(video) == 1
        and len(audio) == 1
        and audio[0]["codec_name"] == "aac",
        "Requires one video and one AAC track.",
    )
    v = video[0]
    require(
        v["codec_name"] == "h264"
        and v["pix_fmt"] == "yuv420p"
        and v.get("color_transfer") in (None, "bt709", "smpte170m", "bt470bg")
        and v["width"] <= 1920
        and v["height"] <= 1080,
        "Trial requires SDR H.264 up to 1080p.",
    )
    duration = float(meta["format"]["duration"])
    require(
        math.isfinite(duration) and duration >= 60,
        "Requires a minute of video.",
    )
    return duration


def encoder(device):
    if device == "cpu":
        return [
            "-c:v",
            "libx265",
            "-preset",
            "fast",
            "-x265-params",
            "pools=2:frame-threads=1:log-level=error",
        ]
    return [
        "-c:v",
        "hevc_nvenc",
        "-gpu",
        "0",
        "-preset",
        "p5",
        "-tune",
        "hq",
        "-multipass",
        "fullres",
        "-rc",
        "vbr",
    ]


def cut(path, folder, offset):
    clip = folder / "sample.mp4"
    run(
        [
            *FF,
            "-ss",
            offset,
            *READ,
            "-i",
            path,
            "-t",
            10,
            "-map",
            "0:v:0",
            "-map",
            "0:a:0",
            "-map_metadata",
            "-1",
            "-map_chapters",
            "-1",
            "-c",
            "copy",
            "-avoid_negative_ts",
            "make_zero",
            "-fs",
            128 * MIB,
            clip,
        ],
        folder,
    )
    require(clip.stat().st_size < 127 * MIB, "Clip exceeds the sample limit.")
    return clip


def encode(clip, target, device):
    original = probe(clip)["streams"][0]
    duration = float(original["duration"])
    require(8 < duration < 30, "Unsuitable keyframe spacing.")
    packets = run(
        [
            "ffprobe",
            "-v",
            "error",
            *READ,
            "-select_streams",
            "v:0",
            "-show_entries",
            "packet=size",
            "-of",
            "csv=p=0",
            clip,
        ],
        clip.parent,
    )
    budget = (
        sum(int(x) for x in packets.splitlines() if x.isdigit())
        - clip.stat().st_size * target / 100
    )
    rate = round(8 * budget / duration)
    require(rate > 50000, "Insufficient bitrate after preserving audio.")
    output = clip.parent / "output.mp4"
    run(
        [
            *FF,
            *READ,
            "-i",
            clip,
            "-map",
            "0:v:0",
            "-map",
            "0:a:0",
            "-c:a",
            "copy",
            *encoder(device),
            "-b:v",
            rate,
            "-maxrate",
            round(rate * 1.5),
            "-bufsize",
            rate * 2,
            "-fps_mode",
            "passthrough",
            "-tag:v",
            "hvc1",
            "-fs",
            150 * MIB,
            output,
        ],
        clip.parent,
        device,
        240,
    )
    video, audio = probe(output)["streams"]
    require(
        video["codec_name"] == "hevc"
        and audio["codec_name"] == "aac"
        and all(
            video[k] == original[k] for k in ("width", "height", "nb_frames")
        )
        and abs(duration - float(video["duration"])) < 0.15,
        "Output validation failed.",
    )
    return output


def score(clip, output):
    graph = (
        "[0:v]settb=AVTB,setpts=PTS-STARTPTS[d];"
        "[1:v]settb=AVTB,setpts=PTS-STARTPTS[r];"
        "[d][r]libvmaf=n_threads=2:n_subsample=5:"
        "log_fmt=json:log_path=score.json"
    )
    run(
        [
            *FF,
            *READ,
            "-i",
            output,
            "-threads",
            2,
            *READ,
            "-i",
            clip,
            "-lavfi",
            graph,
            "-an",
            "-f",
            "null",
            "-",
        ],
        clip.parent,
        limit=180,
    )
    quality = json.loads((clip.parent / "score.json").read_text())[
        "pooled_metrics"
    ]["vmaf"]["mean"]
    saved = 100 * (1 - output.stat().st_size / clip.stat().st_size)
    require(math.isfinite(quality), "Invalid VMAF score.")
    return dict(
        saved=round(saved, 2),
        quality=round(quality, 2),
        passed=saved >= 15 and quality >= 93,
    )


def trial(job, report):
    require(
        describe(job["video"])["fingerprint"] == job["fingerprint"],
        "Source changed. Queue a fresh trial.",
    )
    path = source(job["video"])
    duration = eligible(probe(path))
    device = job["device"]
    target = job["target"]
    results = []
    for pos in (0.2, 0.5, 0.8):
        require(
            shutil.disk_usage(Env.CACHE_DIR).free > 2 * 1024 * MIB,
            "Less than 2 GiB of cache space free.",
        )
        with tempfile.TemporaryDirectory(
            dir=Env.CACHE_DIR, prefix="cv-cut-"
        ) as folder:
            clip = cut(path, Path(folder), int(duration * pos))
            output = encode(clip, target, device)
            results.append(score(clip, output))
            report(results)
    require(
        describe(job["video"])["fingerprint"] == job["fingerprint"],
        "Source changed during trial.",
    )
    return (
        "Review full-file test"
        if all(r["passed"] for r in results)
        else "Keep original"
    )
