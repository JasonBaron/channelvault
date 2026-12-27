"""Exercise channel selection without changing a real queue."""

# flake8: noqa: E402
import os
from unittest.mock import Mock, patch

import django
import pytest

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()
from channel.src import policies
from download.src import channel_order as order
from download.src.yt_dlp_handler import VideoDownloader
from task.src.config_schedule import ScheduleBuilder

A, B, C = ["UC" + letter * 22 for letter in "abc"]
PREFS = {
    "enabled": True,
    "default": "newest",
    "channels": {A: {"priority": 1, "order": "oldest"}, B: {"priority": 1}},
}
ROWS = [{"id": cid, "first": t} for t, cid in enumerate([C, A, B])]


@pytest.mark.django_db
def test_preserve_profile():
    before = policies.update(
        {
            "revision": 0,
            "action": "assign",
            "channel": A,
            "profile": "gaming",
            "overrides": {"limit": 13},
        }
    )
    policies.update(
        {"revision": 1, "action": "queue_order", "queue_order": PREFS}
    )
    book = policies.read_book()
    assert book["links"] == before["links"]
    assert book["queue_order"] == PREFS
    assert not policies.assigned(book, B)
    with pytest.raises(policies.Conflict):
        policies.update(
            {
                "revision": 1,
                "action": "queue_order",
                "queue_order": policies.DEFAULT_QUEUE,
            }
        )
    policies.update(
        {"revision": 2, "action": "archive", "channel": C, "archive": True}
    )
    assert policies.read_book()["queue_order"] == PREFS


@pytest.mark.parametrize(
    "bad",
    [
        {"enabled": 1},
        {"default": "random"},
        {"channels": {A: {"priority": True}}},
        {"channels": {A: {"priority": 4}}},
        {"channels": {A: {"order": "middle"}}},
        {"channels": {"bad": {}}},
        {"channels": {B: {"format": "bad"}}},
    ],
)
def test_reject_invalid(bad):
    with pytest.raises(ValueError):
        policies.validate_order({**PREFS, **bad})


def test_equal_priorities_rotate():
    def ids(previous):
        return [r["id"] for r in order.rank(ROWS, PREFS, previous)]

    assert ids([]) == [A, B, C]
    assert ids([A]) == [B, A, C]
    assert ids([A, B]) == [A, B, C]
    assert ids([B, A]) == [B, A, C]
    assert order.rank(ROWS[:1], PREFS, [C])[0]["id"] == C


@pytest.mark.django_db
@pytest.mark.parametrize(
    "history,channel,direction", [([], A, "asc"), ([A], B, "desc")]
)
def test_worker_respects_eligibility(history, channel, direction):
    worker = object.__new__(VideoDownloader)
    worker.policy_start = "01:00"
    mock = Mock()
    mock.side_effect = lambda key: Mock(
        get_all=lambda: history if key == order.TURNS else []
    )
    with patch.object(
        policies, "read_book", return_value={"queue_order": PREFS}
    ), patch.object(policies, "blocked", return_value=[C]), patch.object(
        policies,
        "windows",
        return_value={A: {"start": "01:00"}, B: {"start": "01:00"}},
    ), patch.object(
        order, "RedisQueue", mock
    ), patch.object(
        order, "subscribed_videos", return_value=[]
    ), patch.object(
        order, "candidates", return_value=ROWS[1:]
    ), patch.object(
        order,
        "search",
        return_value={
            "hits": {"hits": [{"_source": {"channel_id": channel}}]}
        },
    ) as lookup:
        assert worker._get_next(True)["channel_id"] == channel
    doc = lookup.call_args.args[0]
    query, scope = doc["query"]["bool"]["filter"]
    assert scope == {"term": {"channel_id": channel}}
    must = query["bool"]["must"]
    assert {"term": {"auto_start": {"value": True}}} in must
    assert {"terms": {"channel_id": [A, B]}} in must
    assert {"terms": {"channel_id": [C]}} in query["bool"]["must_not"]
    assert {"exists": {"field": "message"}} in query["bool"]["must_not"]
    assert doc["sort"] == [
        {"published": {"order": direction, "missing": "_last"}},
        "timestamp",
        "youtube_id",
    ]


def test_requested_video_first():
    with patch.object(order, "RedisQueue") as queue, patch.object(
        order,
        "search",
        return_value={
            "hits": {"hits": [{"_source": {"youtube_id": "manual"}}]}
        },
    ) as lookup:
        queue.return_value.get_all.return_value = ["manual"]
        assert (
            order.next_item({"match_all": {}}, PREFS)["youtube_id"] == "manual"
        )
        assert {"ids": {"values": ["manual"]}} in lookup.call_args.args[0][
            "query"
        ]["bool"]["filter"]


def test_manual_and_rotating_turns():
    with patch.object(order, "RedisQueue") as queue:
        order.remember_request("v")
        queue.return_value.add.assert_called_once_with("v")
        order.started(A, "v")
        queue.return_value.add.assert_called_with(A)
        queue.return_value.conn.zrem.assert_called_once_with(
            queue.return_value.key, "v"
        )


def test_queued_only_channels():
    response = {
        "aggregations": {
            "channels": {
                "buckets": [
                    {
                        "key": {"id": A},
                        "doc_count": 3,
                        "first": {"value": 22},
                        "sample": {
                            "hits": {
                                "hits": [{"_source": {"channel_name": "test"}}]
                            }
                        },
                    }
                ]
            }
        }
    }
    with patch.object(order, "search", return_value=response):
        rows = order.overview(
            [{"channel_id": B, "channel_name": "other"}], PREFS
        )
    assert [(r["id"], r["count"]) for r in rows] == [(A, 3), (B, 0)]


@pytest.mark.django_db
def test_subscription_schedule_is_independent():
    builder = ScheduleBuilder()
    window = {"start": "23:00", "end": "07:00"}
    task = builder.update_schedule(
        "download_pending", "0 23 *", {"window": window}
    )
    subscription = builder.update_schedule("update_subscribed", "0 9 0", None)
    assert subscription.schedule_parsed == "0 9 0"
    subscription.delete()
    task.refresh_from_db()
    assert task.enabled and task.task_config["window"] == window
