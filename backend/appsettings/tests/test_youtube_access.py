"""Offline regression checks for YouTube access and scan status."""

# flake8: noqa: E402

import os
from http.cookiejar import LoadError
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import django

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()

import pytest
from appsettings import views
from appsettings.src.reindex import Reindex
from channel.src.index import YoutubeChannel
from django.test import override_settings
from download.src import yt_dlp_base as yt


@pytest.fixture
def access():
    config = {"downloads": {"cookie_import": True, "pot_provider_url": None}}
    with (
        patch.object(views, "AppConfig") as config_cls,
        patch.object(yt, "AppConfig", config_cls),
        patch.object(yt, "RedisArchivist") as cache,
        patch.object(views, "RedisArchivist", cache),
        patch.object(yt.yt_dlp, "YoutubeDL") as ydl,
    ):
        config_cls.return_value.config = config
        redis = cache.return_value
        redis.get_message_dict.return_value = {"status": True}
        redis.get_message_str.return_value = "old-session"
        extract = ydl.return_value.__enter__.return_value.extract_info
        yield config, redis, extract


@pytest.mark.parametrize("provider", [None, "", "http://provider.invalid"])
def test_provider_is_optional_and_keeps_extractor_options(access, provider):
    config, _, _ = access
    config["downloads"]["pot_provider_url"] = provider
    options = {"youtubetab": {"approximate_date": ["true"]}}
    wrapper = yt.YtWrap({"extractor_args": options}, config)
    args = wrapper.obs["extractor_args"]
    assert args["youtubetab"]["approximate_date"] == ["true"]
    expected = {"base_url": [provider]} if provider else {"disable": ["True"]}
    assert args["youtubepot-bgutilhttp"] == expected


def test_manual_validation_bypasses_cache(access):
    _, redis, extract = access
    extract.return_value = {"id": "LL"}
    response = views.CookieView().post(None)
    assert response.status_code == 200
    extract.assert_called_once_with("LL")
    assert redis.set_message.call_args_list[0].args[0] == "cookie:valid"


def test_cached_failure_remains_a_failure(access):
    config, redis, extract = access
    redis.get_message_dict.return_value = {"status": False}
    assert not yt.CookieHandler(config).validate()
    extract.assert_not_called()


@override_settings(DEBUG=True)
@pytest.mark.parametrize("valid", [False, True])
def test_replacement_checks_candidate_before_saving(access, capsys, valid):
    config, redis, extract = access
    config["downloads"]["pot_provider_url"] = "http://private.invalid"
    candidate = "synthetic-session-value"

    def check(_):
        options = yt.yt_dlp.YoutubeDL.call_args.args[0]
        assert options["cookiefile"].getvalue() == candidate
        redis.set_message.assert_not_called()
        if valid:
            return {"id": "LL"}
        raise LoadError(candidate)

    extract.side_effect = check
    request = SimpleNamespace(data={"cookie": candidate})
    response = views.CookieView().put(request)
    extract.assert_called_once_with("LL")
    assert response.status_code == (200 if valid else 400)
    if valid:
        redis.set_message.assert_any_call("cookie", candidate, save=True)
        redis.del_message.assert_called_once_with("cookie:valid")
    else:
        redis.set_message.assert_not_called()
        redis.del_message.assert_not_called()
    output = capsys.readouterr()
    for value in (candidate, "private.invalid"):
        assert value not in output.out + output.err + str(response.data)


def test_progress_describes_current_item_without_claiming_completion():
    task = MagicMock()
    channel = SimpleNamespace(task=task, json_data={"channel_name": "Demo"})
    YoutubeChannel._notify_single_playlist(channel, 5, 235)
    assert (
        "Checking playlist 6 of 235" in task.send_progress.call_args.args[0][0]
    )
    assert task.send_progress.call_args.kwargs["progress"] == 5 / 235
    Reindex._notify(channel, "channel", 1, 1)
    task.send_progress.assert_called_with(
        ["Refreshing channel 1 of 1"], progress=0
    )
