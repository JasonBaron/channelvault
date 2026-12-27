"""Channel list summaries from synthetic local indexes."""

import os
from unittest.mock import patch

import django
import pytest

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()

from channel.serializers import ChannelListItemSerializer  # noqa: E402
from channel.src.index import YoutubeChannel  # noqa: E402
from channel.src.inventory import add_inventory  # noqa: E402
from channel.views import ChannelApiListView  # noqa: E402
from requests.exceptions import Timeout  # noqa: E402
from rest_framework.test import APIRequestFactory  # noqa: E402


def response(*rows):
    return {"aggregations": {"channels": {"buckets": list(rows)}}}, 200


def test_local_summary_for_one_page():
    channels = [{"channel_id": "a"}, {"channel_id": "b"}]
    library = response(
        {
            "key": "a",
            "doc_count": 2,
            "bytes": {"value": 2048.0},
            "sized": {"value": 2},
            "latest": {"value": 1796101200000.0},
        }
    )
    queue = response(
        {"key": "b", "queued": {"doc_count": 5}, "ignored": {"doc_count": 3}}
    )
    with patch("channel.src.inventory.ElasticWrap") as es:
        get = es.return_value.get
        get.side_effect = [library, queue]
        add_inventory(channels, include_queue=True)
        assert get.call_count == 2
        for call, field in zip(
            get.call_args_list, ["channel.channel_id", "channel_id"]
        ):
            query = call.kwargs["data"]
            assert query["query"] == {"terms": {field: ["a", "b"]}}
            assert query["size"] == 0
    assert channels[0]["inventory"] == {
        "saved": 2,
        "media_size": 2048,
        "last_download_ms": 1796101200000,
        "queued": 0,
        "ignored": 0,
    }
    assert channels[1]["inventory"] == {
        "saved": 0,
        "media_size": 0,
        "queued": 5,
        "ignored": 3,
    }


def test_empty_page_and_viewer_never_query_queue():
    row = dict(
        channel_id="a",
        channel_active=True,
        channel_name="Test",
        channel_subscribed=False,
        channel_last_refresh="2026-12-01",
    )
    with patch("channel.src.inventory.ElasticWrap") as es:
        add_inventory([], include_queue=True)
        es.assert_not_called()
        es.return_value.get.return_value = response(
            {
                "key": "a",
                "doc_count": 3,
                "sized": {"value": 1},
                "latest": {"value": None},
            }
        )
        add_inventory([row], include_queue=False)
        es.assert_called_once_with("ta_video/_search")
    data = ChannelListItemSerializer(row).data
    assert data["inventory"] == {"saved": 3}
    assert data["channel_subs"] is None


@pytest.mark.parametrize(
    "failure",
    [
        Timeout(),
        ({}, 503),
        ({"timed_out": True}, 200),
        ({"_shards": {"failed": 1}, **response()[0]}, 200),
    ],
)
def test_unavailable_counts_are_not_zero(failure):
    channels = [{"channel_id": "a"}]
    with patch("channel.src.inventory.ElasticWrap") as es:
        es.return_value.get.side_effect = [failure, response()]
        add_inventory(channels, include_queue=True)
    assert channels[0]["inventory"] == {"queued": 0, "ignored": 0}


@pytest.mark.parametrize(
    "old, new, expected",
    [
        (1200, None, 1200),
        (1200, 0, 1200),
        (0, None, None),
        (None, 0, None),
        (None, None, None),
        (1200, 1300, 1300),
    ],
)
def test_subscriber_refresh(old, new, expected):
    with patch("common.src.index_generic.AppConfig"):
        channel = YoutubeChannel("a")
    channel.json_data = {"channel_subs": old}
    channel.youtube_meta = {
        "uploader": "Example",
        "thumbnails": [],
        "channel_follower_count": new,
    }
    with patch.object(channel, "get_channel_tabs", return_value=[]):
        channel.process_youtube_meta()
    assert channel.json_data["channel_subs"] == expected
    channel._video_fallback({"uploader": "Example"})
    assert channel.json_data["channel_subs"] is None


@pytest.mark.parametrize(
    "params, admin, calls",
    [
        ({}, True, 0),
        ({"inventory": "true"}, False, 1),
        ({"inventory": "true"}, True, 2),
    ],
)
def test_list_inventory_is_opt_in_and_queue_is_admin_only(
    params, admin, calls
):
    request = APIRequestFactory().get("/api/channel/", params)
    view = ChannelApiListView()
    request = view.initialize_request(request)
    view.response = {
        "data": [
            dict(
                channel_id="a",
                channel_active=True,
                channel_name="Test",
                channel_subscribed=True,
                channel_last_refresh="2026-12-01",
            )
        ],
        "paginate": dict(
            page_size=12,
            page_from=0,
            prev_pages=[],
            current_page=1,
            max_hits=False,
            params="",
            last_page=1,
            next_pages=[],
            total_hits=1,
        ),
    }
    with (
        patch.object(view, "get_document_list"),
        patch("channel.views.check_admin", return_value=admin),
        patch("channel.src.inventory.ElasticWrap") as es,
    ):
        es.return_value.get.return_value = response()
        row = view.get(request).data["data"][0]
        assert es.call_count == calls
        assert ("inventory" in row) == bool(params)
        assert ("queued" in row.get("inventory", {})) == (calls == 2)
