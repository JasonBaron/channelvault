"""Exercise the publish job's actual shell with an offline registry stand-in."""

import os
import subprocess
from pathlib import Path
from textwrap import dedent

import pytest

WORKFLOW = Path(__file__).resolve().parents[1] / ".github/workflows/channelvault-ghcr.yml"
REVISION = "a" * 40
DIGEST = "sha256:" + "b" * 64


def promote(tmp_path, branch, channel, head=REVISION, published=DIGEST):
    block = WORKFLOW.read_text().split("id: promote\n", 1)[1]
    script = dedent(block.split("run: |\n", 1)[1].split("\n      - name:", 1)[0])
    output = tmp_path / "summary"
    registry = """
gh() {
    test "$2" = "repos/example/project/git/ref/heads/$BRANCH" || return 1
    echo "$HEAD_SHA"
}
docker() {
    case "$3" in
        create)
            test "$4" = --prefer-index=false
            test "$5" = --tag
            test "$7" = "$IMAGE@$DIGEST"
            echo "$6" ;;
        inspect) echo "$PUBLISHED" ;;
        *) return 1 ;;
    esac
}
"""
    result = subprocess.run(
        ["bash", "-c", registry + script],
        env=dict(
            PATH=os.defpath,
            BRANCH=branch,
            GITHUB_REF="refs/heads/" + branch,
            GITHUB_SHA=REVISION,
            GITHUB_REPOSITORY="example/project",
            GITHUB_OUTPUT=str(output),
            CHANNEL=channel,
            IMAGE="registry/app",
            HEAD_SHA=head,
            PUBLISHED=published,
            DIGEST=DIGEST,
        ),
        capture_output=True, text=True, timeout=5,
    )
    return result, output


@pytest.mark.parametrize("branch,channel,tags", [
    ("main", "main", ["main", "latest"]),
    ("develop", "develop", ["develop", "nightly"]),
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
