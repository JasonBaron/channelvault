"""Worker status transitions and safeguards for competing maintenance runs."""

import os
from unittest.mock import Mock, call

import django
import pytest

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()


from task import tasks as jobs  # noqa: E402

ID = "abcd-1234"


@pytest.fixture
def worker(monkeypatch):
    for name in ("RedisArchivist", "TaskManager", "record", "Notifications"):
        monkeypatch.setattr(jobs, name, Mock())
    mgr = jobs.TaskManager.return_value
    mgr.get_task.return_value = {"command": "start"}
    mgr.is_pending.return_value = False
    task = jobs.download_pending
    task.push_request(id=ID, retries=0)
    try:
        yield task
    finally:
        task.pop_request()


def status():
    return jobs.RedisArchivist.return_value.set_message.call_args


@pytest.mark.parametrize(
    "flags,result,event,summary",
    [
        (
            {"cv_skipped": True, "cv_gone": True},
            None,
            None,
            "Video no longer pending",
        ),
        (
            {"cv_skipped": True},
            None,
            "skipped",
            "Another download is already running",
        ),
        ({"cv_stopped": True}, None, "cancelled", "Download stopped"),
        ({}, "Queue waiting for YouTube verification.", "blocked", None),
        ({}, "Scheduled verification retry cancelled.", "cancelled", None),
        ({}, None, "done", "Download run finished"),
        (
            {"cv_failure": "disk full"},
            None,
            "done",
            "Video not saved · disk full",
        ),
    ],
)
def test_final_download_state(worker, flags, result, event, summary):
    for key, value in flags.items():
        setattr(worker.request, key, value)
    worker.on_success(result, ID, (), {})
    if event:
        jobs.record.assert_called_once_with(worker, event)
    else:
        jobs.record.assert_not_called()
    key, message = status().args
    assert key.endswith(":abcd")
    assert message["messages"] == [summary or result]
    assert message["api_stop"] is False
    assert message["level"] == ("error" if "cv_failure" in flags else "info")
    assert status().kwargs == {"expire": 5}


def test_resumed_task_keeps_identity_and_reports_transfer(worker):
    worker.before_start(ID, (), {})
    key, initial = status().args
    worker.on_retry(Exception(), ID, (), {}, None)
    worker.request.retries = 1
    worker.before_start(ID, (), {})
    worker.send_progress(
        ["copy"], progress=0.4, title="Transfer", transfer={"bytes": 42}
    )
    assert jobs.record.call_args_list == [
        call(worker, x) for x in ("start", "retry", "resume")
    ]
    assert key == status().args[0]
    assert initial["messages"] == ["New task received."]
    assert status().args[1] == {
        **initial,
        "progress": 0.4,
        "title": "Transfer",
        "messages": ["copy"],
        "transfer": {"bytes": 42},
    }
    assert initial["command"] == "start" and initial["id"] == ID
    mgr = jobs.TaskManager.return_value
    mgr.is_stopped.return_value = True
    assert worker.is_stopped() and worker.request.cv_stopped
    worker.on_success(None, ID, (), {})
    jobs.record.assert_called_with(worker, "cancelled")


@pytest.mark.parametrize(
    "exc,reason",
    [
        (jobs.VerificationRequired("wait"), "YouTube verification required"),
        (ValueError("bad file"), ""),
    ],
)
def test_failed_job_status_and_notification(worker, exc, reason):
    worker.on_failure(exc, ID, (), {}, None)
    jobs.record.assert_called_once_with(worker, "failed", reason=reason)
    assert status().args[1]["level"] == "error"
    assert status().kwargs == {"expire": 20}
    worker.after_return("FAILURE", None, ID, (), {}, None)
    jobs.Notifications.return_value.send.assert_called_once_with(
        ID, jobs.TASK_CONFIG[worker.name]["title"]
    )


@pytest.mark.parametrize(
    "name,args,service",
    [
        ("update_subscribed", (), "SubscriptionScanner"),
        ("check_reindex", (), "ReindexPopulate"),
        ("manual_import", (True, False), "ImportFolderScanner"),
        ("run_backup", (), "ElasticBackup"),
        ("run_restore_backup", ("backup.zip",), "ElasticBackup"),
        ("rescan_filesystem", (False, True), "Scanner"),
        ("thumbnail_check", (), "ThumbValidator"),
        ("re_sync_metadata", (), "MetadataEmbed"),
    ],
)
def test_busy_worker_never_starts_second_job(
    worker, monkeypatch, name, args, service
):
    mgr = jobs.TaskManager.return_value
    mgr.is_pending.return_value = True
    sentinel = Mock()
    monkeypatch.setattr(jobs, service, sentinel)
    task = getattr(jobs, name)
    task.push_request(id=ID)
    try:
        task.run(*args)
        assert task.request.cv_skipped
        assert "already" in status().args[1]["messages"][0]
        sentinel.assert_not_called()
        mgr.init.assert_not_called()
    finally:
        task.pop_request()


@pytest.mark.parametrize("missing", [[], ["missing.mp4"]])
def test_missing_entries_prevent_thumbnail_sweep(worker, monkeypatch, missing):
    scan = Mock(missing=missing, to_index=["new"])
    monkeypatch.setattr(jobs, "Scanner", Mock(return_value=scan))
    sweep = Mock()
    monkeypatch.setattr(jobs.thumbnail_check, "delay", sweep)
    report = jobs.rescan_filesystem.run(False, True)
    assert scan.method_calls == [call.scan(), call.apply()]
    assert f"Kept {len(missing)} missing" in report
    assert sweep.call_count == int(not missing)


@pytest.mark.django_db
@pytest.mark.parametrize("added,auto", [(0, True), (3, True), (3, False)])
def test_only_auto_subscriptions_start_downloads(
    worker, monkeypatch, added, auto
):
    scan = Mock(auto_start=auto)
    scan.scan.return_value = added
    monkeypatch.setattr(jobs, "SubscriptionScanner", Mock(return_value=scan))
    dispatch = Mock()
    monkeypatch.setattr(worker, "delay", dispatch)
    task = jobs.update_subscribed
    task.push_request(id=ID)
    try:
        result = task.run()
    finally:
        task.pop_request()
    assert bool(result) == bool(added)
    if added and auto:
        dispatch.assert_called_once_with(auto_only=True)
    else:
        dispatch.assert_not_called()


def test_reindex_selection_and_periodic_stages(worker, monkeypatch):
    for name in ("Reindex", "ReindexManual", "ReindexPopulate"):
        monkeypatch.setattr(jobs, name, Mock())
    task = jobs.check_reindex
    task.push_request(id=ID)
    try:
        data = {"video": ["chosen"]}
        handler = jobs.Reindex.return_value
        task.run(data, scope="comments")
        handler.refresh_fields.assert_called_once_with("chosen", "comments")
        handler.reindex_all.assert_not_called()
        task.run(data, extract_videos=True)
        jobs.ReindexManual.return_value.extract_data.assert_called_once_with(
            data
        )
        jobs.ReindexPopulate.assert_not_called()
        task.run()
        assert handler.reindex_all.call_count == 2
        assert jobs.ReindexPopulate.return_value.method_calls == [
            call.get_interval(),
            call.add_recent(),
            call.add_outdated(),
        ]
    finally:
        task.pop_request()


def test_validation_error_prevents_cleanup_and_restore_success(
    worker, monkeypatch
):
    validator = Mock()
    validator.validate.side_effect = OSError("unmounted")
    monkeypatch.setattr(jobs, "ThumbValidator", Mock(return_value=validator))
    with pytest.raises(OSError, match="unmounted"):
        jobs.thumbnail_check.run()
    validator.clean_up.assert_not_called()
    backup = Mock()
    monkeypatch.setattr(jobs, "ElasticBackup", Mock(return_value=backup))
    jobs.run_backup.run("manual")
    backup.backup_all_indexes.assert_called_once_with()
    backup.restore.side_effect = ValueError("invalid archive")
    task = jobs.run_restore_backup
    task.push_request(id=ID)
    try:
        with pytest.raises(ValueError, match="invalid archive"):
            task.run("bad.zip")
        assert status().args[1]["messages"] == [
            "Staging backup for validation"
        ]
    finally:
        task.pop_request()
