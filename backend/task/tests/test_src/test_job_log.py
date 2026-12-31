"""Only admin-visible, bounded and explicitly selected job events."""

# flake8: noqa: E402
import os
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import django

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()

import redis
from rest_framework.test import APIRequestFactory, force_authenticate
from task.src import job_log as log
from task.views import JobLogView


def test_event():
    """Keep IDs and progress but never include raw input."""
    row = log.event(
        "miss", item="https://test.invalid/?token=abc", reason="token=abc"
    )
    assert row["text"] == "Download failed"
    assert "Private video" in log.event("miss", reason="Private video")["text"]
    assert "PtcQaVbjyIM" in log.event("saved", item="PtcQaVbjyIM")["text"]
    assert log.percentage("embedding", 2, 4) == 25
    assert log.percentage("embed", 2, 4) == 50
    assert log.percentage("done") == 100
    assert log.percentage("fetch") == ""


@patch.object(log, "connection")
def test_limits(connection):
    """Append, trim, expire, keep worker operational on an outage."""
    task = SimpleNamespace(
        request=SimpleNamespace(id="test-1"), name="download_pending"
    )
    log.record(task, "saved", item="PtcQaVbjyIM")
    key = log.ROOT + "run:test-1"
    pipe = connection.return_value.pipeline.return_value
    pipe.hincrby.assert_any_call(key, "saved", 1)
    pipe.hincrby.assert_any_call(key, "event_count", 1)
    pipe.ltrim.assert_called_once_with(key + ":events", -2000, -1)
    pipe.zremrangebyrank.assert_called_once_with(log.RECENT, 0, -201)
    pipe.expire.assert_any_call(key, 604800)
    pipe.expire.assert_any_call(key + ":events", 604800)
    connection.side_effect = redis.ConnectionError()
    log.record(task, "start")


@patch.object(log, "connection")
def test_selected(connection):
    """No arbitrary Redis key selection."""
    client = connection.return_value
    client.zrevrange.return_value = ["known"]
    pipe = client.pipeline.return_value
    pipe.execute.return_value = [{"id": "known"}]
    assert log.recent("other")["events"] == []
    pipe.lrange.assert_not_called()
    pipe.execute.return_value = [{"id": "known"}, ['{"text":"Started"}']]
    assert log.recent("known")["events"] == [{"text": "Started"}]


@patch("task.views.recent")
def test_admin_only(recent):
    """Reject non-admin access before looking up events."""
    req = APIRequestFactory().get("/api/task/history/?job=chosen")
    user = MagicMock(is_authenticated=True, is_staff=False)
    user.groups.filter.return_value.exists.return_value = False
    force_authenticate(req, user=user)
    assert JobLogView.as_view()(req).status_code == 403
    recent.assert_not_called()
    user.is_staff = True
    recent.return_value = {"jobs": [], "events": []}
    assert JobLogView.as_view()(req).status_code == 200
    recent.assert_called_once_with("chosen")


@patch.object(log, "connection")
def test_issue_and_queue_summary(connection):
    """Keep a searchable reason after later steps replace the detail."""
    pipe = connection.return_value.pipeline.return_value
    key = log.ROOT + "run:demo"
    log.record_id("demo", "update_subscribed", "issue", item="PtcQaVbjyIM")
    log.record_id("demo", "update_subscribed", "queued", added=8)
    log.record_id("demo", "update_subscribed", "done")
    pipe.hincrby.assert_any_call(key, "issues", 1)
    pipe.hincrby.assert_any_call(key, "added", 8)
    pipe.hset.assert_any_call(
        key, "last_issue", "Metadata unavailable · PtcQaVbjyIM"
    )


def test_progress_and_redaction():
    """Reindex progress reflects completed items before the active one."""
    assert log.percentage("video", 3, 5) == 40
    assert log.percentage("processed", 3, 5) == 60
    assert log.event("channel", item="private.url")["text"] == (
        "Refreshing channel"
    )
    assert (
        "secret"
        not in log.event("queued", added="secret", current="secret", total=1)[
            "text"
        ]
    )


@patch("task.views.recent", side_effect=redis.ConnectionError("secret"))
def test_history_unavailable(_recent):
    """Return a generic response without details of the connection."""
    req = APIRequestFactory().get("/api/task/history/")
    force_authenticate(
        req, user=MagicMock(is_authenticated=True, is_staff=True)
    )
    response = JobLogView.as_view()(req)
    assert response.status_code == 503
    assert "secret" not in str(response.data)


def test_detail_fields():
    """Structured milestones never require parsing user-provided text."""
    event = log.event(
        "scanned",
        outcome="library",
        media="How to frame",
        item="abcdefghijk",
        current=2,
        total=5,
    )
    assert event["media"] == "How to frame"
    assert event["outcome"] == "Already in library"
    assert event["current"] == 2
    assert "media" not in log.event("fetch", media="https://example.com")
    assert "media" not in log.event("fetch", media="Bearer abc")
    assert "file" not in log.event("backup", filename="/private/a.zip")
    assert "category" not in log.event("processed", index="token=abc")
    row = log.event(
        "backup",
        filename="ta_backup-20261226-manual.zip",
        size=1048576,
        count=105,
    )
    assert row["count"] == 105 and row["bytes"] == 1048576
    video = log.event("exported", index="video", count=21)
    assert video["category"] == "Videos"


def test_duplicate_outcome():
    """Report archived and pending items without a second lookup."""
    from download.src.queue import PendingList

    queue = PendingList.__new__(PendingList)
    queue.task = object()
    queue.auto_start = False
    queue.missing_videos = []
    queue.youtube_ids = [
        {"type": "video", "url": "abcdefghijk"},
        {"type": "video", "url": "12345678901"},
    ]
    queue.all_pending = [{"youtube_id": "12345678901"}]
    queue.all_videos = [{"youtube_id": "abcdefghijk", "title": "Example"}]
    queue.all_ignored = []
    known = queue._known_items()
    assert known["12345678901"][0] == "pending"
    with patch("download.src.queue.record") as capture:
        queue._queue_result(queue.youtube_ids[0], "pending", known, 1, 2)
    row = log.event("scanned", **capture.call_args.kwargs)
    assert row["outcome"] == "Already in library"
    assert row["media"] == "Example" and row["count"] == 0


def test_backup_stages(tmp_path):
    """Check resulting ZIP and named export with real archive writes."""
    from zipfile import ZipFile

    from appsettings.src.backup import ElasticBackup

    backup = ElasticBackup.__new__(ElasticBackup)
    backup.task = object()
    backup.timestamp = "20261226"
    backup.reason = "manual"
    backup.index_config = [{"index_name": "video"}]
    backup.CACHE_DIR = str(tmp_path)
    backup.BACKUP_DIR = str(tmp_path / "backup")
    (tmp_path / "backup").mkdir()
    (tmp_path / "backup/es_video_1.json").write_text("test")
    with (
        patch("appsettings.src.backup.record") as capture,
        patch.object(backup, "index_exists", return_value=True),
        patch.object(backup, "_get_total", return_value=1),
        patch("appsettings.src.backup.IndexPaginate") as pager,
    ):
        backup.task = MagicMock()

        def export_page():
            docs = [{"_id": "new", "_index": "ta_video_v1", "_source": {}}]
            pager.call_args.kwargs["callback"](docs, "ta_video").run()
            return docs

        pager.return_value.get_results.side_effect = export_page
        backup.backup_all_indexes()
    assert [c.args[1] for c in capture.call_args_list] == [
        "export",
        "exported",
        "compress",
        "backup",
    ]
    archive = capture.call_args.kwargs
    path = tmp_path / "backup" / archive["filename"]
    assert archive["size"] == path.stat().st_size
    with ZipFile(path) as zip_file:
        [member] = zip_file.namelist()
        assert member.startswith("es_video-") and member.endswith("-0.json")
        assert b'"_id": "new"' in zip_file.read(member)
    assert (tmp_path / "backup/es_video_1.json").read_text() == "test"


def test_pacing():
    """Expose the actual interval selected without adding a second sleep."""
    from common.src.helper import rand_sleep

    notify = MagicMock()
    with (
        patch("common.src.helper.random.randrange", return_value=13),
        patch("common.src.helper.sleep") as sleep,
    ):
        rand_sleep({"downloads": {"sleep_interval": 10}}, notify)
        rand_sleep({"downloads": {}}, notify)
    notify.assert_called_once_with(seconds=13)
    sleep.assert_called_once_with(13)
    assert log.event("pacing", seconds=13)["seconds"] == 13


@patch.object(log, "ElasticWrap")
@patch.object(log, "connection")
def test_legacy_video_titles(connection, elastic):
    """Resolve once, keep IDs and never invent a historical skip reason."""
    client = connection.return_value
    client.zrevrange.return_value = ["job"]
    pipe = client.pipeline.return_value
    pipe.execute.return_value = [
        {"id": "job"},
        [
            '{"stage":"scan","text":"Checking · YYs2FKzd9j4 · 1/5"}',
            '{"stage":"scanned","text":"Finished URL · YYs2FKzd9j4 · 1/5"}',
        ],
    ]
    elastic.return_value.get.return_value = (
        {
            "hits": {
                "hits": [
                    {
                        "_id": "YYs2FKzd9j4",
                        "_index": "ta_video",
                        "_source": {"title": "Volume"},
                    },
                    {
                        "_id": "YYs2FKzd9j4",
                        "_index": "ta_download",
                        "_source": {"title": "Older"},
                    },
                ]
            }
        },
        200,
    )
    rows = log.recent("job")["events"]
    elastic.assert_called_once_with("ta_video,ta_download/_search")
    elastic.return_value.get.assert_called_once_with(
        {
            "query": {"ids": {"values": ["YYs2FKzd9j4"]}},
            "size": 2,
            "_source": ["title"],
        },
        timeout=1,
        print_error=False,
    )
    for row in rows:
        assert row["media"] == "Volume" and row["item"] == "YYs2FKzd9j4"
        assert "Volume" in row["text"] and "YYs2FKzd9j4" in row["text"]
        assert "outcome" not in row
    pipe.rpush.assert_not_called()


@patch.object(log, "ElasticWrap")
def test_reuse_recorded_titles(elastic):
    """The usual path needs no lookups, even for multi-stage jobs."""
    rows = [
        log.event("fetch", item="YYs2FKzd9j4", media="Volume"),
        log.event("miss", item="YYs2FKzd9j4", reason="Timed out"),
        log.event("scan", item="UC" + "x" * 22),
    ]
    log._add_titles(rows)
    elastic.assert_not_called()
    assert rows[1]["media"] == "Volume" and "Timed out" in rows[1]["text"]
    assert "media" not in rows[2]


@patch.object(log, "ElasticWrap")
def test_missing_and_redacted_titles(elastic):
    """An unavailable index or unsafe title leaves the event readable."""
    rows = [log.event("scan", item="YYs2FKzd9j4")]
    elastic.return_value.get.return_value = (
        {
            "hits": {
                "hits": [
                    {
                        "_id": "YYs2FKzd9j4",
                        "_source": {"title": "https://example.org/?token=abc"},
                    }
                ]
            }
        },
        200,
    )
    log._add_titles(rows)
    assert "media" not in rows[0]
    elastic.return_value.get.side_effect = log.RequestException()
    log._add_titles(rows)
    assert "media" not in rows[0]


def test_handled_download_failure_is_not_reported_as_saved():
    """A successful worker callback can still have a failed download."""
    from task.tasks import BaseTask

    task = SimpleNamespace(
        name="download_pending",
        request=SimpleNamespace(cv_failure="Private video"),
    )
    message = {"api_stop": True}
    BaseTask._completion_message(task, message, None)
    assert message == {
        "api_stop": False,
        "level": "error",
        "messages": ["Video not saved · Private video"],
    }


@patch.object(log, "connection")
def test_live_video_count_does_not_displace_source_events(connection):
    pipe = connection.return_value.pipeline.return_value
    key = log.ROOT + "run:demo"
    log.record_id(
        "demo",
        "update_subscribed",
        "metadata",
        current=43,
        total=100,
        flat=True,
    )
    data = pipe.hset.call_args.kwargs["mapping"]
    assert (data["video"], data["video_total"], data["scan_mode"]) == (
        43,
        100,
        "Fast add",
    )
    assert "percent" not in data and "detail" not in data
    pipe.rpush.assert_not_called()
    log.record_id(
        "demo",
        "update_subscribed",
        "scan_backoff",
        seconds=32,
        current=1,
        total=3,
    )
    pipe.hincrby.assert_any_call(key, "retry", 1)
    data = pipe.hset.call_args.kwargs["mapping"]
    assert data["retry_at"] == data["updated"] + 32
    assert "percent" not in data and "detail" not in data
    log.record_id("demo", "update_subscribed", "scanned", current=9, total=128)
    assert pipe.hset.call_args.kwargs["mapping"]["video"] == ""
    log.record_id("demo", "update_subscribed", "scan_aborted", seconds=600)
    pipe.hincrby.assert_any_call(key, "issues", 1)
    assert "600s" in pipe.hset.call_args.args[-1]


def test_source_labels_are_allowlisted():
    assert log.event("scan", tab="streams")["tab"] == "Streams"
    assert "private" not in str(log.event("scan", tab="private"))
