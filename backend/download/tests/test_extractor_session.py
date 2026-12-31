"""Distinguish temporary download sessions, access checks and failures."""

# flake8: noqa: E402
import os
from io import BytesIO
from unittest.mock import Mock, call, patch

import django
import pytest

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()

from download.src import yt_dlp_base as yt


@pytest.fixture
def cache(monkeypatch):
    redis = Mock()
    redis.get_message_str.return_value = "initial"
    monkeypatch.setattr(yt, "RedisArchivist", lambda: redis)
    monkeypatch.setattr(yt, "managed", lambda name: False)
    return redis


@pytest.fixture
def extractor():
    with patch.object(yt.yt_dlp, "YoutubeDL") as factory:
        yield factory.return_value.__enter__.return_value


@pytest.mark.parametrize(
    "enabled,key,expire",
    [(True, "cookie", False), (False, "cookie_temp", 1800)],
)
def test_success_updates_only_the_active_cookie_store(
    cache, extractor, enabled, key, expire
):
    client = yt.YtWrap({}, config={"downloads": {"cookie_import": enabled}})
    client.obs["cookiefile"].write(" updated")
    assert client.download("fixture") == (True, True)
    extractor.download.assert_called_once_with(["fixture"])
    cache.set_message.assert_called_once_with(
        key, " updated", expire=expire, save=True
    )


def test_utf8_caption_fetch_never_writes_unchanged_session(cache, extractor):
    client = yt.YtWrap({}, config={"downloads": {"cookie_import": False}})
    extractor.urlopen.side_effect = [
        BytesIO("café".encode()),
        BytesIO(b"\xff"),
        yt.RequestError("offline"),
    ]
    assert client.fetch_text("caption") == ("café", None)
    for detail in ("utf-8", "offline"):
        text, error = client.fetch_text("caption")
        assert text is None and detail in error
    cache.set_message.assert_not_called()


def test_extractor_distinguishes_absent_tab_verification_and_denial(
    cache, extractor
):
    client = yt.YtWrap({}, config={"downloads": {"cookie_import": True}})
    extractor.extract_info.side_effect = [
        yt.yt_dlp.utils.DownloadError(
            "This channel does not have a shorts tab"
        ),
        yt.yt_dlp.utils.ExtractorError("Sign in to confirm you are not a bot"),
        yt.yt_dlp.utils.ExtractorError("Members only"),
    ]
    assert client.extract("shorts") == (None, None)
    with pytest.raises(yt.VerificationRequired):
        client.extract("challenge")
    data, error = client.extract("denied")
    assert data is None and "Members only" in error
    cache.set_message.assert_not_called()


def test_deployment_credentials_cannot_be_replaced_or_revoked(
    cache, monkeypatch
):
    monkeypatch.setattr(yt, "managed", lambda name: True)
    handler = yt.CookieHandler({})
    with pytest.raises(ValueError, match="Managed"):
        handler.set_cookie("sample")
    with pytest.raises(ValueError, match="Managed"):
        handler.revoke()
    cache.set_message.assert_not_called()
    cache.del_message.assert_not_called()


def test_revoke_removes_cached_validation_and_disables_import(cache):
    with patch.object(yt, "AppConfig") as config:
        yt.CookieHandler.revoke()
        assert cache.del_message.call_args_list == [
            call("cookie", save=True),
            call("cookie:valid"),
        ]
        config.return_value.update_config.assert_called_once_with(
            {"downloads": {"cookie_import": False}}
        )
