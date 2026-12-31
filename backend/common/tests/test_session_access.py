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
    with (
        patch("config.middleware.record_api"),
        patch("user.views.reserve", return_value=0),
    ):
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


@pytest.fixture
def accounts(client):
    """Separate cookie jars, real logins, CSRF checks and database rows."""
    sign_in(client, "staff")
    viewer = APIClient(enforce_csrf_checks=True)
    sign_in(viewer)
    return client, viewer


def test_viewer_cannot_manage_shared_library_or_reuse_staff_session(accounts):
    staff, viewer = accounts
    assert staff.get("/api/user/account/").json()["is_staff"]
    assert not viewer.get("/api/user/account/").json()["is_staff"]
    with patch("appsettings.views.TaskCommand.start") as start:
        start.return_value = {"task_id": "one"}
        assert staff.post(BACKUPS).status_code == 200
        assert viewer.post(BACKUPS).status_code == 403
        start.assert_called_once_with("run_backup")
    assert viewer.delete(f"/api/video/{VIDEO}/").status_code == 403
    assert viewer.post("/api/playlist/PL1/remove/").status_code == 403
    assert viewer.post("/api/user/logout/").status_code == 204
    assert viewer.get(MEDIA).status_code == 403
    assert staff.get(MEDIA).status_code == 200


def test_playlist_resumes_are_private_across_sessions(accounts):
    from playlist.tests.test_resume import MARK, playlist

    staff, viewer = accounts
    url = "/api/playlist/PL1/"
    resume = url + "resume/"
    with (
        patch("common.views_base.ApiBaseView.get_document", playlist),
        patch(
            "playlist.views.PlaylistMissingView.availability", return_value={}
        ),
        patch("playlist.views.add_saved_upload_dates"),
    ):
        assert staff.post(resume, MARK, format="json").status_code == 204
        assert "resume" not in viewer.get(url + "?availability=1").json()
        other = dict(MARK, seconds=31, user=staff.session["_auth_user_id"])
        assert viewer.post(resume, other, format="json").status_code == 204
        assert staff.get(url + "?availability=1").json()["resume"] == MARK
        assert (
            viewer.get(url + "?availability=1").json()["resume"]["seconds"]
            == 31
        )
        assert staff.delete(resume).status_code == 204
        assert "resume" not in staff.get(url + "?availability=1").json()
        assert (
            viewer.get(url + "?availability=1").json()["resume"]["seconds"]
            == 31
        )


def test_hiding_and_voting_do_not_change_the_other_account(accounts):
    from playlist.models import HiddenPlaylist
    from video.models import VideoRating

    staff, viewer = accounts
    url = f"/api/video/{VIDEO}/rating/"
    visibility = "/api/playlist/visibility/"
    data = dict(kind="playlist", target="PL1", playlist="PL1", hide=True)
    doc = {"_source": {"playlist_id": "PL1", "playlist_name": "Shared"}}
    with (
        patch("playlist.management_api.imported", return_value=doc),
        patch(
            "video.src.comments.video_fields", return_value={"title": "Shared"}
        ),
    ):
        for client, rating in [(staff, "like"), (viewer, "dislike")]:
            assert (
                client.post(visibility, data, format="json").status_code == 204
            )
            assert client.post(url, {"rating": rating}).status_code == 200
    assert VideoRating.objects.count() == HiddenPlaylist.objects.count() == 2
    assert viewer.post(url, {"rating": "none"}).status_code == 200
    assert (
        staff.post(
            visibility, dict(data, hide=False), format="json"
        ).status_code
        == 204
    )
    assert HiddenPlaylist.objects.get().user.name == "viewer"
    vote = VideoRating.objects.get()
    assert (vote.user.name, vote.rating) == ("staff", "like")


def test_history_progress_and_dismissals_are_private(accounts):
    from video.src.query_building import QueryBuilder

    staff, viewer = accounts
    url = f"/api/video/{VIDEO}/progress/"
    history = "/api/video/history/"
    cache = {}

    def document(view, video_id):
        view.status_code = 200
        view.response = {
            "player": dict(duration=200, duration_str="3:20", watched=False)
        }

    with (
        patch("video.views.VideoProgressView.get_document", document),
        patch("video.views.RedisArchivist") as redis,
        patch("video.history.RedisArchivist", redis),
        patch("video.src.query_building.RedisArchivist", redis),
        patch("video.history.ElasticWrap") as catalog,
    ):
        store = redis.return_value
        store.get_message_dict.side_effect = cache.get
        store.set_message.side_effect = lambda key, row, expire: cache.update(
            {key: row.copy()}
        )
        store.list_items.side_effect = lambda prefix: [
            row for key, row in cache.items() if key.startswith(prefix)
        ]
        catalog.return_value.post.return_value = ({"docs": []}, 200)
        for client, position, pid in [(staff, 31, "PL1"), (viewer, 62, "PL2")]:
            assert client.get(history).json()["total"] == 0
            data = {"position": position, "playlist_id": pid}
            assert client.post(url, data, format="json").status_code == 200
        assert viewer.patch(url).status_code == 204
        for client, position, pid in [(staff, 31, "PL1"), (viewer, 62, "PL2")]:
            (item,) = client.get(history).json()["items"]
            assert (item["id"], item["position"], item["playlist"]) == (
                VIDEO,
                position,
                pid,
            )
            uid = int(client.session["_auth_user_id"])
            assert cache[f"{uid}:progress:{VIDEO}"]["position"] == position
            query = QueryBuilder(uid).parse_watch("continue")
            assert query == (
                {"ids": {"values": [VIDEO]}} if client is staff else None
            )


def test_bare_host_supports_same_origin_without_cross_origin_trust(
    client, settings
):
    from common.src.helper import ta_host_parser

    hosts, trusted = ta_host_parser("archive.example nas.local")
    settings.ALLOWED_HOSTS = hosts + ["testserver"]
    settings.CSRF_TRUSTED_ORIGINS = trusted
    sign_in(client)
    url = "/api/user/logout/"
    for origin in ("http://nas.local", "https://nas.local"):
        response = client.post(
            url, HTTP_HOST="archive.example", HTTP_ORIGIN=origin
        )
        assert response.status_code == 403
        assert "_auth_user_id" in client.session
    response = client.post(
        url, HTTP_HOST="archive.example", HTTP_ORIGIN="http://archive.example"
    )
    assert response.status_code == 204


POLICIES = "/api/channel/policies/"


@pytest.mark.parametrize(
    "query",
    [
        {"inventory": CHANNEL},
        {"queue": "1"},
        {"suggestion": CHANNEL},
        {"channels": "1"},
        {"exclusions": "1"},
    ],
)
def test_channel_policy_reads_are_private(client, query):
    with patch("channel.policy_api.ElasticWrap.get") as catalog:
        assert client.get(POLICIES, query).status_code == 403
        sign_in(client)
        assert client.get(POLICIES, query).status_code == 403
        catalog.assert_not_called()


def test_channel_policy_inventory_distinguishes_empty_from_outage(client):
    sign_in(client, "staff")
    empty = {"aggregations": {"channels": {"buckets": []}}}
    with patch("channel.policy_api.ElasticWrap.get") as search:
        invalid = client.get(POLICIES, {"inventory": "bad-id"})
        assert invalid.status_code == 400
        search.assert_not_called()
        search.side_effect = [
            (empty, 200),
            ({"timed_out": True}, 200),
            ({"_shards": {"failed": 1}}, 200),
            (empty, 200),
        ]
        query = {"inventory": CHANNEL}
        first = client.get(POLICIES, query)
        second = client.get(POLICIES, query)
    assert first.status_code == second.status_code == 200
    assert first.json()["inventory"] == {"saved": 0, "media_size": 0}
    assert second.json()["inventory"] == {"queued": 0, "ignored": 0}
    assert first.json()["revision"] == second.json()["revision"]


def test_channel_policy_queue_keeps_unsaved_channels(client):
    sign_in(client, "staff")
    library = {
        "channel_id": CHANNEL,
        "channel_name": "Archived",
        "channel_subscribed": True,
    }
    pending = {"id": "UC" + "b" * 22, "count": 2, "name": "New"}
    with (
        patch("channel.policy_api.get_channels", return_value=[library]),
        patch("download.src.channel_order.candidates", return_value=[pending]),
    ):
        queue = client.get(POLICIES, {"queue": "1"})
        channels = client.get(POLICIES, {"channels": "1"})
    assert queue.status_code == 200
    assert "no-store" in queue["Cache-Control"]
    first, second = queue.json()["channels"]
    assert first == pending
    assert second["subscribed"] is True
    assert second["count"] == 0
    assert second["id"] == CHANNEL
    assert channels.json()["channels"] == [library]


def test_suggestion_failure_keeps_catalog_details_private(client):
    sign_in(client, "staff")
    with patch(
        "channel.policy_api.ElasticWrap.get",
        side_effect=OSError("private catalog address"),
    ):
        response = client.get(POLICIES, {"suggestion": CHANNEL})
    assert response.status_code == 400
    assert response.json() == {"error": "Profile suggestions unavailable."}


# Keep a separate policy inventory. Discovering protected views alone would
# silently skip the very view whose permission was accidentally removed.
ADMIN_ROUTES = {
    "api/refresh/": "get post",
    "api/video/<slug:video_id>/audio/": "post",
    "api/video/<slug:video_id>/": "delete",
    "api/channel/<slug:channel_id>/inventory/missing/": "post",
    "api/channel/<slug:channel_id>/inventory/missing/<slug:video_id>/": "post",
    "api/channel/<slug:channel_id>/cleanup/": "post",
    "api/channel/<slug:channel_id>/comments/": "post",
    "api/channel/<slug:channel_id>/inventory/": "get post",
    "api/channel/policies/": "get post",
    "api/channel/": "post",
    "api/channel/<slug:channel_id>/": "post delete",
    "api/playlist/<slug:playlist_id>/remove/": "post",
    "api/playlist/": "post",
    "api/playlist/custom/": "post",
    "api/playlist/custom/<slug:playlist_id>/": "post",
    "api/playlist/<slug:playlist_id>/missing/<slug:video_id>/": "post",
    "api/playlist/<slug:playlist_id>/missing/": "post",
    "api/playlist/<slug:playlist_id>/": "post delete",
    "api/download/": "get patch post delete",
    "api/download/<slug:video_id>/now/": "post",
    "api/download/order/": "patch post",
    "api/download/<slug:video_id>/": "get patch post delete",
    "api/task/subscription-scan/": "get post",
    "api/task/history/": "get",
    "api/task/by-name/": "get",
    "api/task/by-name/<slug:task_name>/": "get post",
    "api/task/by-id/<slug:task_id>/": "get post",
    "api/task/schedule/": "get",
    "api/task/schedule/<slug:task_name>/": "get post delete",
    "api/task/notification/": "get post delete",
    "api/task/notification/test/": "post",
    "api/appsettings/updates/": "get post",
    "api/appsettings/features/": "get patch",
    "api/appsettings/speed-test/": "post",
    "api/appsettings/config/": "post",
    "api/appsettings/snapshot/": "get post",
    "api/appsettings/snapshot/<slug:snapshot_id>/": "get post delete",
    "api/appsettings/backup/": "get post",
    "api/appsettings/backup/<str:filename>/": "get post delete",
    "api/appsettings/cookie/": "get put post delete",
    "api/appsettings/token/": "get delete",
    "api/appsettings/rescan-filesystem/": "get post",
    "api/appsettings/manual-import/": "post",
    "api/appsettings/membership/profile/": "get",
    "api/appsettings/membership/sync/": "post",
    "api/appsettings/membership/token/": "get post delete",
    "api/stats/performance/live/": "get",
    "api/stats/performance/": "get patch delete",
    "api/stats/takeout/": "get",
    "api/stats/processing/": "get post",
    "api/stats/media-audit/": "get post",
    "api/stats/history/": "get",
}


def test_admin_route_inventory():
    from common.views_base import AdminOnly, AdminWriteOnly
    from django.urls import URLResolver, get_resolver

    def restricted(resolver, prefix=""):
        for entry in resolver.url_patterns:
            path = prefix + str(entry.pattern)
            if isinstance(entry, URLResolver):
                yield from restricted(entry, path)
                continue
            cls = getattr(entry.callback, "cls", None)
            permissions = getattr(cls, "permission_classes", ())
            if AdminOnly in permissions or AdminWriteOnly in permissions:
                methods = [
                    method
                    for method in ("get", "put", "patch", "post", "delete")
                    if hasattr(cls, method)
                    and (method != "get" or AdminOnly in permissions)
                ]
                yield path, " ".join(methods)

    assert dict(restricted(get_resolver())) == ADMIN_ROUTES


@pytest.mark.parametrize("role", ["anonymous", "viewer", "staff"])
def test_every_admin_operation_checks_access_before_dispatch(client, role):
    from django.urls import resolve
    from rest_framework.response import Response

    if role != "anonymous":
        sign_in(client, role)
    values = {
        "<slug:channel_id>": CHANNEL,
        "<slug:video_id>": VIDEO,
        "<slug:playlist_id>": "PL" + "x" * 32,
        "<slug:task_name>": "update_subscribed",
        "<slug:task_id>": "abc",
        "<slug:snapshot_id>": "nightly",
        "<str:filename>": "example.zip",
    }
    for route, methods in ADMIN_ROUTES.items():
        url = "/" + route
        for token, value in values.items():
            url = url.replace(token, value)
        view = resolve(url).func.cls
        for method in methods.split():
            # Replace only the endpoint action. Keep middleware, auth,
            # CSRF, URL dispatch and permission checks in the request path.
            with patch.object(
                view, method, return_value=Response(status=204)
            ) as action:
                response = getattr(client, method)(url)
                if role == "staff":
                    assert response.status_code == 204, (method, url)
                    action.assert_called_once()
                else:
                    assert response.status_code == 403, (method, url)
                    action.assert_not_called()


@pytest.mark.parametrize("flag", [True, False])
def test_only_admin_can_mark_entire_collections(accounts, flag):
    staff, viewer = accounts
    with patch("common.views.WatchState") as state:
        for collection in (CHANNEL, "PL" + "c" * 32):
            data = {"id": collection, "is_watched": flag}
            assert (
                viewer.post("/api/watched/", data, format="json").status_code
                == 403
            )
            state.assert_not_called()
            assert (
                staff.post("/api/watched/", data, format="json").status_code
                == 200
            )
            state.return_value.change.assert_called_once()
            state.reset_mock()
        data["id"] = VIDEO
        assert (
            viewer.post("/api/watched/", data, format="json").status_code
            == 200
        )
        state.return_value.change.assert_called_once()


def test_login_limits_checked_before_authentication(client):
    from redis.exceptions import ConnectionError as RedisUnavailable

    data = {"username": "viewer", "password": secrets.token_urlsafe(25)}
    with (
        patch("user.views.authenticate") as auth,
        patch("user.views.reserve", side_effect=[17, RedisUnavailable()]),
    ):
        response = client.post(LOGIN, data, format="json")
        assert response.status_code == 429
        assert response["Retry-After"] == "17"
        assert client.post(LOGIN, data, format="json").status_code == 503
        auth.assert_not_called()
        assert "_auth_user_id" not in client.session
