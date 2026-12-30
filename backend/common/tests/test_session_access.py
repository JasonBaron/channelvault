"""Exercise real sessions at the media and backup HTTP boundaries."""

# flake8: noqa: E402
import asyncio
import os
import secrets
from unittest.mock import patch

import django
import pytest

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()

from appsettings.src.backup import ElasticBackup
from common.src.env_settings import EnvironmentSettings
from download.src.thumbnails import ThumbManager
from rest_framework.test import APIClient
from user.models import Account

pytestmark = pytest.mark.django_db

LOGIN = "/api/user/login/"
BACKUPS = "/api/appsettings/backup/"
CHANNEL = "UC" + "a" * 22
VIDEO = "b" * 11
MEDIA = f"/media/stream/{CHANNEL}/{VIDEO}.mp4"


@pytest.fixture
def client(settings, monkeypatch, tmp_path):
    settings.TA_START = "0"
    monkeypatch.setattr(EnvironmentSettings, "MEDIA_DIR", str(tmp_path))
    folder = tmp_path / CHANNEL
    folder.mkdir()
    (folder / f"{VIDEO}.mp4").write_bytes(b"0123456789")
    with patch("config.middleware.record_api"):
        yield APIClient(enforce_csrf_checks=True)


def sign_in(client, role="viewer", remember="off"):
    password = secrets.token_urlsafe(20)
    user = Account.objects.create_user(role, password)
    if role == "staff":
        user.is_staff = True
        user.save(update_fields=["is_staff"])
    credentials = {
        "username": role,
        "password": password,
        "remember_me": remember,
    }
    response = client.post(LOGIN, credentials, format="json")
    assert response.status_code == 204
    assert client.session["_auth_user_id"] == str(user.pk)
    client.credentials(HTTP_X_CSRFTOKEN=client.cookies["csrftoken"].value)


def test_failed_login_cannot_start_a_session_or_read_media(client):
    Account.objects.create_user("viewer", secrets.token_urlsafe(20))
    for name in ("viewer", "unknown"):
        data = {"username": name, "password": secrets.token_urlsafe(20)}
        response = client.post(LOGIN, data, format="json")
        assert response.status_code == 400
        assert response.json() == {"error": "Invalid credentials"}
        assert "_auth_user_id" not in client.session
        assert client.get(MEDIA).status_code == 403


async def read_stream(response):
    return b"".join([chunk async for chunk in response.streaming_content])


@pytest.mark.parametrize("remember,days", [("on", 365), ("off", 2)])
def test_media_session_expires_on_logout(client, remember, days):
    request = {"HTTP_RANGE": "bytes=2-5"}
    assert client.get(MEDIA, **request).status_code == 403
    sign_in(client, remember=remember)
    assert client.session.get_expiry_age() == days * 86400
    response = client.get(MEDIA, **request)
    assert response.status_code == 206
    assert response["Content-Range"] == "bytes 2-5/10"
    assert asyncio.run(read_stream(response)) == b"2345"
    assert client.post("/api/user/logout/").status_code == 204
    assert client.get(MEDIA, **request).status_code == 403


def test_viewer_can_seek_replay_and_recover_from_a_bad_range(client):
    sign_in(client)
    assert client.head(MEDIA)["Content-Length"] == "10"
    invalid = client.get(MEDIA, HTTP_RANGE="bytes=10-")
    assert invalid.status_code == 416
    assert invalid["Content-Range"] == "bytes */10"
    assert asyncio.run(read_stream(invalid)) == b""
    suffix = client.get(MEDIA, HTTP_RANGE="bytes=-3")
    assert suffix.status_code == 206
    assert asyncio.run(read_stream(suffix)) == b"789"
    replay = client.get(MEDIA, HTTP_RANGE="bytes=4-", HTTP_IF_RANGE='"old"')
    assert replay.status_code == 200
    assert "Content-Range" not in replay
    assert asyncio.run(read_stream(replay)) == b"0123456789"


@pytest.mark.parametrize("role", ["anonymous", "viewer", "staff"])
def test_backup_permissions(client, role, tmp_path, monkeypatch):
    directory = tmp_path / "backup"
    directory.mkdir()
    monkeypatch.setattr(ElasticBackup, "CACHE_DIR", str(tmp_path))
    monkeypatch.setattr(ElasticBackup, "BACKUP_DIR", str(directory))
    archive = directory / "ta_backup-20261230-manual.zip"
    archive.write_bytes(b"untouched")
    url = BACKUPS + archive.name + "/"
    if role != "anonymous":
        sign_in(client, role)
    with (
        patch("appsettings.views.run_restore_backup.delay") as restore,
        patch("appsettings.views.TaskCommand.start") as start,
    ):
        restore.return_value.id = "restore-id"
        start.return_value = {"task_id": "start-id"}
        if role != "staff":
            for request, path in (
                (client.get, BACKUPS),
                (client.post, BACKUPS),
                (client.get, url),
                (client.post, url),
                (client.delete, url),
            ):
                assert request(path).status_code == 403
            start.assert_not_called()
            restore.assert_not_called()
            assert archive.read_bytes() == b"untouched"
            return
        assert client.get(BACKUPS).json()[0]["filename"] == archive.name
        assert client.post(BACKUPS).status_code == 200
        start.assert_called_once_with("run_backup")
        assert client.get(url).json()["filename"] == archive.name
        assert client.post(url).json()["task_id"] == "restore-id"
        restore.assert_called_once_with(archive.name)
        assert client.delete(url).status_code == 204
        assert not archive.exists()
        assert client.get(url).status_code == 404
        assert client.delete(url).status_code == 404
        assert client.post(url).status_code == 404
        restore.assert_called_once_with(archive.name)


def test_media_files_require_a_session_before_checking_existence(
    client, tmp_path, monkeypatch
):
    monkeypatch.setattr(ThumbManager, "CACHE_DIR", str(tmp_path))
    playlist = "PL" + "c" * 16
    samples = {
        f"thumb/channel/{CHANNEL}/banner.jpg": f"channels/{CHANNEL}_banner.jpg",
        f"thumb/video/{VIDEO}.jpg": f"videos/b/{VIDEO}.jpg",
        f"thumb/playlist/{playlist}.jpg": f"playlists/{playlist}.jpg",
        f"subtitle/{CHANNEL}/{VIDEO}.en.vtt": f"{CHANNEL}/{VIDEO}.en.vtt",
    }
    for route, name in samples.items():
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(name.encode())
        assert client.get("/media/" + route).status_code == 403
    sign_in(client)
    for route, name in samples.items():
        response = client.get("/media/" + route)
        assert response.status_code == 200
        assert "private" in response["Cache-Control"]
        if route.startswith("subtitle/"):
            assert response["Content-Type"].startswith("text/vtt")
            assert b"".join(response.streaming_content) == name.encode()
        else:
            assert response["Content-Type"] == "image/jpeg"
            assert response.content == name.encode()
        (tmp_path / name).unlink()
        assert client.get("/media/" + route).status_code == 404

    for route in (
        f"stream/{CHANNEL}/bad.mp4",
        f"subtitle/{CHANNEL}/{VIDEO}.x.vtt",
        "thumb/video/bad.jpg",
        f"thumb/channel/{CHANNEL}/invalid.jpg",
        "thumb/playlist/bad.jpg",
    ):
        assert client.get("/media/" + route).status_code == 400


@pytest.mark.parametrize("role", ["anonymous", "viewer"])
def test_administrative_operations_reject_non_admins(client, role):
    if role == "viewer":
        sign_in(client)
    rules = {
        "config": ["post"],
        "snapshot": ["get", "post"],
        "snapshot/nightly": ["get", "post", "delete"],
        "rescan-filesystem": ["get", "post"],
        "manual-import": ["post"],
        "token": ["get", "delete"],
        "cookie": ["get", "post", "put", "delete"],
        "membership/token": ["get", "post", "delete"],
        "membership/profile": ["get"],
        "membership/sync": ["post"],
    }
    for endpoint, methods in rules.items():
        for method in methods:
            response = getattr(client, method)(f"/api/appsettings/{endpoint}/")
            assert response.status_code == 403, (method, endpoint)


def test_admin_delete_requires_csrf_and_a_current_session(
    client, tmp_path, monkeypatch
):
    monkeypatch.setattr(ElasticBackup, "CACHE_DIR", str(tmp_path))
    archive = tmp_path / "backup" / "ta_backup-20261230.zip"
    archive.parent.mkdir()
    archive.write_bytes(b"preserve")
    sign_in(client, "staff")
    client.credentials()
    url = BACKUPS + archive.name + "/"
    assert client.delete(url).status_code == 403
    assert archive.read_bytes() == b"preserve"
    client.credentials(HTTP_X_CSRFTOKEN=client.cookies["csrftoken"].value)
    assert client.post("/api/user/logout/").status_code == 204
    assert client.delete(url).status_code == 403
    assert archive.read_bytes() == b"preserve"


def test_revoked_api_token_loses_access_without_ending_session(client):
    sign_in(client, "staff")
    url = "/api/appsettings/token/"
    token = client.get(url).json()["token"]
    api = APIClient()
    api.credentials(HTTP_AUTHORIZATION=f"Token {token}")
    assert api.head(MEDIA).status_code == 200
    assert client.delete(url).status_code == 204
    assert api.head(MEDIA).status_code == 403
    assert client.head(MEDIA).status_code == 200
    api.credentials(
        HTTP_AUTHORIZATION="Token " + client.get(url).json()["token"]
    )
    assert api.head(MEDIA).status_code == 200


@pytest.mark.parametrize("command", ["rescan_filesystem", "manual_import"])
def test_admin_import_validates_options_before_dispatch(client, command):
    sign_in(client, "staff")
    url = "/api/appsettings/" + command.replace("_", "-") + "/"
    options = {"prefer_local": True, "ignore_error": False}
    with patch("appsettings.views.TaskCommand.start") as start:
        assert client.post(url, {}, format="json").status_code == 400
        start.assert_not_called()
        start.return_value = {"task_id": "confirmed"}
        response = client.post(url, options, format="json")
        assert response.status_code == 200
        assert response.json()["task_id"] == "confirmed"
        start.assert_called_once_with(command, options)


def test_admin_snapshot_success_and_failure_responses(client):
    sign_in(client, "staff")
    base = "/api/appsettings/snapshot/"
    url = base + "nightly/"
    item = {
        "id": "nightly",
        "state": "SUCCESS",
        "es_version": "9.5.5",
        "start_date": "2026-01-01",
        "end_date": "2026-01-01",
        "end_stamp": 123,
        "duration_s": 12,
    }
    with patch("appsettings.views.ElasticSnapshot") as snapshot:
        service = snapshot.return_value
        service.get_snapshot_stats.return_value = {
            "next_exec": 456,
            "next_exec_str": "tomorrow",
            "expire_after": "7d",
            "snapshots": [item],
        }
        assert client.get(base).json()["snapshots"] == [item]
        service.get_single_snapshot.side_effect = [item, None]
        assert client.get(url).json() == item
        service.get_single_snapshot.assert_called_once_with("nightly")
        assert client.get(url).status_code == 404
        service.take_snapshot_now.return_value = {"snapshot_name": "manual"}
        assert client.post(base).json()["snapshot_name"] == "manual"
        service.restore_all.side_effect = [
            {"accepted": True},
            False,
            ValueError("Incomplete snapshot"),
        ]
        assert client.post(url).json() == {"accepted": True}
        service.restore_all.assert_called_once_with("nightly")
        assert client.post(url).status_code == 400
        assert client.post(url).status_code == 400
        service.delete_single_snapshot.assert_not_called()
        service.delete_single_snapshot.side_effect = [False, True]
        assert client.delete(url).status_code == 400
        service.delete_single_snapshot.assert_called_once_with("nightly")
        assert client.delete(url).status_code == 204
