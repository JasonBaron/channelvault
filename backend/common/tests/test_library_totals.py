"""Keep aggregate counts distinct and scope bulk watched updates."""

import os
from unittest.mock import Mock

import django
import pytest

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()


from common.src import watched  # noqa: E402
from stats.src import aggs  # noqa: E402


@pytest.fixture
def result(monkeypatch):
    elastic = Mock()
    monkeypatch.setattr(aggs, "ElasticWrap", elastic)
    data = {}
    elastic.return_value.get.return_value = ({"aggregations": data}, 200)
    return data


@pytest.mark.parametrize(
    "agg",
    [
        aggs.Video,
        aggs.Channel,
        aggs.Playlist,
        aggs.Download,
        aggs.WatchProgress,
        aggs.DownloadHist,
        lambda: aggs.BiggestChannel("duration"),
    ],
)
def test_missing_aggregations_are_not_zero_counts(result, agg):
    assert agg().process() is None


@pytest.mark.parametrize(
    "kind,agg", [("channel", aggs.Channel), ("playlist", aggs.Playlist)]
)
def test_active_and_subscribed_are_independent(result, kind, agg):
    result[kind + "_count"] = {"value": 10}
    result[kind + "_active"] = {
        "buckets": [{"key_as_string": "true", "doc_count": 7}]
    }
    result[kind + "_subscribed"] = {
        "buckets": [{"key_as_string": "true", "doc_count": 3}]
    }
    assert agg().process() == {
        "doc_count": 10,
        "active_true": 7,
        "subscribed_true": 3,
    }


def test_queue_type_counts_exclude_ignored_items(result):
    result.update(
        attention={"doc_count": 1},
        status={
            "buckets": [
                {"key": "pending", "doc_count": 4},
                {"key": "ignore", "doc_count": 3},
            ]
        },
        video_type={
            "type_pending": {"buckets": [{"key": "shorts", "doc_count": 2}]}
        },
    )
    assert aggs.Download().process() == {
        "pending": 4,
        "ignore": 3,
        "attention": 1,
        "pending_shorts": 2,
    }


def test_download_history_preserves_empty_days_and_exact_bytes(result):
    history = aggs.DownloadHist()
    result[history.name] = {
        "buckets": [
            {
                "doc_count": i,
                "key_as_string": str(i),
                "media_size": {"value": i * 2**34},
            }
            for i in (0, 1)
        ]
    }
    assert history.process() == [
        {"date": "0", "count": 0, "media_size": 0},
        {"date": "1", "count": 1, "media_size": 2**34},
    ]


@pytest.fixture
def bulk(monkeypatch):
    es = Mock()
    cache = Mock()
    monkeypatch.setattr(watched, "ElasticWrap", es)
    monkeypatch.setattr(watched, "RedisArchivist", lambda: cache)
    cache.list_keys.return_value = ["42:progress:one", "42:progress:other"]
    es.return_value.put.return_value = ({}, 200)
    return es, cache


@pytest.mark.parametrize(
    "outcome",
    [
        ({}, 200),
        ({}, 500),
        ({"timed_out": True}, 200),
        ({"failures": ["partial"]}, 200),
    ],
)
def test_channel_update_always_removes_pipeline(monkeypatch, bulk, outcome):
    es, cache = bulk
    cid = "UC" + "1" * 22
    channel = Mock()
    channel.return_value.get_channel_videos.return_value = [
        {"youtube_id": "one"}
    ]
    monkeypatch.setattr("channel.src.index.YoutubeChannel", channel)
    es.return_value.post.return_value = outcome
    update = watched.WatchState(cid, True, 42)
    if outcome == ({}, 200):
        update.change()
    else:
        with pytest.raises(ValueError, match="Failed to update"):
            update.change()
    es.assert_called_with(update.pipeline)
    es.return_value.delete.assert_called_once_with()
    terms = es.return_value.post.call_args.args[0]["query"]["bool"]["must"]
    assert terms == [
        {"term": {"channel.channel_id": {"value": cid}}},
        {"term": {"player.watched": {"value": False}}},
    ]
    cache.list_keys.assert_called_once_with("42:progress")
    cache.del_message.assert_called_once_with("42:progress:one")


def test_playlist_scope_uses_one_deduplicated_snapshot(monkeypatch, bulk):
    es, cache = bulk
    playlist = Mock()
    monkeypatch.setattr("playlist.src.index.YoutubePlaylist", playlist)
    playlist.return_value.json_data = None
    update = watched.WatchState("TA_playlist_local", False, 42)
    update.change()
    es.assert_not_called()
    cache.del_message.assert_not_called()
    playlist.return_value.json_data = {
        "playlist_entries": [
            {"youtube_id": key} for key in ("one", "two", "one", None)
        ]
    }
    es.return_value.post.return_value = ({}, 200)
    update.change()
    terms = es.return_value.post.call_args.args[0]["query"]["bool"]["must"]
    assert terms[0] == {"ids": {"values": ["one", "two"]}}
    cache.del_message.assert_called_once_with("42:progress:one")
