"""Playlist metadata cadence and discovery resume behavior."""

# flake8: noqa: E402
import os
from unittest.mock import Mock, call, patch

import django
import pytest

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()

from appsettings.serializers import AppConfigSerializer
from channel.src.index import YoutubeChannel
from playlist.src import refresh

NOW = 1800000000
SUB = "playlist_refresh_hours"
CHANNEL = "channel_playlist_refresh_hours"
CONFIG = {"subscriptions": {SUB: 2, CHANNEL: 24}}


@pytest.mark.parametrize("key", [SUB, CHANNEL])
@pytest.mark.parametrize("value", [None, 0, 2, 720, -1, 1.5, 721, "invalid"])
def test_setting_bounds_and_reset(key, value):
    change = {"subscriptions": {key: value}}
    serializer = AppConfigSerializer(data=change)
    if value in (None, 0, 2, 720):
        assert serializer.is_valid(), serializer.errors
        assert serializer.validated_data == change
    else:
        assert not serializer.is_valid()
        assert key in serializer.errors["subscriptions"]


@pytest.fixture
def catalog(monkeypatch):
    rows = {}
    monkeypatch.setattr(refresh, "time", lambda: NOW)

    def read(data):
        keys = data["query"]["terms"]["playlist_id"]
        assert len(keys) == data["size"] <= 500
        assert "playlist_entries" not in data["_source"]
        hits = [{"_source": rows[k]} for k in keys if k in rows]
        return {"hits": {"hits": hits}}, 200

    api = Mock()
    api.return_value.get.side_effect = read
    monkeypatch.setattr(refresh, "ElasticWrap", api)
    return rows, api


def row(key, age, subscribed=False):
    return {
        "playlist_id": key,
        "playlist_active": True,
        "playlist_last_refresh": NOW - age,
        "playlist_subscribed": subscribed,
    }


def test_recent_only_until_exact_boundary(catalog):
    rows, _ = catalog
    rows["sub"] = row("sub", 7200, True)
    rows["fresh"] = row("fresh", 7199, True)
    rows["channel"] = row("channel", 7200)
    rows["old"] = row("old", 86400)
    rows["future"] = row("future", -1)
    rows["bad"] = dict(row("bad", 0), playlist_last_refresh="invalid")
    rows["off"] = dict(row("off", 0), playlist_active=False)
    assert refresh.due_ids([*rows, "new", "new"], CONFIG) == [
        "sub",
        "old",
        "future",
        "bad",
        "off",
        "new",
    ]


def test_default_keeps_existing_behavior_without_extra_queries(catalog):
    _, api = catalog
    ids = ["p", "q", "p"]
    for config in ({}, {"subscriptions": {SUB: None, CHANNEL: 0}}):
        assert refresh.due_ids(ids, config) == ["p", "q"]
    api.assert_not_called()


def test_deduplication_precedes_bounded_reads(catalog):
    rows, api = catalog
    ids = [str(i) for i in range(1110)]
    rows["500"] = row("500", 0)
    assert refresh.due_ids(ids + ids, CONFIG) == ids[:500] + ids[501:]
    assert api.return_value.get.call_count == 3


def test_discovery_persists_only_due_ids_and_resumes_without_refilter(catalog):
    rows, api = catalog
    rows["cached"] = row("cached", 100)
    channel = object.__new__(YoutubeChannel)
    channel.youtube_id = "channel"
    channel.config = CONFIG
    channel.task = Mock()
    channel.task.request.id = "job"
    channel.task.is_stopped.return_value = False
    channel.get_from_es = Mock()
    channel.json_data = {"channel_name": "channel"}
    channel.get_all_playlists = Mock()
    channel.all_playlists = [(i, i) for i in ["a", "cached", "a", "b"]]
    channel._index_single_playlist = Mock()
    with (
        patch("channel.src.index.discovery.checkpoint") as save,
        patch("channel.src.index.rand_sleep") as delay,
    ):
        channel.index_channel_playlists({"next": 0})
        assert save.call_args_list == [
            call("channel", "job", ids=["a", "b"]),
            call("channel", "job", next=1),
            call("channel", "job", next=2),
        ]
        assert delay.call_count == 2
        rows["b"] = row("b", 0)
        channel.index_channel_playlists({"ids": ["a", "b"], "next": 1})
    channel.get_all_playlists.assert_called_once()
    api.return_value.get.assert_called_once()
    assert channel._index_single_playlist.call_args_list == [
        call("a"),
        call("b"),
        call("b"),
    ]


def test_failed_lookup_does_not_mark_work_complete(catalog):
    _, api = catalog
    api.return_value.get.side_effect = None
    api.return_value.get.return_value = ({}, 503)
    with pytest.raises(RuntimeError, match="playlist refresh times"):
        refresh.due_ids(["a"], CONFIG)
