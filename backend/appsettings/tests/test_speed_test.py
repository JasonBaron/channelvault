"""Offline checks for server-side download samples."""

# flake8: noqa: E402

import os
from unittest.mock import MagicMock, patch

import django

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()

import pytest
import requests
from appsettings import views
from appsettings.src import speed_test
from rest_framework.test import APIRequestFactory, force_authenticate


@pytest.fixture
def sample(monkeypatch):
    """Run without an external connection."""
    session = MagicMock()
    monkeypatch.setattr(speed_test.requests, "Session", session)
    get = session.return_value.__enter__.return_value.get
    response = get.return_value.__enter__.return_value
    response.status_code = 200
    response.headers = {}
    response.iter_content.side_effect = lambda **_: iter(
        [b"1234", b"x" * 1000000]
    )
    monkeypatch.setattr(speed_test, "SAMPLE_BYTES", 1000004)
    monkeypatch.setattr(
        speed_test, "monotonic", iter([2, 2.5, 3, 3.1]).__next__
    )
    return get, response


def test_sample(sample):
    """Ignore first chunk and convert bytes to decimal megabits."""
    get, _ = sample
    assert speed_test.measure_download() == {
        "mbps": 48.0,
        "samples_mbps": [16.0, 80.0],
        "seconds": 0.6,
        "bytes_measured": 2000000,
    }
    assert get.call_count == 2
    assert get.call_args.args == ("https://speed.cloudflare.com/__down",)
    assert get.call_args.kwargs["allow_redirects"] is False
    assert get.call_args.kwargs["timeout"] == (3, 3)
    assert get.call_args.kwargs["stream"] is True


@pytest.mark.parametrize("problem", ["redirect", "compressed", "short"])
def test_invalid_response(sample, problem):
    """Do not display an error page as a speed estimate."""
    _, response = sample
    if problem == "redirect":
        response.status_code = 302
    elif problem == "compressed":
        response.headers = {"Content-Encoding": "gzip"}
    else:
        response.iter_content.side_effect = lambda **_: iter([b"x", b"y"])
    with pytest.raises(requests.RequestException):
        speed_test.measure_download()


def test_time_budget(sample, monkeypatch):
    """Return a partial sample on slower connections."""
    _, response = sample
    monkeypatch.setattr(speed_test, "monotonic", iter([1, 9, 10, 18]).__next__)
    response.iter_content.side_effect = lambda **_: iter(
        [b"a", b"x" * 100000, b"y"]
    )
    assert speed_test.measure_download()["mbps"] == 0.1


@pytest.mark.parametrize(
    "admin,allowed,fail,expected",
    [
        (False, True, False, 403),
        (True, False, False, 429),
        (True, True, True, 502),
        (True, True, False, 200),
    ],
)
def test_speed_view(admin, allowed, fail, expected):
    """Check permissions, global cooldown, error handling and success."""
    request = APIRequestFactory().post("/api/appsettings/speed-test/")
    user = MagicMock(is_staff=admin)
    user.groups.filter.return_value.exists.return_value = False
    force_authenticate(request, user=user)
    with (
        patch.object(views, "RedisArchivist") as cache,
        patch.object(views, "measure_download") as measure,
    ):
        cache.return_value.NAME_SPACE = "test:"
        lock = cache.return_value.conn.set
        lock.return_value = allowed
        measure.return_value = {
            "mbps": 16,
            "samples_mbps": [20, 12],
            "seconds": 1,
            "bytes_measured": 2000000,
        }
        if fail:
            measure.side_effect = requests.Timeout
        result = views.SpeedTestView.as_view()(request)
        assert result.status_code == expected
        if admin:
            lock.assert_called_once_with(
                "test:speed-test:cooldown", "1", nx=True, ex=60
            )
        else:
            lock.assert_not_called()
        if admin and allowed:
            measure.assert_called_once_with()
        else:
            measure.assert_not_called()


def test_incomplete_run(sample):
    """A failed second request must never produce a suggested limit."""
    get, _ = sample
    get.side_effect = [get.return_value, requests.Timeout("secret-proxy")]
    with pytest.raises(speed_test.SpeedTestFailure) as exc:
        speed_test.measure_download()
    assert isinstance(exc.value.__cause__, requests.Timeout)
    assert str(exc.value) == "Sample 2 of 2 failed. Cloudflare timed out."
    assert get.call_count == 2


def rate_serializer(changes, current=None):
    """Validate the same partial update as the settings API."""
    return views.AppConfigSerializer(
        data={"downloads": changes},
        partial=True,
        context={"downloads": current or {}},
    )


@pytest.mark.parametrize(
    "speed,percent,cap",
    [
        (764.047, 10, 9326),
        (3000, 10, 36621),
        (1024, 12.5, 15625),
        (1024, 100, 125000),
    ],
)
def test_relative_limit(speed, percent, cap):
    """Recompute the cap, even if a client sends a different fixed value."""
    fields = {"limit_percent": percent, "limit_reference_mbps": speed}
    update = rate_serializer({**fields, "limit_speed": 1})
    assert update.is_valid(), update.errors
    assert update.validated_data["downloads"] == {**fields, "limit_speed": cap}


@pytest.mark.parametrize("value", [None, 25000])
def test_fixed_limit(value):
    """A legacy client can reset a relative limit or remove it."""
    update = rate_serializer({"limit_speed": value})
    assert update.is_valid()
    assert update.validated_data["downloads"] == {
        "limit_speed": value,
        "limit_percent": None,
        "limit_reference_mbps": None,
    }
    update = rate_serializer({"format": "bv*+ba/b"})
    assert update.is_valid()
    assert update.validated_data["downloads"] == {"format": "bv*+ba/b"}


@pytest.mark.parametrize(
    "speed,percent",
    [
        (None, 10),
        (1000, None),
        (None, None),
        ("NaN", 10),
        (1000, "NaN"),
        (0, 10),
        (1000, 0),
        (1000, 101),
        (0.001, 1),
        (1024, 1.001),
        (100.0001, 10),
    ],
)
def test_bad_limit(speed, percent):
    """Invalid measurements or percentages must never remove a cap."""
    update = rate_serializer(
        {"limit_percent": percent, "limit_reference_mbps": speed}
    )
    assert not update.is_valid()


def test_relative_threshold():
    """Validate partial updates against the saved retry threshold or cap."""
    fields = {"limit_percent": 10, "limit_reference_mbps": 8.192}
    assert not rate_serializer(fields, {"throttledratelimit": 100}).is_valid()
    assert rate_serializer(
        {**fields, "throttledratelimit": None}, {"throttledratelimit": 100}
    ).is_valid()
    assert not rate_serializer(
        {"throttledratelimit": 100}, {**fields, "limit_speed": 100}
    ).is_valid()


def test_transfer_size():
    """Use the smaller request size that Cloudflare accepted."""
    assert speed_test.SAMPLE_BYTES == 25_000_000
    assert speed_test.SAMPLE_COUNT == 2


def test_denied_sample(sample):
    """An upstream rejection is different from a local permission issue."""
    _, response = sample
    response.status_code = 403
    request = APIRequestFactory().post("/api/appsettings/speed-test/")
    force_authenticate(request, user=MagicMock(is_staff=True))
    with (
        patch.object(views, "RedisArchivist"),
        patch.object(views.SPEED_LOG, "error") as log,
    ):
        result = views.SpeedTestView.as_view()(request)
    assert result.status_code == 502
    assert result.data["error"] == (
        "Sample 1 of 2 failed. Cloudflare returned HTTP 403."
    )
    assert result.data["error"] in log.call_args.args


def test_html_is_not_a_measurement(sample):
    """Reject a gateway page even when its HTTP status is 200."""
    _, response = sample
    response.headers = {"Content-Type": "text/html"}
    with pytest.raises(speed_test.SpeedTestFailure, match="binary data"):
        speed_test.measure_download()


@pytest.mark.parametrize("status", [200, 400, 403, 404, 429, 500, 502])
def test_safe_api_status(status):
    """Log only failed API requests without dynamic paths or query values."""
    from config import middleware
    from django.http import HttpResponse

    request = APIRequestFactory().get("/api/private-id/?token=secret")
    request.resolver_match = MagicMock(view_name="api-download")
    handler = middleware.StartTimeMiddleware(
        lambda _: HttpResponse("private response", status=status)
    )
    with (
        patch.object(middleware.settings, "TA_START", "1", create=True),
        patch.object(middleware.API_LOG, "log") as log,
    ):
        assert handler(request).status_code == status
    if status < 400:
        log.assert_not_called()
    else:
        args = log.call_args.args
        message = args[1] % args[2:]
        assert message == (
            f"api_error status={status} method='GET' view=api-download"
        )


def test_rounding_for_percent_settings(sample, monkeypatch):
    """A half-thousandth average should still pass settings validation."""
    monkeypatch.setattr(
        speed_test,
        "_sample",
        MagicMock(side_effect=[(1000000, 0.5), (1000001, 0.100001)]),
    )
    result = speed_test.measure_download()
    assert result["mbps"] == round(sum(result["samples_mbps"]) / 2, 3)
    update = rate_serializer(
        {"limit_percent": 10, "limit_reference_mbps": result["mbps"]}
    )
    assert update.is_valid(), update.errors
