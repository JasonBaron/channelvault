"""Upgrades preserve user settings, queue state and metadata."""

import os
from unittest.mock import Mock

import django
import pytest

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()


from config.management.commands import ta_startup as startup  # noqa: E402


@pytest.mark.parametrize("status", [200, 404, 503])
def test_only_genuine_absence_initializes_defaults(monkeypatch, status):
    client = Mock()
    client.return_value.get.return_value = ("unavailable", status)
    monkeypatch.setattr(startup, "ElasticWrap", client)
    monkeypatch.setattr(startup, "sleep", Mock())
    defaults = Mock(return_value=({}, 201))
    merge = Mock(return_value=["new"])
    clear = Mock(return_value=["retired"])

    class Config:
        sync_defaults = defaults
        add_new_defaults = merge
        clear_old_keys = clear

    monkeypatch.setattr(startup, "AppConfig", Config)
    command = startup.Command()
    if status == 503:
        with pytest.raises(startup.CommandError, match="lookup failed"):
            command._init_app_config()
    else:
        command._init_app_config()
    assert defaults.call_count == int(status == 404)
    assert merge.call_count == clear.call_count == int(status == 200)


def test_cache_creation_keeps_interrupted_files_and_user_progress(
    monkeypatch, tmp_path
):
    monkeypatch.setattr(
        startup.EnvironmentSettings, "CACHE_DIR", str(tmp_path)
    )
    cmd = startup.Command()
    cmd._make_folders()
    partial = tmp_path / "download" / "file.part"
    partial.write_bytes(b"partial upload")
    cmd._make_folders()
    assert partial.read_bytes() == b"partial upload"
    keys = {
        "1:progress:test",
        "manual_import",
        "reindex:ta_video",
        "dl_queue_id",
        "cookie",
        "message:download:job",
    }
    redis = Mock()
    redis.del_message.side_effect = lambda k: k in keys and not keys.remove(k)
    redis.list_keys.return_value = ["message:download:job"]
    monkeypatch.setattr(startup, "RedisArchivist", lambda: redis)
    monkeypatch.setattr(startup, "TaskManager", Mock())
    monkeypatch.setattr(startup, "interrupt_discoveries", Mock())
    cmd._clear_redis_keys()
    cmd._clear_redis_keys()
    cmd._clear_tasks()
    assert keys == {"1:progress:test", "cookie"}
    startup.TaskManager.return_value.fail_pending.assert_called_once()
    startup.interrupt_discoveries.assert_called_once()


def test_beat_notified_only_when_timezone_changes(monkeypatch):
    rows = Mock()
    rows.exists.side_effect = [True, False]
    schedule = Mock()
    schedule.objects.exclude.return_value = rows
    monkeypatch.setattr(startup, "CrontabSchedule", schedule)
    monkeypatch.setattr(startup, "PeriodicTasks", Mock())
    cmd = startup.Command()
    cmd._update_schedule_tz()
    cmd._update_schedule_tz()
    rows.update.assert_called_once_with(
        timezone=startup.EnvironmentSettings.TZ
    )
    startup.PeriodicTasks.update_changed.assert_called_once()


def test_legacy_cleanup_skips_missing_and_real_descriptions(monkeypatch):
    def rows(field, key):
        return [
            {field: key, key: ""},
            {field: "preserve", key: "keep"},
            {field: "missing"},
        ]

    channels = Mock(return_value=rows("channel_id", "channel_description"))
    monkeypatch.setattr(startup, "get_channels", channels)
    paginate = Mock()
    paginate.return_value.get_results.return_value = rows(
        "youtube_id", "description"
    )
    monkeypatch.setattr(startup, "IndexPaginate", paginate)
    for name, key in (
        ("YoutubeChannel", "channel_description"),
        ("YoutubeVideo", "description"),
    ):
        factory = Mock()
        factory.return_value.json_data = {key: "", "title": "keep"}
        monkeypatch.setattr(startup, name, factory)
    cmd = startup.Command()
    cmd._mig_fix_channel_description()
    cmd._mig_fix_video_description()
    for factory in (startup.YoutubeChannel, startup.YoutubeVideo):
        factory.return_value.upload_to_es.assert_called_once()
        assert factory.return_value.json_data == {"title": "keep"}
    startup.YoutubeChannel.return_value.sync_to_videos.assert_called_once()


@pytest.mark.parametrize("updated,status", [(3, 200), (0, 200), (0, 503)])
def test_refresh_only_after_successful_migration(monkeypatch, updated, status):
    es = Mock()
    es.return_value.post.return_value = (
        {"updated": updated} if status == 200 else "service unavailable",
        status,
    )
    monkeypatch.setattr(startup, "ElasticWrap", es)
    monkeypatch.setattr(startup, "sleep", Mock())
    migrate = startup.Command()._run_migration
    if status != 200:
        with pytest.raises(startup.CommandError, match="failed"):
            migrate("ta_video", "legacy", {}, {})
    else:
        migrate("ta_video", "legacy", {}, {})
    if updated:
        es.assert_called_with("ta_video/_refresh")
    else:
        assert es.call_count == 1


@pytest.mark.parametrize(
    "status,detail",
    [
        (400, {"error": "private data"}),
        (503, {"error": "private data"}),
        (200, {"failures": [{"reason": "private data"}]}),
        (200, {"timed_out": True}),
    ],
)
def test_migration_reports_structured_failures_without_printing_response(
    monkeypatch, capsys, status, detail
):
    es = Mock()
    es.return_value.post.return_value = (
        {"updated": 1, **detail},
        status,
    )
    monkeypatch.setattr(startup, "ElasticWrap", es)
    monkeypatch.setattr(startup, "sleep", Mock())
    with pytest.raises(startup.CommandError, match="failed to run legacy"):
        startup.Command()._run_migration("ta_video", "legacy", {}, {})
    assert "private data" not in capsys.readouterr().out
    es.assert_called_once()


def test_failed_defaults_stop_startup_without_logging_the_body(
    monkeypatch, capsys
):
    client = Mock()
    client.return_value.get.return_value = ({}, 404)
    monkeypatch.setattr(startup, "ElasticWrap", client)
    monkeypatch.setattr(
        startup.AppConfig,
        "sync_defaults",
        lambda self: ({"reason": "private-document"}, 503),
    )
    with pytest.raises(startup.CommandError, match="create default"):
        startup.Command()._init_app_config()
    output = capsys.readouterr().out
    assert "Created default" not in output and "private-document" not in output
    client.return_value.get.assert_called_once_with(print_error=False)


def test_missing_config_section_preserves_personal_settings(monkeypatch):
    from copy import deepcopy

    from appsettings.src import config

    index = Mock()
    expected = deepcopy(config.AppConfig.CONFIG_DEFAULTS)
    expected["downloads"]["limit_speed"] = 750
    before = deepcopy(expected)
    del before["subscriptions"]
    index.get.return_value = ({"_source": before}, 200)
    index.post.return_value = ({}, 200)
    monkeypatch.setattr(config, "ElasticWrap", lambda path: index)
    app = config.AppConfig()
    assert len(app.add_new_defaults()) == 1
    assert not app.add_new_defaults()
    index.post.assert_called_once_with(expected, print_error=False)
    index.get.return_value = ({"error": "unavailable"}, 503)
    with pytest.raises(ValueError, match="no config found"):
        config.AppConfig()
    assert index.post.call_count == 1
