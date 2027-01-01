"""Exercise the publish job's actual shell with an offline registry stand-in."""

import hashlib
import os
import subprocess
from pathlib import Path
from textwrap import dedent

import pytest

WORKFLOW = Path(__file__).resolve().parents[1] / ".github/workflows/channelvault-ghcr.yml"
REVISION = "a" * 40
MANIFEST = '{"config":{"digest":"sha256:fixture"}}'
DIGEST = "sha256:" + hashlib.sha256(MANIFEST.encode()).hexdigest()


REDIS_MANIFEST = '{"config":{"digest":"sha256:redis"}}'
REDIS_DIGEST = "sha256:" + hashlib.sha256(REDIS_MANIFEST.encode()).hexdigest()


def promote(tmp_path, branch, channel, head=REVISION, published=MANIFEST, mode="ok",
            redis_digest=REDIS_DIGEST):
    block = WORKFLOW.read_text().split("id: promote\n", 1)[1]
    script = dedent(block.split("run: |\n", 1)[1].split("\n      - name:", 1)[0])
    output = tmp_path / "summary"
    registry = """
attempt=0
sleep() { attempt=$((attempt+1)); }
gh() {
    if [[ "$MODE" == moved* && $attempt -ge 2 ]]; then echo newer; return; fi
    test "$2" = "repos/example/project/git/ref/heads/$BRANCH" || return 1
    echo "$HEAD_SHA"
}
docker() {
    case "$3" in
        create)
            test "$4" = --prefer-index=false
            test "$5" = --tag
            expected=$DIGEST
            if [[ "$6" == "$IMAGE:redis-"* ]]; then expected=$REDIS_DIGEST; fi
            test "$7" = "$IMAGE@$expected" || return 1
            echo "$6"
            case "$MODE:$attempt" in
                fail:*|retry:1|moved:1) return 1 ;;
            esac ;;
        inspect)
            test "$5" = --raw || return 1
            if [[ "$4" == "$IMAGE:redis-"* && $MODE != wrong_redis ]]; then
                printf '%s' "$REDIS_MANIFEST"
                return
            fi
            case "$MODE:$attempt" in
                unavailable:*|retry:2|moved_read:1)
                    printf '%s' "$PUBLISHED"
                    return 1 ;;
                retry:3) printf 'stale' ;;
                *) printf '%s' "$PUBLISHED" ;;
            esac ;;
        *) return 1 ;;
    esac
}
"""
    result = subprocess.run(
        ["bash", "-c", registry + script],
        env=dict(
            PATH=os.environ["PATH"],
            BRANCH=branch,
            MODE=mode,
            GITHUB_REF="refs/heads/" + branch,
            GITHUB_SHA=REVISION,
            GITHUB_REPOSITORY="example/project",
            GITHUB_OUTPUT=str(output),
            CHANNEL=channel,
            IMAGE="registry/app",
            HEAD_SHA=head,
            PUBLISHED=published,
            DIGEST=DIGEST, REDIS_DIGEST=redis_digest, REDIS_MANIFEST=REDIS_MANIFEST,
        ),
        capture_output=True, text=True, timeout=5,
    )
    return result, output


@pytest.mark.parametrize("branch,channel,tags", [
    ("main", "main", ["main", "redis-latest", "latest"]),
    ("develop", "develop", ["develop", "redis-nightly", "nightly"]),
    ("codex/sidebar-layouts", "sidebar", ["sidebar"]),
])
def test_only_matching_branch_gets_rolling_tag(tmp_path, branch, channel, tags):
    result, output = promote(tmp_path, branch, channel)
    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines() == ["registry/app:" + tag for tag in tags]
    assert output.read_text().strip() == "tags=" + " ".join(tags)


@pytest.mark.parametrize("branch,channel,head", [
    ("develop", "main", REVISION),
    ("main", "nightly", REVISION),
    ("feature", "latest", REVISION),
    ("main", "main", "c" * 40),
])
def test_wrong_or_outdated_ref_cannot_publish(tmp_path, branch, channel, head):
    result, output = promote(tmp_path, branch, channel, head)
    assert result.returncode != 0
    assert "registry/app:" not in result.stdout
    assert not output.exists()


def test_tag_verification_must_pass_before_alias(tmp_path):
    result, output = promote(tmp_path, "develop", "develop", published="wrong")
    assert result.returncode != 0
    assert result.stdout.splitlines() == ["registry/app:develop"]
    assert not output.exists()


@pytest.mark.parametrize("mode,pushes", [
    ("fail", 6), ("unavailable", 1), ("moved", 1), ("moved_read", 1),
])
def test_failed_or_superseded_promotion_stops_before_alias(tmp_path, mode, pushes):
    result, output = promote(tmp_path, "develop", "develop", mode=mode)
    assert result.returncode != 0
    assert result.stdout.splitlines() == ["registry/app:develop"] * pushes
    assert not output.exists()


def test_transient_push_failed_read_and_stale_manifest(tmp_path):
    result, output = promote(tmp_path, "develop", "develop", mode="retry")
    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines() == [
        "registry/app:develop", "registry/app:develop",
        "registry/app:redis-nightly", "registry/app:nightly"
    ]
    assert output.read_text().strip() == "tags=develop redis-nightly nightly"


@pytest.mark.parametrize("mode,success", [
    ("transient", True), ("missing", False), ("mismatch", False), ("wrong_config", False),
    ("wrong_redis_config", False),
])
def test_versioned_manifest_must_match_scan_and_digest(tmp_path, mode, success):
    block = WORKFLOW.read_text().split("id: publish\n", 1)[1]
    script = dedent(block.split("run: |\n", 1)[1].split("\n  clean-install:", 1)[0])
    output = tmp_path / "digest"
    registry = """
attempt=0
sleep() { attempt=$((attempt+1)); }
docker() {
    case "$1" in
        tag|push) return 0 ;;
    esac
    test "$3" = inspect && test "$5" = --raw || return 1
    if [[ "$MODE" == missing || "$MODE:$attempt" == transient:1 ]]; then return 1; fi
    if [[ "$4" == "$IMAGE:redis-candidate" || "$4" == "$IMAGE@$REDIS_ID" ]]; then
        printf '%s' "$REDIS_MANIFEST"
    elif [[ "$4" == "$IMAGE:candidate" ]]; then
        printf '%s' "$MANIFEST"
    elif [[ "$4" == "$IMAGE@$SCAN_ID" ]]; then
        if [[ "$MODE" == mismatch || "$MODE:$attempt" == transient:2 ]]; then
            printf 'wrong bytes'
        else
            printf '%s' "$MANIFEST"
        fi
    else
        return 1
    fi
}
"""
    result = subprocess.run(
        ["bash", "-c", registry + script],
        env=dict(
            PATH=os.environ["PATH"], MODE=mode, MANIFEST=MANIFEST,
            GITHUB_REF="refs/heads/develop",
            IMAGE="registry/app", BUILD_ID="candidate", SCAN_ID=DIGEST,
            REDIS_ID=REDIS_DIGEST, REDIS_MANIFEST=REDIS_MANIFEST,
            REDIS_CONFIG="wrong" if mode == "wrong_redis_config" else "sha256:redis",
            CONFIG_ID="wrong" if mode == "wrong_config" else "sha256:fixture",
            GITHUB_OUTPUT=str(output),
        ),
        capture_output=True, text=True, timeout=10,
    )
    if success:
        assert result.returncode == 0, result.stderr
        assert output.read_text().splitlines() == ["digest=" + DIGEST, "redis_digest=" + REDIS_DIGEST]
    elif mode == "wrong_redis_config":
        # An already verified app cannot stand in for the patched Redis image.
        assert result.returncode != 0
        assert output.read_text().splitlines() == ["digest=" + DIGEST]
    else:
        assert result.returncode != 0
        assert not output.exists()


@pytest.mark.parametrize("wrong", ["", "nightly", DIGEST])
def test_missing_mutable_or_swapped_redis_blocks_tags(tmp_path, wrong):
    result, output = promote(tmp_path, "develop", "develop", redis_digest=wrong)
    assert result.returncode != 0
    assert "registry/app:" not in result.stdout
    assert not output.exists()


def test_wrong_redis_alias_stops_before_nightly(tmp_path):
    result, output = promote(tmp_path, "develop", "develop", mode="wrong_redis")
    assert result.returncode != 0
    assert result.stdout.splitlines() == ["registry/app:develop", "registry/app:redis-nightly"]
    assert not output.exists()
