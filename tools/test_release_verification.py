"""Verify the checks used to qualify a published digest."""

import sys
from http.client import HTTPConnection
from subprocess import CompletedProcess
from unittest.mock import call, patch

import pytest

from tools import drill_fixture as fixture
from tools import release_drill as drill


def test_resumed_transfer_reconstructs_exact_media(tmp_path, monkeypatch):
    data = bytes(range(256)) * 12
    monkeypatch.setattr(fixture, "CACHE", tmp_path)
    monkeypatch.setattr(fixture, "generate_clip", lambda: data)
    server = fixture.serve()
    client = HTTPConnection("127.0.0.1", server.server_port, timeout=5)
    try:
        client.request("GET", f"/{fixture.QUEUE[0]}.mp4")
        response = client.getresponse()
        assert response.status == 200
        assert response.read() == data
        offset = 1027
        (tmp_path / "interrupt-now").write_text(str(offset))
        client.request(
            "GET", f"/{fixture.QUEUE[1]}.mp4", headers={"Range": f"bytes={offset}-"}
        )
        response = client.getresponse()
        assert response.status == 206
        assert response.getheader("Content-Range") == "bytes 1027-3071/3072"
        assert data[:offset] + response.read() == data
        assert (tmp_path / "resumed").read_text() == str(offset)
    finally:
        client.close()
        server.shutdown()
        server.server_close()
    monkeypatch.setattr(fixture, "generate_clip", lambda: data + b"changed")
    with pytest.raises(RuntimeError, match="Fixture changed"):
        fixture.serve()


def test_stage_check_rejects_leftovers_and_corruption(tmp_path, monkeypatch):
    for name, path in {
        "CACHE": tmp_path,
        "FOLDER": tmp_path,
        "TRACK": tmp_path / "video",
        "CLIP": tmp_path / "original",
    }.items():
        monkeypatch.setattr(fixture, name, path)
    fixture.CLIP.write_bytes(b"complete")
    fixture.TRACK.write_bytes(b"partial")
    (tmp_path / "stage-test").write_text("stage")
    stage = tmp_path / "stage"
    stage.touch()
    with pytest.raises(RuntimeError, match="Abandoned stage"):
        fixture.verify_stage()
    stage.unlink()
    with pytest.raises(RuntimeError, match="Original changed"):
        fixture.verify_stage()
    fixture.TRACK.write_bytes(fixture.CLIP.read_bytes())
    fixture.verify_stage()


@pytest.mark.parametrize("key", ["CV_DRILL", "ES_URL", "REDIS_CON"])
def test_fixture_refuses_non_drill_environment(monkeypatch, key):
    monkeypatch.setenv("CV_DRILL", "cv-drill-" + "c" * 20)
    monkeypatch.setenv("ES_URL", "http://es:9200")
    monkeypatch.setenv("REDIS_CON", "redis://redis:6379")
    monkeypatch.setenv(key, "unrelated")
    with pytest.raises(RuntimeError, match="Run via release_drill"):
        fixture.main()


def test_readiness_retries_only_while_running():
    driver = drill.Drill()
    driver.containers["app"] = "app-id"
    replies = ["true", RuntimeError("starting"), "true", "ready"]
    with patch.object(drill, "docker", side_effect=replies) as docker, patch(
        "time.sleep"
    ):
        driver.wait("curl", "probe")
    probe = call("exec", "app-id", "curl", "probe")
    running = call("inspect", "-f", "{{.State.Running}}", "app-id")
    assert docker.call_args_list == [running, probe, running, probe]


def test_dead_worker_logs_keep_diagnostics_and_redact_both_passwords():
    driver = drill.Drill()
    driver.containers["app"] = "app-id"
    secrets = [driver.env[key] for key in ("TA_PASSWORD", "ELASTIC_PASSWORD")]
    log = CompletedProcess([], 0, "worker stopped " + " ".join(secrets))
    with patch.object(drill, "docker", return_value="false"), patch(
        "subprocess.run", return_value=log
    ), pytest.raises(RuntimeError) as error:
        driver.wait("curl", "probe")
    assert str(error.value).endswith("worker stopped [redacted] [redacted]")


def test_cli_rejects_revision_mismatch_before_creating_storage(monkeypatch):
    baseline, candidate = [drill.APP + char * 64 for char in "ab"]
    monkeypatch.setattr(
        sys,
        "argv",
        ["release_drill.py", baseline, candidate, "--candidate-revision", "c" * 40],
    )
    report = (
        '[{"Config":{"Labels":{"org.opencontainers.image.revision":"'
        + "a" * 40
        + '"}}}]'
    )
    with patch.object(
        drill, "docker", side_effect=["", report, "", report]
    ) as docker, pytest.raises(ValueError, match="differs"):
        drill.main()
    assert [args.args[0] for args in docker.call_args_list] == [
        "pull",
        "image",
        "pull",
        "image",
    ]


def test_docker_errors_do_not_echo_command_or_stdin():
    result = CompletedProcess([], 1, stderr="!" * 2048 + "stage failed")
    with patch("subprocess.run", return_value=result), pytest.raises(
        RuntimeError
    ) as error:
        drill.docker("run", "private-arg", data="private-input")
    assert str(error.value) == "Docker run failed: " + result.stderr[-1200:]


def test_incomplete_check_is_not_success():
    driver = drill.Drill()
    driver.containers["app"] = "app-id"
    with patch.object(drill, "docker", return_value="started"):
        with pytest.raises(RuntimeError, match="did not finish"):
            driver.fixture("restore")
        driver.fixture("interrupt_migration")


def test_prepare_app_copy_preserves_baseline_and_companion_volumes():
    driver = drill.Drill()
    for generation in ("baseline", "candidate"):
        for key in ("cache", "media", "es", "redis"):
            driver.volumes[generation, key] = f"{driver.name}-{generation}-{key}"
    with patch.object(drill, "docker", return_value="1000:1000") as docker:
        driver.prepare_app_copy("candidate-image")
    copies = [c.args for c in docker.call_args_list if c.args[0] == "run"]
    assert len(copies) == 2
    for args, key in zip(copies, ("cache", "media")):
        assert args[args.index("-v") + 1] == f"{driver.name}-candidate-{key}:/copy"
        assert args[-4:] == ("chown", "-Rh", "1000:1000", "/copy")


@pytest.mark.parametrize("owner", ["", "root", "0:0", "unexpected", "1000:1000"])
def test_prepare_app_copy_never_changes_unknown_storage(owner):
    driver = drill.Drill()
    driver.volumes["candidate", "cache"] = "existing-library"
    with patch.object(drill, "docker", return_value=owner) as docker:
        if owner in ("unexpected", "1000:1000"):
            with pytest.raises(RuntimeError):
                driver.prepare_app_copy("candidate-image")
        else:
            driver.prepare_app_copy("candidate-image")
    docker.assert_called_once()
