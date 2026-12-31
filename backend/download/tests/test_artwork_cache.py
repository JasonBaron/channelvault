"""Exercise cache reconciliation on disposable media with no network."""

import os
from io import BytesIO
from pathlib import Path
from unittest.mock import MagicMock, Mock

import django
import pytest
from PIL import Image

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()

from download.src import thumbnails as art  # noqa: E402

CHANNEL = "UC" + "1" * 22
VIDEO = "a" + "1" * 10
URL = "https://i.ytimg.com/vi/sample/hqdefault.jpg"


@pytest.fixture
def cache(tmp_path, monkeypatch):
    for folder in ["channels", "videos", "playlists", "static/img"]:
        (tmp_path / folder).mkdir(parents=True)
    for kind in [
        "video-thumb",
        "playlist-thumb",
        "channel-icon",
        "channel-banner",
        "channel-art",
    ]:
        Image.new("RGB", (160, 120), "red").save(
            tmp_path / f"static/img/default-{kind}.jpg"
        )
    monkeypatch.setattr(art.EnvironmentSettings, "CACHE_DIR", str(tmp_path))
    monkeypatch.setattr(art.EnvironmentSettings, "APP_DIR", str(tmp_path))
    monkeypatch.setattr(art.ThumbManagerBase, "CACHE_DIR", str(tmp_path))
    monkeypatch.setattr(art, "sleep", Mock())
    monkeypatch.setattr(
        art.requests,
        "get",
        Mock(side_effect=AssertionError("unexpected download")),
    )
    return tmp_path


def response(status, body):
    request = MagicMock()
    request.__enter__.return_value = request
    request.status_code = status
    request.raw = BytesIO(body)
    return request


@pytest.mark.parametrize("status", [301, 404, 200])
def test_redirect_missing_and_invalid_image_use_local_art(cache, status):
    art.requests.get.side_effect = [response(status, b"invalid")]
    with art.ThumbManager(VIDEO).download_raw(URL) as image:
        assert image.getpixel((0, 0))[0] > 240
    art.requests.get.assert_called_once_with(
        URL, stream=True, timeout=5, allow_redirects=False
    )


def test_transient_artwork_failure_retries_and_saves_once(cache):
    stream = BytesIO()
    Image.new("RGB", (320, 240), "blue").save(stream, "PNG")
    art.requests.get.side_effect = [
        art.requests.ReadTimeout(),
        response(503, b""),
        response(200, stream.getvalue()),
    ]
    manager = art.ThumbManager(VIDEO)
    manager.download(URL)
    path = cache / manager.vid_thumb_path()
    assert str(path) == manager.vid_thumb_path(absolute=True)
    with Image.open(path) as image:
        assert image.size == (320, 180)
        assert image.getpixel((5, 5))[2] > 240
    playlist = art.ThumbManager("PLdemo", "playlist")
    playlist.download(manager.vid_thumb_path())
    with Image.open(playlist.playlist_art_path()) as image:
        assert image.size == (336, 189)
        assert image.getpixel((5, 5))[2] > 240
    playlist.delete()
    assert path.is_file() and not Path(playlist.playlist_art_path()).exists()
    manager.delete()
    manager.delete()
    assert not path.exists()
    assert art.requests.get.call_count == 3


def test_validation_retains_good_art_and_only_repairs_missing_files(cache):
    def validate():
        for index, row in [
            ("ta_channel", {"channel_id": CHANNEL}),
            ("ta_download", {"youtube_id": VIDEO, "vid_thumb_url": None}),
            ("ta_video", {"youtube_id": VIDEO, "vid_thumb_url": None}),
            (
                "ta_playlist",
                {
                    "playlist_id": "PLdemo",
                    "playlist_thumbnail": "videos/x/missing.jpg",
                },
            ),
        ]:
            art.ValidatorCallback([{"_source": row}], index).run()

    validate()
    manager = art.ThumbManager(CHANNEL, "channel")
    banner = Path(manager.channel_art_path("banner"))
    icon = Path(manager.channel_art_path("thumb"))
    banner.unlink()
    icon.write_bytes(b"custom")
    validate()
    assert banner.is_file() and icon.read_bytes() == b"custom"
    assert len(list(cache.glob("channels/*.jpg"))) == 3
    assert len(list(cache.glob("videos/*/*.jpg"))) == 1
    assert len(list(cache.glob("playlists/*.jpg"))) == 1
    manager.delete()
    assert not list(cache.glob("channels/*.jpg"))
    assert (cache / "playlists/PLdemo.jpg").exists()


def test_cleanup_preserves_archived_and_pending_art(cache, monkeypatch):
    stale = "UC" + "2" * 22

    def populate(video, channel, playlist):
        art.ThumbManager(video).download(None)
        art.ThumbManager(channel, "channel").download((None, None, None))
        art.ThumbManager(playlist, "playlist").download(None)

    populate(VIDEO, CHANNEL, "PLsaved")
    populate("a3333333333", stale, "PLgone")
    pending = "A4444444444"
    art.ThumbManager(pending).download(None)
    paged = Mock()
    paged.return_value.get_results.return_value = [
        {"youtube_id": VIDEO},
        {"youtube_id": pending},
    ]
    monkeypatch.setattr(art, "IndexPaginate", paged)
    monkeypatch.setattr(
        art,
        "is_missing",
        lambda ids, index, field: list(set(ids) & {stale, "PLgone"}),
    )
    task = Mock()
    validator = art.ThumbValidator(task)
    validator.clean_up()
    assert paged.call_args.args[0] == "ta_video,ta_download"
    assert {p.stem for p in cache.glob("videos/*/*.jpg")} == {VIDEO, pending}
    assert {p.stem for p in cache.glob("playlists/*.jpg")} == {"PLsaved"}
    assert {p.stem for p in cache.glob("channels/*.jpg")} == {
        CHANNEL + "_" + kind for kind in ("thumb", "banner", "tvart")
    }
    assert task.send_progress.call_count == 3
    validator.clean_up()
    assert task.send_progress.call_count == 3


def test_artwork_validation_skips_empty_indexes_and_repairs_pending_art(
    cache, monkeypatch
):
    def count(path):
        assert path.endswith("/_count")
        response = Mock()
        response.get.return_value = (
            {"count": int(path == "ta_download/_count")},
            200,
        )
        return response

    def page(**options):
        assert options["index_name"] == "ta_download"
        assert options["data"]["query"] == {
            "term": {"status": {"value": "pending"}}
        }
        assert options["total"] == 1
        assert set(options["data"]["_source"]) == {
            "youtube_id",
            "vid_thumb_url",
        }
        row = {"_source": {"youtube_id": VIDEO, "vid_thumb_url": None}}
        return Mock(get_results=options["callback"]([row], "ta_download").run)

    counts = Mock(side_effect=count)
    pages = Mock(side_effect=page)
    monkeypatch.setattr(art, "ElasticWrap", counts)
    monkeypatch.setattr(art, "IndexPaginate", pages)
    art.ThumbValidator().validate()
    assert {c.args[0] for c in counts.call_args_list} == {
        "ta_video/_count",
        "ta_download/_count",
        "ta_playlist/_count",
        "ta_channel/_count",
    }
    pages.assert_called_once()
    thumb = Path(art.ThumbManager(VIDEO).vid_thumb_path(absolute=True))
    with Image.open(thumb) as image:
        image.verify()
    art.requests.get.assert_not_called()
