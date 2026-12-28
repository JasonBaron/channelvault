"""Source dates, local video dates and refresh times stay distinct."""

# flake8: noqa: E402
import os
from unittest.mock import patch

import django
import pytest

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()

from appsettings.src.index_setup import ElasticIndex, MappingAction
from common.src.helper import get_mapping
from playlist import views
from playlist.serializers import PlaylistSerializer
from playlist.src.index import YoutubePlaylist
from requests.exceptions import Timeout


def source(**kwargs):
    obj = object.__new__(YoutubePlaylist)
    obj.youtube_id = "PLsample"
    obj.json_data = None
    obj.youtube_meta = dict(
        thumbnails=[{"url": "thumb"}],
        title="Title",
        channel="Creator",
        channel_id="UCsample",
        entries=[{"upload_date": "20121212"}],
        **kwargs
    )
    obj.process_youtube_meta()
    return obj


def test_source_dates_are_distinct_and_survive_partial_updates():
    obj = source(upload_date="20240229", modified_date="20261001")
    obj.youtube_meta.pop("upload_date")
    obj.youtube_meta["modified_date"] = "20261301"
    obj.process_youtube_meta()
    obj.json_data.update(
        playlist_entries=[],
        playlist_subscribed=False,
        playlist_sort_order="top",
    )
    data = PlaylistSerializer(obj.json_data).data
    assert data["playlist_published"] == "2024-02-29"
    assert data["playlist_updated"] == "2026-10-01"
    assert data["playlist_last_refresh"] != data["playlist_updated"]


def test_modified_date_is_not_creation_or_first_video():
    data = source(upload_date="20230229", modified_date="20261001").json_data
    assert "playlist_published" not in data
    assert data["playlist_updated"] == "2026-10-01"


def test_mapping_update_needs_no_rebuild():
    current = next(
        row["expected_map"]
        for row in get_mapping()
        if row["index_name"] == "playlist"
    )
    old = current.copy()
    for name in ("playlist_published", "playlist_updated"):
        assert old.pop(name)["format"] == "strict_date"
    with patch.object(
        ElasticIndex,
        "index_exists",
        return_value=(True, {"mappings": {"properties": old}}),
    ):
        assert ElasticIndex("playlist", current).validate() == (
            MappingAction.PUT_MAPPING,
            set(),
        )


def test_date_ranges_batched_and_scoped_to_saved_members():
    entries = [
        {"youtube_id": "a", "downloaded": True},
        {"youtube_id": "b", "downloaded": False},
    ]
    rows = [
        {"playlist_entries": entries},
        {"playlist_entries": entries, "playlist_published": "2013-01-02"},
        {"playlist_entries": []},
        {"playlist_entries": entries},
    ]
    buckets = {
        "0": {
            "first": {"value_as_string": "2018-03-05"},
            "last": {"value_as_string": "2022-06-09"},
        }
    }
    with patch.object(views, "ElasticWrap") as es:
        es.return_value.get.return_value = (
            {"aggregations": {"ranges": {"buckets": buckets}}},
            200,
        )
        views.add_saved_upload_dates(rows)
        es.return_value.get.assert_called_once()
        aggs = es.return_value.get.call_args.kwargs["data"]["aggs"]["ranges"]
        assert aggs["filters"]["filters"] == {
            k: {"ids": {"values": ["a"]}} for k in ("0", "3")
        }
    assert rows[0]["first_saved_upload"] == "2018-03-05"
    assert rows[0]["last_saved_upload"] == "2022-06-09"
    assert "playlist_published" not in rows[0]
    assert all("first_saved_upload" not in r for r in rows[1:])


@pytest.mark.parametrize(
    "failure", [Timeout(), ({"timed_out": True}, 200), ({}, 503)]
)
def test_unavailable_ranges_leave_playlists_usable(failure):
    row = {"playlist_entries": [{"youtube_id": "id", "downloaded": True}]}
    with patch.object(views, "ElasticWrap") as es:
        es.return_value.get.side_effect = [failure]
        views.add_saved_upload_dates([row])
    assert set(row) == {"playlist_entries"}
