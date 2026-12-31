"""Provider cooldowns use a simulated clock. No provider traffic."""

# flake8: noqa: E402
import os
from email.utils import formatdate
from io import BytesIO
from types import SimpleNamespace
from unittest.mock import Mock, patch

import django
import pytest

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()
from download.src import scan_pacing as pace
from download.src import yt_dlp_base as yt
from download.src.scan_state import ScanPaused
from yt_dlp.networking.common import Response
from yt_dlp.networking.exceptions import HTTPError
from yt_dlp.utils import DownloadError, ExtractorError


class Clock:
    now = 0

    def monotonic(self):
        return self.now

    def time(self):
        return 1700000000 + self.now

    def sleep(self, seconds):
        self.now += seconds


@pytest.fixture
def env(monkeypatch):
    clock = Clock()
    monkeypatch.setattr(pace, "time", clock)
    monkeypatch.setattr(pace.random, "randint", lambda low, high: high)
    cache = Mock()
    cache.pttl.return_value = -2
    monkeypatch.setattr(pace, "connection", lambda: cache)
    events = Mock()
    monkeypatch.setattr(pace, "record", events)
    task = Mock()
    task.is_stopped.return_value = False
    with patch.object(yt.yt_dlp, "YoutubeDL") as factory:
        yield SimpleNamespace(
            clock=clock,
            cache=cache,
            events=events,
            task=task,
            factory=factory,
            fetch=factory.return_value.__enter__.return_value.extract_info,
        )


def busy(header):
    response = Response(
        BytesIO(),
        "https://example.invalid/",
        {"Retry-After": header},
        status=429,
    )
    exc = ExtractorError("provider refused", cause=HTTPError(response))
    return DownloadError("lookup failed", exc_info=(type(exc), exc, None))


@pytest.mark.parametrize(
    "error,delay",
    [
        (busy("30"), 30),
        (busy(formatdate(1700000030, usegmt=True)), 30),
        (DownloadError("Too much traffic. Try again in 30"), 30),
        (DownloadError("Please wait 2 minutes"), 120),
        (DownloadError("This content isn't available, try again later"), 5),
        (DownloadError("HTTP Error 503: Service Unavailable"), 5),
        (busy("invalid"), 5),
        (TimeoutError(), 5),
    ],
)
def test_provider_minimum_and_jitter(env, error, delay):
    env.fetch.side_effect = [error, {"id": "ok"}]
    with pace.subscription_requests(env.task):
        assert yt.YtWrap({}).extract("mock") == ({"id": "ok"}, None)
    assert env.clock.now == delay + 2
    env.cache.set.assert_called_once_with(pace.COOLDOWN, "1", ex=delay + 2)
    assert env.events.call_args.kwargs["seconds"] == delay + 2
    assert env.fetch.call_count == 2
    assert pace.active.get() is None


def test_healthy_scans_and_downloads_use_separate_settings(env):
    client = yt.YtWrap({})
    env.fetch.return_value = {"entries": []}
    with pace.subscription_requests(env.task):
        for _ in range(3):
            client.extract("mock")
        opts = env.factory.call_args.args[0]
        assert opts["sleep_interval_requests"] == 0.75
        assert opts["retries"] == opts["extractor_retries"] == 0
    assert env.clock.now == 2
    assert client.obs["extractor_retries"] == 3
    assert "sleep_interval_requests" not in client.obs
    env.events.assert_not_called()
    client.extract("manual")
    assert env.factory.call_args.args[0] == client.obs


def test_repeated_failure_ends_job_without_raw_details(env):
    env.fetch.side_effect = DownloadError("HTTP Error 429: private detail")
    with pytest.raises(pace.ScanUnavailableError, match="Scan stopped"):
        with pace.subscription_requests(env.task):
            yt.YtWrap({}).extract("mock")
    assert env.fetch.call_count == 4
    assert [x.kwargs["seconds"] for x in env.events.call_args_list[:-1]] == [
        7,
        22,
        67,
    ]
    assert env.events.call_args.args[1] == "scan_aborted"
    assert "private" not in str(env.events.call_args_list)
    assert pace.active.get() is None


def test_resume_respects_a_wait_that_exceeds_the_budget(env):
    env.fetch.side_effect = busy("3600")
    with pytest.raises(pace.ScanUnavailableError), pace.subscription_requests(
        env.task
    ):
        yt.YtWrap({}).extract("mock")
    env.cache.set.assert_called_once_with(pace.COOLDOWN, "1", ex=3600)
    env.cache.pttl.return_value = 3599123
    with pytest.raises(pace.ScanUnavailableError), pace.subscription_requests(
        env.task
    ):
        yt.YtWrap({}).extract("mock")
    assert env.fetch.call_count == 1
    assert env.clock.now == 0


def test_user_pause_during_backoff_and_recovery(env):
    progress = Mock()
    progress.check.side_effect = [None, None, ScanPaused()]
    env.fetch.side_effect = [busy("30"), {"ok": True}]
    with pytest.raises(ScanPaused), pace.subscription_requests(
        env.task, progress
    ):
        yt.YtWrap({}).extract("mock")
    assert env.fetch.call_count == 1
    env.cache.pttl.return_value = 30700
    with pace.subscription_requests(env.task):
        yt.YtWrap({}).extract("mock")
    assert env.clock.now == 32


def test_stop_during_backoff(env):
    env.task.is_stopped.side_effect = [False, False, True]
    env.fetch.side_effect = busy("30")
    with pytest.raises(pace.ScanStopped), pace.subscription_requests(env.task):
        yt.YtWrap({}).extract("mock")
    assert env.fetch.call_count == 1
    assert env.clock.now == 1


def test_signed_out_and_private_items_never_retry(env):
    env.fetch.side_effect = [
        DownloadError("Members only"),
        DownloadError("Confirm you're not a bot"),
    ]
    with pace.subscription_requests(env.task):
        assert yt.YtWrap({}).extract("mock") == (None, "Members only")
        with pytest.raises(yt.VerificationRequired):
            yt.YtWrap({}).extract("mock")
    assert env.fetch.call_count == 2
    env.events.assert_not_called()
