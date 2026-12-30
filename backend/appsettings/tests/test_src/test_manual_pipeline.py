"""Manual import exercises real files, isolating the catalog and provider."""

# flake8: noqa: E402
import json
import os
import shutil
import subprocess
from pathlib import Path
from unittest.mock import Mock, patch

import django
import pytest
from PIL import Image

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()

from appsettings.src import manual as m

VID = "abc123-_XYZ"
MEDIA = f"channel/{VID}.mp4"


@pytest.fixture
def inbox(tmp_path, monkeypatch):
    folder = tmp_path / "import"
    folder.mkdir()
    monkeypatch.setattr(m.ImportFolderScanner, "IMPORT_DIR", str(folder))
    monkeypatch.setattr(m.ImportFolderScanner, "CACHE_DIR", str(tmp_path))
    monkeypatch.setattr(
        m.EnvironmentSettings, "MEDIA_DIR", str(tmp_path / "library")
    )
    monkeypatch.setattr(m, "AppConfig", lambda: Mock(config={}))
    return folder


@pytest.fixture
def source(inbox):
    title = "Clip.name"
    media = inbox / (title + ".mp4")
    media.write_bytes(b"video")
    (inbox / (title + ".info.json")).write_text(
        json.dumps({"id": VID, "title": "Clip"})
    )
    Image.new("RGBA", (20, 10)).save(inbox / (title + ".png"))
    for lang in ("de", "en"):
        (inbox / f"{title}.{lang}.vtt").write_text("WEBVTT\n" + lang)
    scanner = m.ImportFolderScanner()
    scanner.match_files(scanner.get_all_files())
    (row,) = scanner.to_import
    scanner._detect_youtube_id(row)
    return row


@pytest.fixture
def providers(monkeypatch):
    mocks = Mock()
    for name in [
        "YoutubeVideo",
        "Comments",
        "ThumbManager",
        "IndexFromEmbed",
        "PendingInteract",
    ]:
        monkeypatch.setattr(m, name, getattr(mocks, name))
    mocks.YoutubeVideo.return_value.json_data = {
        "channel": {"channel_id": "channel"},
        "media_url": MEDIA,
        "vid_thumb_url": "art",
    }
    mocks.IndexFromEmbed.return_value.run_index.return_value = None
    return mocks


def test_scan_matches_multiple_languages_and_commits_after_publication(
    inbox, source, providers
):
    for ignored in [".hidden.mp4", "notes.txt"]:
        (inbox / ignored).write_bytes(b"skip")
    art = inbox.parent / "thumb.jpg"
    providers.ThumbManager.return_value.vid_thumb_path.return_value = str(art)
    task = Mock()
    target = inbox.parent / "library" / MEDIA

    def verify_files(print_error):
        assert target.read_bytes() == b"video"
        for lang in ("de", "en"):
            assert (
                target.with_suffix(f".{lang}.vtt").read_text()
                == "WEBVTT\n" + lang
            )

    providers.PendingInteract.return_value.delete_item.side_effect = (
        verify_files
    )
    (imported,) = m.ImportFolderScanner(task=task).scan()
    assert imported["video_id"] == VID
    assert sorted(p.name for p in inbox.iterdir()) == [
        ".hidden.mp4",
        "notes.txt",
    ]
    assert task.send_progress.call_args.kwargs["progress"] == 1
    with Image.open(art) as image:
        assert (image.format, image.mode) == ("JPEG", "RGB")
    video = providers.YoutubeVideo.return_value
    video.build_json.assert_called_once_with(
        youtube_meta_overwrite={"id": VID, "title": "Clip"},
        media_path=source["media"],
    )
    video.check_subtitles.assert_called_once_with(
        subtitle_files=source["subtitle"]
    )
    video.upload_to_es.assert_called_once()
    providers.PendingInteract.assert_called_once_with(youtube_id=VID)
    providers.PendingInteract.return_value.delete_item.assert_called_once()
    providers.Comments.return_value.build_json.assert_called_once_with(
        upload=True
    )


@pytest.mark.parametrize("name", [f"Title [{VID}].mp4", f"Title-{VID}.MKV"])
def test_filename_precedes_sidecar(inbox, name):
    row = dict(media=str(inbox / name), metadata="absent.json")
    m.ImportFolderScanner()._detect_youtube_id(row)
    assert row["video_id"] == VID


def test_missing_id_preserves_input(inbox, providers):
    media = inbox / "short.mp4"
    media.write_bytes(b"original")
    with pytest.raises(ValueError, match="failed to find video id"):
        m.ImportFolderScanner().scan()
    assert media.read_bytes() == b"original"
    providers.YoutubeVideo.assert_not_called()


@pytest.mark.parametrize("ignore", [False, True])
@pytest.mark.parametrize("error", ["no metadata", "provider", "bad json"])
def test_failed_lookup_keeps_inputs_and_pending_record(
    inbox, source, providers, ignore, error
):
    video = providers.YoutubeVideo.return_value
    if error == "no metadata":
        video.json_data = None
    elif error == "provider":
        video.build_json.side_effect = RuntimeError("offline")
    else:
        Path(source["metadata"]).write_text("{")
    before = {p: p.read_bytes() for p in inbox.iterdir()}
    job = m.ManualImport(source, {}, ignore, False)
    if ignore:
        assert job.run() is False
    else:
        with pytest.raises(ValueError):
            job.run()
    assert {p: p.read_bytes() for p in inbox.iterdir()} == before
    providers.IndexFromEmbed.return_value.run_index.assert_called_once()
    providers.PendingInteract.assert_not_called()
    video.upload_to_es.assert_not_called()


@pytest.mark.parametrize("prefer", [True, False])
def test_embedded_metadata_can_replace_provider_lookup(
    source, providers, prefer
):
    providers.IndexFromEmbed.return_value.run_index.return_value = {
        "youtube_id": VID
    }
    providers.YoutubeVideo.return_value.json_data = None
    assert m.ManualImport(source, {}, False, prefer).run()
    assert providers.YoutubeVideo.called == (not prefer)
    providers.PendingInteract.return_value.delete_item.assert_called_once()
    assert not Path(source["metadata"]).exists()


def test_publication_failure_does_not_report_success(source, providers):
    providers.YoutubeVideo.return_value.offline_import = False
    source["metadata"] = False
    with patch.object(
        m, "archive_file", side_effect=OSError("no space")
    ), pytest.raises(OSError):
        m.ManualImport(source, {}, False, True).run()
    assert Path(source["media"]).read_bytes() == b"video"
    assert all(Path(path).exists() for path in source["subtitle"])
    providers.ThumbManager.return_value.download_video_thumb.assert_called_once_with(
        "art"
    )
    providers.PendingInteract.assert_not_called()
    providers.Comments.assert_not_called()


@pytest.mark.parametrize("replace_at", ["conversion", "publication"])
def test_replaced_source_is_never_deleted(inbox, replace_at):
    original = inbox / "clip.mkv"
    original.write_bytes(b"old")
    scanner = m.ImportFolderScanner()

    def convert(src, dst):
        Path(dst).write_bytes(b"converted")
        if replace_at == "conversion":
            original.write_bytes(b"replacement")

    def publish(*args):
        original.write_bytes(b"replacement")
        return True

    with patch.object(scanner, "_convert_video", convert), patch.object(
        scanner, "_run_import", side_effect=publish
    ) as archive:
        if replace_at == "conversion":
            with pytest.raises(ValueError, match="source changed"):
                scanner._import_video({"media": str(original)}, {})
            archive.assert_not_called()
        else:
            scanner._import_video({"media": str(original)}, {})
    assert list(inbox.iterdir()) == [original]
    assert original.read_bytes() == b"replacement"


@pytest.mark.parametrize(
    "stream",
    [
        {"codec_type": "audio", "duration": "10"},
        {"codec_type": "video", "duration": "0"},
        {
            "codec_type": "video",
            "duration": "10",
            "disposition": {"attached_pic": 1},
        },
    ],
)
def test_conversion_rejects_no_playable_video(stream):
    scanner = m.ImportFolderScanner()
    with patch.object(m.subprocess, "run"), patch.object(
        scanner, "_get_streams", return_value={"streams": [stream]}
    ), pytest.raises(ValueError, match="verify converted"):
        scanner._convert_video("source.webm", "target.mp4")


def test_extract_embedded_subtitles_and_cover_stream(inbox):
    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        pytest.skip("FFmpeg required")
    sub = inbox / "input.vtt"
    sub.write_text("WEBVTT\n\n00:00:00.000 --> 00:00:00.800\nCaption\n")
    cover = inbox / "cover.bin"
    Image.new("RGB", (16, 16)).save(cover, format="PNG")
    video = inbox / "track.mkv"
    subprocess.run(
        [
            "ffmpeg",
            "-nostdin",
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            "color=s=64x64:d=1",
            "-i",
            str(sub),
            "-c:v",
            "mpeg4",
            "-c:s",
            "srt",
            "-metadata:s:s:0",
            "language=eng",
            "-attach",
            str(cover),
            "-metadata:s:t:0",
            "mimetype=application/octet-stream",
            str(video),
        ],
        check=True,
        timeout=15,
    )
    scanner = m.ImportFolderScanner()
    row = dict(media=str(video), subtitle=[], thumb=False)
    scanner._get_subtitles(row)
    (caption,) = row["subtitle"]
    assert Path(caption).name == "track.en.vtt"
    assert "Caption" in Path(caption).read_text()
    # A generic attachment stays an attachment across FFmpeg versions.
    scanner._dump_thumb(row)
    assert Path(row["thumb"]) == video.with_suffix(".bin")
    assert Path(row["thumb"]).read_bytes() == cover.read_bytes()


def test_mp4_cover_is_separate_from_video(inbox):
    media = inbox / "clip4.mp4"
    scanner = m.ImportFolderScanner()
    row = dict(media=str(media), thumb=False)
    with patch.object(
        scanner,
        "_get_streams",
        return_value={
            "streams": [{"codec_name": "h264"}, {"codec_name": "png"}]
        },
    ), patch.object(m.subprocess, "run") as run:
        scanner._dump_thumb(row)
    assert row["thumb"] == str(media.with_suffix(".png"))
    assert run.call_args.args[0][-1] == row["thumb"]


@pytest.mark.parametrize("title", ["Clip.name", "Clip.en", "Clip.info"])
@pytest.mark.parametrize("suffix", [".vtt", ".en-US.vtt"])
def test_dotted_titles_keep_sidecars_together(inbox, title, suffix):
    scanner = m.ImportFolderScanner()
    files = [
        str(inbox / (title + ext))
        for ext in (".mp4", ".info.json", ".png", suffix)
    ]
    scanner.match_files(sorted(files))
    (row,) = scanner.to_import
    assert row == {
        "media": files[0],
        "metadata": files[1],
        "thumb": files[2],
        "subtitle": [files[3]],
        "video_id": False,
    }


def test_overlapping_titles_do_not_split_sorted_sidecars(inbox):
    scanner = m.ImportFolderScanner()
    stems = [str(inbox / title) for title in ("Clip", "Clip.name")]
    paths = sorted(
        stem + suffix
        for stem in stems
        for suffix in (".en.vtt", ".mp4", ".png", ".info.json")
    )
    scanner.match_files(paths)
    assert len(scanner.to_import) == len(stems)
    for row in scanner.to_import:
        stem = str(Path(row["media"]).with_suffix(""))
        assert row["subtitle"] == [stem + ".en.vtt"]
        assert row["thumb"] == stem + ".png"
        assert row["metadata"] == stem + ".info.json"


def test_orphan_sidecars_do_not_block_other_imports(inbox):
    orphan = inbox / "abandoned.info.json"
    orphan.write_text("{}")
    media = inbox / "other.mp4"
    media.write_bytes(b"video")
    scanner = m.ImportFolderScanner()
    scanner.match_files(scanner.get_all_files())
    (row,) = scanner.to_import
    assert row["media"] == str(media)
    assert not row["metadata"]
    assert orphan.read_text() == "{}"
