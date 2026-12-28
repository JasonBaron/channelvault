"""Selection against indexed subscriptions, independent of queue origin."""

# flake8: noqa: E402
import os
from unittest.mock import patch

import django
import pytest
from requests import RequestException

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()
from download.src import channel_order as order

PREFS = {
    "enabled": True,
    "default": "newest",
    "channels": {
        "low": {"priority": 3, "order": "oldest"},
        "high": {"priority": 1},
    },
}
ELIGIBLE = {
    "bool": {
        "must": [{"term": {"status": "pending"}}],
        "must_not": [{"exists": {"field": "message"}}],
    }
}
MEMBERS = {"ids": {"values": ["member"]}}


def page(buckets, **extra):
    return {"aggregations": {"members": {"buckets": buckets, **extra}}}, 200


def test_distinct_members_across_pages_and_overlapping_subscriptions():
    # Composite terms emit a single bucket even when two playlists match.
    buckets = [{"key": {"video": str(i)}, "doc_count": 2} for i in range(4000)]
    cursor = {"video": "3999"}
    with patch.object(order, "ElasticWrap") as api:
        read = api.return_value.get
        read.side_effect = [
            page(buckets, after_key=cursor),
            page([{"key": {"video": "last"}}]),
        ]
        ids = order.subscribed_videos()
        assert len(ids) == len(set(ids)) == 4001
        assert ids[-1] == "last"
        api.assert_called_with("ta_playlist/_search")
        body = read.call_args.kwargs["data"]
        assert body["query"] == {"term": {"playlist_subscribed": True}}
        group = body["aggs"]["members"]["composite"]
        assert group["sources"] == [
            {"video": {"terms": {"field": "playlist_entries.youtube_id"}}}
        ]
        assert group["after"] == cursor


def test_badges_only_request_visible_ids():
    with patch.object(order, "ElasticWrap") as api:
        assert order.subscribed_videos([]) == []
        api.assert_not_called()
        read = api.return_value.get
        read.return_value = page([{"key": "member", "doc_count": 2}])
        assert order.subscribed_videos(["member", "other"]) == ["member"]
        terms = read.call_args.kwargs["data"]["aggs"]["members"]["terms"]
        assert terms["include"] == ["member", "other"]
        assert terms["size"] == 2


@pytest.mark.parametrize(
    "failure",
    [
        RequestException(),
        ({}, 503),
        ({"timed_out": True}, 200),
        ({"_shards": {"failed": 1}}, 200),
    ],
)
def test_unavailable_membership_falls_back(failure):
    with patch.object(order, "ElasticWrap") as api:
        api.return_value.get.side_effect = [failure]
        assert order.subscribed_videos() == []


def bucket(channel, first, playlist=None):
    return {
        "key": {"id": channel},
        "doc_count": 2,
        "first": {"value": first},
        "playlist": {
            "doc_count": int(playlist is not None),
            "first": {"value": playlist},
        },
    }


@pytest.mark.parametrize(
    "turns,chosen", [([], "low"), (["low"], "high"), (["high"], "low")]
)
def test_members_share_high_turns_without_promoting_siblings(turns, chosen):
    channels = [bucket("normal", 0), bucket("low", 1, 2), bucket("high", 3, 4)]
    with patch.object(order, "RedisQueue") as redis, patch.object(
        order, "subscribed_videos", return_value=["member"]
    ), patch.object(order, "search") as search:
        redis.return_value.get_all.side_effect = [[], turns]
        search.side_effect = [
            {"aggregations": {"channels": {"buckets": channels}}},
            {"hits": {"hits": [{"_source": {"channel_id": chosen}}]}},
        ]
        assert order.next_item(ELIGIBLE, PREFS)["channel_id"] == chosen
        group, lookup = [call.args[0] for call in search.call_args_list]
        assert group["query"] == ELIGIBLE
        assert (
            group["aggs"]["channels"]["aggs"]["playlist"]["filter"] == MEMBERS
        )
        filters = [ELIGIBLE, {"term": {"channel_id": chosen}}]
        if chosen == "low":
            filters.append(MEMBERS)
            assert lookup["sort"][0]["published"]["order"] == "asc"
        assert lookup["query"]["bool"]["filter"] == filters


def test_only_member_arrival_breaks_ties_with_other_high_channels():
    rows = [
        {"id": "low", "first": 1, "playlist_first": 5},
        {"id": "high", "first": 3},
    ]
    assert order.rank(rows, PREFS, [])[0]["id"] == "high"


def test_standard_queue_rechecks_membership_on_each_pick():
    with patch.object(order, "RedisQueue") as redis, patch.object(
        order, "subscribed_videos", side_effect=[["member"], []]
    ), patch.object(order, "pick") as pick:
        redis.return_value.get_all.return_value = []
        pick.side_effect = ["member", "ordinary"]
        prefs = {"enabled": False}
        assert order.next_item(ELIGIBLE, prefs) == "member"
        assert order.next_item(ELIGIBLE, prefs) == "ordinary"
        assert [c.args[:2] for c in pick.call_args_list] == [
            (ELIGIBLE, [MEMBERS]),
            (ELIGIBLE, []),
        ]


def test_standard_queue_skips_ineligible_members():
    with patch.object(order, "RedisQueue") as redis, patch.object(
        order, "subscribed_videos", return_value=["member"]
    ), patch.object(order, "pick", side_effect=[None, "ordinary"]) as pick:
        redis.return_value.get_all.return_value = []
        assert order.next_item(ELIGIBLE, {"enabled": False}) == "ordinary"
        assert pick.call_args.args[:2] == (ELIGIBLE, [])
