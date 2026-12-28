"""Failure paths for library maintenance. No live server required."""

# flake8: noqa: E402
import os
import shutil
import subprocess
from pathlib import Path
from unittest.mock import patch

import django
import pytest
from mutagen.mp4 import MP4
from PIL import Image

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()

from appsettings.src.cutover import CatalogReplacement
from appsettings.src.filesystem import Scanner
from appsettings.src.index_setup import ElasticIndex
from appsettings.src.snapshot import ElasticSnapshot
from common.src.env_settings import EnvironmentSettings
from common.src.es_connect import ElasticWrap
from download.src.thumbnails import ThumbManager
from video.src.index import YoutubeVideo
from video.src.mp4_edit import edit_mp4


@pytest.mark.parametrize("missing", [1, 50])
def test_empty_mount_preserves_catalog(tmp_path, missing):
    scan = Scanner()
    scan.VIDEOS = tmp_path
    scan.config = {"downloads": {}}
    known = {(str(i), f"channel/{i}.mp4") for i in range(missing)}
    with patch.object(scan, "_get_indexed", return_value=known), patch(
        "appsettings.src.filesystem.YoutubeVideo"
    ) as video:
        scan.scan()
        assert scan.summary() == {"new": 0, "missing": missing}
        scan.apply()
        video.assert_not_called()


def test_partial_mount_moved_files_links_and_duplicates(tmp_path):
    for folder in ("one", "two"):
        channel = tmp_path / folder
        channel.mkdir()
        (channel / "duplicate.mp4").touch()
    new = channel / "new.mp4"
    new.touch()
    (channel / "moved.mp4").touch()
    (channel / "link.mp4").symlink_to(new)
    scan = Scanner()
    scan.VIDEOS = tmp_path
    scan.config = {"downloads": {}}
    with patch.object(
        scan,
        "_get_indexed",
        return_value={("moved", "one/moved.mp4"), ("lost", "one/lost.mp4")},
    ):
        scan.scan()
    assert scan.to_index == {("new", "two/new.mp4")}
    assert len(scan.missing) == 2
    new.unlink()
    with patch("appsettings.src.filesystem.index_new_video") as index:
        scan.apply()
        index.assert_not_called()


@pytest.fixture
def media(tmp_path):
    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        pytest.skip("ffmpeg and ffprobe required")
    channel = tmp_path / "channel"
    channel.mkdir()
    path = channel / "test.mp4"
    subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            "color=s=64x64:d=1",
            "-c:v",
            "mpeg4",
            str(path),
        ],
        check=True,
    )
    return path


def test_real_embed_with_artwork(media, monkeypatch, tmp_path):
    cover = tmp_path / "cover.jpg"
    Image.new("RGB", (64, 64)).save(cover)
    monkeypatch.setattr(EnvironmentSettings, "MEDIA_DIR", tmp_path)
    video = object.__new__(YoutubeVideo)
    video.youtube_id = "test"
    video.config = {"downloads": {"add_metadata": True}}
    video.json_data = {
        "title": "new title",
        "media_url": "channel/test.mp4",
        "channel": {"channel_id": "channel", "channel_name": "Channel"},
    }
    original = media.stat()
    with patch.object(
        ThumbManager, "vid_thumb_path", return_value=cover
    ), patch.object(ThumbManager, "channel_art_path", return_value=cover):
        video.embed_metadata()
    assert media.stat().st_ino != original.st_ino
    assert media.stat().st_mode == original.st_mode
    tags = MP4(media).tags
    assert tags["\xa9nam"] == ["new title"]
    assert tags["covr"][0] == cover.read_bytes()
    assert tags["----:com.tubearchivist:channel_icon"][0] == cover.read_bytes()


@pytest.mark.parametrize("failure", [OSError, SystemExit])
def test_interrupted_write_keeps_original(media, failure):
    original = media.read_bytes()

    def corrupt(video):
        Path(video.filename).write_bytes(b"partial")
        raise failure()

    with patch.object(MP4, "save", corrupt), pytest.raises(failure):
        with edit_mp4(media):
            pass
    assert media.read_bytes() == original
    assert list(media.parent.iterdir()) == [media]


def test_changed_original_not_replaced(media):
    with pytest.raises(ValueError, match="changed"):
        with edit_mp4(media) as staged:
            staged["desc"] = ["text"]
            media.write_bytes(b"replacement")
    assert media.read_bytes() == b"replacement"


@pytest.mark.parametrize("state", ["PARTIAL", "FAILED", "INCOMPATIBLE"])
def test_failed_snapshot_stops_migration_and_restore(state):
    snapshot = ElasticSnapshot()
    rows = {"snapshots": [{"state": state, "snapshot": "test"}]}
    with patch.object(
        ElasticWrap, "get", return_value=(rows, 200)
    ), patch.object(ElasticWrap, "post") as post:
        with pytest.raises(ValueError):
            snapshot._wait_for_snapshot("test")
        with pytest.raises(ValueError):
            snapshot.restore_all("test")
        post.assert_not_called()


def test_snapshot_deadline():
    with patch("appsettings.src.snapshot.monotonic", side_effect=[0, 1801]):
        with pytest.raises(TimeoutError):
            ElasticSnapshot()._wait_for_snapshot("test")


@pytest.mark.parametrize(
    "invalid",
    [
        {"failures": [{"reason": "partial"}]},
        {"timed_out": True},
        {"version_conflicts": 1},
        {"created": 0},
        {"total": 0},
    ],
)
def test_http_success_can_still_be_incomplete(invalid):
    index = object.__new__(ElasticIndex)
    index.index_name = "video"
    result = {"total": 1, "created": 1, "failures": [], "version_conflicts": 0}
    result.update(invalid)
    with patch.object(ElasticWrap, "post", return_value=(result, 200)):
        with pytest.raises(ValueError):
            index.reindex(3, set(), 1)


def test_mismatched_counts_never_publish():
    change = CatalogReplacement(["ta_video"])
    with patch("appsettings.src.cutover.count", return_value=1), patch.object(
        ElasticWrap, "post"
    ) as post:
        with pytest.raises(ValueError, match="count mismatch"):
            change.publish({"ta_video": 2})
        post.assert_not_called()


def test_abrupt_exit_leaves_original_intact(media):
    """A dead worker cannot run the ordinary finally cleanup."""
    import sys

    original = media.read_bytes()
    code = """
import os
import sys
from pathlib import Path
from video.src.mp4_edit import edit_mp4
with edit_mp4(Path(sys.argv[1])) as staged:
    Path(staged.filename).write_bytes(b"partial")
    os._exit(27)
"""
    result = subprocess.run(
        [sys.executable, "-c", code, str(media)],
        cwd=Path(__file__).resolve().parents[3],
        timeout=30,
        check=False,
    )
    assert result.returncode == 27
    assert media.read_bytes() == original
    assert list(media.parent.glob("*.mp4")) == [media]
    assert len(list(media.parent.glob(".cv-embed-*.part"))) == 1


def test_track_change_cannot_replace_original(media):
    original = media.read_bytes()
    with patch("video.src.mp4_edit._streams", side_effect=[["video"], []]):
        with pytest.raises(ValueError, match="verification"):
            with edit_mp4(media) as staged:
                staged["desc"] = ["example"]
    assert media.read_bytes() == original


def test_snapshot_wait_success_after_in_progress():
    def state(value):
        return {"snapshots": [{"snapshot": "test", "state": value}]}, 200

    with patch.object(
        ElasticWrap,
        "get",
        side_effect=[({}, 404), state("IN_PROGRESS"), state("SUCCESS")],
    ), patch("appsettings.src.snapshot.sleep") as sleep:
        ElasticSnapshot()._wait_for_snapshot("test")
        assert sleep.call_count == 2


@pytest.mark.parametrize(
    "indexes", [[], ["ta_video"], ["ta_video", "ta_video_v1"]]
)
def test_incomplete_snapshot_fails_before_restore(indexes):
    result = {
        "snapshots": [
            {"snapshot": "test", "state": "SUCCESS", "indices": indexes}
        ]
    }
    with patch.object(
        ElasticWrap, "get", return_value=(result, 200)
    ), patch.object(ElasticWrap, "post") as post:
        with pytest.raises(ValueError):
            ElasticSnapshot().restore_all("test")
        post.assert_not_called()


def test_new_video_import_survives_partial_mount(tmp_path):
    channel = tmp_path / "channel"
    channel.mkdir()
    (channel / "new.mp4").touch()
    scan = Scanner(prefer_local=True)
    scan.VIDEOS = tmp_path
    scan.config = {"downloads": {}}
    with patch("appsettings.src.filesystem.IndexPaginate") as paging, patch(
        "appsettings.src.filesystem.IndexFromEmbed"
    ) as embedded, patch.object(scan, "_cleanup") as cleanup:
        paging.return_value.get_results.return_value = [
            {"youtube_id": "lost", "media_url": "channel/lost.mp4"}
        ]
        embedded.return_value.run_index.return_value = {"title": "Example"}
        scan.scan()
        assert scan.summary() == {"new": 1, "missing": 1}
        scan.apply()
        cleanup.assert_called_once_with("new")
