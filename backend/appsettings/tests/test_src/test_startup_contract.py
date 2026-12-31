"""Startup must preserve operator configuration and recover only safe work."""

import os
from unittest.mock import Mock, patch

import django
import pytest

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()

from config.management.commands import (  # noqa: E402
    ta_connection,
    ta_envcheck,
    ta_startup,
)
from download.models import DownloadRunState  # noqa: E402
from download.src import download_now  # noqa: E402
from playlist.src import discovery  # noqa: E402
from user.models import Account  # noqa: E402


@pytest.fixture
def install(monkeypatch):
    values = {
        "TA_HOST": "localhost",
        "TA_USERNAME": "operator",
        "TA_PASSWORD_FILE": "/run/secrets/admin",
        "ELASTIC_PASSWORD_FILE": "/run/secrets/elastic",
        "ES_URL": "http://elasticsearch:9200",
    }
    # Credentials were already resolved when Django loaded the settings.
    monkeypatch.setattr(
        ta_envcheck.EnvironmentSettings, "TA_USERNAME", "operator"
    )
    monkeypatch.setattr(
        ta_envcheck.EnvironmentSettings, "TA_PASSWORD", "initial-value"
    )
    monkeypatch.setattr(ta_envcheck, "sleep", Mock())
    for key in ("EXPECTED_ENV_VARS", "UNEXPECTED_ENV_VARS"):
        monkeypatch.setattr(ta_envcheck, key, getattr(ta_envcheck, key).copy())
    with patch.dict(os.environ, values, clear=True):
        yield ta_envcheck.Command()


@pytest.mark.django_db
def test_reboot_preserves_operator_password(install, monkeypatch, capsys):
    install.handle()
    account = Account.objects.get(is_superuser=True)
    assert account.name == "operator"
    assert account.check_password("initial-value")
    account.set_password("changed-by-owner")
    account.save()
    monkeypatch.setattr(
        ta_envcheck.EnvironmentSettings, "TA_PASSWORD", "new-default"
    )
    install.handle()
    account.refresh_from_db()
    assert account.check_password("changed-by-owner")
    assert Account.objects.filter(is_superuser=True).count() == 1
    output = capsys.readouterr().out
    assert "initial-value" not in output and "new-default" not in output


@pytest.mark.django_db
@pytest.mark.parametrize(
    "mode, extra, error",
    [
        ("local", {"TA_LDAP": "1"}, "TA_LDAP"),
        ("forwardauth", {"TA_LDAP": "1"}, "TA_LDAP"),
        ("ldap", {}, "TA_LDAP_SERVER_URI"),
        ("ldap_local", {}, "TA_LDAP_SERVER_URI"),
        ("single", {"REDIS_HOST": "old"}, "REDIS_HOST"),
    ],
)
def test_invalid_install_stops_before_creating_account(
    install, mode, extra, error
):
    os.environ.update(extra, TA_LOGIN_AUTH_MODE=mode)
    with pytest.raises(ta_envcheck.CommandError, match=error):
        install.handle()
    assert not Account.objects.filter(is_superuser=True).exists()


@pytest.fixture
def dependencies(monkeypatch):
    redis = Mock()
    elastic = Mock()
    monkeypatch.setattr(ta_connection, "sleep", Mock())
    monkeypatch.setattr(ta_connection, "RedisArchivist", redis)
    monkeypatch.setattr(ta_connection, "ElasticWrap", elastic)
    return redis.return_value.conn, elastic.return_value.get


def test_unavailable_redis_stops_before_es(dependencies):
    redis, get = dependencies
    redis.execute_command.side_effect = ConnectionError("offline")
    with pytest.raises(ta_connection.CommandError, match="offline"):
        ta_connection.Command().handle()
    redis.config_set.assert_not_called()
    get.assert_not_called()


@pytest.mark.parametrize("timeout", [0, 120])
def test_shards_recover_without_overwriting_redis_policy(
    dependencies, timeout
):
    redis, get = dependencies
    redis.execute_command.side_effect = [ConnectionError(), True]
    redis.config_get.return_value = {"timeout": timeout}
    get.side_effect = [
        ({"status": "red", "timed_out": False}, 200),
        ({"status": "yellow", "timed_out": False}, 200),
        ({"version": {"number": "9.5.5"}}, 200),
        (
            {
                "nodes": {
                    "one": {
                        "roles": ["data"],
                        "settings": {"path": {"repo": ["/snapshots"]}},
                    }
                }
            },
            200,
        ),
    ]
    ta_connection.Command().handle()
    assert get.call_count == 4
    if timeout:
        redis.config_set.assert_not_called()
    else:
        redis.config_set.assert_called_once_with("timeout", 3600)


@pytest.mark.django_db
def test_restart_after_failed_migration(monkeypatch, tmp_path, settings):
    """Keep partial bytes and durable discovery progress over two starts."""
    settings.TA_VERSION = "test1"
    for variable in ("CV_PLEX_PULL", "CV_PLEX_PUSH", "TA_MIG_SKIP_TEST1"):
        monkeypatch.delenv(variable, raising=False)
    monkeypatch.setattr(
        ta_startup.EnvironmentSettings, "CACHE_DIR", str(tmp_path)
    )
    cache = tmp_path / "download"
    cache.mkdir()
    partial = cache / "video000001.f137.mp4.part"
    partial.write_bytes(b"resume this")
    (cache / "video000002.mp4.part").write_bytes(b"abandoned")
    scope = {"auto_only": True, "policy_start": 123}
    DownloadRunState.objects.update_or_create(
        pk=1,
        defaults={
            "state": {
                "job": "original",
                "waiting": [],
                "manual": False,
                "active": "video000001",
                "scope": scope,
            }
        },
    )
    progress = ta_startup.scan_state.ScanProgress.claim("scanning", False)
    progress.save("playlist:example:unknown", 2)
    monkeypatch.setattr(ta_startup.scan_state, "record_id", Mock())
    discovery.reserve("channel", "old")
    assert discovery.claim("channel", "old")
    discovery.checkpoint("channel", "old", next=7)
    redis = Mock()
    redis.return_value.get_message_dict.return_value = {}
    redis.return_value.get_single.return_value = {}
    redis.return_value.list_keys.return_value = []
    monkeypatch.setattr(download_now, "RedisArchivist", redis)
    monkeypatch.setattr(download_now, "TaskRedis", redis)
    monkeypatch.setattr(discovery, "TaskRedis", redis)
    monkeypatch.setattr(ta_startup, "RedisArchivist", redis)
    for name in (
        "sleep",
        "sweep",
        "TaskManager",
        "interrupt_discoveries",
        "ElasticIndexWrap",
        "ElasticWrap",
        "download_pending",
        "index_channel_playlists",
        "update_subscribed",
        "IndexPaginate",
        "get_channels",
    ):
        monkeypatch.setattr(ta_startup, name, Mock())
    ta_startup.get_channels.return_value = []
    ta_startup.IndexPaginate.return_value.get_results.return_value = []
    cmd = ta_startup.Command()
    for name in ("_version_check", "_init_app_config", "_snapshot_check"):
        monkeypatch.setattr(cmd, name, Mock())
    post = ta_startup.ElasticWrap.return_value.post
    post.return_value = ("cluster unavailable", 503)
    download = ta_startup.download_pending.apply_async
    scan = ta_startup.index_channel_playlists.apply_async
    with pytest.raises(ta_startup.CommandError, match="ta_playlist"):
        cmd.handle()
    download.assert_not_called()
    scan.assert_not_called()
    subscriptions = ta_startup.update_subscribed.apply_async
    subscriptions.assert_not_called()
    assert partial.read_bytes() == b"resume this"
    assert list(cache.iterdir()) == [partial]
    schedules = ta_startup.CustomPeriodicTask.objects
    task = schedules.get(name="check_reindex")
    task.task_config["days"] = 15
    task.save()
    post.return_value = ({"updated": 0}, 200)
    cmd.handle()
    status = ta_startup.scan_state.current()
    assert status["phase"] == "queued"
    assert status["job"] != "scanning"
    assert status["completed"] == 1 and status["added"] == 2
    subscriptions.assert_called_once_with(
        task_id=status["job"], kwargs={"continuation": True}
    )
    task.refresh_from_db()
    assert task.task_config["days"] == 15
    assert schedules.filter(name="check_reindex").count() == 1
    assert partial.read_bytes() == b"resume this"
    lease = download_now.DownloadRun.snapshot()
    assert lease["interrupted"] == "video000001"
    download.assert_called_once_with(
        kwargs={"single_id": None, "recovered": True, **scope},
        task_id=lease["job"],
    )
    scan.assert_called_once()
    assert scan.call_args.kwargs["args"] == ["channel"]
    job = scan.call_args.kwargs["task_id"]
    assert discovery.claim("channel", "old") is None
    assert discovery.claim("channel", job)["next"] == 7
    assert discovery.claim("channel", job) is None
