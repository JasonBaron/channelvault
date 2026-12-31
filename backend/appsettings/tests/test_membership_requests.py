"""Membership responses, notification preferences and token handling."""

# flake8: noqa: E402
import json
import os
from types import SimpleNamespace
from unittest.mock import Mock

import django
import pytest

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()

from appsettings import views_mb as views
from appsettings.src import membership
from requests import Response


@pytest.fixture
def remote(monkeypatch):
    monkeypatch.setattr(
        membership,
        "AppConfig",
        lambda: SimpleNamespace(
            config={"subscriptions": {"live_channel_size": 0}}
        ),
    )
    monkeypatch.setattr(
        membership.Membership, "token", lambda *args: "test-only"
    )
    http = Mock()
    monkeypatch.setattr(membership, "requests", http)
    return http


def reply(code, body):
    result = Response()
    result.status_code = code
    result._content = (
        body if isinstance(body, bytes) else json.dumps(body).encode()
    )
    return result


def test_profile_allows_only_public_fields(remote):
    profile = {
        "id": 42,
        "user": {"id": 2, "username": "viewer"},
        "sponsor_tier": {
            "tier_id": 4,
            "name": "test",
            "description": "fixture",
            "max_subs": 3,
        },
        "subscription_count": 1,
        "subscription_is_max": False,
        "is_connected": True,
    }
    remote.get.return_value = reply(200, {**profile, "token": "sensitive"})
    result = views.MembershipProfileView.get(None)
    assert result.status_code == 200
    assert result.data == profile
    assert (
        remote.get.call_args.kwargs["headers"]["Authorization"]
        == "Token test-only"
    )


@pytest.mark.parametrize(
    "request_view",
    [
        views.MembershipProfileView.get,
        views.MembershipSubscriptionSync.post,
    ],
)
def test_missing_token_never_calls_service(remote, monkeypatch, request_view):
    monkeypatch.setattr(membership.Membership, "token", lambda *args: None)
    channels = Mock()
    monkeypatch.setattr(membership, "get_channels", channels)
    result = request_view(None)
    assert result.status_code == 400
    assert result.data == {"error": "Membership token required."}
    channels.assert_not_called()
    remote.get.assert_not_called()
    remote.post.assert_not_called()


@pytest.mark.parametrize(
    "request_view",
    [views.MembershipProfileView.get, views.MembershipSubscriptionSync.post],
)
def test_missing_token_keeps_internal_details_private(
    remote, monkeypatch, request_view
):
    failure = membership.MissingMembershipToken("internal fixture detail")
    monkeypatch.setattr(
        membership.Membership, "token", Mock(side_effect=failure)
    )

    result = request_view(None)

    assert result.status_code == 400
    assert result.data == {"error": "Membership token required."}
    remote.get.assert_not_called()
    remote.post.assert_not_called()


@pytest.mark.parametrize(
    "response,message",
    [
        (reply(403, {"detail": "denied"}), "denied"),
        (
            reply(503, b"private diagnostic"),
            "Connection to remote server failed: 503",
        ),
    ],
)
def test_profile_and_sync_surface_remote_failure(
    remote, monkeypatch, response, message
):
    monkeypatch.setattr(membership, "get_channels", lambda **kw: [])
    remote.get.return_value = remote.post.return_value = response
    for result in (
        views.MembershipProfileView.get(None),
        views.MembershipSubscriptionSync.post(None),
    ):
        assert result.status_code == 400
        assert result.data == {"message": message}


def test_sync_respects_channel_and_global_opt_out(remote, monkeypatch):
    subscribed = Mock(
        return_value=[
            {"channel_id": "one"},
            {
                "channel_id": "two",
                "channel_overwrites": {
                    "subscriptions_channel_size": 0,
                    "subscriptions_shorts_channel_size": 0,
                },
            },
        ]
    )
    monkeypatch.setattr(membership, "get_channels", subscribed)
    remote.post.return_value = reply(204, b"")
    assert views.MembershipSubscriptionSync.post(None).status_code == 204
    subscribed.assert_called_once_with(subscribed_only=True)
    remote.post.assert_called_once()
    assert remote.post.call_args.kwargs["json"] == [
        {
            "channel_id": "one",
            "notify_videos": True,
            "notify_streams": False,
            "notify_shorts": True,
        },
        {
            "channel_id": "two",
            "notify_videos": False,
            "notify_streams": False,
            "notify_shorts": False,
        },
    ]


def test_update_and_clear_credential_return_only_status(monkeypatch):
    store = Mock()
    for module in (views, membership):
        monkeypatch.setattr(module, "managed", lambda name: False)
        monkeypatch.setattr(module, "RedisArchivist", lambda: store)
    view = views.MembershipToken()
    assert view.post(SimpleNamespace(data={"token": None})).status_code == 400
    store.set_message.assert_not_called()
    store.get_message_dict.return_value = {"token": "test-only"}
    saved = view.post(SimpleNamespace(data={"token": "test-only"}))
    assert saved.data == {"configured": True, "locked": False}
    key = membership.Membership.REDIS_KEY
    store.set_message.assert_called_once_with(
        key, message={"token": "test-only"}, save=True
    )
    assert view.delete(None).status_code == 204
    store.del_message.assert_called_once_with(key, save=True)
