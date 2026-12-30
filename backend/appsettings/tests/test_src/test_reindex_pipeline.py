"""Check refresh scope, queue reporting and metadata preserved by reindexing."""

# flake8: noqa: E402
import json
import os
from collections import defaultdict
from datetime import datetime
from unittest.mock import Mock, call, patch

import django
import pytest

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()

from appsettings.src import reindex as ri


@pytest.fixture
def queues(monkeypatch):
    config = {"downloads": {"cookie_import": False}}
    monkeypatch.setattr(ri, "AppConfig", lambda: Mock(config=config))
    monkeypatch.setattr(ri, "record", Mock())
    by_name = defaultdict(Mock)
    monkeypatch.setattr(
        ri, "RedisQueue", lambda queue_name: by_name[queue_name]
    )
    return by_name


@pytest.mark.parametrize("expand", [True, False])
def test_manual_targets_only_selected_parents_and_optional_members(
    queues, expand
):
    request = ri.ReindexManual(extract_videos=expand)
    with patch.object(ri, "IndexPaginate") as read:
        read.return_value.get_results.side_effect = [
            [{"youtube_id": "member"}],
            [],
        ]
        request.extract_data(
            {"channel": ["c"], "playlist": ["p"], "video": ["v"]}
        )
        assert read.call_count == 2 * int(expand)
        if expand:
            terms = [c.args[1]["query"]["term"] for c in read.call_args_list]
            assert terms == [
                {"channel.channel_id": {"value": "c"}},
                {"playlist.keyword": {"value": "p"}},
            ]
    queues["reindex:ta_channel"].add_list.assert_called_once_with(["c"])
    queues["reindex:ta_playlist"].add_list.assert_called_once_with(["p"])
    assert queues["reindex:ta_video"].add_list.call_args_list == (
        [call(["member"])] if expand else []
    ) + [call(["v"])]
    with pytest.raises(ValueError):
        request.extract_data({"unsupported": []})


def test_scheduled_refresh_only_enqueues_active_stale_documents(queues):
    job = ri.ReindexPopulate()
    with patch.object(ri.CustomPeriodicTask.objects, "get") as task:
        task.side_effect = ri.CustomPeriodicTask.DoesNotExist
        job.get_interval()
        assert job.interval == 90
        task.side_effect = None
        task.return_value.task_config = {"days": 10}
        job.get_interval()
    assert job._get_daily_should(1000000) == 9999
    with (
        patch.object(ri, "IndexPaginate") as count,
        patch.object(ri, "ElasticWrap") as es,
    ):
        count.return_value.get_results.return_value = range(40)
        es.return_value.get.side_effect = [
            ({"hits": {"hits": [{"_id": i}]}}, 200) for i in ("v", "c", "p")
        ]
        job.add_outdated()
    for n, (kind, identifier, active, refresh) in enumerate(
        [
            ("video", "v", "active", "vid_last_refresh"),
            ("channel", "c", "channel_active", "channel_last_refresh"),
            ("playlist", "p", "playlist_active", "playlist_last_refresh"),
        ]
    ):
        assert count.call_args_list[n].args[0] == "ta_" + kind
        assert es.call_args_list[n] == call(f"ta_{kind}/_search")
        body = es.return_value.get.call_args_list[n].kwargs["data"]
        assert body["size"] == 6
        assert body["sort"] == [{refresh: {"order": "asc"}}]
        assert body["query"]["bool"]["must"] == [
            {"match": {active: True}},
            {"range": {refresh: {"lte": str(job.now - 864000)}}},
        ]
        queues["reindex:ta_" + kind].add_list.assert_called_once_with(
            [identifier]
        )


def test_recent_refresh_preserves_result_order_and_ignores_empty_page(queues):
    job = ri.ReindexPopulate()
    hits = [{"_source": {"youtube_id": k}} for k in ("new", "older")]
    with patch.object(ri, "ElasticWrap") as es:
        es.return_value.get.side_effect = [
            ({"hits": {"hits": page}}, 200) for page in ([], hits)
        ]
        job.add_recent()
        job.add_recent()
    data = es.return_value.get.call_args.kwargs["data"]
    cutoff = datetime.fromtimestamp(job.now - 3 * 86400).date().isoformat()
    assert {"range": {"published": {"gte": cutoff}}} in data["query"]["bool"][
        "must"
    ]
    queues["reindex:ta_video"].add_list.assert_called_once_with(
        ["new", "older"]
    )


@pytest.mark.parametrize(
    "active,rank,state",
    [
        ("v", 0, "processing"),
        ("other", 0, "in_queue"),
        (None, None, "not_in_queue"),
    ],
)
def test_progress_distinguishes_active_from_rank_zero(
    queues, active, rank, state
):
    items = queues["reindex:ta_video"]
    items.get_all.return_value = ["v"]
    items.get_rank.return_value = rank
    with patch.object(ri, "RedisArchivist") as cache:
        cache.return_value.get_message_str.return_value = active
        result = ri.ReindexProgress("video", "v").get_progress()
    assert result == dict(
        id="v",
        queue_type="video",
        total_queued=1,
        state=state,
        queue_position=0 if state == "in_queue" else None,
    )


def test_global_progress(queues):
    for name in ["video", "channel", "playlist"]:
        queues["reindex:ta_" + name].get_all.return_value = []
    assert ri.ReindexProgress().get_progress()["state"] == "empty"
    queues["reindex:ta_playlist"].get_all.return_value = ["one", "two"]
    result = ri.ReindexProgress().get_progress()
    assert (result["state"], result["total_queued"]) == ("running", 2)
    with pytest.raises(ValueError):
        ri.ReindexProgress("unknown").get_progress()


def test_invalid_credentials_leave_queue_untouched(queues):
    worker = ri.Reindex()
    worker.config["downloads"]["cookie_import"] = True
    with patch.object(ri, "CookieHandler") as cookie:
        cookie.return_value.validate.return_value = False
        worker.reindex_all()
    assert not queues
    assert worker.build_message() == ""


def test_refresh_queue_marks_active_and_reports_previous_completed(queues):
    task = Mock()
    worker = ri.Reindex(task=task)
    for kind in ("video", "channel", "playlist"):
        q = queues["reindex:ta_" + kind]
        q.key = "reindex:ta_" + kind
        q.length.return_value = 1
        q.max_score.return_value = 1
        q.get_next.side_effect = [(kind, 1), (None, None)]
    with (
        patch.object(ri, "RedisArchivist") as cache,
        patch.object(worker, "reindex_single_video") as video,
        patch.object(worker, "_reindex_video_related") as related,
        patch.object(worker, "_reindex_single_channel") as channel,
        patch.object(worker, "_reindex_single_playlist") as playlist,
    ):
        worker.reindex_all()
    video.assert_called_once_with("video")
    related.assert_called_once_with(video.return_value)
    channel.assert_called_once_with(channel_id="channel")
    playlist.assert_called_once_with(playlist_id="playlist")
    assert [
        c.kwargs["progress"] for c in task.send_progress.call_args_list
    ] == [0, 0, 0]
    for kind in ("video", "channel", "playlist"):
        key = f"reindex:ta_{kind}:active"
        cache.return_value.set_message.assert_any_call(
            key=key, message=kind, expire=300
        )
        cache.return_value.del_message.assert_any_call(key=key)


@pytest.mark.parametrize(
    "kind,active", [("custom", True), ("regular", False), ("regular", True)]
)
def test_custom_lists_never_refresh_from_provider(queues, kind, active):
    worker = ri.Reindex()
    with patch.object(ri, "YoutubePlaylist") as factory:
        playlist = factory.return_value
        playlist.json_data = {"playlist_type": kind}
        playlist.update_playlist.return_value = active
        worker._reindex_single_playlist("p")
    assert playlist.update_playlist.called == (kind != "custom")
    assert playlist.deactivate.called == (kind != "custom" and not active)
    assert worker.processed["playlists"] == int(kind != "custom" and active)


@pytest.mark.parametrize("accessible", [True, False])
def test_channel_refresh_preserves_subscriptions_and_local_overrides(
    queues, accessible
):
    worker = ri.Reindex()
    old = {
        "channel_subscribed": True,
        "channel_overwrites": {"subscriptions_channel_size": 5},
    }
    with (
        patch.object(ri, "YoutubeChannel") as factory,
        patch.object(ri, "ChannelFullScan") as rescan,
    ):
        channel = factory.return_value
        channel.json_data = old.copy()
        channel.youtube_meta = {"name": "new"} if accessible else None
        channel.process_youtube_meta.side_effect = lambda: setattr(
            channel, "json_data", {"channel_name": "new"}
        )
        worker._reindex_single_channel("c")
    channel.sync_to_videos.assert_called_once()
    if accessible:
        assert channel.json_data == dict(old, channel_name="new")
        channel.upload_to_es.assert_called_once()
        rescan.return_value.scan.assert_called_once()
        assert worker.build_message() == "reindexed 1 channels"
    else:
        channel.deactivate.assert_called_once()
        channel.upload_to_es.assert_not_called()
        rescan.assert_not_called()


def test_full_scan_changes_only_mismatched_local_video_types(queues):
    local = [
        dict(youtube_id=v, vid_type="videos")
        for v in ["changed", "same", "gone"]
    ]
    remote = [
        dict(id="same", vid_type="videos"),
        dict(id="changed", vid_type="shorts"),
    ]
    with (
        patch.object(ri, "YoutubeChannel") as channel,
        patch.object(ri, "get_last_channel_videos", return_value=remote),
        patch.object(ri, "ElasticWrap") as es,
    ):
        channel.return_value.get_channel_videos.return_value = local
        es.return_value.post.return_value = ({}, 200)
        scan = ri.ChannelFullScan("c", {})
        scan.scan()
        local[0]["vid_type"] = "shorts"
        scan.scan()
    es.assert_called_once_with("_bulk")
    payload = es.return_value.post.call_args.kwargs["data"]
    assert [json.loads(line) for line in payload.splitlines() if line] == [
        {"update": {"_id": "changed", "_index": "ta_video"}},
        {"doc": {"vid_type": "shorts"}},
    ]


def test_invalid_scope_and_expired_cookie_block_provider_access(queues):
    task = Mock()
    worker = ri.Reindex(task=task)
    with patch.object(ri, "YoutubeVideo") as video:
        with pytest.raises(ValueError, match="Unknown video refresh"):
            worker.refresh_fields("v", "everything")
        worker.config["downloads"]["cookie_import"] = True
        with patch.object(ri, "CookieHandler") as auth:
            auth.return_value.validate.return_value = False
            with pytest.raises(ValueError, match="invalid cookies"):
                worker.refresh_fields("v", "details")
        ri.record.assert_called_once_with(task, "invalid_cookie")
        video.assert_not_called()


@pytest.mark.parametrize(
    "active,expected",
    [(False, "disabled"), (True, "Existing comments preserved")],
)
def test_comments_only_reports_unavailable_results(queues, active, expected):
    with (
        patch.object(ri, "Comments") as comments,
        patch.object(ri, "YoutubeVideo") as video,
    ):
        comments.return_value.is_activated = active
        comments.return_value.comments_format = []
        result = ri.Reindex(task=Mock()).refresh_fields("v", "comments")
        assert expected in result
        comments.return_value.reindex_comments.assert_called_once()
        video.assert_not_called()


@pytest.mark.parametrize(
    "document,meta,expected",
    [
        (None, None, "no longer in library"),
        ({"title": "local"}, {"id": "v"}, "No video details"),
        ({"title": "local"}, {"id": "other"}, "Could not verify"),
        ({"title": "local"}, {"id": "v", "title": "new"}, "Unable to save"),
    ],
)
def test_details_refresh_never_claims_an_unverified_write(
    queues, document, meta, expected
):
    with (
        patch.object(ri, "YoutubeVideo") as video,
        patch.object(ri, "ElasticWrap") as es,
    ):
        item = video.return_value
        item.json_data = document
        item.youtube_meta = meta
        es.return_value.post.return_value = ({}, 409)
        with pytest.raises(ValueError, match=expected):
            ri.Reindex(task=Mock()).refresh_fields("v", "details")
        if expected == "Unable to save":
            doc = es.return_value.post.call_args.kwargs["data"]["doc"]
            assert set(doc) == {"title", "vid_last_refresh"}
            assert doc["title"] == "new"
        else:
            es.assert_not_called()
        item.upload_to_es.assert_not_called()


def test_changed_channel_invalidates_extracted_metadata(queues):
    video = Mock(youtube_id="v")
    with patch.object(ri, "video_fields") as fields:
        fields.return_value = {"channel": {"channel_id": "changed"}}
        with pytest.raises(ValueError, match="Video changed"):
            ri.Reindex()._save_video(video, {"channel": {"channel_id": "c"}})
        video.upload_to_es.assert_not_called()


def test_related_metadata_reloads_counts_before_embedding(queues):
    manager = Mock()
    manager.video.youtube_id = "v"
    manager.video.json_data = {"vid_thumb_url": "thumb"}
    with (
        patch.object(ri, "ThumbManager", manager.thumbnails),
        patch.object(ri, "Comments", manager.comments),
    ):
        worker = ri.Reindex()
        worker._reindex_video_related(manager.video)
    assert manager.mock_calls == [
        call.thumbnails("v"),
        call.thumbnails().delete_video_thumb(),
        call.thumbnails().download_video_thumb("thumb"),
        call.comments("v", config=worker.config),
        call.comments().reindex_comments(),
        call.video.get_from_es(),
        call.video.embed_metadata(),
    ]


def test_removed_targets_are_not_recreated(queues):
    with (
        patch.object(ri, "YoutubeVideo") as video,
        patch.object(ri, "YoutubeChannel") as channel,
    ):
        video.return_value.json_data = None
        channel.return_value.json_data = None
        worker = ri.Reindex()
        assert worker.reindex_single_video("missing") is None
        worker._reindex_single_channel("missing")
        channel.return_value.get_from_youtube.assert_not_called()
        video.return_value.build_json.assert_not_called()
        assert sum(worker.processed.values()) == 0
