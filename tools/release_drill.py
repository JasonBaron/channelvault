"""Run an isolated recovery drill with two immutable GHCR images."""

import argparse
import json
import os
import re
import secrets
import subprocess
import time
from pathlib import Path

# Linux AMD64 child of the Redis 7.4.12 base used before package upgrades.
REDIS = "redis@sha256:e4ee3e03ce8f75471f40937a7c6b2b0e500390b6812fcdf5cb32c01295ded446"
ES = "docker.elastic.co/elasticsearch/elasticsearch:9.5.9"
WOLFI = Path(__file__).with_name("elasticsearch.image").read_text().strip()
FIXTURE = Path(__file__).with_name("drill_fixture.py")
REGISTRY = "ghcr.io/jasonbaron/channelvault@"
APP = REGISTRY + "sha256:"


def docker(*args, data=None, env=None, timeout=180, check=True):
    result = subprocess.run(
        ["docker", *args],
        env=env,
        input=data,
        text=True,
        capture_output=True,
        timeout=timeout,
        check=False,
    )
    if check and result.returncode:
        # Never echo commands, container environments or credentials.
        raise RuntimeError(f"Docker {args[0]} failed: {result.stderr[-1200:]}")
    return result.stdout.strip()


def verify(image, expected_revision=None):
    if not re.fullmatch(re.escape(APP) + r"[0-9a-f]{64}", image):
        raise ValueError("Specify an immutable ChannelVault GHCR digest")
    docker("pull", "--platform", "linux/amd64", image, timeout=600)
    details = json.loads(docker("image", "inspect", image))[0]
    revision = details["Config"]["Labels"]["org.opencontainers.image.revision"]
    if not re.fullmatch("[0-9a-f]{40}", revision):
        raise ValueError("Missing image revision")
    if expected_revision and expected_revision != revision:
        raise ValueError(
            "Candidate revision differs from the requested commit"
        )
    print(image, revision, flush=True)


class Drill:
    """Create private volumes and an internal-only network. No host mounts."""

    def __init__(self, scheduled=False, redis_digest=None):
        self.redis = REDIS
        if redis_digest is not None:
            if not re.fullmatch(r"sha256:[a-f0-9]{64}", redis_digest):
                raise ValueError("Expected the published Redis manifest digest")
            self.redis = REGISTRY + redis_digest
        self.scheduled = scheduled
        self.name = "cv-drill-" + secrets.token_hex(10)
        self.env = dict(
            os.environ,
            ELASTIC_PASSWORD=secrets.token_hex(24),
            TA_PASSWORD=secrets.token_hex(24),
        )
        self.volumes = {}
        self.containers = {}
        self.script = FIXTURE.read_text(encoding="utf-8")

    def run(self, role, *args):
        name = self.name + "-" + role
        self.containers[role] = docker(
            "run",
            "-d",
            "--network",
            self.name,
            "--network-alias",
            role,
            "--name",
            name,
            *args,
            env=self.env,
        )

    def remove(self, role, kill=False, check_exit=False):
        cid = self.containers[role]
        if kill:
            docker("kill", cid)
        else:
            docker("stop", "-t", "75", cid)
            if check_exit:
                status = docker("inspect", "-f", "{{.State.ExitCode}}", cid)
                if status != "0":
                    raise RuntimeError(f"Graceful stop failed (exit {status})")
        docker("rm", cid)
        del self.containers[role]

    def volume(self, generation, key):
        return self.volumes[generation, key]

    def stores(self, generation):
        candidate = generation == "candidate"
        self.run(
            "redis", "-v", self.volume(generation, "redis") + ":/data",
            self.redis if candidate else REDIS,
        )
        self.run(
            "es",
            "-v",
            self.volume(generation, "es") + ":/usr/share/elasticsearch/data",
            "-e",
            "discovery.type=single-node",
            "-e",
            "xpack.security.enabled=true",
            "-e",
            "xpack.security.http.ssl.enabled=false",
            # Reserve fixed headroom for these tiny, isolated test volumes.
            "-e",
            "cluster.routing.allocation.disk.watermark.low=4gb",
            "-e",
            "cluster.routing.allocation.disk.watermark.high=3gb",
            "-e",
            "cluster.routing.allocation.disk.watermark.flood_stage=2gb",
            "-e",
            "path.repo=/usr/share/elasticsearch/data/snapshot",
            "-e",
            "ES_JAVA_OPTS=-Xms512m -Xmx512m",
            "-e",
            "ELASTIC_PASSWORD",
            WOLFI if candidate else ES,
        )
        self.check_store_space()

    def check_store_space(self):
        """Fail before a low disk watermark blocks restore shard allocation."""
        report = docker(
            "exec",
            self.containers["es"],
            "df",
            "-Pk",
            "/usr/share/elasticsearch/data",
        )
        try:
            available_kib = int(report.splitlines()[-1].split()[-3])
        except (ValueError, IndexError) as exc:
            raise RuntimeError("Cannot read drill volume free space") from exc
        if available_kib < 4 * 1024**2:
            raise RuntimeError(
                "Drill Elasticsearch volume needs at least 4 GiB free. "
                f"Available: {available_kib / 1024**2:.2f} GiB"
            )

    def wait_for_baseline_store(self):
        """The rollback image cannot retry a recovering auth index."""
        deadline = time.monotonic() + 120
        while time.monotonic() < deadline:
            raw = docker(
                "exec",
                "-i",
                self.containers["es"],
                "curl",
                "-fsS",
                "--max-time",
                "6",
                "--config",
                "-",
                "http://localhost:9200/_cluster/health"
                "?wait_for_status=yellow&timeout=4s",
                data='user = "elastic:' + self.env["ELASTIC_PASSWORD"] + '"\n',
                check=False,
            )
            if raw:
                health = json.loads(raw)
                if health.get("timed_out") is False and health.get(
                    "status"
                ) in ("yellow", "green"):
                    return
            time.sleep(2)
        raise RuntimeError("Baseline store did not recover within 120 seconds")

    def start(self, generation, image, worker=False):
        if generation == "baseline":
            self.wait_for_baseline_store()
        self.run(
            "app",
            "--platform",
            "linux/amd64",
            "-v",
            self.volume(generation, "cache") + ":/cache",
            "-v",
            self.volume(generation, "media") + ":/youtube",
            "-e",
            "ELASTIC_PASSWORD",
            "-e",
            "TA_PASSWORD",
            "-e",
            "TA_USERNAME=drill",
            "-e",
            "TA_HOST=http://localhost:8000",
            "-e",
            "ES_URL=http://es:9200",
            "-e",
            "REDIS_CON=redis://redis:6379",
            "-e",
            "TZ=UTC",
            "-e",
            "CV_DRILL=" + self.name,
            "-e",
            "CV_DRILL_QUEUE=" + ("scheduled" if self.scheduled else "manual"),
            image,
            *(["python", "-u", "-c", self.script, "worker"] if worker else []),
        )
        if not worker:
            self.wait("curl", "-fsS", "http://localhost:8000/api/health/")
            self.execute("python", "manage.py", "migrate", "--check")

    def execute(self, *args):
        return docker("exec", self.containers["app"], *args)

    def fixture(self, action):
        data = docker(
            "exec",
            "-i",
            self.containers["app"],
            "python",
            "-",
            action,
            data=self.script,
        )
        if action != "interrupt_migration" and not data.endswith("DRILL OK"):
            raise RuntimeError("Fixture did not finish")
        print(action, "passed", flush=True)

    def wait(self, *args):
        cid = self.containers["app"]
        deadline = time.monotonic() + 240
        while time.monotonic() < deadline:
            if docker("inspect", "-f", "{{.State.Running}}", cid) != "true":
                break
            try:
                self.execute(*args)
                return
            except RuntimeError:
                time.sleep(2)
        # Keep output limited to the isolated worker and strip test secrets.
        log = subprocess.run(
            ["docker", "logs", "--tail", "24", cid],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            check=False,
        ).stdout
        for key in ("ELASTIC_PASSWORD", "TA_PASSWORD"):
            log = log.replace(self.env[key], "[redacted]")
        raise RuntimeError(f"Drill readiness failed: {log[-1200:]}")

    def dependencies(self):
        """Pause only disposable stores. Liveness must stay independent."""
        url = "http://localhost:8000/api/ready/"
        self.wait("curl", "-fsS", "--max-time", "7", url)
        for role, name in (("redis", "redis"), ("es", "catalog")):
            cid = self.containers[role]
            docker("pause", cid)
            try:
                reply = self.execute(
                    "curl", "-sS", "--max-time", "7", "-w", "%{http_code}", url
                )
                if (
                    not reply.endswith("503")
                    or json.loads(reply[:-3]).get(name) is not False
                ):
                    raise RuntimeError(f"Readiness missed paused {name}")
                self.execute(
                    "curl",
                    "-fsS",
                    "--max-time",
                    "7",
                    "http://localhost:8000/api/health/",
                )
            finally:
                docker("unpause", cid)
            self.wait("curl", "-fsS", "--max-time", "7", url)
            print(name, "outage and recovery passed", flush=True)

    def prepare_app_copy(self, image):
        owner = docker("image", "inspect", image, "--format", "{{.Config.User}}")
        if owner in ("", "0", "root", "0:0"):
            return
        if owner != "1000:1000":
            raise RuntimeError("Check the candidate image user")
        for key in ("cache", "media"):
            volume = self.volume("candidate", key)
            if volume != f"{self.name}-candidate-{key}":
                raise RuntimeError("Expected a disposable candidate volume")
            docker(
                "run", "--rm", "--network", "none",
                "-v", volume + ":/copy", REDIS, "chown", "-Rh", owner, "/copy"
            )

    def exercise(self, old, new):
        for key in ("cache", "media", "es", "redis"):
            for generation in ("baseline", "candidate"):
                name = f"{self.name}-{generation}-{key}"
                self.volumes[generation, key] = docker(
                    "volume", "create", name
                )
        self.stores("baseline")
        self.start("baseline", old)
        self.execute(
            "python", "manage.py", "protect_credentials", "--init-key"
        )
        self.fixture("seed")
        self.remove("app")
        self.remove("redis")
        self.remove("es")
        # Keep the stopped generation untouched for rollback.
        for key in ("cache", "media", "es", "redis"):
            docker(
                "run",
                "--rm",
                "--network",
                "none",
                "-v",
                self.volume("baseline", key) + ":/src:ro",
                "-v",
                self.volume("candidate", key) + ":/dst",
                REDIS,
                "cp",
                "-a",
                "/src/.",
                "/dst/",
            )
        # Older images wrote root-owned keys. Only prepare these two new,
        # isolated copies for the candidate UID. Keep rollback data intact.
        self.prepare_app_copy(new)
        self.stores("candidate")
        self.start("candidate", new)
        self.fixture("upgrade")
        self.fixture("restore")
        self.fixture("convert_credentials")
        self.fixture("abandon_stage")
        self.fixture("interrupt_migration")
        self.remove("app", kill=True)
        self.remove("redis", check_exit=True)
        self.remove("es")
        self.stores("candidate")
        self.start("candidate", new)
        self.fixture("migration_recovery")
        self.fixture("verify_credentials")
        self.fixture("verify_stage")
        self.dependencies()
        self.remove("app", check_exit=True)
        self.start("candidate", new, worker=True)
        if self.scheduled:
            self.wait("test", "-f", "/cache/before-open")
            self.fixture("open_window")
            self.wait("test", "-f", "/cache/closed")
            self.fixture("next_window")
        self.wait("test", "-f", "/cache/interrupt-now")
        offset = self.execute("cat", "/cache/interrupt-now")
        print("Killing worker at byte", int(offset), flush=True)
        self.remove("app", kill=True)
        self.start("candidate", new, worker=True)
        self.wait("test", "-f", "/cache/finished")
        if self.scheduled:
            self.fixture("start_discovery")
            self.wait("test", "-f", "/cache/discovery-ready")
            self.fixture("check_checkpoint")
            self.remove("app", kill=True)
            self.start("candidate", new, worker=True)
            self.wait("test", "-f", "/cache/discovery-finished")
        self.fixture("verify_downloads")
        self.remove("app")
        self.start("candidate", new)
        self.fixture("verify_downloads")
        self.wait(
            "curl",
            "-fsS",
            "--max-time",
            "7",
            "http://localhost:8000/api/ready/",
        )
        self.fixture("private_state")
        self.fixture("playlist_removal")
        self.remove("app", check_exit=True)
        self.start("candidate", new)
        self.fixture("verify_boundaries")
        self.remove("app", check_exit=True)
        self.remove("redis")
        self.remove("es")
        self.stores("baseline")
        self.start("baseline", old)
        self.fixture("rollback")

    def run_all(self, old, new):
        print("Disposable project", self.name, flush=True)
        network = docker("network", "create", "--internal", self.name)
        try:
            self.exercise(old, new)
        finally:
            for cid in self.containers.values():
                docker("rm", "-f", cid, check=False)
            for volume in self.volumes.values():
                docker("volume", "rm", volume, check=False)
            docker("network", "rm", network, check=False)
            if docker("volume", "ls", "-q", "--filter", "name=" + self.name):
                raise RuntimeError(
                    "Check leftover drill volumes: " + self.name
                )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--redis-digest", help="Test patched Redis on candidate volumes")
    parser.add_argument("baseline")
    parser.add_argument("candidate")
    parser.add_argument("--candidate-revision")
    parser.add_argument(
        "--scheduled",
        action="store_true",
        help="Exercise overnight windows, transfers and playlist recovery",
    )
    args = parser.parse_args()
    verify(args.baseline)
    verify(args.candidate, args.candidate_revision)
    driver = Drill(scheduled=args.scheduled, redis_digest=args.redis_digest)
    driver.run_all(args.baseline, args.candidate)
    print("Release drill passed")


if __name__ == "__main__":
    main()
