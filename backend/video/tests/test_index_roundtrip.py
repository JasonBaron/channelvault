"""Offline indexing and restore using a disposable MP4 and in-memory index."""

import os
import shutil
import subprocess
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import django
import pytest
from mutagen.mp4 import MP4, MP4FreeForm
from PIL import Image

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()

from appsettings.src.config import AppConfig  # noqa: E402
from common.src import index_generic  # noqa: E402
from video.src import index, meta_embed  # noqa: E402

VID = "testvideo01"
CID = "UC" + "a" * 22
PID = "PLtest"
META = dict(
    id=VID,
    channel_id=CID,
    upload_date="20261212",
    title="Test clip",
    description="Clips • Part 1",
    thumbnail="https://example.invalid/art.jpg",
    like_count=7,
    chapters=[dict(start_time=0, end_time=42, title=" Start ")],
)
CHANNEL = dict(
    channel_id=CID,
    channel_active=True,
    channel_name="Demo",
    channel_subscribed=True,
    channel_last_refresh="1",
    channel_overwrites={},
)


@pytest.fixture
def library(tmp_path, monkeypatch):
    media = tmp_path / "media"
    cache = tmp_path / "cache"
    path = media / CID / f"{VID}.mp4"
    path.parent.mkdir(parents=True)
    (cache / "download").mkdir(parents=True)
    (cache / "videos").mkdir()
    for cls in (
        index.EnvironmentSettings,
        index.ThumbManager,
        meta_embed.IndexFromEmbed,
    ):
        monkeypatch.setattr(cls, "CACHE_DIR", str(cache))
    monkeypatch.setattr(index.EnvironmentSettings, "MEDIA_DIR", str(media))
    monkeypatch.setattr(meta_embed.IndexFromEmbed, "VIDEOS_BASE", str(media))
    config = deepcopy(AppConfig.CONFIG_DEFAULTS)
    config["downloads"].update(
        add_metadata=True, integrate_sponsorblock=False, integrate_ryd=False
    )
    monkeypatch.setattr(
        index_generic, "AppConfig", lambda: SimpleNamespace(config=config)
    )
    records = {}

    def read(item, print_error=True):
        item.json_data = deepcopy(records.get(item.es_path))

    def save(item):
        records[item.es_path] = deepcopy(item.json_data)

    monkeypatch.setattr(index.YouTubeItem, "get_from_es", read)
    monkeypatch.setattr(index.YouTubeItem, "upload_to_es", save)
    monkeypatch.setattr(
        index.YoutubeVideo,
        "get_from_youtube",
        Mock(side_effect=OSError("offline")),
    )
    monkeypatch.setattr(
        index.ta_channel.YoutubeChannel,
        "build_json",
        lambda item, **kwargs: setattr(item, "json_data", deepcopy(CHANNEL)),
    )
    return SimpleNamespace(
        path=path,
        cache=cache,
        records=records,
        config=config,
        video=index.YoutubeVideo(VID),
        reader=meta_embed.IndexFromEmbed(
            str(path), use_user_conf=False, config=config
        ),
    )


@pytest.fixture
def clip(library):
    if not all(shutil.which(tool) for tool in ("ffmpeg", "ffprobe")):
        pytest.skip("MP4 round trip requires ffmpeg and ffprobe")
    subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            "color=s=64x64:d=2",
            "-c:v",
            "mpeg4",
            str(library.path),
        ],
        check=True,
        timeout=30,
    )
    library.video.build_json(youtube_meta_overwrite=deepcopy(META))
    return library


def test_embed_restore(clip, tmp_path):
    video = clip.video
    assert video.offline_import
    data = video.json_data
    assert (
        data["stats"]["like_count"] == 7 and data["stats"]["view_count"] == 0
    )
    assert data["player"]["duration"] == 2
    assert data["media_size"] == clip.path.stat().st_size
    assert data["streams"]
    data["player"]["watched"] = True
    thumb = Path(index.ThumbManager(VID).vid_thumb_path(absolute=True))
    thumb.parent.mkdir(exist_ok=True)
    Image.new("RGB", (20, 20)).save(thumb)
    artwork = thumb.read_bytes()
    video.embed_metadata()
    tags = MP4(clip.path)
    assert tags["\xa9nam"] == [META["title"]]
    assert tags["©ART"] == [CHANNEL["channel_name"]]
    assert tags["desc"] == tags["ldes"] == [META["description"]]
    assert bytes(tags["covr"][0]) == artwork
    thumb.unlink()
    incoming = clip.path.rename(tmp_path / "incoming.mp4")
    restored = meta_embed.IndexFromEmbed(
        str(incoming), False, clip.config
    ).run_index()
    assert clip.path.exists() and not incoming.exists()
    assert index.get_duration_sec(str(clip.path)) == 2
    assert not restored["player"]["watched"]
    assert not restored["channel"]["channel_subscribed"]
    assert "channel_overwrites" not in restored["channel"]
    assert restored["chapters"] == [
        dict(start_time=0, end_time=2, title="Start")
    ]
    assert restored["media_url"] == f"{CID}/{VID}.mp4"
    assert clip.records[video.es_path] == restored
    assert thumb.read_bytes() == artwork


def test_playlist_embedding_and_restore_defaults(clip):
    playlist = index.ta_playlist.YoutubePlaylist(PID)
    clip.records[playlist.es_path] = dict(
        playlist_id=PID,
        playlist_active=True,
        playlist_channel="Demo",
        playlist_channel_id=CID,
        playlist_entries=[],
        playlist_last_refresh="1",
        playlist_name="Series",
        playlist_subscribed=True,
        playlist_sort_order="bottom",
        playlist_thumbnail=META["thumbnail"],
        playlist_type="regular",
    )
    clip.video.json_data["playlist"] = [PID]
    art = clip.cache / "playlists" / f"{PID}.jpg"
    art.parent.mkdir()
    Image.new("RGB", (20, 20)).save(art)
    expected = art.read_bytes()
    clip.video.embed_metadata()
    assert (
        MP4(clip.path)[f"----:com.tubearchivist:playlist_{PID}"][0] == expected
    )
    art.unlink()
    clip.records.clear()
    clip.reader.index_playlists(clip.reader._get_embedded(), clip.video)
    assert not clip.records[playlist.es_path]["playlist_subscribed"]
    assert clip.records[playlist.es_path]["playlist_sort_order"] == "top"
    assert art.read_bytes() == expected
    # Existing playlists keep local edits, including their manual order.
    saved = clip.records[playlist.es_path]
    saved["playlist_sort_order"] = "bottom"
    clip.reader.index_playlists(clip.reader._get_embedded(), clip.video)
    assert clip.records[playlist.es_path] == saved
    clip.records.clear()
    data = clip.reader._get_embedded()
    data["playlists"][0]["playlist_type"] = "custom"
    clip.reader.index_playlists(data, clip.video)
    assert not clip.records
    clip.reader.use_user_conf = True
    clip.reader.index_playlists(data, clip.video)
    assert clip.records[playlist.es_path]["playlist_subscribed"]


@pytest.mark.parametrize(
    "stamp,expected",
    [
        (123, 123),
        (123.8, 123),
        ("1.23e2", 123),
        ("invalid", "2026-12-12"),
        (None, "2026-12-12"),
    ],
)
def test_publication_date(library, stamp, expected):
    video = library.video
    video.youtube_meta = dict(META, timestamp=stamp)
    video.process_youtube_meta()
    assert video.json_data["published"] == expected


def test_reject_redirect_and_missing_date(library):
    with pytest.raises(OSError, match="offline"):
        library.video.build_json()
    with pytest.raises(ValueError, match="redirect"):
        library.video.build_json(dict(META, id="wrong"))
    with pytest.raises(ValueError, match="published date"):
        index.YoutubeVideo(VID).build_json(dict(META, upload_date=None))
    assert not library.records


def test_no_metadata_or_missing_file(library, monkeypatch):
    monkeypatch.setattr(
        index.YoutubeVideo, "get_from_youtube", lambda self: None
    )
    with pytest.raises(ValueError, match="failed to get metadata"):
        index.index_new_video(VID)
    library.video.embed_metadata()
    with pytest.raises(FileNotFoundError):
        library.video.build_json(META)
    library.video.embed_metadata()
    assert not library.path.exists()
    cached = library.cache / "download" / library.path.name
    cached.touch()
    library.path.touch()
    assert Path(library.video.build_dl_cache_path()) == cached


def test_index_new_and_redownload(clip, monkeypatch):
    from appsettings.src.reindex import Reindex

    def remote(video):
        video.youtube_meta = dict(META, title="Published title")

    monkeypatch.setattr(index.YoutubeVideo, "get_from_youtube", remote)
    thumb = Mock()
    monkeypatch.setattr(index.ThumbManager, "download_video_thumb", thumb)
    monkeypatch.setattr(
        index.YoutubeSubtitle, "get_subtitles", lambda self: []
    )
    fresh = index.index_new_video(VID)
    assert fresh["title"] == "Published title"
    thumb.assert_called_once_with(url=META["thumbnail"])
    reindex = Mock(return_value=clip.video)
    monkeypatch.setattr(Reindex, "__init__", lambda self: None)
    monkeypatch.setattr(Reindex, "reindex_single_video", reindex)
    assert index.index_new_video(VID) == clip.video.json_data
    reindex.assert_called_once_with(youtube_id=VID, from_download=True)
    assert thumb.call_count == 1


def test_optional_stats_and_segments(clip, monkeypatch):
    clip.config["downloads"].update(
        integrate_ryd=True, integrate_sponsorblock=True
    )
    response = Mock(ok=True)
    response.json.return_value = [
        {"category": "sponsor"},
        {"category": "intro", "locked": True},
    ]
    request = Mock(
        side_effect=[
            response,
            Mock(ok=False, status_code=404),
            Mock(ok=False, status_code=503),
            index.requests.ReadTimeout(),
        ]
    )
    monkeypatch.setattr(index.requests, "get", request)
    monkeypatch.setattr(
        index.ryd_client,
        "get",
        Mock(
            side_effect=[
                dict(status=200, dislikes=5, rating=4),
                dict(status=404),
                OSError(),
                dict(status=200),
            ]
        ),
    )
    data = []
    for _ in range(4):
        clip.video.build_json(META)
        data.append(clip.video.json_data)
    assert data[0]["stats"]["dislike_count"] == 5
    assert [s["actionType"] for s in data[0]["sponsorblock"]["segments"]] == [
        "skip",
        "none",
    ]
    assert data[1]["sponsorblock"]["segments"] == []
    assert all("sponsorblock" not in row for row in data[2:])
    assert all(row["stats"]["dislike_count"] == 0 for row in data[1:])
    data[-1]["channel"]["channel_overwrites"]["integrate_sponsorblock"] = False
    assert not clip.video._check_get_sb()


def test_disabled_and_repeated_import(clip):
    before = clip.path.read_bytes()
    clip.config["downloads"]["add_metadata"] = False
    clip.video.embed_metadata()
    assert clip.path.read_bytes() == before
    assert clip.reader.run_index() is None
    clip.config["downloads"]["add_metadata"] = True
    clip.video.embed_metadata()
    embedded = clip.reader._get_embedded()
    embedded["video"]["comment_count"] = 27
    channel = clip.reader.index_channel(embedded)
    restored = clip.reader.index_video(embedded, channel)
    assert "comment_count" not in restored.json_data
    clip.records[restored.es_path]["title"] = "Local title"
    embedded = clip.reader._get_embedded()
    embedded["video"]["channel"]["channel_name"] = "Older name"
    current = clip.reader.index_channel(embedded)
    assert current["channel_name"] == "Demo"
    assert (
        clip.reader.index_video(embedded, current).json_data["title"]
        == "Local title"
    )


@pytest.mark.parametrize(
    "tag,reason",
    [
        (b"wrong", "unexpected"),
        (["wrong"], "unexpected"),
        ([MP4FreeForm(b"{")], "decoding failed"),
        ([MP4FreeForm(b"{}")], "video key"),
    ],
)
def test_corrupt_tag(library, monkeypatch, tag, reason):
    monkeypatch.setattr(
        meta_embed, "MP4", lambda path: {"----:com.tubearchivist:ta": tag}
    )
    with pytest.raises(ValueError, match=reason):
        library.reader.run_index()
    assert not library.records


def test_invalid_records(library):
    reader = library.reader
    for reason, method, args in [
        ("missing channel", reader.index_channel, ({"video": {}},)),
        (
            "channel serializer",
            reader.index_channel,
            ({"video": {"channel": {"invalid": True}}},),
        ),
        (
            "video serializer",
            reader.index_video,
            ({"video": {"channel": CHANNEL}}, CHANNEL),
        ),
        (
            "playlist serializer",
            reader.index_playlists,
            ({"playlists": [{}]}, library.video),
        ),
        (
            "subtitle serializer",
            reader.index_subtitles,
            ({"subtitles": [{}]}, library.video),
        ),
        (
            "comments serializer",
            reader.index_comments,
            ({"comments": {"invalid": True}},),
        ),
    ]:
        with pytest.raises(ValueError, match=reason):
            method(*args)
    assert not library.records


def test_comment_restore_requires_matching_video_and_empty_index(
    library, monkeypatch
):
    comments = Mock()
    monkeypatch.setattr(meta_embed, "Comments", comments)
    record = dict(
        youtube_id=VID,
        comment_channel_id=CID,
        comment_comments=[],
        comment_last_refresh=1,
    )
    entry = {"video": {"youtube_id": "other"}, "comments": record}
    library.reader.index_comments(entry)
    comments.assert_not_called()
    entry["video"]["youtube_id"] = VID
    instance = comments.return_value
    instance.get_es_comments.side_effect = [record, None]
    library.reader.index_comments(entry)
    instance.upload_comments.assert_not_called()
    library.reader.index_comments(entry)
    assert instance.json_data == record
    instance.upload_comments.assert_called_once_with(restore=True)


def test_subtitles_round_trip(clip, monkeypatch):
    clip.video.check_subtitles(["test.part.one.en.vtt"])
    assert (
        clip.video.json_data["subtitles"][0]["media_url"]
        == f"{CID}/{VID}.en.vtt"
    )
    segment = dict(
        title="Demo",
        youtube_id=VID,
        subtitle_channel="Demo",
        subtitle_channel_id=CID,
        subtitle_source="user",
        subtitle_lang="en",
        subtitle_last_refresh=1,
        subtitle_start="00:00:00.000",
        subtitle_end="00:00:01.000",
    )
    rows = [
        dict(
            segment,
            subtitle_index=i,
            subtitle_fragment_id=f"cue{i}",
            subtitle_line=f"line{i}",
        )
        for i in (2, 1)
    ]
    monkeypatch.setattr(
        index.YoutubeSubtitle, "get_es_subtitles", Mock(side_effect=[rows, []])
    )
    save = Mock()
    monkeypatch.setattr(index.YoutubeSubtitle, "index_subtitle", save)
    clip.video.embed_metadata()
    clip.reader.index_subtitles(clip.reader._get_embedded(), clip.video)
    vtt = clip.path.with_suffix(".en.vtt").read_text()
    assert vtt.index("line1") < vtt.index("line2")
    query = save.call_args.args[0]
    assert query.index("cue1") < query.index("cue2")


def test_bulk_embed_uses_only_paged_ids(library, monkeypatch):
    monkeypatch.setattr(
        meta_embed.ElasticWrap, "get", lambda self: ({"count": 2}, 200)
    )
    pager = Mock()
    monkeypatch.setattr(meta_embed, "IndexPaginate", pager)
    meta_embed.MetadataEmbed().embed()
    pager.return_value.get_results.assert_called_once_with()
    options = pager.call_args.kwargs
    assert options["data"]["_source"] == ["youtube_id"]
    assert options["total"] == 2
    saved = []
    monkeypatch.setattr(
        index.YoutubeVideo,
        "embed_metadata",
        lambda item: saved.append(item.youtube_id),
    )
    options["callback"](
        [{"_source": {"youtube_id": key}} for key in (VID, "testvideo02")],
        options["index_name"],
    ).run()
    assert saved == [VID, "testvideo02"]


def test_local_playlist_edits_on_video_removal(library, monkeypatch):
    remove = Mock()
    monkeypatch.setattr(index.ta_playlist.YoutubePlaylist, "del_video", remove)
    library.video.json_data = {"playlist": ["missing", "regular", "custom"]}
    for kind in ("regular", "custom"):
        key = index.ta_playlist.YoutubePlaylist(kind).es_path
        library.records[key] = dict(
            playlist_type=kind,
            playlist_entries=[
                dict(youtube_id=vid, downloaded=True) for vid in (VID, "other")
            ],
        )
    library.video.del_in_playlists()
    remove.assert_called_once_with(VID)
    for playlist in library.records.values():
        first, second = playlist["playlist_entries"]
        assert not first["downloaded"]
        assert second["downloaded"]


def test_verified_index_wins_over_embedded_user_state(clip):
    clip.video.json_data["player"]["watched"] = True
    clip.video.embed_metadata()
    clip.reader.use_user_conf = True
    entry = clip.reader._get_embedded()
    channel = clip.reader.index_channel(entry)
    video = clip.reader.index_video(entry, channel)
    assert channel["channel_subscribed"]
    assert video.json_data["player"]["watched"]
    assert not clip.reader._process_subtitle([], "en", "auto")
    clip.config["downloads"].update(subtitle="en, es", subtitle_source="user")
    assert not clip.reader._process_subtitle([], "es", "user")
    assert clip.reader._process_subtitle([], "fr", "user")


@pytest.mark.parametrize("tag", [[], b"not a list", None])
def test_unusable_artwork_does_not_replace_files(library, tag):
    target = library.cache / "art.jpg"
    library.reader._restore_art_item({"art": tag}, "art", target)
    assert not target.exists()
    target.write_bytes(b"local")
    library.reader._restore_art_item({"art": [b"import"]}, "art", target)
    assert target.read_bytes() == b"local"


@pytest.mark.parametrize("missing", ["catalog", "file", "after_preview"])
def test_verified_removal_stops_before_catalog_cleanup(
    library, monkeypatch, missing
):
    video = library.video
    library.path.write_bytes(b"original")
    if missing != "catalog":
        library.records[video.es_path] = {
            "youtube_id": VID,
            "media_url": f"{CID}/{VID}.mp4",
            "channel": CHANNEL,
        }
    if missing == "file":
        library.path.unlink()
    cleanup = Mock()
    for method in (
        "del_in_playlists",
        "del_in_es",
        "delete_comments",
        "delete_subtitles",
    ):
        monkeypatch.setattr(video, method, getattr(cleanup, method))

    def verify(data, path):
        assert data["youtube_id"] == VID and path == library.path
        if missing == "after_preview":
            path.unlink()

    with pytest.raises(FileNotFoundError):
        video.delete_media_file(verify=verify)
    assert not cleanup.mock_calls
    if missing == "catalog":
        assert library.path.read_bytes() == b"original"
    else:
        assert video.es_path in library.records


def test_online_caption_refresh_preserves_existing_tracks_on_empty_results(
    library, monkeypatch
):
    video = library.video
    video.offline_import = False
    video.youtube_meta = deepcopy(META)
    existing = [{"lang": "de"}]
    video.json_data = {"subtitles": existing}
    service = Mock()
    monkeypatch.setattr(index, "YoutubeSubtitle", service)
    service.return_value.get_subtitles.side_effect = [[], ["en"]]
    refreshed = [{"lang": "en"}]
    service.return_value.download_subtitles.return_value = refreshed
    video.check_subtitles()
    assert video.json_data["subtitles"] == existing
    service.return_value.download_subtitles.assert_not_called()
    video.check_subtitles()
    service.return_value.download_subtitles.assert_called_once_with(
        relevant_subtitles=["en"]
    )
    assert video.json_data["subtitles"] == refreshed
