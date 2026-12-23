"""Signing key, thumbnail and safe error reporting regression checks."""

# flake8: noqa: E402
import os
import secrets
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
from unittest.mock import Mock, patch

import django
import pytest
from django.core.exceptions import ImproperlyConfigured
from django.test import override_settings
from PIL import Image
from rest_framework.exceptions import PermissionDenied

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()

from appsettings.src.speed_test import SpeedTestFailure
from channel import policy_api
from channel.src.policies import InputError
from common import views_base
from common.src.file_paths import child_path, video_thumbnail
from common.src.search_processor import _has_thumbnail
from common.views_static import VideoThumbView
from config.signing import KEY_FILE, SETTING, signing_key
from download.src.thumbnails import ThumbManager
from stats import processing_view
from task.src.notify import Notifications


@pytest.fixture
def key_dir(tmp_path, monkeypatch):
    monkeypatch.delenv(SETTING, raising=False)
    monkeypatch.delenv(SETTING + "_FILE", raising=False)
    return tmp_path


def test_concurrent_workers_reuse_one_key(key_dir, monkeypatch):
    with ThreadPoolExecutor(max_workers=8) as pool:
        values = list(pool.map(signing_key, [key_dir] * 24))
    assert len(set(values)) == 1
    assert len(values[0]) >= 50
    assert (key_dir / KEY_FILE).stat().st_mode & 0o777 == 0o600
    monkeypatch.setenv("TA_PASSWORD", "changed")
    assert signing_key(key_dir) == values[0]


def test_external_secret(key_dir, monkeypatch):
    secret = secrets.token_urlsafe(48)
    monkeypatch.setenv(SETTING, secret)
    assert signing_key(key_dir) == secret
    source = key_dir / "mounted"
    source.write_text(secret + "\n")
    monkeypatch.setenv(SETTING + "_FILE", str(source))
    with pytest.raises(ImproperlyConfigured):
        signing_key(key_dir)
    monkeypatch.delenv(SETTING)
    assert signing_key(key_dir) == secret
    source.unlink()
    with pytest.raises(ImproperlyConfigured):
        signing_key(key_dir)
    assert not (key_dir / KEY_FILE).exists()


@pytest.mark.parametrize("condition", ["empty", "link", "permissions"])
def test_invalid_stored_key_fails_closed(key_dir, condition):
    path = key_dir / KEY_FILE
    if condition == "link":
        path.symlink_to(key_dir / "missing")
    else:
        path.write_text(
            "" if condition == "empty" else secrets.token_urlsafe(48)
        )
        path.chmod(0o644 if condition == "permissions" else 0o600)
    with pytest.raises(ImproperlyConfigured):
        signing_key(key_dir)


@pytest.mark.parametrize("first", ["A", "z", "1", "-", "_"])
def test_thumbnail_roundtrip(tmp_path, monkeypatch, first):
    monkeypatch.setattr(ThumbManager, "CACHE_DIR", tmp_path)
    video = first + "1234567890"
    thumb = ThumbManager(video)
    thumb.download_raw = Mock(return_value=Image.new("RGB", (16, 9)))
    thumb.download_video_thumb(None)
    thumb.download_video_thumb(None, skip_existing=True)
    thumb.download_raw.assert_called_once()
    assert _has_thumbnail(video)
    path = tmp_path / "videos" / first.lower() / (video + ".jpg")
    assert thumb.vid_thumb_path() == str(path.relative_to(tmp_path))
    response = VideoThumbView().get(None, video)
    assert response.status_code == 200
    assert response.content == path.read_bytes()
    thumb.delete_video_thumb()
    assert not _has_thumbnail(video)


def test_bad_cache_paths(tmp_path, monkeypatch):
    monkeypatch.setattr(ThumbManager, "CACHE_DIR", tmp_path)
    (tmp_path / "videos").mkdir()
    (tmp_path / "videos/a").symlink_to(tmp_path)
    with pytest.raises(ValueError):
        video_thumbnail(tmp_path, "a1234567890")
    with pytest.raises(ValueError):
        child_path(tmp_path)
    assert not _has_thumbnail("a1234567890")
    assert VideoThumbView().get(None, "a1234567890").status_code == 400


@pytest.mark.parametrize(
    "failure,status",
    [
        (policy_api.ScanUnavailable("private context"), 502),
        (ValueError("private context"), 400),
        (InputError("Choose a content type."), 400),
    ],
)
def test_policy_errors(failure, status):
    with patch.object(policy_api, "update", side_effect=failure):
        response = policy_api.PolicyView().post(SimpleNamespace(data={}))
    assert response.status_code == status
    assert "private context" not in response.data["error"]
    if isinstance(failure, InputError):
        assert response.data["error"] == "Choose a content type."


def test_processing_errors():
    req = SimpleNamespace(data={"action": "test-encoders"})
    with patch.object(
        processing_view,
        "check_encoders",
        side_effect=ValueError("private context"),
    ):
        response = processing_view.ProcessingView().post(req)
    assert response.status_code == 400
    assert "private context" not in response.data["error"]


def test_notification_errors():
    with patch("task.src.notify.apprise.Apprise") as client:
        client.return_value.add.return_value = False
        notify = Notifications("test")
        assert "private context" not in notify.test("private context")[1]
        client.return_value.add.side_effect = ValueError("private context")
        ok, message = notify.test("private context")
        assert not ok and "private context" not in message


def test_speed_error_allowlist():
    error = SpeedTestFailure("private context", sample=1)
    assert (
        error.public_message
        == "Sample 1 of 2 failed. The Cloudflare transfer failed."
    )


@override_settings(DEBUG=True)
def test_csrf_log_omits_details():
    req = SimpleNamespace(path="/private-context/")
    auth = views_base.CsrfLoggingSessionAuthentication()
    with (
        patch.object(
            views_base.SessionAuthentication,
            "enforce_csrf",
            side_effect=PermissionDenied("private-context"),
        ),
        patch.object(views_base.DRF_LOGGER, "warning") as warning,
        pytest.raises(PermissionDenied),
    ):
        auth.enforce_csrf(req)
    warning.assert_called_once()
    assert "private-context" not in str(warning.call_args)
