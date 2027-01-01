"""Safety boundaries for the Docker release exercise."""

import json
from unittest.mock import call, patch

import pytest

from tools import release_drill as drill


@pytest.mark.parametrize(
    "ref",
    ["--help", "latest", drill.APP + "a" * 63, drill.APP + "b" * 64 + ":tag"],
)
def test_only_pinned_channelvault_images(ref):
    with patch.object(drill, "docker") as run, pytest.raises(ValueError):
        drill.verify(ref)
    run.assert_not_called()


def test_verify_source_revision():
    labels = {"org.opencontainers.image.revision": "b" * 40}
    response = json.dumps([{"Config": {"Labels": labels}}])
    with patch.object(drill, "docker", return_value=response):
        drill.verify(drill.APP + "c" * 64, "b" * 40)
        with pytest.raises(ValueError, match="differs"):
            drill.verify(drill.APP + "c" * 64, "a" * 40)


def test_cleanup_after_kill_failure(monkeypatch):
    driver = drill.Drill()

    def fail(*_):
        driver.containers["app"] = "app-id"
        driver.volumes["candidate", "cache"] = "test-cache"
        raise RuntimeError("worker stalled")

    monkeypatch.setattr(driver, "exercise", fail)
    with patch.object(
        drill, "docker", side_effect=["network-id", "", "", "", ""]
    ) as run:
        with pytest.raises(RuntimeError, match="worker stalled"):
            driver.run_all("old", "new")
    assert run.call_args_list == [
        call("network", "create", "--internal", driver.name),
        call("rm", "-f", "app-id", check=False),
        call("volume", "rm", "test-cache", check=False),
        call("network", "rm", "network-id", check=False),
        call("volume", "ls", "-q", "--filter", "name=" + driver.name),
    ]


@pytest.mark.parametrize("scheduled", [False, True])
def test_generation_isolation(scheduled):
    driver = drill.Drill(scheduled=scheduled, redis_digest="sha256:" + "b" * 64)
    commands = []

    def capture(*args, **kwargs):
        commands.append(args)
        if args[:2] == ("volume", "create"):
            return args[-1]
        if args[0] == "run" and "-d" in args:
            return args[args.index("--name") + 1]
        if args[:2] == ("exec", "-i") and "curl" in args:
            return '{"status":"yellow","timed_out":false}'
        if args[0] == "exec" and args[2] == "df":
            return "fixture 8388608 4194304 4194304 50% /data"
        if args[0] == "inspect":
            return "0"
        if args[0] == "exec" and args[-1].endswith("/ready/"):
            field = (
                "redis" if commands[-2][1].endswith("-redis") else "catalog"
            )
            return json.dumps({field: False}) + "503"
        if args[0] == "exec" and args[-2] == "cat":
            return "131072"
        return ""

    with (
        patch.object(drill, "docker", side_effect=capture),
        patch.object(driver, "wait") as wait,
        patch.object(driver, "fixture") as fixture,
    ):
        driver.run_all("old", "new")
    launches = [cmd for cmd in commands if cmd[0] == "run"]
    kills = [cmd for cmd in commands if cmd[0] == "kill"]
    assert len(kills) == (3 if scheduled else 2)
    markers = ["interrupt-now", "finished"]
    if scheduled:
        markers = [
            "before-open",
            "closed",
            *markers,
            "discovery-ready",
            "discovery-finished",
        ]
    assert [
        step for step in wait.call_args_list if step.args[:2] == ("test", "-f")
    ] == [call("test", "-f", "/cache/" + name) for name in markers]
    for key in ("redis", "es"):
        mount = driver.name + "-candidate-" + key + ":"
        assert (
            sum(
                any(arg.startswith(mount) for arg in cmd) and "-d" in cmd
                for cmd in launches
            )
            == 2
        )
    for role, original, hardened in (
        ("redis", drill.REDIS, drill.APP + "b" * 64),
        ("es", drill.ES, drill.WOLFI),
    ):
        stores = [cmd[-1] for cmd in launches if "--network-alias" in cmd
                  and cmd[cmd.index("--network-alias") + 1] == role]
        assert stores == [original, hardened, hardened, original]
    for command in launches:
        assert "-p" not in command and "--privileged" not in command
        assert command[command.index("--network") + 1] in ("none", driver.name)
        mounts = [
            command[i + 1] for i, arg in enumerate(command) if arg == "-v"
        ]
        assert mounts and all(m.startswith(driver.name + "-") for m in mounts)
        if "new" in command:
            mode = "scheduled" if scheduled else "manual"
            assert "CV_DRILL_QUEUE=" + mode in command
            assert all("-candidate-" in m for m in mounts)
        if "old" in command:
            assert all("-baseline-" in m for m in mounts)
        if "cp" in command:
            assert "-baseline-" in mounts[0] and mounts[0].endswith(":/src:ro")
            assert "-candidate-" in mounts[1]
    assert fixture.call_args_list == [
        call(action)
        for action in (
            "seed",
            "upgrade",
            "restore",
            "convert_credentials",
            "abandon_stage",
            "interrupt_migration",
            "migration_recovery",
            "verify_credentials",
            "verify_stage",
            *(
                (
                    "open_window",
                    "next_window",
                    "start_discovery",
                    "check_checkpoint",
                )
                if scheduled
                else ()
            ),
            "verify_downloads",
            "verify_downloads",
            "private_state",
            "playlist_removal",
            "verify_boundaries",
            "rollback",
        )
    ]


def test_releases_pause_even_when_probe_fails():
    driver = drill.Drill()
    driver.containers.update(redis="test-redis", app="test-app")
    with (
        patch.object(drill, "docker", return_value="{}200") as run,
        patch.object(driver, "wait"),
        pytest.raises(RuntimeError, match="missed"),
    ):
        driver.dependencies()
    assert run.call_args == call("unpause", "test-redis")


def test_killed_container_fails_drain():
    driver = drill.Drill()
    driver.containers.update(app="disposable")
    with (
        patch.object(drill, "docker", side_effect=["", "137"]),
        pytest.raises(RuntimeError, match="137"),
    ):
        driver.remove("app", check_exit=True)
    assert driver.containers["app"] == "disposable"


def test_baseline_waits_for_security_index():
    driver = drill.Drill()
    driver.containers["es"] = "baseline-store"
    with (
        patch.object(
            drill,
            "docker",
            side_effect=[
                "",
                '{"timed_out":true,"status":"red"}',
                '{"timed_out":false,"status":"yellow"}',
            ],
        ) as run,
        patch.object(drill.time, "sleep") as pause,
    ):
        driver.wait_for_baseline_store()
    assert pause.call_count == 2
    assert run.call_count == 3
    assert driver.env["ELASTIC_PASSWORD"] not in str(run.call_args.args)


def test_baseline_store_timeout():
    driver = drill.Drill()
    driver.containers["es"] = "baseline-store"
    with (
        patch.object(drill.time, "monotonic", side_effect=[0, 121]),
        pytest.raises(RuntimeError, match="Baseline store"),
    ):
        driver.wait_for_baseline_store()


@pytest.mark.parametrize(
    ("report", "reason"),
    [
        ("disk 8388608 4194305 4194303 51% /data", "at least 4 GiB"),
        ("", "Cannot read"),
        ("bad df output", "Cannot read"),
    ],
)
def test_insufficient_store_space(report, reason):
    driver = drill.Drill()
    driver.containers["es"] = "test-catalog"
    with (
        patch.object(drill, "docker", return_value=report) as run,
        pytest.raises(RuntimeError, match=reason),
    ):
        driver.check_store_space()
    run.assert_called_once_with(
        "exec", "test-catalog", "df", "-Pk", "/usr/share/elasticsearch/data"
    )


@pytest.mark.parametrize("digest", ["", "redis:latest", "sha256:abc", "sha256:" + "x" * 64])
def test_mutable_or_missing_candidate_is_rejected(digest):
    with pytest.raises(ValueError, match="Redis manifest digest"):
        drill.Drill(redis_digest=digest)
