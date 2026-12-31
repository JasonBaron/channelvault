"""Exercise the boundaries used by the search client, media and backups."""

# flake8: noqa: E402
import os
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch
from zipfile import ZipFile

import django
import pytest
from django.http import Http404
from PIL import Image

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()

from appsettings import features
from appsettings.src.backup import BackupCallback, ElasticBackup
from appsettings.src.snapshot import ElasticSnapshot
from common.src.env_settings import EnvironmentSettings as Env
from common.src.es_connect import ElasticWrap
from common.src.file_paths import child_path, indexed_video
from common.src.search_processor import SearchProcess
from common.src.staging import stage_folder
from common.views_base import ApiBaseView
from common.views_frontend import _serve_file
from download.src.thumbnails import ThumbManager, thumbnail_url
from rest_framework.exceptions import ValidationError
from video.audio import media_path
from video.src.subtitle import YoutubeSubtitle


@pytest.mark.parametrize(
    "route",
    [
        "/",
        "_bulk",
        "ta_video_v3/_mapping",
        "ta_download/_update/ab-CD_1/?refresh=true",
        "ta_video,ta_channel,ta_playlist/_search",
        "ta_video,ta_download/_pit?keep_alive=15m",
        "_slm/policy/ta_daily/_execute",
        "_snapshot/ta_snapshot/ta_daily_-test/_restore",
        "_snapshot/ta_snapshot/*?sort=start_time&order=desc",
        "_ingest/pipeline/watch_ab-10",
        "ta_video/_update_by_query?pipeline=watch_ab-10",
        "ta_subtitle/_delete_by_query?refresh=true",
        "ta_video/_mget?_source=published,player.duration",
        "_cluster/health?wait_for_status=yellow&timeout=60s&wait_for_active_shards=1",
    ],
)
def test_search_routes_keep_proxy_prefix(monkeypatch, route):
    base = "http://archivist-es:9200/prefix/"
    monkeypatch.setattr(Env, "ES_URL", base)
    assert ElasticWrap(route).url == base + route.lstrip("/")


@pytest.mark.parametrize(
    "route",
    [
        "https://example.invalid",
        "//example.invalid",
        "ta_video/_doc/../name",
        "ta_video/_doc/bad%2Fid",
        "ta_video/_doc/name?other=1",
        "_snapshot/ta_snapshot/..",
    ],
)
def test_invalid_route(route):
    with pytest.raises(ValueError):
        ElasticWrap(route)


@pytest.mark.parametrize("method", ["get", "post", "put", "delete"])
def test_search_no_redirect(method):
    client = ElasticWrap("ta_video/_doc/test")
    with patch("common.src.es_connect.requests." + method) as call:
        call.return_value.status_code = 200
        getattr(client, method)()
        assert call.call_args.kwargs["allow_redirects"] is False


def test_invalid_snapshot_rejected_before_reset():
    with patch.object(ElasticWrap, "delete") as delete:
        with pytest.raises(ValueError):
            ElasticSnapshot().restore_all("invalid/name")
        delete.assert_not_called()


@pytest.mark.parametrize(
    "url",
    [
        "https://yt3.ggpht.com.example.invalid/a",
        "https://user@i.ytimg.com/a",
        "https://i.ytimg.com:8080/a",
        "file:///tmp/a",
        None,
    ],
)
def test_unknown_artwork_uses_fallback(url):
    thumb = ThumbManager("test")
    thumb.get_fallback = Mock(return_value="fallback")
    with patch("download.src.thumbnails.requests.get") as get:
        assert thumb.download_raw(url) == "fallback"
        get.assert_not_called()


def test_image_redirect_and_valid_jpeg():
    thumb = ThumbManager("test")
    thumb.get_fallback = Mock(return_value="fallback")
    url = "http://i.ytimg.com/vi/test/hqdefault.jpg?v=1"
    assert thumbnail_url(url) == url.replace("http:", "https:")
    with patch("download.src.thumbnails.requests.get") as get:
        response = get.return_value.__enter__.return_value
        response.status_code = 302
        assert thumb.download_raw(url) == "fallback"
        assert get.call_args.kwargs["allow_redirects"] is False
        get.assert_called_once()
        response.raw = BytesIO()
        Image.new("RGB", (16, 9)).save(response.raw, "JPEG")
        response.raw.seek(0)
        response.status_code = 200
        assert thumb.download_raw(url).size == (16, 9)


@pytest.mark.parametrize("part", ["..", ".", "", "/file", "a/b", "a\\b"])
def test_reject_ambiguous_file_names(tmp_path, part):
    with pytest.raises(ValueError):
        child_path(tmp_path, part)


def test_static_assets_and_symlinks(tmp_path):
    asset = tmp_path / "main-ABC.js"
    asset.write_bytes(b"ok")
    assert _serve_file(tmp_path, asset.name, "no-cache").content == b"ok"
    (tmp_path / "linked.js").symlink_to(asset)
    with pytest.raises(Http404):
        _serve_file(tmp_path, "linked.js", "no-cache")


def test_cache_links_are_not_followed(tmp_path, monkeypatch):
    monkeypatch.setattr(Env, "CACHE_DIR", tmp_path)
    monkeypatch.setattr(ThumbManager, "CACHE_DIR", tmp_path)
    marker = tmp_path / features.TAKEOUT
    marker.touch()
    (tmp_path / "features").symlink_to(tmp_path)
    assert not features.enabled(features.TAKEOUT)
    thumb = ThumbManager("ABC-12")
    name = Path(thumb.vid_thumb_path(absolute=True, create_folder=True))
    assert name == tmp_path / "videos/a/ABC-12.jpg"
    name.symlink_to(marker)
    with pytest.raises(ValueError):
        thumb.delete_video_thumb()
    assert marker.exists()
    data = {
        "playlist_id": "PL1",
        "playlist_entries": [{"downloaded": True, "youtube_id": "ABC-12"}],
    }
    assert (
        SearchProcess._playlist_thumb_vid_check(data)
        == "/media/thumb/playlist/PL1.jpg"
    )


def test_media_matches_selected_item(tmp_path, monkeypatch):
    monkeypatch.setattr(Env, "MEDIA_DIR", tmp_path)
    source = {"media_url": "UC1/id.mp4", "channel": {"channel_id": "UC1"}}
    name = indexed_video(tmp_path, source, "id")
    name.parent.mkdir()
    name.touch()
    with patch.object(
        ElasticWrap, "get", return_value=({"_source": source}, 200)
    ):
        assert media_path("id") == name
        assert media_path("other") is None
        name.unlink()
        name.symlink_to(tmp_path / "other.mp4")
        assert media_path("id") is None
    sub = YoutubeSubtitle(SimpleNamespace(json_data=source, youtube_id="id"))
    assert (
        sub._subtitle_path("UC1/id.en-US.vtt") == tmp_path / "UC1/id.en-US.vtt"
    )
    with pytest.raises(ValueError):
        sub._subtitle_path("UC1/other.en-US.vtt")


@pytest.fixture
def backups(tmp_path, monkeypatch):
    directory = tmp_path / "backup"
    directory.mkdir()
    monkeypatch.setattr(Env, "CACHE_DIR", tmp_path)
    monkeypatch.setattr(ElasticBackup, "CACHE_DIR", tmp_path)
    monkeypatch.setattr(ElasticBackup, "BACKUP_DIR", str(directory))
    return ElasticBackup(reason="manual")


@pytest.mark.parametrize(
    "member,data",
    [
        ("folder/es_video.json", b""),
        ("es_video.json", b""),
        ("es_video.json", b"\xff"),
        ("es_invalid.json", b'{"index":{"_index":"unknown"}}\n{}\n'),
        ("es_video.json", b'{"index":{"_index":"ta_video"}}\n'),
    ],
)
def test_reject_bad_backup_before_reset(backups, member, data):
    filename = "ta_backup-20251201.zip"
    with ZipFile(backups._archive_path(filename), "w") as archive:
        archive.writestr(member, data)
    with patch("appsettings.src.backup.CatalogReplacement") as change:
        with pytest.raises(ValueError):
            backups.restore(filename)
        change.assert_not_called()
    assert backups.delete_file("../" + filename) is False


def test_backup_roundtrip_without_extracting(backups):
    doc = {"_index": "ta_video_v1", "_id": "abc", "_source": {"title": "Test"}}
    with stage_folder(backups.BACKUP_DIR, "backup") as stage:
        writer = BackupCallback([doc], "ta_video", stage=stage)
        writer.run()
        backups.zip_it(stage, {"ta_video": 1})
    directory = Path(backups.BACKUP_DIR)
    [archive] = directory.iterdir()
    [item] = backups.get_all_backup_files()
    assert item["filename"] == archive.name
    result = {"errors": False, "items": [{"create": {"status": 201}}]}
    with (
        patch("appsettings.src.backup.CatalogReplacement") as replacement,
        patch("appsettings.src.backup.ElasticIndex"),
        patch.object(ElasticWrap, "post", return_value=(result, 200)) as post,
    ):
        change = (
            replacement.return_value.exclusive.return_value.__enter__.return_value
        )
        change.targets = {"ta_video": "ta_video_v123"}
        change.version = 123
        backups.restore(archive.name)
        change.publish.assert_called_once_with({"ta_video": 1})
        payload = post.call_args.kwargs["data"]
        assert '"create": {"_index": "ta_video_v123", "_id": "abc"}' in payload
        assert '{"title": "Test"}' in payload
    assert list(directory.iterdir()) == [archive]
    assert backups.delete_file(archive.name)
    assert not archive.exists()


def test_invalid_document_returns_validation_error():
    view = ApiBaseView()
    view.search_base = "ta_video/_doc/"
    with patch.object(ElasticWrap, "get") as get:
        with pytest.raises(ValidationError):
            view.get_document("abc?refresh=true")
        get.assert_not_called()


def test_subtitle_response_headers(tmp_path, monkeypatch):
    from django.test import override_settings
    from rest_framework.test import APIClient

    channel = "UC" + "a" * 22
    name = "abcdefghijk.en.vtt"
    path = tmp_path / channel / name
    path.parent.mkdir()
    data = b"WEBVTT\n\n00:00:00.000 --> 00:00:01.000\nHello\n"
    path.write_bytes(data)
    monkeypatch.setattr(Env, "MEDIA_DIR", str(tmp_path))
    client = APIClient()
    client.force_authenticate(
        user=SimpleNamespace(is_authenticated=True, pk=1)
    )
    with override_settings(TA_START="test", ALLOWED_HOSTS=["testserver"]):
        response = client.get(f"/media/subtitle/{channel}/{name}")

    assert response.status_code == 200
    assert response["Content-Type"] == "text/vtt; charset=utf-8"
    assert response["X-Content-Type-Options"] == "nosniff"
    assert "sandbox" in response["Content-Security-Policy"].split("; ")
    assert "default-src 'none'" in response["Content-Security-Policy"]
    assert response["Content-Disposition"].startswith("inline")
    assert b"".join(response.streaming_content) == data


@pytest.mark.parametrize("method", ["get", "post", "put", "delete"])
def test_catalog_errors_do_not_log_payloads(method, capsys):
    """An indexing rejection can echo a document with private fields."""
    from requests import Response

    response = Response()
    response.status_code = 400
    response._content = b'{"error":"private-response-marker"}'
    client = ElasticWrap("ta_config/_doc/notify")
    payload = {"destination": "private-request-marker"}
    request = getattr(client, method)
    with patch(
        "common.src.es_connect.requests." + method, return_value=response
    ):
        if method == "put":
            with pytest.raises(ValueError, match="failed to add"):
                request(data=payload)
        else:
            result, status = request(data=payload)
            assert status == 400
            assert result == response.json()
    captured = capsys.readouterr()
    output = captured.out + captured.err
    assert "private-" not in output
    assert "400" in output
    assert method.upper() in output


@pytest.mark.parametrize("method", ["get", "post", "delete"])
def test_silent_catalog_failure_preserves_status(method, capsys):
    client = ElasticWrap("ta_config/_doc/notify")
    with patch("common.src.es_connect.requests." + method) as request:
        request.return_value.ok = False
        request.return_value.status_code = 409
        request.return_value.json.return_value = {"error": "conflict"}
        result = getattr(client, method)(print_error=False)
    assert result == ({"error": "conflict"}, 409)
    assert capsys.readouterr().out == ""


@pytest.mark.parametrize("method", ["post", "put", "delete"])
@pytest.mark.parametrize(
    "path,seconds",
    [("ta_config/_doc/notify", 120), ("_reindex?refresh=true", 1800)],
)
def test_database_writes_bound_idle_time_without_replaying(
    method, path, seconds
):
    from requests.exceptions import ReadTimeout

    client = ElasticWrap(path)
    with patch(
        "common.src.es_connect.requests." + method, side_effect=ReadTimeout
    ) as send:
        with pytest.raises(ReadTimeout):
            getattr(client, method)()
    send.assert_called_once()
    assert send.call_args.kwargs["timeout"] == (5, seconds)
