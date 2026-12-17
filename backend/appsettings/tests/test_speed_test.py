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
    get = MagicMock()
    monkeypatch.setattr(speed_test.requests, "get", get)
    response = get.return_value.__enter__.return_value
    response.status_code = 200
    response.headers = {}
    response.iter_content.return_value = iter([b"1234", b"x" * 1000000])
    monkeypatch.setattr(speed_test, "SAMPLE_BYTES", 1000004)
    monkeypatch.setattr(speed_test, "monotonic", iter([2, 2.5]).__next__)
    return get, response


def test_sample(sample):
    """Ignore first chunk and convert bytes to decimal megabits."""
    get, _ = sample
    assert speed_test.measure_download() == {
        "mbps": 16.0,
        "seconds": 0.5,
        "bytes_measured": 1000000,
    }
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
        response.iter_content.return_value = iter([b"x", b"y"])
    with pytest.raises(requests.RequestException):
        speed_test.measure_download()


def test_time_budget(sample, monkeypatch):
    """Return a partial sample on slower connections."""
    _, response = sample
    monkeypatch.setattr(speed_test, "monotonic", iter([1, 9]).__next__)
    response.iter_content.return_value = iter([b"a", b"x" * 100000, b"y"])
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
