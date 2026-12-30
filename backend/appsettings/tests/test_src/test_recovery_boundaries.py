"""Failures at the handoff between a recovery point and a live catalog."""

import os
from datetime import datetime, timezone
from unittest.mock import patch

import django
import pytest

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()

from appsettings.src import cutover  # noqa: E402
from appsettings.src.cutover import CatalogReplacement  # noqa: E402
from appsettings.src.index_setup import ElasticIndexWrap  # noqa: E402
from appsettings.src.snapshot import ElasticSnapshot  # noqa: E402
from common.src.es_connect import ElasticWrap  # noqa: E402


@pytest.fixture
def journal(tmp_path, monkeypatch):
    monkeypatch.setattr(
        cutover.EnvironmentSettings, "CACHE_DIR", str(tmp_path)
    )
    return CatalogReplacement._journal()


def settings(uuid):
    return {"settings": {"index": {"uuid": uuid}}}


def test_recovery_ignores_foreign_markers_and_reused_names(journal):
    old = journal / "ta_video_v1.old"
    old.touch()
    alias = journal / "ta_channel.original"
    alias.touch()
    foreign = journal / "other_v3.abc"
    foreign.touch()
    malformed = journal / "ta_video_v1.bad.uuid"
    malformed.touch()
    link = journal / "ta_video_v1.new"
    link.symlink_to(foreign)
    data = {
        "ta_video_v1": settings("new"),
        "ta_channel_v2": settings("replacement"),
    }
    with (
        patch.object(ElasticWrap, "get", return_value=(data, 200)) as get,
        patch.object(ElasticWrap, "put") as put,
    ):
        CatalogReplacement([])._recover_blocks()
    assert get.call_count == 2
    put.assert_not_called()
    assert set(journal.iterdir()) == {foreign, malformed, link}


def test_block_release_failure_keeps_marker_for_retry(journal):
    marker = journal / "ta_video_v1.current"
    marker.touch()
    data = {"ta_video_v1": settings("current")}
    with (
        patch.object(ElasticWrap, "get", return_value=(data, 200)),
        patch.object(
            ElasticWrap, "put", side_effect=[({}, 503), ({}, 200)]
        ) as put,
    ):
        with pytest.raises(ValueError, match="Incomplete"):
            CatalogReplacement([])._recover_blocks()
        assert marker.is_file()
        CatalogReplacement([])._recover_blocks()
        assert not marker.exists()
        CatalogReplacement([])._recover_blocks()
    assert put.call_count == 2
    put.assert_called_with({"index.blocks.write": None})


@pytest.mark.parametrize("blocked", [True, "true"])
def test_foreign_write_block_never_becomes_ours(journal, blocked):
    data = settings("existing")
    data["settings"]["index"]["blocks"] = {"write": blocked}
    with (
        patch.object(
            ElasticWrap, "get", return_value=({"ta_video": data}, 200)
        ),
        patch.object(ElasticWrap, "put") as put,
        pytest.raises(ValueError, match="already blocked"),
    ):
        CatalogReplacement(["ta_video"]).freeze("ta_video")
    put.assert_not_called()
    assert not list(journal.iterdir())


@pytest.mark.parametrize("snapshot", [True, False])
def test_upgrade_retries_failed_backup_once_for_all_indexes(snapshot):
    setup = ElasticIndexWrap()
    with (
        patch("appsettings.src.config.AppConfig") as config,
        patch("appsettings.src.backup.ElasticBackup") as archive,
        patch.object(ElasticSnapshot, "take_snapshot_now") as take,
    ):
        config.return_value.config = {
            "application": {"enable_snapshot": snapshot}
        }
        backup = archive.return_value.backup_all_indexes
        operation = take if snapshot else backup
        operation.side_effect = [TimeoutError, None]
        with pytest.raises(TimeoutError):
            setup._check_backup()
        assert not setup.backup_run
        setup._check_backup()
        setup._check_backup()
        assert setup.backup_run and operation.call_count == 2
        if snapshot:
            take.assert_called_with(wait=True)
            archive.assert_not_called()
        else:
            archive.assert_called_with(reason="update")
            take.assert_not_called()


@pytest.mark.parametrize("status", [200, 503])
def test_pre_migration_snapshot_must_have_a_name(status):
    with (
        patch.object(ElasticWrap, "post", return_value=({}, status)),
        patch.object(ElasticWrap, "get") as get,
        pytest.raises(ValueError, match="did not start"),
    ):
        ElasticSnapshot().take_snapshot_now(wait=True)
    get.assert_not_called()


@pytest.mark.parametrize("names", [[], ["another"], ["night", "night"]])
def test_restore_rejects_ambiguous_snapshot_before_writing(names):
    rows = [{"snapshot": name} for name in names]
    with (
        patch.object(
            ElasticWrap, "get", return_value=({"snapshots": rows}, 200)
        ),
        patch.object(ElasticWrap, "post") as post,
        pytest.raises(ValueError, match="identity"),
    ):
        ElasticSnapshot().restore_all("night")
    post.assert_not_called()


@pytest.mark.parametrize(
    "fault", ["partial", "failed", "empty", "wrong index"]
)
def test_restore_never_switches_aliases_on_partial_result(fault):
    snapshot = ElasticSnapshot()
    snapshot.all_indices = ["ta_video"]
    row = {"snapshot": "night", "indices": ["ta_video_v2"], "state": "SUCCESS"}
    change = CatalogReplacement(snapshot.all_indices)
    shards = {"successful": 2, "total": 2, "failed": 0}
    indices = list(change.targets.values())
    if fault == "partial":
        shards["successful"] = 1
    elif fault == "failed":
        shards["failed"] = 1
    elif fault == "empty":
        shards.update(successful=0, total=0)
    else:
        indices = ["ta_video_v2"]
    restored = {"snapshot": {"indices": indices, "shards": shards}}
    with (
        patch.object(
            ElasticWrap, "get", return_value=({"snapshots": [row]}, 200)
        ),
        patch.object(
            ElasticWrap, "post", return_value=(restored, 200)
        ) as restore,
        patch.object(CatalogReplacement, "exclusive") as lock,
        patch.object(change, "publish") as publish,
        pytest.raises(ValueError, match="restore incomplete"),
    ):
        lock.return_value.__enter__.return_value = change
        snapshot.restore_all("night")
    publish.assert_not_called()
    request = restore.call_args.kwargs["data"]
    assert request["indices"] == ["ta_video_v2"]
    assert request["rename_replacement"] == f"$1_v{change.version}"
    assert not any(
        request[k]
        for k in ("include_global_state", "include_aliases", "partial")
    )


@pytest.mark.parametrize(
    "targets",
    [
        {},
        {"ta_video_v1": {}, "ta_video_v2": {}},
        {"ta_video_latest": {}},
        {"ta_video": {"aliases": {"another": {}}}},
        {"ta_video_v1": {"aliases": {}}},
        {
            "ta_video_v1": {
                "aliases": {"ta_video": {}},
                "settings": {"index": {"blocks": {"write": "true"}}},
            }
        },
    ],
)
def test_ambiguous_or_blocked_source_stops_before_staging(targets):
    with (
        patch.object(ElasticWrap, "get", return_value=(targets, 200)),
        patch.object(ElasticWrap, "put") as put,
        pytest.raises(ValueError),
    ):
        cutover.resolve("ta_video")
    put.assert_not_called()


@pytest.mark.parametrize("shards", [(0, 0), (2, 1)])
def test_missing_shards_cannot_certify_a_zero_count(shards):
    total, ok = shards
    result = {"count": 0, "_shards": {"total": total, "successful": ok}}
    with (
        patch.object(ElasticWrap, "post", return_value=({}, 200)),
        patch.object(ElasticWrap, "get", return_value=(result, 200)),
        pytest.raises(ValueError, match="Incomplete index count"),
    ):
        cutover.count("ta_video")


@pytest.mark.parametrize(
    "age,expected", [(0, False), (86400, False), (86401, True)]
)
def test_snapshot_setup_only_refreshes_expired_backups(age, expected):
    snap = ElasticSnapshot()
    repo = {snap.REPO: {"settings": snap.REPO_SETTINGS}}
    now = datetime(2026, 1, 1, 12, tzinfo=timezone.utc)
    policy = {snap.POLICY: {"policy": {"schedule": "daily"}}}
    with (
        patch.object(
            ElasticWrap, "get", side_effect=[(repo, 200), (policy, 200)]
        ),
        patch.object(ElasticWrap, "put") as put,
        patch.object(ElasticWrap, "post") as post,
        patch.object(
            snap,
            "_get_all_snapshots",
            return_value=[{"end_stamp": now.timestamp() - age}],
        ),
        patch.object(snap, "take_snapshot_now") as take,
        patch.object(
            snap, "_build_policy_data", return_value={"schedule": "daily"}
        ),
        patch("appsettings.src.snapshot.datetime") as clock,
    ):
        clock.now.return_value = now
        snap.setup()
    put.assert_not_called()
    post.assert_not_called()
    assert take.call_count == int(expected)


@pytest.mark.parametrize("missing", [True, False])
def test_snapshot_setup_repairs_missing_or_obsolete_configuration(missing):
    snap = ElasticSnapshot()
    repo = ({snap.REPO: {"settings": {}}}, 200)
    policy = ({snap.POLICY: {"policy": {}}}, 200)
    empty = ({}, 404)
    reads = (
        [empty, empty, empty]
        if missing
        else [repo, policy, ({"snapshots": []}, 200)]
    )
    with (
        patch.object(ElasticWrap, "get", side_effect=reads),
        patch.object(
            ElasticWrap, "put", return_value=({}, 200)
        ) as policy_write,
        patch.object(ElasticWrap, "post", return_value=({}, 200)) as post,
    ):
        snap.setup()
    policy_write.assert_called_once_with(snap._build_policy_data())
    assert post.call_args_list[0].kwargs["data"] == {
        "type": "fs",
        "settings": snap.REPO_SETTINGS,
    }
    assert post.call_count == 2


@pytest.mark.parametrize("error", [False, True])
def test_reindex_waits_for_confirmed_snapshot_before_rebuilding(error):
    setup = ElasticIndexWrap()
    setup.index_config = [
        {
            "index_name": "video",
            "expected_map": {},
            "expected_set": {"number_of_shards": "2"},
        }
    ]
    live = {"ta_video_v7": {"settings": {"index": {"number_of_shards": "1"}}}}
    with (
        patch("appsettings.src.config.AppConfig") as config,
        patch.object(
            ElasticWrap,
            "get",
            side_effect=[
                (live, 200),
                (live, 200),
                (
                    {
                        "snapshots": [
                            {
                                "snapshot": "point",
                                "state": "FAILED" if error else "SUCCESS",
                            }
                        ]
                    },
                    200,
                ),
            ],
        ),
        patch.object(
            ElasticWrap, "post", return_value=({"snapshot_name": "point"}, 200)
        ),
        patch(
            "appsettings.src.index_setup.ElasticIndex.rebuild_index"
        ) as rebuild,
    ):
        config.return_value.config = {"application": {"enable_snapshot": True}}
        if error:
            with pytest.raises(ValueError, match="did not succeed"):
                setup._update_mappings()
            rebuild.assert_not_called()
        else:
            setup._update_mappings()
            rebuild.assert_called_once_with(set())
        assert setup.backup_run == (not error)
