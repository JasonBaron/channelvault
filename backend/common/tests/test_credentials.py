"""Storage boundaries and explicit legacy conversion."""

# flake8: noqa: E402
import os
from concurrent.futures import ThreadPoolExecutor
from io import StringIO
from unittest.mock import MagicMock, patch

import django
import pytest
from cryptography.fernet import Fernet

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()

from appsettings.views import CookieView
from appsettings.views_mb import MembershipToken
from common.src.credentials import (
    KEY,
    PREFIX,
    CredentialError,
    reveal,
    seal,
    secret,
)
from common.src.env_settings import EnvironmentSettings
from common.src.ta_redis import RedisArchivist
from config.management.commands import protect_credentials as migration
from django.core.management.base import CommandError
from download.src.yt_dlp_base import CookieHandler
from task.src import notify


@pytest.fixture(autouse=True)
def cache(tmp_path, monkeypatch):
    monkeypatch.setattr(EnvironmentSettings, "CACHE_DIR", str(tmp_path))
    return tmp_path / ".channelvault-credentials" / "key"


def test_first_writers_and_missing_key(cache):
    with ThreadPoolExecutor(max_workers=4) as pool:
        values = list(pool.map(lambda _: seal("cookie", "private"), range(8)))
    assert len(set(values)) == 8
    assert cache.stat().st_mode & 0o777 == 0o600
    assert cache.parent.stat().st_mode & 0o777 == 0o700
    for value in values:
        assert reveal("cookie", value) == "private"
    cache.unlink()
    with pytest.raises(CredentialError):
        reveal("cookie", values[0])
    with pytest.raises(CredentialError):
        seal("cookie", "new")
    assert not cache.exists()


def test_external_key_and_slot_binding(cache, tmp_path, monkeypatch):
    file = tmp_path / "mounted"
    file.write_bytes(Fernet.generate_key() + b"\n")
    monkeypatch.setenv(KEY + "_FILE", str(file))
    value = seal("cookie", "private")
    assert not cache.exists()
    assert reveal("cookie", value) == "private"
    for slot, stored in [
        ("other", value),
        ("cookie", value[:-10]),
        ("cookie", "cv-secret:v2:x"),
    ]:
        with pytest.raises(CredentialError):
            reveal(slot, stored)
    file.write_bytes(Fernet.generate_key())
    with pytest.raises(CredentialError):
        reveal("cookie", value)
    monkeypatch.setenv(KEY, "do-not-print")
    with pytest.raises(CredentialError) as error:
        secret(KEY)
    assert "do-not-print" not in str(error.value)


def test_redis_encryption():
    redis = RedisArchivist.__new__(RedisArchivist)
    redis.conn = MagicMock()
    redis.set_message("MB:KEY", {"token": "private"})
    stored = redis.conn.execute_command.call_args.args[-1]
    assert stored.startswith(PREFIX) and "private" not in stored
    redis.conn.execute_command.return_value = stored
    assert redis.get_message_dict("MB:KEY") == {"token": "private"}
    redis.conn.execute_command.return_value = "legacy"
    assert redis.get_message_str("cookie") == "legacy"


def test_managed_settings(monkeypatch, tmp_path):
    mounted = tmp_path / "managed"
    mounted.write_text("private\n")
    monkeypatch.setenv("CV_MEMBERSHIP_TOKEN_FILE", str(mounted))
    monkeypatch.setenv("CV_YOUTUBE_COOKIES_FILE", str(mounted))
    assert MembershipToken().get(None).data == {
        "configured": True,
        "locked": True,
    }
    assert CookieHandler({}).get().read() == "private\n"
    for fn in (
        MembershipToken().post,
        MembershipToken().delete,
        CookieView().put,
        CookieView().delete,
    ):
        assert fn(None).status_code == 409
    mounted.unlink()
    with pytest.raises(CredentialError):
        CookieHandler({}).get()


def test_notification_status_and_delete():
    task = next(iter(notify.TASK_CONFIG))
    doc = {"_source": {}, "_seq_no": 1, "_primary_term": 2}
    with patch.object(notify, "ElasticWrap") as client:
        client.return_value.get.return_value = doc, 200
        client.return_value.post.return_value = {}, 200
        handler = notify.Notifications(task)
        handler.add_url("private")
        assert "private" not in str(doc)
        assert handler.get_urls() == ["private"]
        handler.add_url("private")
        client.return_value.post.assert_called_once()
        name = notify.get_all_notifications()[task]["urls"][0]
        assert name.startswith("Destination ") and "private" not in name
        handler.remove_url(name)
        assert doc["_source"] == {}


def test_conversion_preview_apply_repeat(cache):
    command = migration.Command(stdout=StringIO())
    doc = {"_source": {"task": ["private"]}}
    with patch.object(migration, "RedisArchivist") as connection, patch.object(
        migration, "notification_document", return_value=doc
    ), patch.object(migration, "save_notifications") as save:
        redis = connection.return_value
        redis.NAME_SPACE = "ta:"
        pipe = redis.conn.pipeline.return_value.__enter__.return_value
        values = {"ta:cookie_temp": "private"}
        pipe.get.side_effect = values.get
        command.handle(apply=False)
        pipe.set.assert_not_called()
        assert not cache.exists()
        save.assert_not_called()
        command.handle(apply=True)
        name, stored = pipe.set.call_args.args
        assert pipe.set.call_args.kwargs == {"keepttl": True}
        assert reveal("cookie_temp", stored) == "private"
        values[name] = stored
        command.handle(apply=True)
        save.assert_called_once()
        pipe.set.assert_called_once()
        assert "private" not in command.stdout.getvalue()
        values[name] = PREFIX + "bad"
        with pytest.raises(CommandError):
            command.handle(apply=True)
        pipe.set.assert_called_once()
