"""Exercise the local performance settings and the strict event schema."""

# flake8: noqa: E402
import os
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import django
import pytest

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()

from config.middleware import StartTimeMiddleware
from django.http import HttpResponse
from redis.exceptions import RedisError
from rest_framework.test import APIRequestFactory, force_authenticate
from stats import performance as perf
from stats.src import live


@pytest.fixture
def store():
    fake = MagicMock()
    fake.hget.return_value = None
    fake.hgetall.return_value = {"api": "1", "player": "0"}
    fake.pipeline.return_value.execute.return_value = [
        {"api": "2", "api_ms": "99", "secret": "do not include"},
        {"api": "3"},
    ]
    with patch.object(perf, "client", return_value=fake):
        yield fake


def call(method="get", data=None, *, sample=False, admin=True, view=None):
    factory = APIRequestFactory()
    request = getattr(factory, method)("/", data, format="json")
    user = SimpleNamespace(
        is_authenticated=True, is_staff=admin, groups=MagicMock()
    )
    user.groups.filter.return_value.exists.return_value = False
    force_authenticate(request, user=user)
    view = view or (perf.SampleView if sample else perf.PerformanceView)
    return view.as_view()(request)


def test_settings_and_privacy(store):
    response = call()
    assert response.data["hours"] == 24
    assert response.data["enabled"] == {
        "api": True,
        "player": False,
        "browser": False,
    }
    assert response.data["totals"]["api"] == 5
    assert response.data["totals"]["api_ms"] == 99
    assert "secret" not in response.data["totals"]
    assert "no-store" in response["Cache-Control"]
    assert call(sample=True, admin=False).data == {
        "browser": False,
        "player": False,
    }
    for method in ("get", "delete", "patch"):
        assert call(method, admin=False).status_code == 403
    for view in (perf.SampleView, perf.PerformanceView):
        assert view.as_view()(APIRequestFactory().get("/")).status_code == 403
    store.delete.assert_not_called()
    assert call("delete").status_code == 200
    store.delete.assert_called_once_with(
        *perf.buckets(720), *perf.pulse_keys()
    )
    assert perf.FLAGS not in store.delete.call_args.args


@pytest.mark.parametrize("enabled", [False, True])
def test_save_switch(store, enabled):
    data = {"group": "player", "enabled": enabled}
    assert call("patch", data).status_code == 200
    target = store if enabled else store.pipeline.return_value
    target.hset.assert_called_once_with(perf.FLAGS, "player", int(enabled))
    if not enabled:
        target.delete.assert_called_once_with(*perf.pulse_keys())


@pytest.mark.parametrize("hours", perf.HOURS)
def test_retention(store, hours):
    store.hget.return_value = str(hours)
    with patch.object(perf.time, "time", return_value=1000 * 3600 + 30):
        assert call("patch", {"hours": hours}).data["hours"] == hours
    pipe = store.pipeline.return_value
    pipe.hset.assert_called_once_with(perf.FLAGS, "hours", hours)
    assert pipe.expireat.call_count == 720
    pipe.expireat.assert_any_call(perf.PREFIX + "1000", (1000 + hours) * 3600)
    pipe.expireat.assert_any_call(perf.PREFIX + "999", (999 + hours) * 3600)
    assert pipe.hgetall.call_count == hours


@pytest.mark.parametrize(
    "body",
    [
        {},
        [],
        {"hours": True},
        {"hours": 0},
        {"hours": 721},
        {"hours": "24"},
        {"hours": 6, "extra": 1},
        {"group": "api", "enabled": 1},
        {"group": "secret", "enabled": True},
    ],
)
def test_invalid_settings(store, body):
    assert call("patch", body).status_code == 400
    store.hset.assert_not_called()
    store.pipeline.assert_not_called()


@pytest.mark.parametrize("event,group", list(perf.EVENTS.items()))
def test_sample(store, event, group):
    body = {"event": event}
    if event in perf.TIMINGS:
        body["ms"] = 72
    assert call("post", body, sample=True, admin=False).status_code == 204
    args = store.eval.call_args.args
    assert args[4] == group
    assert args[6:8] == (event, 1)
    if "ms" in body:
        assert args[8:] == (event + "_ms", 72)


@pytest.mark.parametrize(
    "data",
    [
        [],
        {},
        {"event": []},
        {"event": "api", "ms": 9},
        {"event": "startup"},
        {"event": "startup", "ms": True},
        {"event": "startup", "ms": -1},
        {"event": "startup", "ms": 300001},
        {"event": "media_error", "url": "private"},
        {"event": "waiting", "ms": 1},
    ],
)
def test_no_arbitrary_fields(store, data):
    assert call("post", data, sample=True).status_code == 400
    store.eval.assert_not_called()


def test_storage_outage_and_size(store):
    assert call("post", {"event": "x" * 160}, sample=True).status_code == 413
    store.hget.return_value = "999999"
    assert call().status_code == 503
    store.hget.side_effect = RedisError
    store.eval.side_effect = RedisError
    store.hgetall.side_effect = RedisError
    store.hset.side_effect = RedisError
    store.delete.side_effect = RedisError
    perf.record_api(200, 0.05)
    assert call().status_code == 503
    assert call("delete").status_code == 503
    assert call("patch", {"group": "api", "enabled": True}).status_code == 503
    assert call(sample=True).status_code == 503
    assert call("post", {"event": "waiting"}, sample=True).status_code == 503


@patch("config.middleware.settings.TA_START", 1, create=True)
def test_middleware_counts_only_authenticated_api_traffic(store):
    perf.record_api(503, 1.1)
    assert store.eval.call_args.args[6:] == (
        "api",
        1,
        "api_ms",
        1100,
        "server_error",
        1,
        "slow_api",
        1,
    )
    store.reset_mock()
    handler = StartTimeMiddleware(lambda _: HttpResponse())
    for path in (
        "/api/notification/",
        "/api/stats/performance/",
        "/api/health/",
        "/media/video",
        "/api/video/private/",
    ):
        request = APIRequestFactory().get(path)
        handler(request)
        request.user = SimpleNamespace(is_authenticated=True)
        handler(request)
    assert store.eval.call_count == 1
    assert "private" not in str(store.eval.call_args)


def test_live_counters(store):
    assert call(admin=False, view=perf.LiveView).status_code == 403
    assert (
        call("post", {"event": "playing", "id": 5}, sample=True).status_code
        == 400
    )
    with patch.object(perf.time, "time", return_value=120):
        pulse = call("post", {"event": "playing"}, sample=True, admin=False)
        assert pulse.status_code == 204
        store.eval.assert_called_once_with(
            perf.PULSE, 2, perf.FLAGS, perf.LIVE + "12"
        )
        pipe = store.pipeline.return_value
        pipe.execute.return_value = ("1", "3")
        response = call(view=perf.LiveView)
        assert response.data["playing"] == 3
        assert "no-store" in response["Cache-Control"]
        pipe.get.assert_called_once_with(perf.LIVE + "11")
        pipe.execute.return_value = ("0", "3")
        assert call(view=perf.LiveView).data["playing"] is None
        pipe.execute.side_effect = RedisError
        assert call(view=perf.LiveView).status_code == 503
        store.eval.side_effect = RedisError
        assert (
            call("post", {"event": "playing"}, sample=True).status_code == 503
        )


def test_live_linux_stats():
    text = "head\nhead\nlo: 9 0 0 0 0 0 0 0 9\neth0: 8 0 0 0 0 0 0 0 123"
    with patch.object(live.Path, "read_text") as read:
        read.side_effect = ["usage_usec 1234\nuser_usec 20", "42", "max", text]
        result = live.snapshot()
        assert result["cpu_us"] == 1234
        assert result["sent"] == 123
        assert result["memory"] == 42
        assert result["limit"] is None
        read.side_effect = OSError
        result = live.snapshot()
        assert result["seconds"] > 0
        assert result["sent"] is None
        assert result["cpu_us"] is None
        assert result["memory"] is None
