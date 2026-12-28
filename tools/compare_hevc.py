"""Local ChannelVault HEVC comparison. Use a local H.264 MP4 or three trial clips."""

import argparse
import fcntl
import hashlib
import json
import os
import platform
import re
import shutil
import stat
import subprocess as sp
import sys
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path


def call(*a, **kw):
    return sp.check_output(list(map(str, a)), text=True, **kw).strip()


def check(test, msg):
    if not test:
        raise SystemExit(msg)


def probe(path):
    return json.loads(
        call("ffprobe", "-v", "error", "-show_streams", "-of", "json", path)
    )["streams"]


def parameters(mode):
    if mode.startswith("va-"):
        return [
            "-vf",
            "format=nv12,hwupload",
            "-c:v",
            "hevc_vaapi",
            "-rc_mode",
            "CQP",
            "-qp",
            mode[3:],
        ]

    if mode == "cpu":
        return [
            "-c:v",
            "libx265",
            "-preset",
            "fast",
            "-crf",
            "24",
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
        "-rc",
        "vbr",
        "-cq",
        mode,
        "-b:v",
        "0",
    ]


FF = ["ffmpeg", "-loglevel", "error", "-nostdin", "-xerror", "-n"]


@dataclass(frozen=True)
class Engine:
    inputs: Path = Path("/clips")
    scorer: tuple = ()
    gpu_uuid: str | None = None

    def encode(self, *args, timeout):
        env = os.environ.copy()
        if self.gpu_uuid:
            # GPU 0 within a process limited to the requested physical device.
            env["CUDA_VISIBLE_DEVICES"] = self.gpu_uuid
        call(*FF, *args, env=env, timeout=timeout)

    def score(self, out, src, vf):
        # Docker sees only the output directory and the three copied clips.
        if self.scorer:
            out = Path("/out") / out.resolve().relative_to(Path.cwd())
            src = Path("/clips") / src.name
        call(
            *self.scorer,
            *FF,
            "-threads",
            "2",
            "-i",
            out,
            "-threads",
            "2",
            "-i",
            src,
            "-filter_complex",
            vf,
            "-f",
            "null",
            "-",
            timeout=600,
        )


def measure(src, out, mode, engine):
    ref = probe(src)
    v = ref[0]
    check(
        v["codec_name"] == "h264"
        and v["pix_fmt"] == "yuv420p"
        and not v["disposition"]["attached_pic"],
        "Expected H.264 video",
    )
    check(
        0 < float(v["duration"]) < 60
        and all(s["codec_type"] == "audio" for s in ref[1:]),
        "Expected short trial clips",
    )
    t = time.monotonic()
    engine.encode(
        "-threads",
        "2",
        "-i",
        src,
        "-map",
        "0:v:0",
        "-map",
        "0:a?",
        "-c:a",
        "copy",
        *parameters(mode),
        "-fps_mode",
        "passthrough",
        "-tag:v",
        "hvc1",
        out,
        timeout=600,
    )
    elapsed = time.monotonic() - t
    encoded = probe(out)
    w = encoded[0]
    frames = int(v["nb_frames"])
    check(
        w["codec_name"] == "hevc"
        and len(encoded) == len(ref)
        and all(v[key] == w[key] for key in ("width", "height", "nb_frames"))
        and abs(float(v["duration"]) - float(w["duration"])) < 0.15,
        "Stream or duration check failed",
    )
    # Match by frame number after checking the count. Do not time the quality pass.
    vf = (
        "[0:v]settb=AVTB,setpts=N*40000[dist];[1:v]settb=AVTB,setpts=N*40000[ref];"
        "[dist][ref]libvmaf=n_threads=2:log_fmt=json:log_path=quality.json"
    )
    engine.score(out, src, vf)
    metrics = json.loads(Path("quality.json").read_text())
    check(len(metrics["frames"]) == frames, "Incomplete VMAF comparison")
    values = sorted(f["metrics"]["vmaf"] for f in metrics["frames"])
    return dict(
        before=src.stat().st_size,
        after=out.stat().st_size,
        duration=float(v["duration"]),
        seconds=elapsed,
        frames=frames,
        vmaf=sum(values) / frames,
        p05=values[int(frames * 0.05)],
        sha256=digest(src),
    )


def digest(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def cut():
    source = Path("/source.mp4")
    v = next(
        s
        for s in probe(source)
        if s["codec_type"] == "video" and not s["disposition"]["attached_pic"]
    )
    duration = float(v.get("duration", 0))
    check(
        duration >= 60
        and v["codec_name"] == "h264"
        and v["pix_fmt"] == "yuv420p"
        and v.get("color_transfer") not in ("smpte2084", "arib-std-b67"),
        "Use an SDR H.264 8-bit MP4 with a duration of at least 60 seconds.",
    )
    for i, fraction in enumerate((0.2, 0.5, 0.8), 1):
        call(
            *FF,
            "-ss",
            int(duration * fraction),
            "-i",
            source,
            "-t",
            "10",
            "-map",
            f"0:{v['index']}",
            "-map",
            "0:a:0?",
            "-map_chapters",
            "-1",
            "-map_metadata",
            "-1",
            "-c",
            "copy",
            "-avoid_negative_ts",
            "make_zero",
            f"{i}-original.mp4",
            timeout=180,
        )


def checkpoint(src, mode, i, engine):
    # Record completion only after decoding and scoring the entire sample.
    out = Path(f"{mode}-{i}.mp4")
    record = out.with_suffix(".json")
    if record.is_file() and out.is_file():
        try:
            row = json.loads(record.read_text())
            if (
                row["sha256"] == digest(src)
                and row["output_sha256"] == digest(out)
                and row["before"] == src.stat().st_size
                and row["after"] == out.stat().st_size
                and row["seconds"] > 0
                and row["frames"] > 0
                and "vmaf" in row
                and "p05" in row
            ):
                print(f"Reused verified {out}", flush=True)
                return row
        except (KeyError, ValueError, TypeError):
            pass
    with tempfile.TemporaryDirectory(dir=".") as folder:
        candidate = Path(folder) / out
        row = measure(src, candidate, mode, engine)
        row["output_sha256"] = digest(candidate)
        info = Path(folder) / record
        info.write_text(json.dumps(row, indent=2))
        candidate.replace(out)
        info.replace(record)
    return row


def bench(kind, engine=Engine()):
    if kind == "cut":
        return cut()
    va = kind.startswith("va")
    if va:
        FF.extend(["-vaapi_device", "/dev/dri/renderD128"])
    if kind.endswith("test"):
        engine.encode(
            "-f",
            "lavfi",
            "-i",
            "color=size=640x360:rate=5",
            "-frames:v",
            "5",
            *parameters("va-24" if va else "24"),
            "-f",
            "null",
            "-",
            timeout=45,
        )
        print("Hardware preflight passed")
        return
    results = {}
    for mode in (["cpu"] if kind == "cpu" else ["21", "24", "27"]):
        if va:
            mode = "va-" + mode
        rows = []
        for i in (1, 2, 3):
            row = checkpoint(engine.inputs / f"{i}-original.mp4", mode, i, engine)
            rows.append(row)
            print(
                f"{mode:>3} clip {i}: {row['seconds']:.2f}s, {row['frames']/row['seconds']:.1f} fps, "
                f"reduction {1-row['after']/row['before']:.1%}, VMAF {row['vmaf']:.2f}, p05 {row['p05']:.2f}",
                flush=True,
            )
        results[mode] = rows
        Path("metrics.json").write_text(json.dumps(results, indent=2))


def summarize(root, names):
    reference = None
    print("\nEncoder             Size change   Seconds    FPS   VMAF    Speed vs CPU")
    for name in names:
        results = json.loads((names[name] / "metrics.json").read_text())
        for mode, rows in results.items():
            key = [r["sha256"] for r in rows]
            if reference is None:
                reference = key
            check(key == reference, "Input clips differ, cannot compare")

            def total(k):
                return sum(r[k] for r in rows)

            seconds = total("seconds")
            if name == "cpu":
                baseline = seconds
            change = total("after") / total("before") - 1
            vmaf = sum(r["vmaf"] * r["frames"] for r in rows) / total("frames")
            label = (
                "x265 fast CRF24" if name == "cpu" else f"{name} NVENC p5 CQ{mode}"
            )
            if mode.startswith("va-"):
                label = f"{name} QP{mode[3:]}"
            print(
                f"{label:20} {change:+9.1%} {seconds:9.2f} {total('frames')/seconds:6.1f} {vmaf:6.2f} {baseline/seconds:9.2f}x"
            )
    print(
        "Negative size change means smaller. Compare quality and inspect clip 3 before deciding."
    )
    print(f"Private samples and measurements: {root}")


TRIAL_CLIPS = ("1-original.mp4", "2-original.mp4", "3-original.mp4")


def container_trial_name(value):
    """Reserve the legacy app syntax before consulting the host filesystem."""
    path = Path(value)
    if path.parent.parts != ("/", "tmp") or not path.name.startswith("cv-trial-"):
        return None
    check(re.fullmatch(r"cv-trial-[a-zA-Z0-9_]+", path.name), "Invalid trial folder")
    return path.name


def copy_trial_clip(app, folder, destination):
    """Pin the running container and pass the clip selection as data."""
    check(re.fullmatch(r"cv-trial-[a-zA-Z0-9_]+", folder), "Invalid trial folder")
    check(destination.name in TRIAL_CLIPS, "Invalid trial clip")
    container = call("docker", "inspect", "--type", "container", "-f", "{{.Id}}", "--", app)
    check(re.fullmatch("[a-f0-9]{64}", container), "Unexpected container ID")
    with destination.open("xb") as output:
        sp.run(
            [
                "docker", "exec", "-i", "--env", "CV_TRIAL_FOLDER",
                "--env", "CV_TRIAL_CLIP", "--", container,
                "python", "-IB", "-", "--export-trial",
            ],
            env=dict(os.environ, CV_TRIAL_FOLDER=folder, CV_TRIAL_CLIP=destination.name),
            input=Path(__file__).read_bytes(),
            stdout=output,
            timeout=60,
            check=True,
        )


def export_trial_clip(folder, name, output):
    """Only accept a direct child of the app's temporary directory."""
    check(re.fullmatch(r"cv-trial-[a-zA-Z0-9_]+", folder), "Invalid trial folder")
    check(name in TRIAL_CLIPS, "Invalid trial clip")
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    parent = os.open(tempfile.gettempdir(), flags)
    try:
        directory = os.open(folder, flags, dir_fd=parent)
    finally:
        os.close(parent)
    try:
        info = os.fstat(directory)
        check(
            info.st_uid == os.geteuid() and not info.st_mode & 0o022,
            "Expected a trial folder owned by the app and writable only by its owner",
        )
        flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
        with os.fdopen(os.open(name, flags, dir_fd=directory), "rb") as clip:
            info = os.fstat(clip.fileno())
            check(
                stat.S_ISREG(info.st_mode)
                and info.st_uid == os.geteuid()
                and not info.st_mode & 0o022
                and info.st_nlink == 1
                and 0 < info.st_size < 128 * 1024**2,
                "Expected a small, regular trial clip owned by the app",
            )
            remaining = info.st_size
            while remaining:
                block = clip.read(min(remaining, 1024**2))
                check(block, "Trial clip changed while copying")
                output.write(block)
                remaining -= len(block)
    finally:
        os.close(directory)


def host():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "clips",
        help="Local MP4, host clip folder or /tmp/cv-trial-* folder in the application",
    )
    parser.add_argument("--app", default="tubearchivist")
    parser.add_argument(
        "--gpu",
        nargs="+",
        type=int,
        help="NVIDIA indices, e.g. --gpu 0 1. Device selection is explicit.",
    )
    parser.add_argument(
        "--vaapi", nargs="+", help="Linux render device(s), e.g. /dev/dri/renderD128"
    )
    parser.add_argument(
        "--cache",
        type=Path,
        default=Path.home() / ".cache" / "channelvault-compare",
        help="Private, persistent result directory. Use an empty location for fresh timings.",
    )
    parser.add_argument(
        "--image",
        help="Trusted local ChannelVault image. Default uses the running app image.",
    )
    parser.add_argument(
        "--host-encoder",
        action="store_true",
        help="Use host FFmpeg for CPU and NVIDIA encoding. The image still cuts and scores clips.",
    )
    parser.add_argument("--save-only", action="store_true")
    a = parser.parse_args()
    if a.host_encoder and a.vaapi:
        parser.error("Use VAAPI in the container without --host-encoder")
    os.umask(0o077)
    target = a.image or call(
        "docker", "inspect", "--type", "container", "-f", "{{.Image}}", "--", a.app
    )
    image = call("docker", "image", "inspect", "--format", "{{.Id}}", "--", target)
    check(re.fullmatch("sha256:[0-9a-f]{64}", image), "Could not resolve local image")
    base = a.cache.expanduser().resolve()
    base.mkdir(mode=0o700, parents=True, exist_ok=True)
    check(
        base.stat().st_uid == os.getuid() and not base.stat().st_mode & 0o077,
        "Use a private cache directory owned by you (mode 700)",
    )
    lock = (base / "lock").open("a")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        sys.exit("Another comparison is using this cache.")
    check(shutil.disk_usage(base).free > 1024**3, "Free 1 GiB before testing")
    cpu = platform.processor()
    if Path("/proc/cpuinfo").is_file():
        cpu = next(
            (
                l
                for l in Path("/proc/cpuinfo").read_text().splitlines()
                if l.startswith("model name")
            ),
            cpu,
        )
    version = [image, digest(Path(__file__)), cpu, platform.platform()]

    if a.host_encoder:
        for tool in ("ffmpeg", "ffprobe"):
            binary = shutil.which(tool)
            check(binary, f"Missing {tool} on host")
            version.extend([digest(Path(binary)), call(binary, "-version")])
        print("Encoding on host:", call("ffmpeg", "-version").splitlines()[0])

    def key(values):
        return hashlib.sha256(json.dumps(values).encode()).hexdigest()[:24]

    print("Image:", image, flush=True)

    def run(out, kind, device=None, source=None):
        out.mkdir(exist_ok=True)
        cmd = [
            "docker",
            "run",
            "--rm",
            "-i",
            "--pull",
            "never",
            "--network",
            "none",
            "--read-only",
            "--cap-drop",
            "ALL",
            "--security-opt",
            "no-new-privileges",
            "--cpus",
            "2",
            "--memory",
            "2g",
            "--user",
            f"{os.getuid()}:{os.getgid()}",
            "--tmpfs",
            "/tmp:size=96m",
            "--mount",
            f"type=bind,src={out},dst=/out",
            "-w",
            "/out",
        ]
        if source:
            cmd += ["--mount", f"type=bind,src={source},dst=/source.mp4,readonly"]
        else:
            cmd += ["--mount", f"type=bind,src={inputs},dst=/clips,readonly"]
        if a.host_encoder and not source:
            # Keep the host encoder independent from the image's NVENC API.
            scorer = tuple(cmd + ["--entrypoint", "/usr/bin/env", image])
            previous = Path.cwd()
            try:
                os.chdir(out)
                bench(kind, Engine(inputs, scorer, device))
            finally:
                os.chdir(previous)
            return
        if device and device.startswith("/dev/dri/"):
            cmd += [
                "--device",
                f"{device}:/dev/dri/renderD128",
                "--group-add",
                str(os.stat(device).st_gid),
            ]
        elif device:
            cmd += [
                "--gpus",
                f"device={device}",
                "-e",
                "NVIDIA_DRIVER_CAPABILITIES=compute,video,utility",
            ]
        cmd += [
            "--entrypoint",
            "/opt/venv/bin/python",
            image,
            "-IB",
            "-",
            "--inside",
            kind,
        ]
        print("Testing", kind, flush=True)
        sp.run(cmd, input=Path(__file__).read_bytes(), check=True)

    trial = container_trial_name(a.clips)
    source = None if trial else Path(a.clips).expanduser()
    if source is not None:
        check(source.is_file() or source.is_dir(), "Expected a local MP4 or clip folder")
    with tempfile.TemporaryDirectory(dir=base) as temp:
        staging = Path(temp) / "inputs"
        staging.mkdir()
        local = source is not None and source.is_file()
        if local:
            run(staging, "cut", source=source.resolve())
        hashes = []
        for i in (1, 2, 3):
            dst = staging / f"{i}-original.mp4"
            if trial:
                copy_trial_clip(a.app, trial, dst)
            elif not local:
                src = source / dst.name
                check(
                    src.is_file() and src.stat().st_size < 128 * 1024**2,
                    "Expected small trial clips",
                )
                shutil.copyfile(src, dst)
            check(
                not dst.is_symlink()
                and dst.is_file()
                and 0 < dst.stat().st_size < 128 * 1024**2,
                "Unexpected input file",
            )
            hashes.append(digest(dst))
        root = base / key(hashes)
        root.mkdir(exist_ok=True)
        inputs = root / "clips"
        if not inputs.exists():
            staging.rename(inputs)
        check(
            hashes == [digest(inputs / f"{i}-original.mp4") for i in (1, 2, 3)],
            "Cache mismatch. Use a fresh cache directory.",
        )
    print("Reusable clips:", inputs, flush=True)
    if a.save_only:
        return
    devices = []
    if a.gpu:
        cards = {}
        for line in call(
            "nvidia-smi",
            "--query-gpu=index,uuid,name,driver_version",
            "--format=csv,noheader",
        ).splitlines():
            index, uuid, model, driver = line.split(", ", 3)
            cards[int(index)] = (uuid, driver)
            print(f"GPU {index}: {model}", flush=True)
        for i in dict.fromkeys(a.gpu):
            check(i in cards, "GPU index not found")
            uuid, driver = cards[i]
            devices.append((f"gpu{i}", "nvenc", uuid, driver))
    for device in dict.fromkeys(a.vaapi or []):
        check(
            re.fullmatch("/dev/dri/render[D][0-9]+", device)
            and Path(device).is_char_device(),
            "Invalid render node",
        )
        node = Path(device).name
        dev = Path("/sys/class/drm") / node / "device"
        check(dev.is_dir(), "No device identity available for this render node")
        identity = [str(dev.resolve())] + [
            (dev / f).read_text().strip() for f in ("vendor", "device")
        ]
        devices.append((node, "vaapi", device, identity))
    ready = []
    for name, kind, device, driver in devices:
        try:
            with tempfile.TemporaryDirectory(dir=base) as temp:
                run(Path(temp), "va-test" if kind == "vaapi" else "test", device)
            ready.append((name, kind, device, driver))
        except sp.CalledProcessError:
            print(
                f"{name} failed preflight. Check device access, driver and FFmpeg NVENC or VAAPI support.",
                flush=True,
            )
    check(
        not devices or ready, "No requested device passed. The clips were preserved."
    )
    names = {}
    for name, kind, device, driver in [("cpu", "cpu", None, None)] + ready:
        path = root / (kind + "-" + key(version + [kind, device, driver]))
        run(path, kind, device)
        names[name] = path
    summarize(root, names)
    check(
        len(ready) == len(devices),
        "Partial comparison. One or more requested devices failed preflight.",
    )


if __name__ == "__main__":
    if sys.argv[1:2] == ["--inside"]:
        bench(sys.argv[2])
    elif sys.argv[1:2] == ["--export-trial"]:
        export_trial_clip(
            os.environ["CV_TRIAL_FOLDER"], os.environ["CV_TRIAL_CLIP"], sys.stdout.buffer
        )
    else:
        try:
            host()
        except (sp.CalledProcessError, sp.TimeoutExpired, FileNotFoundError) as e:
            sys.exit(
                f"Comparison stopped: {e}. Check the input path, Docker and selected devices."
            )
