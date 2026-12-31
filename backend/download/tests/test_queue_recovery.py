"""Exercise queue ingestion and replay against a small in-memory catalog."""

# flake8: noqa: E402
import json
import os
from types import SimpleNamespace
from unittest.mock import Mock, patch

import django
import pytest

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()

from channel.models import VideoExclusion
from channel.src import admission
from channel.src.remote_query import ScanUnavailable
from download.src import queue

pytestmark = pytest.mark.django_db


def metadata(vid, **values):
    return {
        "id": vid,
        "title": "Title " + vid,
        "channel": "Creator",
        "channel_id": "creator",
        "duration": 600,
        "thumbnail": "image",
        **values,
    }


def entry(vid, **values):
    return {"type": "video", "url": vid, "vid_type": "videos", **values}


@pytest.fixture
def catalog(monkeypatch):
    """Persist accepted writes between jobs, including partial bulk success."""
    rows = {
        "ta_video": [{"youtube_id": "saved"}],
        "ta_download": [
            {
                "youtube_id": "pending",
                "status": "pending",
                "channel_id": "creator",
            },
            {
                "youtube_id": "ignored",
                "status": "ignore",
                "channel_id": "creator",
            },
        ],
    }
    store = SimpleNamespace(
        rows=rows,
        failed=set(),
        writes=[],
        log=Mock(),
        task=Mock(),
        video=Mock(),
        playlist=Mock(),
        channel=Mock(),
        thumbs=Mock(),
        priority=Mock(),
    )
    store.task.is_stopped.return_value = False
    store.video.side_effect = lambda youtube_id: Mock(
        youtube_meta=metadata(youtube_id)
    )
    store.channel.return_value.json_data = {
        "channel_id": "creator",
        "channel_name": "Creator",
        "channel_overwrites": {"download_format": "best"},
    }
    store.playlist.return_value.json_data = {"playlist_name": "Series"}
    store.playlist.return_value.youtube_meta = {
        "entries": [metadata("one"), metadata("two")],
        "channel": "Owner",
    }

    def post(path, body, ndjson):
        assert ndjson and body.endswith("\n")
        lines = [json.loads(line) for line in body.splitlines() if line]
        items = []
        for action, row in zip(lines[::2], lines[1::2], strict=True):
            vid = row["youtube_id"]
            assert action == {"index": {"_index": "ta_download", "_id": vid}}
            store.writes.append((path, vid))
            result = {"_id": vid, "status": 201}
            if vid in store.failed:
                result.update(status=429, error="busy")
            else:
                rows["ta_download"].append(row)
            items.append({"index": result})
        return {
            "items": items,
            "errors": any("error" in i["index"] for i in items),
        }, 200

    def index(name, query):
        return Mock(get_results=lambda: list(rows[name]))

    def elastic(path):
        return Mock(post=lambda body, ndjson: post(path, body, ndjson))

    monkeypatch.setattr(queue, "IndexPaginate", index)
    monkeypatch.setattr(queue, "ElasticWrap", elastic)
    monkeypatch.setattr(
        queue, "AppConfig", lambda: SimpleNamespace(config={"downloads": {}})
    )
    indexed = store.channel.return_value.json_data.copy()
    monkeypatch.setattr(
        queue, "get_channels", lambda subscribed_only: [indexed]
    )
    monkeypatch.setattr(queue, "YoutubeVideo", store.video)
    monkeypatch.setattr(queue, "YoutubeChannel", store.channel)
    monkeypatch.setattr(queue, "YoutubePlaylist", store.playlist)
    monkeypatch.setattr(queue, "ThumbManager", store.thumbs)
    monkeypatch.setattr(queue, "PendingInteract", store.priority)
    monkeypatch.setattr(queue, "record", store.log)
    monkeypatch.setattr(admission, "limits", lambda: {})
    VideoExclusion.objects.create(channel_id="creator", video_id="excluded")
    return store


def test_replay_after_partial_bulk_failure(catalog):
    """Only retry the rejected item when the same playlist returns."""
    playlist = entry("series", type="playlist")
    catalog.failed.add("two")

    def scan():
        return queue.PendingList(
            [playlist], task=catalog.task, flat=True
        ).parse_url_list()

    assert scan() == 1
    assert catalog.rows["ta_download"][-1]["youtube_id"] == "one"
    assert any(
        "Failed Videos: two" in c.kwargs["message_lines"]
        for c in catalog.task.send_progress.call_args_list
    )
    catalog.failed.clear()
    assert scan() == 1
    assert scan() == 0
    assert [vid for _, vid in catalog.writes] == ["one", "two", "two"]


def test_known_items_are_skipped_and_priority_does_not_requeue(catalog):
    ids = ["ignored", "pending", "saved", "excluded", "new"]
    scan = queue.PendingList(
        [entry(i) for i in ids], task=catalog.task, auto_start=True
    )
    assert scan.parse_url_list() == 1
    catalog.priority.assert_called_once_with(
        youtube_id="pending", status="priority"
    )
    catalog.priority.return_value.update_status.assert_called_once_with()
    catalog.video.assert_called_once_with(youtube_id="new")
    assert scan.video_overwrites == {"pending": {"download_format": "best"}}
    added = catalog.rows["ta_download"][-1]
    assert added["channel_indexed"] and added["auto_start"]
    assert added["status"] == "pending"
    assert [
        c.kwargs["outcome"]
        for c in catalog.log.call_args_list
        if c.args[1] == "scanned"
    ] == [
        "ignored",
        "priority",
        "library",
        "excluded",
        "added",
    ]


def test_repeated_inputs_do_not_overwrite_newly_queued_work(catalog):
    entries = [entry("one"), entry("series", type="playlist"), entry("two")]
    assert queue.PendingList(entries, flat=True).parse_url_list() == 2
    assert [vid for _, vid in catalog.writes] == ["one", "two"]


def test_manual_force_keeps_pending_and_ignored_work(catalog):
    entries = [entry(i) for i in ("saved", "pending", "ignored", "excluded")]
    assert queue.PendingList(entries, force=True).parse_url_list() == 1
    assert catalog.writes == [("_bulk", "saved")]


@pytest.mark.parametrize("limit", [0, 1])
def test_capacity_enforced_before_refresh(catalog, limit):
    with (
        patch.object(admission, "limits", return_value={"creator": 2}),
        patch.object(admission, "capacity", return_value=limit),
    ):
        added = queue.PendingList(
            [entry("series", type="playlist")], task=catalog.task, flat=True
        ).parse_url_list()
    assert added == limit
    assert catalog.writes == [("_bulk?refresh=true", "one")] * limit
    assert catalog.log.call_args.kwargs["outcome"] == (
        "added" if limit else "limited"
    )


def test_stop_then_resume_channel_scan(catalog):
    channel = entry("creator", type="channel", limit=4)
    data = [
        {"id": key, "title": key, "duration": 300}
        for key in ("saved", "a", "b", "c")
    ]
    catalog.task.is_stopped.side_effect = [False, False, True, True]
    with patch.object(queue, "get_last_channel_videos", return_value=data):
        first = queue.PendingList([channel], task=catalog.task, flat=True)
        assert first.parse_url_list() == 1
        assert catalog.rows["ta_download"][-1]["channel_name"] == "Creator"
        catalog.task.is_stopped.side_effect = None
        second = queue.PendingList([channel], task=catalog.task, flat=True)
        assert second.parse_url_list() == 2
    assert [vid for _, vid in catalog.writes] == ["a", "b", "c"]


@pytest.mark.parametrize(
    "result", [ScanUnavailable("timeout"), [], [metadata("new")]]
)
def test_unavailable_channel_preserves_queue(catalog, result):
    catalog.channel.return_value.json_data = None
    with patch.object(queue, "get_last_channel_videos", side_effect=[result]):
        assert not queue.PendingList(
            [entry("creator", type="channel")]
        ).parse_url_list()
    assert not catalog.writes


@pytest.mark.parametrize(
    "data",
    [
        None,
        {"id": "new"},
        metadata("redirect"),
        metadata("new", live_status="is_live"),
        metadata("new", live_status="is_upcoming"),
        metadata("new", title=""),
        metadata("new", channel_id="wrong"),
    ],
)
def test_unusable_metadata_never_enters_queue(catalog, data):
    catalog.video.side_effect = None
    catalog.video.return_value.youtube_meta = data
    item = entry("new", expected_channel="creator")
    assert not queue.PendingList([item], task=catalog.task).parse_url_list()
    assert not catalog.writes


def test_playlist_limit_falls_back_to_actual_uploader(catalog):
    catalog.playlist.return_value.youtube_meta["entries"][0].pop("channel_id")
    item = entry("series", type="playlist", limit=1)
    assert queue.PendingList([item], flat=True).parse_url_list("ignore") == 1
    row = catalog.rows["ta_download"][-1]
    assert (row["channel_name"], row["status"]) == ("Creator", "ignore")
    catalog.video.assert_called_once_with(youtube_id="one")


def test_partial_failure_retries_only_rejected_id_in_same_scan(catalog):
    catalog.failed.add("two")

    def retry(youtube_id):
        assert youtube_id == "two"
        catalog.failed.clear()
        return Mock(youtube_meta=metadata(youtube_id))

    catalog.video.side_effect = retry
    entries = [entry("series", type="playlist"), entry("one"), entry("two")]
    assert queue.PendingList(entries, flat=True).parse_url_list() == 2
    assert [vid for _, vid in catalog.writes] == ["one", "two", "two"]


def test_failed_batch_does_not_mark_item_saved(catalog):
    pending = queue.PendingList(
        [entry("new"), entry("new")], task=catalog.task
    )
    with patch.object(queue, "ElasticWrap") as es:
        es.return_value.post.side_effect = [({}, 503), ({}, 201)]
        assert pending.parse_url_list() == 1
        assert es.return_value.post.call_count == 2
    assert any(
        c.kwargs.get("level") == "error"
        for c in catalog.task.send_progress.call_args_list
    )


def test_playlist_metadata_missing_leaves_queued_items_alone(catalog):
    catalog.playlist.return_value.youtube_meta = None
    assert not queue.PendingList(
        [entry("series", type="playlist")]
    ).parse_url_list()
    assert not catalog.writes


def test_policy_scan_keeps_matches_from_the_requested_channel(catalog):
    channel = entry(
        "creator",
        type="channel",
        limit=10,
        vid_type=queue.VideoTypeEnum.VIDEOS,
    )
    scan = queue.PendingList([channel], task=catalog.task, flat=True)
    scan.channel_scan = True
    rules = {"schedule": {"mode": "daily"}}
    book = {"links": {"creator": {"profile": "test"}}}
    items = [
        metadata("wrong", channel_id="other", vid_type="videos"),
        metadata("right", vid_type="videos"),
    ]
    with (
        patch("channel.src.policies.read_book", return_value=book),
        patch("channel.src.policies.scan_rules", return_value=rules),
        patch("channel.src.selection.discover", return_value=(items, items)),
    ):
        assert scan.parse_url_list() == 1
    assert catalog.writes == [("_bulk", "right")]


@pytest.mark.parametrize(
    "fields, expected",
    [
        ({"timestamp": 123}, 123),
        ({"timestamp": 123.7}, 123),
        ({"timestamp": "1.23e2"}, 123),
        ({"timestamp": "bad", "upload_date": "19700102"}, 86400),
        ({"upload_date": "invalid"}, None),
    ],
)
def test_published_time_falls_back_to_local_upload_date(
    fields, expected, monkeypatch
):
    """Keep ordering stable for timestamps supplied in different formats."""
    monkeypatch.setattr(queue.EnvironmentSettings, "TZ", "UTC")
    assert (
        queue.PendingList._extract_published({"id": "new", **fields})
        == expected
    )


@pytest.mark.parametrize(
    "fields,short,kind",
    [
        ({"live_status": "was_live"}, False, "streams"),
        ({"width": 600, "height": 400}, False, "videos"),
        ({"duration": 181}, False, "videos"),
        ({"duration": 45}, True, "shorts"),
        ({"duration": 45}, False, "videos"),
    ],
)
def test_flat_metadata_classification(catalog, fields, short, kind):
    video = metadata(
        "new", thumbnails=[{"url": "small"}, {"url": "large"}], **fields
    )
    video.pop("thumbnail")
    catalog.playlist.return_value.youtube_meta["entries"] = [video]
    with patch.object(queue, "is_shorts", return_value=short) as probe:
        assert (
            queue.PendingList(
                [entry("series", type="playlist")], flat=True
            ).parse_url_list()
            == 1
        )
    row = catalog.rows["ta_download"][-1]
    assert (row["vid_type"], row["vid_thumb_url"]) == (kind, "large")
    assert probe.called == (fields.get("duration") == 45)


@pytest.mark.parametrize("status", ["pending", "ignore"])
def test_duplicate_playlist_entries_write_once_and_repeat_scan_is_empty(
    catalog, status
):
    catalog.playlist.return_value.youtube_meta["entries"] = [
        metadata("same")
    ] * 2
    pending = queue.PendingList([entry("series", type="playlist")], flat=True)
    assert pending.parse_url_list(status) == 1
    assert pending.parse_url_list(status) == 0
    assert catalog.writes == [("_bulk", "same")]


@pytest.mark.parametrize("flat", [True, False])
@pytest.mark.parametrize("kind", ["channel", "playlist"])
def test_discovery_avoids_known_access_denials(catalog, flat, kind):
    items = [
        metadata("priv", availability="private"),
        metadata("member", availability="subscriber_only"),
        metadata("premium", availability="premium_only"),
        {"id": "placeholder", "title": "[Private video]"},
        metadata("visible", availability="public"),
        metadata("unknown"),
    ]
    catalog.playlist.return_value.youtube_meta["entries"] = items
    job = entry("creator", type=kind, limit=10)
    with patch.object(queue, "get_last_channel_videos", return_value=items):
        pending = queue.PendingList([job], auto_start=True, flat=flat)
        assert pending.parse_url_list() == 2
    assert [v for _, v in catalog.writes] == ["visible", "unknown"]
    assert catalog.video.call_count == (0 if flat else 2)


def test_playlist_membership_is_per_uploader(catalog):
    items = [
        metadata("allowed", availability="subscriber_only"),
        metadata("other", channel_id="other", availability="subscriber_only"),
        metadata("private", availability="private"),
        metadata("unknown", channel_id=None, availability="subscriber_only"),
    ]
    catalog.playlist.return_value.youtube_meta["entries"] = items
    book = {"links": {"creator": {"overrides": {"members": True}}}}
    with patch("channel.src.policies.read_book", return_value=book) as read:
        job = queue.PendingList([entry("series", type="playlist")], flat=True)
        assert job.parse_url_list() == 1
        read.assert_called_once()
    assert [v for _, v in catalog.writes] == ["allowed"]
    catalog.video.assert_not_called()


def test_full_metadata_can_stop_discovery_but_not_direct_retry(catalog):
    catalog.video.side_effect = lambda youtube_id: Mock(
        youtube_meta=metadata(youtube_id, availability="subscriber_only")
    )
    playlist = entry("series", type="playlist")
    assert queue.PendingList([playlist]).parse_url_list() == 0
    catalog.thumbs.assert_not_called()
    assert queue.PendingList([entry("one")]).parse_url_list() == 1
    assert [v for _, v in catalog.writes] == ["one"]


def test_next_scan_picks_up_membership_change(catalog):
    catalog.playlist.return_value.youtube_meta["entries"] = [
        metadata("member", availability="subscriber_only")
    ]
    scan = queue.PendingList([entry("series", type="playlist")], flat=True)
    enabled = {"links": {"creator": {"overrides": {"members": True}}}}
    books = [{"links": {}}, enabled, enabled]
    with patch("channel.src.policies.read_book", side_effect=books):
        assert scan.parse_url_list() == 0
        assert scan.parse_url_list() == 1
        assert scan.parse_url_list() == 0
    assert [v for _, v in catalog.writes] == ["member"]


@pytest.mark.parametrize("kind", ["playlist", "channel"])
def test_pause_flushes_partial_source_and_resume_skips_admitted_items(
    catalog, kind
):
    from download.src import scan_state

    source = entry("creator", type=kind, limit=2)
    data = [metadata("one"), metadata("two")]
    progress = scan_state.ScanProgress.claim("first", False)
    first = queue.PendingList([source], task=catalog.task, flat=True)
    first.scan_progress = progress
    first._notify_add = Mock(
        side_effect=lambda **kwargs: scan_state.pause("first")
    )
    with patch.object(queue, "get_last_channel_videos", return_value=data):
        with pytest.raises(scan_state.ScanPaused):
            first.parse_url_list()
        assert [vid for _, vid in catalog.writes] == ["one"]
        assert scan_state.current() == {
            "phase": "paused",
            "job": "first",
            "completed": 0,
            "added": 1,
        }
        assert scan_state.resume("first", Mock())
        second = queue.PendingList([source], task=catalog.task, flat=True)
        second.scan_progress = scan_state.ScanProgress.claim(
            scan_state.current()["job"], True
        )
        assert second.parse_url_list() == 1
        assert [vid for _, vid in catalog.writes] == ["one", "two"]
        assert scan_state.current()["completed"] == 1
        assert scan_state.current()["added"] == 2
        assert second.parse_url_list() == 0
        assert [vid for _, vid in catalog.writes] == ["one", "two"]


def test_flat_subscription_batch_has_no_per_video_fetch_or_transfer_sleep(
    catalog,
):
    from download.src import scan_pacing

    rows = [metadata(f"item{i}") for i in range(100)]
    batch = queue.PendingList(
        [entry("creator", type="channel", limit=100)],
        task=catalog.task,
        flat=True,
    )
    with (
        patch.object(queue, "get_last_channel_videos", return_value=rows),
        patch.object(queue, "rand_sleep") as sleep,
        patch.object(scan_pacing, "record") as events,
        scan_pacing.subscription_requests(catalog.task),
    ):
        assert batch.parse_url_list() == 100
        assert len(catalog.writes) == 100
        assert batch.parse_url_list() == 0
        assert len(catalog.writes) == 100
        assert events.call_args.kwargs == {
            "current": 100,
            "total": 100,
            "flat": True,
        }
        catalog.video.assert_not_called()
        sleep.assert_not_called()
    with patch.object(queue, "rand_sleep") as sleep:
        queue.PendingList([entry("manual")], flat=True).parse_url_list()
        # Direct video requests retain their two existing pacing points.
        assert sleep.call_count == 2
        assert "before_sleep" in sleep.call_args.kwargs


@pytest.mark.parametrize("policy", [False, True])
def test_removed_channel_skips_other_tabs_without_archival_changes(
    catalog, policy
):
    cid = "UC" + "a" * 22
    other = "UC" + "b" * 22
    rows = [
        entry(key, type="channel", limit=10, vid_type=queue.VideoTypeEnum(tab))
        for key, tab in [(cid, "videos"), (cid, "shorts"), (other, "videos")]
    ]
    scan = queue.PendingList(rows, task=catalog.task, flat=True)
    scan.channel_scan = True
    before = json.dumps(catalog.rows)
    book = {"links": {cid: {"profile": "test"}} if policy else {}}
    rules = {"schedule": {"mode": "daily"}, "videos": True, "shorts": True}
    error = (
        "ERROR: [youtube:tab] "
        + cid
        + ": YouTube said: This channel was removed because it violated our Community Guidelines."
    )
    with (
        patch("channel.src.policies.read_book", return_value=book),
        patch("channel.src.policies.scan_rules", return_value=rules),
        patch("channel.src.remote_query.YtWrap") as wrapper,
        patch(
            "channel.src.remote_query.ElasticWrap.post", return_value=({}, 200)
        ) as post,
    ):
        extract = wrapper.return_value.extract
        extract.side_effect = [(None, error), ({"entries": []}, None)]
        assert scan.parse_url_list() == 0
        assert [c.args[0] for c in extract.call_args_list] == [
            f"https://www.youtube.com/channel/{key}/videos"
            for key in (cid, other)
        ]
        post.assert_called_once_with({"doc": {"channel_scan_suspended": True}})
    assert json.dumps(catalog.rows) == before
    assert not catalog.writes
    assert [
        c.kwargs["item"]
        for c in catalog.log.call_args_list
        if c.args[1] == "channel_removed"
    ] == [cid]
