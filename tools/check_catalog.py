"""Run via check-catalog.sh against its disposable Elasticsearch instance."""

import json
import math
import os
import secrets
import subprocess
import sys
import time
from urllib.parse import urlsplit
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

import requests


def wait_for_cluster(client, base):
    """A TLS listener may be up before Elasticsearch can authenticate."""
    deadline = time.monotonic() + 120
    status = "starting"
    while time.monotonic() < deadline:
        try:
            response = client.get(base, timeout=5, allow_redirects=False)
            status = response.status_code
            if status == 200:
                if (
                    response.json().get("cluster_name")
                    != os.environ["CV_TEST_CLUSTER"]
                ):
                    raise RuntimeError("Unexpected Elasticsearch cluster")
                return
        except (requests.ConnectionError, requests.Timeout) as error:
            status = type(error).__name__
        time.sleep(1)
    raise TimeoutError(f"Test cluster not ready. Last response: {status}")


def catalog_client():
    from common.src.env_settings import EnvironmentSettings

    base = EnvironmentSettings.ES_URL
    if not base.startswith("https://127.0.0.1:"):
        raise RuntimeError("Only a local disposable node is supported")
    client = requests.Session()
    client.auth = (EnvironmentSettings.ES_USER, EnvironmentSettings.ES_PASS)
    wait_for_cluster(client, base)
    return client, base


def interrupt_migration(stage, source, uuid):
    """Exit without context manager cleanup in a separate interpreter."""
    import django

    django.setup()
    from appsettings.src.cutover import CatalogReplacement, resolve
    from appsettings.src.index_setup import ElasticIndex, ElasticIndexWrap

    client, base = catalog_client()
    with client:
        data = client.get(f"{base}/ta_video", timeout=10).json()
        assert resolve("ta_video") == source
        assert data[source]["settings"]["index"]["uuid"] == uuid

    setup = ElasticIndexWrap()
    config = next(i for i in setup.index_config if i["index_name"] == "video")
    publish = CatalogReplacement.publish

    def stop(change, expected):
        if stage == "published":
            publish(change, expected)
        os._exit(86)

    with patch.object(CatalogReplacement, "publish", stop):
        ElasticIndex(*setup._config_split(config)).rebuild_index(set())


def exercise_resumption(drill):
    """Resume an interrupted discovery against the real disposable stores."""
    from channel.src import index
    from playlist.src import discovery
    from playlist.src.index import YoutubePlaylist
    from task.tasks import download_pending, index_channel_playlists as task

    class Interrupted(BaseException):
        """Simulate a lost worker, bypassing ordinary task exception handling."""

    def deliver(job):
        task.push_request(id=job)
        try:
            task.run(drill.CHANNEL)
        finally:
            task.pop_request()

    # Save and validate a real Beat schedule, intercept only broker delivery.
    with patch.object(download_pending, "apply_async") as dispatch:
        drill.seed_overnight()
        drill.open_window()
        assert dispatch.call_count == 2
    drill.pending(drill.MANUAL_ONLY)
    with patch.object(task, "apply_async") as start:
        drill.start_discovery()
        start.assert_called_once()
        original = start.call_args.kwargs["task_id"]

    # Limit the synthetic provider and simulated interruption to this test.
    with (
        patch.object(index.YtWrap, "extract"),
        patch.object(index, "rand_sleep"),
        patch.object(YoutubePlaylist, "get_from_youtube"),
        patch.object(YoutubePlaylist, "get_playlist_art"),
        patch.object(drill, "time") as clock,
    ):
        drill.discovery_provider()
        clock.sleep.side_effect = Interrupted
        try:
            deliver(original)
        except Interrupted:
            drill.check_checkpoint()
        else:
            raise AssertionError("Missed the first durable checkpoint")
        replacement = discovery.prepare_restart()[drill.CHANNEL]
        assert replacement != original
        deliver(original)  # Redelivery of the abandoned job must do nothing.
        deliver(replacement)
        drill.verify_discovery()
    print("Overnight queue and interrupted discovery checks passed")


def exercise_queue(drill):
    """A fresh worker must see the same order and stop command."""
    from common.src.ta_redis import RedisQueue, TaskRedis
    from task.src.task_manager import TaskManager

    queue = RedisQueue("reindex:ta_video")
    assert queue.max_score() is None
    queue.add_list(drill.QUEUE)
    assert queue.get_next() == (drill.QUEUE[0], 1)
    resumed = RedisQueue("reindex:ta_video")
    resumed.add(drill.VIDEO)
    assert resumed.length() == 2
    assert resumed.max_score() == 3
    assert resumed.get_rank(drill.VIDEO) == 1
    assert resumed.get_all() == [drill.QUEUE[1], drill.VIDEO]
    assert resumed.get_next() == (drill.QUEUE[1], 2)
    resumed.clear()
    assert queue.get_next() == (None, None)

    state = TaskRedis()
    job = "drill-stop"
    state.set_key(job, {"status": "PENDING", "name": "manual_import"}, expire=True)
    state.set_command(job, "STOP")
    assert TaskManager().is_stopped(job)
    assert TaskManager().get_pending("manual_import")[0]["command"] == "STOP"
    state.del_task(job)
    assert not TaskManager().get_pending("manual_import")


def exercise_playlist_api(drill):
    """Read actual bookmarks and verify edits cannot damage shared media."""
    from django.contrib.auth import get_user_model

    users = get_user_model().objects
    admin = drill.session(users.get(name="drill"))
    viewer = drill.session(users.get(name="viewer"))
    path = "/api/playlist/PLdrill/"
    info = admin.get(path + "?availability=1").json()
    assert info["resume"]["seconds"] == 3
    assert info["playlist_entries"][0]["availability"] == "saved"
    assert "resume" not in viewer.get(path + "?availability=1").json()
    assert "resume" not in admin.get(path).json()
    assert admin.post(path, {}, format="json").status_code == 400
    # Older snapshots may omit artwork. A successful write must still
    # serialize, and the display URL must never be stored as metadata.
    assert "playlist_thumbnail" not in drill.es(drill.PLAYLIST).get()[0]["_source"]
    for subscribed in (True, False):
        payload = {"playlist_subscribed": subscribed}
        response = admin.post(path, payload, format="json")
        assert response.status_code == 200
        assert (
            response.json()["playlist_thumbnail"] == "/media/thumb/playlist/PLdrill.jpg"
        )
        assert "playlist_thumbnail" not in drill.es(drill.PLAYLIST).get()[0]["_source"]
        assert admin.get(path).json()["playlist_subscribed"] is subscribed
    custom = "/api/playlist/custom/"
    result = admin.post(custom, {"playlist_name": "Recovery"}, format="json")
    key = result.json()["playlist_id"]
    edit = custom + key + "/"
    item = {"action": "create", "video_id": drill.VIDEO}
    assert admin.post(custom + "PLdrill/", item, format="json").status_code == 400
    assert admin.post(edit, item, format="json").status_code == 200
    assert admin.post(edit, item, format="json").status_code == 200
    stale = {"action": "remove", "video_id": drill.MISSING}
    assert admin.post(edit, stale, format="json").status_code == 404
    path = "/api/playlist/" + key + "/"
    assert admin.post(path, payload, format="json").status_code == 400
    entries = admin.get(path).json()["playlist_entries"]
    assert [row["youtube_id"] for row in entries] == [drill.VIDEO]
    item["action"] = "remove"
    assert admin.post(edit, item, format="json").status_code == 200
    assert not admin.get(path).json()["playlist_entries"]
    assert admin.delete(path).status_code == 204
    assert admin.get(path).status_code == 404
    assert drill.checksum(drill.TRACK) == drill.checksum(drill.CLIP)
    print("Account bookmarks, duplicate adds and stale playlist edits passed")


def exercise_progress(drill):
    """Changing watched state must not erase another user's progress."""
    from common.src.ta_redis import RedisArchivist
    from common.src.watched import WatchState
    from stats.src import aggs

    cache = RedisArchivist()
    for user in (41, 42):
        cache.set_message(f"{user}:progress:{drill.VIDEO}", {"position": 3})
    cache.set_message("41:progress:other", {"position": 4})
    WatchState(drill.VIDEO, False, 41).change()
    assert cache.list_items("41:progress:") == [{"position": 4}]
    assert cache.list_items("42:progress:") == [{"position": 3}]
    assert aggs.Video().process()["type_videos"]["duration"] == 8
    assert aggs.Playlist().process()["doc_count"] == 1
    assert aggs.BiggestChannel("duration").process()[0]["id"] == drill.CHANNEL
    print("Queue, account progress and library totals passed")


def exercise_login_limits():
    """Real API and Redis, including a second web client and clock expiry."""
    from common.src.ta_redis import RedisArchivist
    from rest_framework.test import APIClient
    from user.src.login_limit import ACCOUNT_LIMIT, WINDOW

    cache = RedisArchivist()
    prefix = cache.NAME_SPACE + "login:"
    clients = [APIClient(HTTP_HOST="localhost:8000") for _ in range(2)]
    path = "/api/user/login/"
    data = {"username": "fixture", "password": secrets.token_urlsafe(24)}
    with patch("user.views.authenticate", return_value=None) as auth:
        for attempt in range(ACCOUNT_LIMIT):
            response = clients[attempt % 2].post(path, data, format="json")
            assert response.status_code == 400 and response.json()["error"] == "Invalid credentials"
        keys = list(cache.conn.scan_iter(match=prefix + "*"))
        assert len(keys) == 2 and all("fixture" not in k for k in keys)
        assert all(0 < cache.conn.ttl(key) <= WINDOW for key in keys)
        response = clients[0].post(
            path, dict(data, username="Fixture"), format="json",
            HTTP_X_FORWARDED_FOR="192.0.2.55",
        )
        assert response.status_code == 429
        assert 0 < int(response["Retry-After"]) <= WINDOW
        assert auth.call_count == ACCOUNT_LIMIT
        assert clients[1].post(path, data, format="json", REMOTE_ADDR="192.0.2.1").status_code == 400
        for key in keys:
            cache.conn.expire(key, 0)
        assert clients[0].post(path, data, format="json").status_code == 400
    print("Shared login budget, expiry and independent peers passed")


def exercise_caption_removal(drill):
    """Deleting one clip must remove only its caption hits."""
    from video.src.index import YoutubeVideo

    vid = "caption0001"
    subtitle = f"{drill.CHANNEL}/{vid}.en.vtt"
    media = drill.MEDIA / drill.CHANNEL / f"{vid}.mp4"
    text = drill.MEDIA / subtitle
    media.write_bytes(b"fixture")
    text.write_text("WEBVTT\n")
    doc = drill.video(vid)
    doc["subtitles"] = [{"media_url": subtitle}]
    drill.put(f"ta_video/_doc/{vid}", doc)
    for key in (vid, drill.VIDEO):
        drill.put(f"ta_subtitle/_doc/{key}", {"youtube_id": key})
    assert drill.es("ta_subtitle/_refresh").post()[1] == 200

    def hits():
        data = {"query": {"terms": {"youtube_id": [vid, drill.VIDEO]}}}
        result, status = drill.es("ta_subtitle/_search").post(data=data)
        assert status == 200
        return {hit["_source"]["youtube_id"] for hit in result["hits"]["hits"]}

    assert hits() == {vid, drill.VIDEO}
    YoutubeVideo(vid).delete_media_file()
    assert hits() == {drill.VIDEO}
    assert not media.exists() and not text.exists()
    print("Video removal dropped only the matching searchable captions")


def exercise_replay(drill):
    """An unfinished replay belongs to its viewer, even just after ending."""
    from common.src.ta_redis import RedisArchivist
    from django.contrib.auth import get_user_model
    from video.models import PlaybackHistory

    users = get_user_model().objects
    viewer = users.get(name="viewer")
    client = drill.session(viewer)
    other = drill.session(users.get(name="drill"))
    vid = "replay00001"
    path = f"/api/video/{vid}/"
    doc = drill.video(vid)
    doc.update(
        active=True, category=[], date_downloaded=1700000000,
        published="2023-11-14", vid_last_refresh=1700000000, streams=[], tags=[],
    )
    doc["channel"].update(
        channel_active=True, channel_subscribed=False, channel_last_refresh=1700000000,
    )
    doc["player"].update(
        duration=3291, duration_str="54:51", watched_date=1700000000,
    )
    drill.put(f"ta_video/_doc/{vid}", doc)
    cache = RedisArchivist()
    key = f"{cache.NAME_SPACE}{viewer.id}:progress:{vid}"

    def save(position, ended=False):
        payload = {"position": position, "ended": ended, "playlist_id": "PLreplay"}
        result = client.post(path + "progress/", payload, format="json")
        assert result.status_code == 200 and result.json()["watched"]
        row = PlaybackHistory.objects.get(user=viewer, video_id=vid)
        assert math.isclose(row.position, position, abs_tol=0.001)
        assert row.playlist_id == "PLreplay"
        assert row.finished == ended

    save(3291, ended=True)
    assert 0 < cache.conn.ttl(key) <= 60
    assert not client.get(path).json()["player"].get("position")
    save(1645)
    save(1646.25)
    player = client.get(path).json()["player"]
    assert math.isclose(player.get("position", 0), 1646.25, abs_tol=0.001), player
    assert player["watched"] and player["watched_date"] == 1700000000
    assert cache.conn.ttl(key) == -1
    assert not other.get(path).json()["player"].get("position")
    save(3291, ended=True)
    assert not client.get(path).json()["player"].get("position")
    print("Watched replay, completion, retention and viewer isolation passed")


def exercise_playlist_windows(drill):
    """Real settings writes, permissions and metadata selection."""
    from django.contrib.auth import get_user_model
    from playlist.src.refresh import due_ids

    users = get_user_model().objects
    admin = drill.session(users.get(name="drill"))
    viewer = drill.session(users.get(name="viewer"))
    url = "/api/appsettings/config/"
    settings = {"playlist_refresh_hours": 2, "channel_playlist_refresh_hours": 24}
    change = {"subscriptions": settings}
    assert viewer.post(url, change, format="json").status_code == 403
    assert admin.post(url, change, format="json").status_code == 200
    cfg = admin.get(url).json()
    for key, value in settings.items():
        assert cfg["subscriptions"][key] == value
    for pid, subscribed in [("PLsub", True), ("PLcreator", False)]:
        drill.put(f"ta_playlist/_doc/{pid}", {
            "playlist_id": pid,
            "playlist_active": True,
            "playlist_subscribed": subscribed,
            "playlist_last_refresh": int(time.time()) - 10800,
        })
    assert drill.es("ta_playlist/_refresh").post()[1] == 200
    ids = ["PLcreator", "PLsub", "PLnew", "PLsub"]
    assert due_ids(ids, cfg) == ["PLsub", "PLnew"]
    reset = {"subscriptions": {"channel_playlist_refresh_hours": None}}
    assert admin.post(url, reset, format="json").status_code == 200
    cfg = admin.get(url).json()
    assert cfg["subscriptions"]["playlist_refresh_hours"] == 2
    assert due_ids(ids, cfg) == ids[:3]
    print("Playlist refresh windows and settings permissions passed")

    from playlist.src.index import YoutubePlaylist

    retry = YoutubePlaylist("PLsub")
    retry.json_data = {
        "playlist_id": "PLsub",
        "playlist_active": True,
        "playlist_subscribed": True,
        "playlist_last_refresh": int(time.time()),
        "playlist_entries": [{"youtube_id": drill.VIDEO, "downloaded": True}],
    }
    with (
        patch.object(retry, "build_json"),
        patch.object(retry, "get_playlist_art"),
        patch.object(retry, "sync_video_memberships", side_effect=[RuntimeError("offline"), None]),
    ):
        try:
            retry.update_playlist(skip_on_empty=True)
        except RuntimeError as error:
            assert str(error) == "offline"
        else:
            raise AssertionError("Refresh claimed success after link failure")
        assert due_ids(["PLsub"], cfg) == ["PLsub"]
        assert retry.update_playlist(skip_on_empty=True)
        assert due_ids(["PLsub"], cfg) == []
    print("Link failure kept playlist due until a successful retry")


def exercise_playlist_links(drill):
    """Use a real index to check link changes and repeat refreshes."""
    from playlist.src.index import YoutubePlaylist

    member = "x" * 11
    missing = "y" * 11
    path = f"ta_video/_doc/{member}"
    drill.put(path, dict(drill.video(member), playlist=["PLother"]))
    playlist = YoutubePlaylist("PLlinks")
    playlist.json_data = {
        "playlist_entries": [{"youtube_id": v} for v in (member, missing, member)]
    }

    def read_links():
        _, status = drill.es("ta_video/_refresh").post()
        assert status == 200
        row, code = drill.es(path).get()
        assert code == 200
        return row["_source"]["playlist"], row["_version"]

    playlist.sync_video_memberships({member})
    links, version = read_links()
    assert links == ["PLother", "PLlinks"]
    with patch.object(playlist, "_write_links") as write:
        playlist.sync_video_memberships({member})
        write.assert_not_called()
    assert read_links() == (links, version)
    playlist.json_data["playlist_entries"] = []
    playlist.sync_video_memberships(set())
    assert read_links() == (["PLother"], version + 1)
    print("Playlist link changes, duplicate slots and repeat refresh passed")


def exercise_library():
    """Run the release fixture on the disposable catalog and temporary DB."""
    from django.contrib.auth import get_user_model
    from django.core.management import call_command
    from django.db import connections
    from common.src.env_settings import EnvironmentSettings as env
    from common.src.ta_redis import RedisArchivist
    from appsettings.src.backup import ElasticBackup
    from appsettings.src.config import AppConfig
    import drill_fixture as drill

    cache = Path(env.CACHE_DIR)
    media = cache / "media"
    if media != Path(env.MEDIA_DIR) or any(media.iterdir()):
        raise RuntimeError("Expected empty temporary media directory")
    broker = urlsplit(env.REDIS_CON)
    if broker.hostname != "127.0.0.1" or not broker.password:
        raise RuntimeError("Expected disposable local Redis")
    if RedisArchivist().conn.dbsize() or (cache / "db.sqlite3").exists():
        raise RuntimeError("Expected unused test databases")
    call_command("migrate", interactive=False, verbosity=0)
    get_user_model().objects.create(
        name="drill", is_staff=True, is_superuser=True
    )
    folder = media / drill.CHANNEL
    archive = Path(ElasticBackup.BACKUP_DIR)
    if archive != cache / "backup":
        raise RuntimeError("Unexpected backup directory")
    archive.rename(cache / "catalog-backup")
    archive.mkdir()
    with patch.multiple(
        drill,
        CACHE=cache,
        CLOCK=cache / "drill-time",
        DISCOVERED=cache / "discovered",
        MEDIA=media,
        FOLDER=folder,
        CLIP=cache / "fixture.mp4",
        TRACK=folder / (drill.VIDEO + ".mp4"),
    ):
        drill.put(AppConfig.ES_PATH, AppConfig.CONFIG_DEFAULTS)
        drill.seed()
        drill.restore()
        print("Library, history, keys and missing media mount checks passed")
        drill.convert_credentials()
        connections.close_all()
        drill.verify_credentials()
        print(
            "Credential migration, repeat conversion and local delivery passed"
        )
        drill.private_state()
        drill.playlist_removal()
        connections.close_all()
        drill.verify_boundaries()
        print("Per-user history and playlist deletion checks passed")
        exercise_playlist_api(drill)
        exercise_queue(drill)
        exercise_progress(drill)
        exercise_resumption(drill)
        exercise_playlist_links(drill)
        exercise_playlist_windows(drill)
        exercise_replay(drill)
        exercise_login_limits()
        exercise_caption_removal(drill)


def exercise_statistics(client, base):
    """Upgrade legacy videos twice on the real index, including sparse data."""
    from config.management.commands.ta_startup import Command

    defaults = dict.fromkeys(
        ("like_count", "average_rating", "view_count", "dislike_count"), 0
    )
    cases = {
        "absent": {},
        "null": {"stats": None},
        "empty": {"stats": {}},
        "partial": {
            "stats": {"average_rating": 4.5, "view_count": 21, "like_count": None}
        },
        "complete": {"stats": {**defaults, "like_count": 6}},
    }
    urls = {}
    for key, data in cases.items():
        url = f"{base}/ta_video/_doc/stats-{key}"
        urls[key] = url
        data["title"] = key
        client.put(url, json=data, timeout=10).raise_for_status()
    client.post(base + "/ta_video/_refresh", timeout=10).raise_for_status()

    for _ in range(2):
        Command()._mig_fix_missing_stats()
        for key, data in cases.items():
            doc = client.get(urls[key], timeout=10).json()
            expected = dict(defaults)
            for field, value in (data.get("stats") or {}).items():
                if value is not None:
                    expected[field] = value
            assert doc["_source"] == {"title": key, "stats": expected}
            assert doc["_version"] == (1 if key == "complete" else 2)
    print("Incomplete stats repaired once, complete videos untouched")


def exercise():
    import django

    django.setup()
    from appsettings.src.backup import ElasticBackup
    from appsettings.src.cutover import CatalogReplacement, resolve
    from appsettings.src.index_setup import ElasticIndex, ElasticIndexWrap
    from appsettings.src.snapshot import ElasticSnapshot
    from common.src.es_connect import ElasticWrap

    client, base = catalog_client()
    indices = client.get(base + "/_cat/indices/ta_*?format=json", timeout=10)
    indices.raise_for_status()
    if indices.json() != []:
        raise RuntimeError("Expected an empty test cluster")

    def put(path, data):
        res = client.put(base + "/" + path, json=data, timeout=60)
        res.raise_for_status()
        return res.json()

    def title():
        return ElasticWrap("ta_video/_doc/test").get()[0]["_source"]["title"]

    setup = ElasticIndexWrap()
    setup.setup()
    put("ta_video/_doc/test?refresh=true", {"title": "before"})
    snap = ElasticSnapshot()
    put(
        "_snapshot/ta_snapshot",
        {
            "type": "fs",
            "settings": {"location": "/usr/share/elasticsearch/cv-snapshots"},
        },
    )

    def save(name):
        result = put(
            f"_snapshot/ta_snapshot/{name}?wait_for_completion=true",
            {"indices": snap.all_indices, "include_global_state": False},
        )
        assert result["snapshot"]["state"] == "SUCCESS"

    save("first")
    snap.create_policy()
    stats = snap.get_snapshot_stats()
    assert stats["snapshots"][0]["id"] == "first" and stats["next_exec"]
    assert not snap._needs_startup_snapshot()
    assert snap._get_policy()
    assert snap.teardown()
    assert not snap._get_policy()
    assert snap.teardown()
    assert snap.get_single_snapshot("first")["state"] == "SUCCESS"
    print("Disabling the policy twice retained the original snapshot")
    put("ta_video/_doc/test?refresh=true", {"title": "live"})
    original = ElasticWrap.post
    attempts = []

    def fail_cutover(client, *args, **kwargs):
        if client.url.endswith("/_aliases"):
            attempts.append(client.url)
            return {}, 503
        return original(client, *args, **kwargs)

    with patch.object(ElasticWrap, "post", fail_cutover):
        try:
            snap.restore_all("first")
        except ValueError:
            pass
        else:
            raise AssertionError("Injected alias failure was ignored")
    assert len(attempts) == 1 and title() == "live"
    put("ta_video/_doc/test?refresh=true", {"title": "still writable"})
    assert snap.restore_all("first")["accepted"]
    assert title() == "before"
    print("Concrete restore and failed cutover passed")
    save("versioned")
    backups = ElasticBackup()
    Path(backups.BACKUP_DIR).mkdir(exist_ok=True)
    ElasticBackup(reason="manual").backup_all_indexes()
    [export] = backups.get_all_backup_files()
    put("ta_video/_doc/test?refresh=true", {"title": "after backup"})
    backups.restore(export["filename"])
    assert title() == "before"
    print("Real ZIP round trip passed")
    filename = "ta_backup-20261228.zip"

    def write(n):
        action = {"index": {"_index": "ta_video", "_id": "test"}}
        with ZipFile(backups._archive_path(filename), "w") as archive:
            archive.writestr(
                "es_video.json",
                (json.dumps(action) + '\n{"title":"zip"}\n') * n,
            )

    write(2)
    try:
        backups.restore(filename)
    except ValueError:
        pass
    else:
        raise AssertionError("Duplicate documents were accepted")
    assert title() == "before"
    write(1)
    backups.restore(filename)
    assert title() == "zip"
    assert snap.restore_all("versioned")["accepted"]
    assert title() == "before"
    print("Versioned snapshot restore and ZIP restore passed")
    previous = resolve("ta_video")
    for index in setup.index_config:
        if index["index_name"] == "video":
            ElasticIndex(*setup._config_split(index)).rebuild_index(set())
    assert title() == "before"
    put("ta_video/_doc/test?refresh=true", {"title": "migrated"})
    assert title() == "migrated"
    print("Migration passed")

    # Switch back to the previous generation and prove its original data
    # survived. This exercises catalog rollback, not application downgrade.
    with CatalogReplacement(["ta_video"]).exclusive() as rollback:
        assert previous and previous != rollback.sources["ta_video"]
        rollback.targets["ta_video"] = previous
        rollback.publish({"ta_video": 1})
    assert title() == "before"
    print("Catalog rollback passed")

    # Hard exits leave the lock, journal and write block to startup recovery.
    for stage in ("copied", "published"):
        source = resolve("ta_video")
        data = client.get(f"{base}/ta_video", timeout=10).json()
        uuid = data[source]["settings"]["index"]["uuid"]
        marker = CatalogReplacement._journal() / f"{source}.{uuid}"
        assert not marker.exists()
        result = subprocess.run(
            [
                sys.executable,
                "-B",
                "-c",
                "import sys; from check_catalog import interrupt_migration; "
                "interrupt_migration(*sys.argv[1:])",
                stage,
                source,
                uuid,
            ],
            cwd=Path(__file__).resolve().parent,
            timeout=90,
            check=False,
        )
        assert result.returncode == 86 and marker.is_file()
        blocked = client.get(f"{base}/{source}", timeout=10).json()
        assert (
            blocked[source]["settings"]["index"]["blocks"]["write"] == "true"
        )
        setup.setup()
        assert not marker.exists()
        current = resolve("ta_video")
        assert current and (current == source) == (stage == "copied")
        assert title() == "before"
        put("ta_video/_doc/test?refresh=true", {"title": "recovered"})
        setup.setup()
        assert resolve("ta_video") == current and title() == "recovered"
        put("ta_video/_doc/test?refresh=true", {"title": "before"})
        print(f"Recovered interrupted migration at {stage}")
    previous = resolve("ta_video")

    # A legacy upgrade could lose the alias between delete and add.
    client.delete(
        base + f"/{previous}/_alias/ta_video", timeout=10
    ).raise_for_status()
    for _ in range(2):
        try:
            setup.setup()
        except ValueError as exc:
            assert "Missing live alias ta_video" in str(exc)
        else:
            raise AssertionError("Startup hid the remaining generations")
        assert resolve("ta_video") is None
    put(f"{previous}/_alias/ta_video", {})
    setup.setup()
    assert title() == "before"
    print("Missing alias guard and manual recovery passed")
    client.delete(
        base + "/ta_video/_doc/test?refresh=true", timeout=10
    ).raise_for_status()
    exercise_library()
    exercise_statistics(client, base)


if __name__ == "__main__":
    exercise()
