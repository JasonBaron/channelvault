"""Local regression tests for subscribing, refresh and targeted discovery."""

# flake8: noqa: E402
import os
from unittest.mock import MagicMock, patch

import django
import pytest

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()

from channel import policy_api
from channel.src.index import YoutubeChannel
from channel.views import ChannelApiListView
from download.src import channel_order, queue, subscriptions
from rest_framework.test import APIRequestFactory, force_authenticate
from task import tasks

CID = "UC" + "a" * 22
OTHER = "UC" + "b" * 22
pytestmark = pytest.mark.django_db


def post(view, **payload):
    req = APIRequestFactory().post("/", payload, format="json")
    force_authenticate(req, user=MagicMock(is_staff=True))
    return view.as_view()(req)


@pytest.mark.parametrize("scan", [True, False])
def test_subscribe_optional_scan(scan):
    args = {"scan": True} if scan else {}
    with patch("channel.views.subscribe_to.delay") as send:
        send.return_value.id = "job"
        response = post(
            ChannelApiListView,
            data=[{"channel_id": CID, "channel_subscribed": True}],
            **args,
        )
        send.assert_called_once_with(CID, expected_type="channel", **args)
        assert response.status_code == 200
        assert ("task_id" in response.data) == scan


def test_subscribe_scans_resolved_channel_ids_once():
    with (
        patch.object(tasks.subscribe_to, "send_progress"),
        patch.object(subscriptions, "Parser") as parser,
        patch.object(subscriptions, "YoutubeChannel") as channel,
        patch.object(tasks, "ChannelSubscription") as sub,
        patch.object(tasks, "download_pending") as wake,
    ):
        parser.return_value.parse.return_value = [
            {"type": "channel", "url": CID}
        ] * 2
        sub.return_value.find_missing.return_value = 2
        tasks.subscribe_to.run("handle", "channel", scan=True)
        channel.return_value.change_subscribe.assert_called_with(
            new_subscribe_state=True
        )
        sub.return_value.find_missing.assert_called_once_with(
            channel_ids={CID}
        )
        wake.delay.assert_not_called()


def test_scan_requires_current_subscription():
    with (
        patch.object(policy_api, "get_channel") as channel,
        patch.object(tasks.update_subscribed, "delay") as send,
    ):
        channel.return_value = {"channel_subscribed": False}
        assert (
            post(policy_api.PolicyView, action="scan", channel=CID).status_code
            == 400
        )
        send.assert_not_called()
        channel.return_value = {"channel_subscribed": True}
        send.return_value.id = "scan-job"
        assert post(
            policy_api.PolicyView, action="scan", channel=CID
        ).data == {"task_id": "scan-job"}
        send.assert_called_once_with(channel_id=CID)


def test_selected_scan_never_expands_scope_or_starts_the_queue():
    with patch.object(subscriptions, "AppConfig"):
        handler = subscriptions.ChannelSubscription()
    handler.config = {
        "subscriptions": {
            "channel_size": 100,
            "shorts_channel_size": 0,
            "auto_start": True,
        }
    }
    channels = [
        {
            "channel_id": CID,
            "channel_tabs": [],
            "channel_overwrites": {"subscriptions_channel_size": 5},
        },
        {"channel_id": OTHER, "channel_tabs": ["videos"]},
    ]
    with (
        patch.object(subscriptions, "get_channels", return_value=channels),
        patch.object(subscriptions, "YoutubeChannel") as source,
        patch.object(subscriptions, "PendingList") as pending,
    ):
        assert handler.find_missing([]) == 0
        assert handler.find_missing(["unsubscribed"]) == 0
        pending.assert_not_called()
        source.return_value.get_channel_tabs.return_value = [
            "videos",
            "shorts",
        ]
        pending.return_value.parse_url_list.return_value = 3
        assert handler.find_missing([CID]) == 3
        source.assert_called_once_with(CID)
        args = pending.call_args.kwargs
        assert not args["auto_start"]
        assert pending.return_value.channel_scan
        assert [(r["url"], r["limit"]) for r in args["youtube_ids"]] == [
            (CID, 5)
        ]


def test_scoped_worker_does_not_launch_playlist_or_global_scan():
    with (
        patch.object(tasks, "TaskManager") as manager,
        patch.object(tasks, "SubscriptionScanner") as global_scan,
        patch.object(tasks, "ChannelSubscription") as sub,
        patch.object(tasks, "download_pending") as wake,
    ):
        manager.return_value.is_pending.return_value = False
        sub.return_value.find_missing.return_value = 4
        tasks.update_subscribed.run(channel_id=CID)
        sub.return_value.find_missing.assert_called_once_with(
            channel_ids=[CID]
        )
        global_scan.assert_not_called()
        wake.delay.assert_not_called()


def test_subscriber_total_from_already_requested_tab():
    with patch("common.src.index_generic.AppConfig"):
        ch = YoutubeChannel(CID)
    ch.config = {}
    ch.youtube_meta = {
        "uploader": "Example",
        "thumbnails": [],
        "channel_follower_count": 0,
    }
    with patch("channel.src.remote_query.YtWrap") as yt:
        yt.return_value.extract.return_value = (
            {
                "entries": [{"id": "vid"}],
                "channel_id": CID,
                "channel_follower_count": 1234,
            },
            None,
        )
        ch.process_youtube_meta()
    assert ch.json_data["channel_subs"] == 1234


def test_queue_order_separates_errors():
    bucket = {
        "key": {"id": CID},
        "first": {"value": 12},
        "doc_count": 4,
        "errors": {"doc_count": 4},
        "sample": {
            "hits": {"hits": [{"_source": {"channel_name": "Example"}}]}
        },
    }
    with patch.object(
        channel_order,
        "search",
        return_value={"aggregations": {"channels": {"buckets": [bucket]}}},
    ) as es:
        row = channel_order.overview(
            [{"channel_id": CID, "channel_subscribed": True}], {"channels": {}}
        )[0]
    assert row["count"] == 0 and row["errors"] == 4 and row["subscribed"]
    assert es.call_args.args[0]["query"] == {"term": {"status": "pending"}}


def test_unavailable_tab_is_reported_instead_of_an_empty_scan():
    pending = object.__new__(queue.PendingList)
    pending.config = {}
    pending.channel_scan = True
    pending.task = MagicMock()
    with (
        patch("channel.src.remote_query.YtWrap") as yt,
        patch.object(queue, "record") as event,
    ):
        yt.return_value.extract.return_value = (None, "Unavailable")
        pending._parse_channel({"url": CID, "vid_type": "videos", "limit": 10})
        event.assert_called_once_with(pending.task, "scan_failed", item=CID)
