"""Exercise release inputs with disposable archives and Git history."""

import io
import json
import os
import runpy
import subprocess
import sys
import tarfile
from pathlib import Path
from unittest.mock import patch

import pytest

from docker_assets import ffmpeg_download as build

ROOT = Path(__file__).resolve().parents[1]
HOOK = ROOT / ".github" / "check_pushed_version.py"


@pytest.mark.parametrize(
    "args,target", [([], "linux64"), (["linux/arm64"], "linuxarm64")]
)
def test_image_build_extracts_only_matching_tools(tmp_path, monkeypatch, args, target):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sys, "argv", ["ffmpeg_download.py", *args])
    assets = []
    for platform in ("linuxarm64", "linux64"):
        archive = tmp_path / f"{platform}.tar.xz"
        assets.append({"name": archive.name, "browser_download_url": archive.as_uri()})
        with tarfile.open(archive, "w:xz") as bundle:
            for name in ("ffmpeg", "ffprobe", "ffplay", "README"):
                member = tarfile.TarInfo(f"release/bin/{name}")
                data = f"{name}-{platform}".encode()
                member.size = len(data)
                member.mode = 0o755
                bundle.addfile(member, io.BytesIO(data))
    manifest = tmp_path / "release.json"
    manifest.write_text(json.dumps({"assets": assets}))
    monkeypatch.setattr(build, "API_URL", manifest.as_uri())
    build.main()
    assert {p.name for p in tmp_path.iterdir() if p.is_dir()} == {"ffmpeg", "ffprobe"}
    for name in ("ffmpeg", "ffprobe"):
        path = tmp_path / name / name
        assert path.read_text() == f"{name}-{target}"
        assert os.access(path, os.X_OK)


def test_no_matching_build_fails_before_download():
    with pytest.raises(ValueError, match="linuxarm64"):
        build.pick_url({"assets": [{"name": "linux64"}]}, "linux/arm64")


@pytest.fixture
def version_repo(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    for name in list(os.environ):
        if name.startswith("GIT_"):
            monkeypatch.delenv(name)

    def git(*args):
        return subprocess.check_output(["git", *args], text=True).strip()

    git("init", "-q")
    settings = tmp_path / "backend/config/settings.py"
    settings.parent.mkdir(parents=True)

    def commit(version, subject="Release"):
        settings.write_text(f'TA_VERSION = "{version}"\n' if version else "")
        git("add", "backend/config/settings.py")
        git(
            "-c",
            "user.name=Fixture",
            "-c",
            "user.email=test@example.invalid",
            "-c",
            "commit.gpgsign=false",
            "commit",
            "-qm",
            subject,
        )
        monkeypatch.setenv("PRE_COMMIT_TO_REF", git("rev-parse", "HEAD"))
        settings.write_text('TA_VERSION = "dirty"\n')

    return commit


def test_tag_matches_the_pushed_commit_even_with_local_edits(
    version_repo, monkeypatch, capsys
):
    version_repo("v1.2.3")
    monkeypatch.setenv("PRE_COMMIT_REMOTE_BRANCH", "refs/tags/v1.2.3")
    runpy.run_path(str(HOOK), run_name="__main__")
    monkeypatch.setenv("PRE_COMMIT_REMOTE_BRANCH", "refs/tags/v1.2.4")
    with pytest.raises(SystemExit):
        runpy.run_path(str(HOOK), run_name="__main__")
    assert "expected v1.2.4" in capsys.readouterr().err


def test_missing_or_stable_build_version(version_repo, monkeypatch, capsys):
    monkeypatch.setenv("PRE_COMMIT_REMOTE_BRANCH", "refs/heads/master")
    for version, message in (("", "could not find"), ("v1.2.3", "unstable")):
        version_repo(version, "Test #build")
        with pytest.raises(SystemExit):
            runpy.run_path(str(HOOK), run_name="__main__")
        assert message in capsys.readouterr().err
    version_repo("v1.2.3-unstable", "Test #build")
    runpy.run_path(str(HOOK), run_name="__main__")


def test_missing_push_context_and_ref_deletion(monkeypatch):
    monkeypatch.setenv("PRE_COMMIT_REMOTE_BRANCH", "refs/heads/develop")
    monkeypatch.delenv("PRE_COMMIT_TO_REF", raising=False)
    with patch("subprocess.run") as run:
        with pytest.raises(SystemExit):
            runpy.run_path(str(HOOK), run_name="__main__")
        monkeypatch.setenv("PRE_COMMIT_TO_REF", "0" * 40)
        runpy.run_path(str(HOOK), run_name="__main__")
        run.assert_not_called()
