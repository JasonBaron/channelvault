"""Synthetic fixture executed inside the private drill containers only."""

import hashlib
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

CACHE = Path("/cache")
MEDIA = Path("/youtube")
CHANNEL = "UC" + "1" * 22
VIDEO = "1" * 11
QUEUE = ["2" * 11, "3" * 11]
MANUAL_ONLY = "4" * 11
SCHEDULED = os.getenv("CV_DRILL_QUEUE") == "scheduled"
CLIP = CACHE / "fixture.mp4"
FOLDER = MEDIA / CHANNEL
TRACK = FOLDER / (VIDEO + ".mp4")
PLAYLIST = "ta_playlist/_doc/PLdrill"


def require(value, message):
    if not value:
        raise RuntimeError(message)


def checksum(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def es(path):
    from common.src.es_connect import ElasticWrap

    return ElasticWrap(path)


def put(path, doc):
    _, status = es(path).put(doc, refresh=True)
    require(status in (200, 201), "Fixture write failed")


def video(vid):
    return {
        "youtube_id": vid,
        "title": "Test clip",
        "vid_type": "videos",
        "media_url": f"{CHANNEL}/{vid}.mp4",
        "media_size": CLIP.stat().st_size,
        "channel": {"channel_id": CHANNEL, "channel_name": "Local fixture"},
        "player": {"watched": True, "duration": 8},
        "stats": dict.fromkeys(
            ("like_count", "view_count", "average_rating", "dislike_count"), 0
        ),
    }


def fingerprint():
    from django.contrib.auth import get_user_model
    from common.src.ta_redis import RedisArchivist
    from django.db import connection
    from video.models import PlaybackHistory

    with connection.cursor() as cursor:
        cursor.execute("PRAGMA integrity_check")
        require(cursor.fetchall() == [("ok",)], "SQLite integrity failure")
    history = PlaybackHistory.objects.get(video_id=VIDEO)
    require(
        history.position == 3 and history.playlist_id == "PLdrill",
        "History changed",
    )
    progress = RedisArchivist().get_message_dict(
        f"{history.user_id}:progress:{VIDEO}"
    )
    require(progress.get("position") == 3, "Position changed")
    users = list(
        get_user_model()
        .objects.order_by("pk")
        .values_list(get_user_model().USERNAME_FIELD, flat=True)
    )
    require(users == ["drill"], "User mismatch")
    paths = [
        TRACK,
        CACHE / ".channelvault-signing-key",
        CACHE / ".channelvault-credentials/key",
    ]
    result = [checksum(path) for path in paths]
    for path in ("ta_video/_doc/" + VIDEO, PLAYLIST):
        result.append(es(path).get()[0]["_source"])
    return result


def verify(downloads=False):
    from task.src.notify import Notifications

    require(
        Notifications(SAVED_TASK).get_urls() == [DRILL_URL],
        "Previously sealed notification lost",
    )
    expected = json.loads((CACHE / "expected.json").read_text())
    require(fingerprint() == expected, "Library content or keys changed")
    for name, total in (
        ("ta_video", 3 if downloads else 1),
        ("ta_playlist", 1 + (len(LISTS) if downloads and SCHEDULED else 0)),
    ):
        require(
            es(name + "/_count").get()[0]["count"] == total, "Count mismatch"
        )


def generate_clip():
    return subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            "testsrc2=size=320x180:rate=24",
            "-t",
            "8",
            "-c:v",
            "mpeg4",
            "-q:v",
            "3",
            "-threads",
            "1",
            "-movflags",
            "frag_keyframe+empty_moov",
            "-f",
            "mp4",
            "pipe:1",
        ],
        check=True,
        stdout=subprocess.PIPE,
    ).stdout


def seed():
    from task.src.notify import Notifications, slot
    from common.src.credentials import seal
    from common.src.ta_redis import RedisArchivist
    from django.contrib.auth import get_user_model
    from video.models import PlaybackHistory
    from appsettings.src.backup import ElasticBackup
    from appsettings.src.snapshot import ElasticSnapshot
    import requests
    from common.src.env_settings import EnvironmentSettings as Env

    user = get_user_model().objects.get()
    PlaybackHistory.objects.create(
        user=user, video_id=VIDEO, playlist_id="PLdrill", position=3
    )
    RedisArchivist().set_message(
        f"{user.pk}:progress:{VIDEO}", {"position": 3, "youtube_id": VIDEO}
    )
    FOLDER.mkdir()
    CLIP.write_bytes(generate_clip())
    TRACK.write_bytes(CLIP.read_bytes())
    put("ta_video/_doc/" + VIDEO, video(VIDEO))
    put(
        PLAYLIST,
        {
            "playlist_id": "PLdrill",
            "playlist_name": "Synthetic",
            "playlist_last_refresh": 1700000000,
            "playlist_active": True,
            "playlist_channel": "Local fixture",
            "playlist_channel_id": CHANNEL,
            "playlist_subscribed": False,
            "playlist_type": "regular",
            "playlist_sort_order": "top",
            "playlist_entries": [
                {
                    "youtube_id": VIDEO,
                    "idx": 1,
                    "downloaded": True,
                    "title": "Test clip",
                    "uploader": "Local fixture",
                }
            ],
        },
    )
    put(
        Notifications.GET_PATH,
        {SAVED_TASK: [seal(slot(SAVED_TASK), DRILL_URL)]},
    )
    (CACHE / "expected.json").write_text(json.dumps(fingerprint()))
    verify()
    ElasticBackup(reason="manual").backup_all_indexes()
    snap = ElasticSnapshot()
    snap.create_repo()
    result = requests.put(
        Env.ES_URL + "/_snapshot/ta_snapshot/drill?wait_for_completion=true",
        json={"indices": snap.all_indices, "include_global_state": False},
        auth=(Env.ES_USER, Env.ES_PASS),
        timeout=90,
    )
    result.raise_for_status()
    require(result.json()["snapshot"]["state"] == "SUCCESS", "Snapshot failed")


def restore():
    from task.src.notify import Notifications
    from appsettings.src.backup import ElasticBackup
    from appsettings.src.snapshot import ElasticSnapshot
    from appsettings.src.filesystem import Scanner

    backups = ElasticBackup()
    snap = ElasticSnapshot()
    try:
        snap.restore_all("absent")
    except ValueError:
        pass
    else:
        raise RuntimeError("Missing snapshot accepted")
    verify()
    [archive] = backups.get_all_backup_files()
    for restore_one in (
        lambda: backups.restore(archive["filename"]),
        lambda: snap.restore_all("drill"),
    ):
        put("ta_video/_doc/" + VIDEO, dict(video(VIDEO), title="altered"))
        put(PLAYLIST, {"playlist_id": "PLdrill", "playlist_name": "altered"})
        put(Notifications.GET_PATH, {})
        restore_one()
        verify()
    scan = Scanner()
    scan.VIDEOS = CACHE / "empty-mount"
    scan.VIDEOS.mkdir()
    scan.scan()
    require(len(scan.missing) == 1, "Missing mount not detected")
    scan.apply()
    verify()


# Synthetic data only. The internal network has no route to a provider.
DRILL_COOKIE = (
    "# Netscape HTTP Cookie File\n"
    ".invalid\tTRUE\t/\tFALSE\t0\ta\tcv-drill-cookie\n"
)
DRILL_TOKEN = "cv-drill-membership"
DRILL_URL = "json://127.0.0.1:18379/cv-drill-notify"
DRILL_TASK = "update_subscribed"
SAVED_TASK = "cv_drill_saved"


def stored_credentials():
    from common.src.ta_redis import RedisArchivist
    from common.src.credentials import SLOTS
    from task.src.notify import notification_document

    redis = RedisArchivist()
    values = redis.conn.mget([redis.NAME_SPACE + k for k in sorted(SLOTS)])
    groups = notification_document()["_source"]
    [url] = groups[DRILL_TASK]
    [saved] = groups[SAVED_TASK]
    return [*values, url, saved]


def migrate_command(apply, counts=None):
    """Check the real CLI output without copying values into drill logs."""
    from io import StringIO
    from django.core.management import call_command, CommandError

    output = StringIO()
    try:
        call_command(
            "protect_credentials", apply=apply, stdout=output, stderr=output
        )
    except CommandError as exc:
        require(counts is None, "Credential conversion failed")
        output.write(str(exc))
    else:
        require(counts is not None, "Invalid key accepted")
        redis, urls = counts
        require(
            f"Legacy entries: {redis} in Redis, {urls} notification URLs."
            in output.getvalue(),
            "Unexpected migration count",
        )
    require(
        not any(
            marker in output.getvalue()
            for marker in (
                "cv-drill-cookie",
                DRILL_TOKEN,
                "cv-drill-notify",
                "cv-secret:",
            )
        ),
        "Credential appeared in migration output",
    )


def convert_credentials():
    """Exercise plain legacy records in the upgraded disposable stores."""
    from common.src.ta_redis import RedisArchivist
    from common.src.credentials import PREFIX
    from task.src.notify import Notifications

    redis = RedisArchivist()
    temporary = redis.NAME_SPACE + "cookie_temp"
    redis.conn.set(redis.NAME_SPACE + "cookie", DRILL_COOKIE)
    redis.conn.set(temporary, DRILL_COOKIE + "# temporary\n", ex=3600)
    redis.conn.set(
        redis.NAME_SPACE + "MB:KEY", json.dumps({"token": DRILL_TOKEN})
    )
    doc = es(Notifications.GET_PATH).get()[0]["_source"]
    doc[DRILL_TASK] = [DRILL_URL]
    put(Notifications.GET_PATH, doc)
    before = stored_credentials()
    expiry = redis.conn.expiretime(temporary)
    migrate_command(False, (3, 1))
    require(stored_credentials() == before, "Preview changed credentials")
    migrate_command(True, (3, 1))
    protected = stored_credentials()
    require(
        all(value.startswith(PREFIX) for value in protected)
        and protected[-1] == before[-1],
        "Legacy conversion failed or rewrote a sealed notification",
    )
    require(
        expiry > 0 and redis.conn.expiretime(temporary) == expiry,
        "Temporary cookie expiration changed",
    )
    migrate_command(False, (0, 0))
    migrate_command(True, (0, 0))
    require(stored_credentials() == protected, "Repeat rewrote credentials")
    # Persist only a fingerprint of the encrypted records and absolute TTL.
    (CACHE / "credential-check.json").write_text(
        json.dumps(
            [
                hashlib.sha256(json.dumps(protected).encode()).hexdigest(),
                expiry,
            ]
        )
    )


def verify_credentials():
    """Verify persistence after replacing all three containers."""
    from appsettings.src.membership import Membership
    from common.src.credentials import KEY
    from common.src.ta_redis import RedisArchivist
    from cryptography.fernet import Fernet
    from download.src.yt_dlp_base import CookieHandler
    from task.src.notify import Notifications
    from unittest.mock import patch

    expected, expiry = json.loads(
        (CACHE / "credential-check.json").read_text()
    )
    protected = stored_credentials()
    redis = RedisArchivist()
    require(
        hashlib.sha256(json.dumps(protected).encode()).hexdigest() == expected
        and redis.conn.expiretime(redis.NAME_SPACE + "cookie_temp") == expiry,
        "Stored credentials or expiration changed across restart",
    )
    # Overrides affect only this fixture process. Never remove the actual key.
    for override in (
        {KEY + "_FILE": "/cache/absent-drill-key"},
        {KEY: Fernet.generate_key().decode()},
    ):
        with patch.dict(os.environ, override):
            migrate_command(False)
            migrate_command(True)
        require(stored_credentials() == protected, "Invalid key changed data")
    migrate_command(False, (0, 0))
    cookies = CookieHandler({})
    require(
        cookies.get().read() == DRILL_COOKIE
        and cookies.get("cookie_temp").read() == DRILL_COOKIE + "# temporary\n"
        and Membership.token() == DRILL_TOKEN,
        "Integration credential unavailable after restart",
    )
    notifications = Notifications(DRILL_TASK)
    require(notifications.get_urls() == [DRILL_URL], "Notification URL lost")
    check_delivery(notifications)


def check_delivery(notifications):
    """Use the real Apprise client against a loopback-only receiver."""
    from http.server import BaseHTTPRequestHandler, HTTPServer
    from threading import Thread

    received = []

    class Receiver(BaseHTTPRequestHandler):
        def do_POST(self):
            body = self.rfile.read(int(self.headers["Content-Length"]))
            received.append((self.path, json.loads(body)))
            self.send_response(200)
            self.end_headers()

        def log_message(self, *args):
            pass

    with HTTPServer(("127.0.0.1", 18379), Receiver) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            success, _ = notifications.test(notifications.get_urls()[0])
        finally:
            server.shutdown()
            thread.join()
    require(
        success
        and len(received) == 1
        and received[0][0].rstrip("/") == "/cv-drill-notify"
        and DRILL_TASK in received[0][1]["title"]
        and received[0][1]["message"].strip(),
        "Expected one local notification after restart",
    )


def interrupt_migration():
    # Leave a replacement and a write block at the cutover boundary.
    from appsettings.src.index_setup import ElasticIndex, ElasticIndexWrap
    from appsettings.src.cutover import CatalogReplacement

    setup = ElasticIndexWrap()
    mapping = next(i for i in setup.index_config if i["index_name"] == "video")

    def stop_before_switch(self, expected):
        (CACHE / "interrupted").write_text(self.targets["ta_video"])
        os._exit(0)

    CatalogReplacement.publish = stop_before_switch
    ElasticIndex(*setup._config_split(mapping)).rebuild_index(set())
    raise RuntimeError("Did not reach migration cutover")


def migration_recovery():
    from appsettings.src.index_setup import ElasticIndex, ElasticIndexWrap

    verify()
    require((CACHE / "interrupted").exists(), "Interruption not reached")
    put("ta_video/_doc/" + VIDEO, video(VIDEO))
    setup = ElasticIndexWrap()
    mapping = next(i for i in setup.index_config if i["index_name"] == "video")
    ElasticIndex(*setup._config_split(mapping)).rebuild_index(set())
    verify()


NIGHT = {"start": "23:00", "end": "07:00"}
CLOCK = CACHE / "drill-time"
IGNORED = "5" * 11
EXCLUDED = "6" * 11
MISSING = "7" * 11
LISTS = ["PLnightC", "PLnightA", "PLnightB"]
DISCOVERED = CACHE / "discovered"


def use_fixture_clock():
    """Only the disposable worker's window readers see the simulated time."""
    from datetime import datetime
    from types import SimpleNamespace
    from django.utils.timezone import get_default_timezone, now
    from download.src import history, verification
    from task.src import download_window

    clock = SimpleNamespace(
        get_default_timezone=get_default_timezone,
        now=now,
        localtime=lambda *, timezone: datetime.fromisoformat(
            CLOCK.read_text()
        ).replace(tzinfo=timezone),
    )
    for module in (download_window, history, verification):
        module.timezone = clock


def pending(vid, auto=False, status="pending"):
    doc = dict(
        video(vid),
        channel_id=CHANNEL,
        channel_name="Local",
        status=status,
        auto_start=auto,
    )
    doc.pop("channel")
    put("ta_download/_doc/" + vid, doc)


def dispatch_schedule():
    """Use the saved Beat entry, without waiting for a wall-clock trigger."""
    from django_celery_beat.schedulers import ModelEntry
    from task.celery import app
    from task.models import CustomPeriodicTask
    from task.tasks import download_pending

    task = CustomPeriodicTask.objects.get(name="download_pending")
    require(
        task.enabled
        and task.schedule_parsed == "0 23 *"
        and task.task_config["window"] == NIGHT,
        "Missing overnight schedule",
    )
    entry = ModelEntry(task, app=app)
    require(entry.task == download_pending.name, "Incorrect Beat task")
    download_pending.apply_async(args=entry.args, kwargs=entry.kwargs)


def seed_overnight():
    from channel.models import VideoExclusion
    from download.src import scheduled
    from task.src.config_schedule import ScheduleBuilder

    ScheduleBuilder().update_schedule(
        "download_pending", "0 23 *", {"window": NIGHT}
    )
    VideoExclusion.objects.create(
        provider="youtube", video_id=EXCLUDED, channel_id=CHANNEL
    )
    pending(IGNORED, auto=True, status="ignore")
    pending(EXCLUDED, auto=True)
    for vid in reversed(QUEUE):
        pending(vid, auto=True)
    require(
        scheduled.edit([IGNORED, EXCLUDED, *QUEUE], "top", 0),
        "Cannot order queue",
    )
    CLOCK.write_text("2026-01-01T22:59")
    dispatch_schedule()


def open_window():
    from download.src import scheduled

    require(
        not (CACHE / "calls").exists()
        and scheduled.read()["first"] == [IGNORED, EXCLUDED, *QUEUE],
        "Closed window started or reordered the queue",
    )
    CLOCK.write_text("2026-01-01T23:00")
    dispatch_schedule()


def next_window():
    from download.src import scheduled
    from task.tasks import download_pending

    require(
        (CACHE / "calls").read_text().splitlines() == QUEUE[:1]
        and checksum(FOLDER / (QUEUE[0] + ".mp4"))
        == (CACHE / "transfer.sha256").read_text()
        and scheduled.read()["first"] == [IGNORED, EXCLUDED, QUEUE[1]]
        and es("ta_download/_doc/" + QUEUE[1]).get()[0]["_source"][
            "auto_start"
        ],
        "Closure failed to finish the active file or preserve pending work",
    )
    # An automatic-only run must retain its narrower scope across a kill.
    pending(MANUAL_ONLY)
    CLOCK.write_text("2026-01-03T00:00")
    download_pending.apply_async(kwargs={"auto_only": True})


def discovery_provider():
    """Keep the channel loop, playlist indexing and checkpoints real."""
    from channel.src import index
    from playlist.src.index import YoutubePlaylist

    def record(value):
        with DISCOVERED.open("a") as log:
            print(value, file=log)

    def listing(self, url, *args, **kwargs):
        require(CHANNEL + "/playlists" in url, "Unexpected provider request")
        record("listing")
        ids = [LISTS[0], *LISTS]
        return {"entries": [{"id": key, "title": key} for key in ids]}, None

    def metadata(self, **kwargs):
        require(self.youtube_id in LISTS, "Unknown playlist requested")
        record(self.youtube_id)
        self.youtube_meta = {
            "title": self.youtube_id,
            "channel_id": CHANNEL,
            "channel": "Local fixture",
            "thumbnails": [],
            "entries": [
                {"id": vid, "title": vid}
                for vid in (MISSING, EXCLUDED, IGNORED, MANUAL_ONLY)
            ],
        }

    def after_checkpoint(config):
        if not (CACHE / "discovery-ready").exists():
            (CACHE / "discovery-ready").touch()
            time.sleep(120)
            raise RuntimeError("Driver missed the playlist interruption")

    index.YtWrap.extract = listing
    YoutubePlaylist.get_from_youtube = metadata
    YoutubePlaylist.get_playlist_art = lambda self, reuse=False: None
    index.rand_sleep = after_checkpoint


def start_discovery():
    from task.models import CustomPeriodicTask
    from task.tasks import request_discovery

    # Prevent the real scheduler from dispatching during the final app boot.
    task = CustomPeriodicTask.objects.get(name="download_pending")
    task.enabled = False
    task.save()

    put("ta_channel/_doc/" + CHANNEL, video(VIDEO)["channel"])
    job = request_discovery(CHANNEL)
    require(request_discovery(CHANNEL) == job, "Duplicate discovery started")


def check_checkpoint():
    from download.src.download_now import DownloadRun
    from playlist.src.discovery import DISCOVERY

    state = DownloadRun.snapshot(DISCOVERY)[CHANNEL]
    require(
        state["ids"] == LISTS
        and state["next"] == 1
        and DISCOVERED.read_text().splitlines() == ["listing", LISTS[0]]
        and es("ta_playlist/_doc/" + LISTS[0]).get()[1] == 200,
        "Discovery checkpoint does not match indexed playlists",
    )


def verify_discovery():
    from download.src.download_now import DownloadRun
    from playlist.src.discovery import DISCOVERY
    from playlist.views import PlaylistMissingView

    require(
        not DownloadRun.snapshot(DISCOVERY)
        and DISCOVERED.read_text().splitlines() == ["listing", *LISTS],
        "Channel discovery repeated or skipped work",
    )
    expected = {
        MISSING: "missing",
        EXCLUDED: "excluded",
        IGNORED: "ignored",
        MANUAL_ONLY: "queued",
    }
    for key in LISTS:
        entries = es("ta_playlist/_doc/" + key).get()[0]["_source"][
            "playlist_entries"
        ]
        require(
            [row["youtube_id"] for row in entries] == list(expected)
            and PlaylistMissingView.availability(entries) == expected,
            "Playlist order or member state changed",
        )


def verify_downloads():
    from download.src.download_now import DownloadRun

    verify(downloads=True)
    require(not DownloadRun.snapshot(), "Queue not drained")
    require(
        es("ta_download/_count").get()[0]["count"] == (3 if SCHEDULED else 0),
        "Unexpected pending count",
    )
    if SCHEDULED:
        verify_discovery()
        pending = es("ta_download/_doc/" + MANUAL_ONLY).get()[0]["_source"]
        require(
            pending["status"] == "pending" and pending["auto_start"] is False,
            "Automatic scope changed",
        )
    for vid in QUEUE:
        require(
            checksum(FOLDER / (vid + ".mp4"))
            == (CACHE / "transfer.sha256").read_text(),
            "Media corrupted",
        )
    calls = (CACHE / "calls").read_text().splitlines()
    require(calls == [QUEUE[0], QUEUE[1], QUEUE[1]], "Wrong retry order")
    require(
        (CACHE / "resumed").read_text()
        == (CACHE / "interrupt-now").read_text(),
        "Wrong byte offset after restart",
    )


def serve():
    """Provide generated bytes on loopback. Log a real Range request."""
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
    from threading import Thread

    # Only serve generated bytes. No request or file can supply the response.
    data = generate_clip()
    digest = hashlib.sha256(data).hexdigest()
    if not (CACHE / "interrupt-now").exists():
        (CACHE / "transfer.sha256").write_text(digest)
    require(
        (CACHE / "transfer.sha256").read_text() == digest, "Fixture changed"
    )

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            vid = self.path[1:-4]
            require(vid in QUEUE, "Unknown fixture")
            match = re.fullmatch(
                r"bytes=(\d+)-", self.headers.get("Range", "")
            )
            offset = int(match[1]) if match else 0
            self.send_response(206 if offset else 200)
            self.send_header("Content-Type", "video/mp4")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Disposition", "attachment")
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Content-Length", str(len(data) - offset))
            if offset:
                require(vid == QUEUE[1], "Wrong item resumed")
                self.send_header(
                    "Content-Range",
                    f"bytes {offset}-{len(data)-1}/{len(data)}",
                )
                (CACHE / "resumed").write_text(str(offset))
            self.end_headers()
            self.wfile.write(data[offset:])

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    Thread(target=server.serve_forever, daemon=True).start()
    return server


def worker():
    """Exercise Redis, the startup hook, SQLite queue and Celery task."""
    from django.core.management import call_command
    from download.src import yt_dlp_handler as handler
    from download.src.download_now import DownloadRun
    from task.celery import app
    from task.tasks import download_pending
    from yt_dlp import YoutubeDL
    from threading import Thread
    from celery.signals import task_failure, task_success

    if SCHEDULED:
        use_fixture_clock()
        discovery_provider()
    server = serve()

    def download(self, youtube_id, channel_id):
        require(
            channel_id == CHANNEL and youtube_id in QUEUE, "Unexpected item"
        )
        path = CACHE / "download" / (youtube_id + ".mp4")
        with (CACHE / "calls").open("a") as log:
            print(youtube_id, file=log)

        def stall(progress):
            if (
                SCHEDULED
                and youtube_id == QUEUE[0]
                and progress["status"] == "downloading"
            ):
                CLOCK.write_text("2026-01-02T07:00")
            if (
                youtube_id == QUEUE[1]
                and progress["status"] == "downloading"
                and progress["downloaded_bytes"] >= 131072
                and not (CACHE / "interrupt-now").exists()
            ):
                partial = Path(progress["tmpfilename"])
                size = partial.stat().st_size
                if not size:
                    return  # The first buffer has not flushed yet.
                require(
                    size < progress["total_bytes"], "Expected a partial file"
                )
                if SCHEDULED:
                    CLOCK.write_text("2026-01-03T06:59")
                (CACHE / "interrupt-now").write_text(str(size))
                time.sleep(120)
                raise RuntimeError("Driver missed the interruption window")

        opts = {
            "progress_hooks": [stall],
            "buffersize": 32768,
            "noresizebuffer": True,
            "outtmpl": str(path),
            "quiet": True,
            "noprogress": True,
            "continuedl": True,
        }
        with YoutubeDL(opts) as client:
            return (
                client.download(
                    [f"http://127.0.0.1:{server.server_port}/{youtube_id}.mp4"]
                )
                == 0
            )

    def index(vid, video_type):
        data = video(vid)
        put("ta_video/_doc/" + vid, data)
        return data

    # Replace provider extraction and online comments only in this worker.
    handler.VideoDownloader._dl_single_vid = download
    handler.index_new_video = index
    handler.DownloadPostProcess.get_comments = lambda *args, **kwargs: None
    call_command("ta_startup")
    if not (CACHE / "interrupt-now").exists():
        if SCHEDULED:
            seed_overnight()
        else:
            run = DownloadRun()
            for vid in QUEUE:
                pending(vid)
                run.request(vid)
            download_pending.apply_async(
                kwargs={"single_id": QUEUE[0]}, task_id=run.job
            )

    @task_success.connect(weak=False)
    def finished(sender, **kwargs):
        if sender.name == "download_pending":
            stage = "finished"
            if SCHEDULED:
                stage = {
                    "22:59": "before-open",
                    "07:00": "closed",
                }.get(CLOCK.read_text()[-5:], "finished")
            (CACHE / stage).touch()
        elif sender.name == "index_playlists":
            (CACHE / "discovery-finished").touch()

    @task_failure.connect(weak=False)
    def failed(**kwargs):
        # Exit the disposable worker so the driver can report its logs.
        Thread(
            target=lambda: (time.sleep(1), os._exit(3)), daemon=True
        ).start()

    app.worker_main(
        [
            "worker",
            "--pool=solo",
            "--concurrency=1",
            "--loglevel=INFO",
            "--without-gossip",
            "--without-mingle",
        ]
    )


def abandon_stage():
    from common.src.staging import stage_file

    with stage_file(FOLDER, "embed") as stage:
        stage.write_bytes(b"partial")
        (CACHE / "stage-test").write_text(stage.name)
        print("DRILL OK", flush=True)
        os._exit(0)


def verify_stage():
    name = (CACHE / "stage-test").read_text()
    require(not (FOLDER / name).exists(), "Abandoned stage still present")
    require(
        checksum(TRACK) == checksum(CLIP), "Original changed during cleanup"
    )


def session(user):
    """Use real URL routing and session permissions on the disposable app."""
    from rest_framework.test import APIClient

    client = APIClient(HTTP_HOST="localhost:8000")
    client.force_login(user)
    return client


def private_state():
    """Two viewers of the same video must have independent playback state."""
    from django.contrib.auth import get_user_model
    from playlist.models import PlaylistResume
    from video.models import PlaybackHistory, VideoRating

    accounts = get_user_model().objects
    owner = accounts.get(name="drill")
    viewer = accounts.create(name="viewer", is_staff=False)
    viewer.set_unusable_password()
    viewer.save(update_fields=["password"])
    admin, member = session(owner), session(viewer)
    history = "/api/video/history/"
    progress = f"/api/video/{VIDEO}/progress/"
    rating = f"/api/video/{VIDEO}/rating/"
    resume = "/api/playlist/PLdrill/resume/"
    require(
        member.get(history).json() == {"items": [], "total": 0},
        "Viewer inherited playback history",
    )
    for client, seconds, vote in ((admin, 3, "like"), (member, 6, "dislike")):
        bookmark = dict(video=VIDEO, seconds=seconds, position=0, audio=True)
        require(
            client.post(resume, bookmark, format="json").status_code == 204,
            "Cannot save private bookmark",
        )
        require(
            client.post(rating, {"rating": vote}, format="json").status_code
            == 200,
            "Cannot save private rating",
        )
    require(
        member.patch(progress).status_code == 204, "Dismiss request failed"
    )
    row = PlaybackHistory.objects.get(user=owner, video_id=VIDEO)
    require(not row.dismissed, "Viewer dismissed owner's suggestion")
    require(admin.patch(progress).status_code == 204, "Owner dismiss failed")
    row.refresh_from_db()
    require(row.dismissed, "Suggestion was not dismissed")
    items = admin.get(history).json()["items"]
    require(
        len(items) == 1
        and items[0]["position"] == 3
        and items[0]["id"] == VIDEO
        and items[0]["playlist"] == "PLdrill",
        "Dismissal lost resume history",
    )
    require(
        member.get(history).json()["total"] == 0, "Dismissal leaked history"
    )
    for user, seconds, vote in ((owner, 3, "like"), (viewer, 6, "dislike")):
        mark = PlaylistResume.objects.get(user=user, playlist_id="PLdrill")
        require(
            mark.bookmark["seconds"] == seconds, "Bookmark crossed accounts"
        )
        require(
            VideoRating.objects.get(user=user, video_id=VIDEO).rating == vote,
            "Rating crossed accounts",
        )
    require(
        member.delete(resume).status_code == 204, "Bookmark removal failed"
    )
    require(
        member.post(rating, {"rating": "none"}, format="json").status_code
        == 200,
        "Clearing vote failed",
    )
    require(
        list(PlaylistResume.objects.values_list("user_id", flat=True))
        == [owner.pk]
        and list(VideoRating.objects.values_list("user_id", flat=True))
        == [owner.pk],
        "Clearing one viewer's choices affected the other",
    )


def playlist_removal():
    """Delete metadata only, leaving the linked file and other list intact."""
    from django.contrib.auth import get_user_model

    users = get_user_model().objects
    admin, member = session(users.get(name="drill")), session(
        users.get(name="viewer")
    )
    path = "/api/playlist/PLremove/"
    index = "ta_playlist/_doc/PLremove"
    vid = "ta_video/_doc/" + VIDEO
    original = es(PLAYLIST).get()[0]["_source"]
    put(index, dict(original, playlist_id="PLremove", playlist_type="regular"))
    video_doc = es(vid).get()[0]["_source"]
    put(vid, dict(video_doc, playlist=["PLdrill", "PLremove"]))
    digest = checksum(TRACK)
    require(
        member.delete(path + "?delete_videos=true").status_code == 403,
        "Non-admin could delete shared media",
    )
    require(
        es(index).get()[1] == 200 and checksum(TRACK) == digest,
        "Denied request changed the library",
    )
    require(admin.delete(path).status_code == 204, "Metadata deletion failed")
    require(
        es(index).get(print_error=False)[1] == 404, "Deleted playlist remains"
    )
    require(
        es(PLAYLIST).get()[0]["_source"] == original, "Other playlist changed"
    )
    require(
        es(vid).get()[0]["_source"] == dict(video_doc, playlist=["PLdrill"]),
        "Playlist deletion changed unrelated video metadata",
    )
    require(checksum(TRACK) == digest, "Playlist deletion changed saved media")


def verify_boundaries():
    """Recheck private state and media after the candidate starts again."""
    from django.contrib.auth import get_user_model
    from video.models import PlaybackHistory, VideoRating

    users = get_user_model().objects
    owner = users.get(name="drill")
    admin = session(owner)
    member = session(users.get(name="viewer"))
    path = "/api/playlist/PLdrill/?availability=1"
    bookmark = admin.get(path).json()["resume"]
    other = member.get(path)
    require(
        bookmark["video"] == VIDEO
        and bookmark["seconds"] == 3
        and other.status_code == 200
        and "resume" not in other.json(),
        "Restart lost or exposed the private bookmark",
    )
    require(
        VideoRating.objects.get(video_id=VIDEO, user=owner).rating == "like"
        and not VideoRating.objects.exclude(user=owner).exists(),
        "Rating changed across restart",
    )
    row = PlaybackHistory.objects.get(user=owner, video_id=VIDEO)
    require(row.dismissed and row.position == 3, "Resume position changed")
    require(
        member.get("/api/video/history/").json()["total"] == 0,
        "History crossed accounts after restart",
    )
    require(
        es("ta_playlist/_doc/PLremove").get(print_error=False)[1] == 404
        and es("ta_video/_doc/" + VIDEO).get()[0]["_source"]["playlist"]
        == ["PLdrill"]
        and checksum(TRACK) == checksum(CLIP),
        "Playlist deletion did not persist safely",
    )


def main():
    require(
        re.fullmatch(r"cv-drill-[a-f0-9]{20}", os.getenv("CV_DRILL", ""))
        and os.getenv("ES_URL") == "http://es:9200"
        and os.getenv("REDIS_CON") == "redis://redis:6379",
        "Run via release_drill.py only",
    )
    import django

    os.environ["DJANGO_SETTINGS_MODULE"] = "config.settings"
    django.setup()
    actions = {
        "seed": seed,
        "abandon_stage": abandon_stage,
        "verify_stage": verify_stage,
        "upgrade": verify,
        "restore": restore,
        "convert_credentials": convert_credentials,
        "verify_credentials": verify_credentials,
        "interrupt_migration": interrupt_migration,
        "migration_recovery": migration_recovery,
        "worker": worker,
        "open_window": open_window,
        "next_window": next_window,
        "start_discovery": start_discovery,
        "check_checkpoint": check_checkpoint,
        "verify_downloads": verify_downloads,
        "private_state": private_state,
        "playlist_removal": playlist_removal,
        "verify_boundaries": verify_boundaries,
        "rollback": verify,
    }
    actions[sys.argv[1]]()
    print("DRILL OK")


if __name__ == "__main__":
    main()
