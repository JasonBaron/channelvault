"""Failures at the boundary between catalog validation and replacement."""

import os
from unittest.mock import Mock

import django
import pytest

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()


from appsettings.src import index_setup as setup  # noqa: E402


@pytest.fixture
def client(monkeypatch):
    es = Mock()
    monkeypatch.setattr(setup, "ElasticWrap", es)
    return es


@pytest.mark.parametrize(
    "reason,response",
    [
        ("Index lookup failed", [({}, 503)]),
        ("failed to fetch aliases", [({}, 200), ({}, 404)]),
        (
            "unexpected version_str",
            [({}, 200), ({"ta_video_vbroken": {}}, 200)],
        ),
    ],
)
def test_bad_catalog_never_becomes_an_empty_library(client, reason, response):
    client.return_value.get.side_effect = response
    with pytest.raises(ValueError, match=reason):
        setup.ElasticIndex("video")
    client.return_value.put.assert_not_called()
    client.return_value.delete.assert_not_called()


@pytest.mark.parametrize("name", ["ta_video", "ta_video_v5"])
def test_incremental_mapping_only_updates_live_generation(client, name):
    http = client.return_value
    http.get.return_value = ({name: {}}, 200)
    schema = {"title": {"type": "text"}}
    handler = setup.ElasticIndex("video", schema)
    http.put.return_value = ({}, 200)
    handler.mapping_update()
    client.assert_called_with(name + "/_mapping")
    http.put.assert_called_once_with({"properties": schema})
    http.put.return_value = ({}, 403)
    with pytest.raises(ValueError, match="failed"):
        handler.mapping_update()
    http.delete.assert_not_called()


def test_config_creation_requires_acknowledgement_and_disables_dynamic_mapping(
    client,
):
    http = client.return_value
    http.get.return_value = ({}, 404)
    http.put.return_value = ({"acknowledged": False}, 200)
    config = setup.ElasticIndex("config", {})
    with pytest.raises(ValueError, match="failed"):
        config.create_blank(4)
    client.assert_called_with("ta_config_v4")
    http.put.assert_called_once_with(
        {"mappings": {"properties": {}, "dynamic": False}}
    )


def test_reindex_rejects_conflicts_even_if_document_counts_match(client):
    http = client.return_value
    http.get.return_value = ({"ta_video_v3": {}}, 200)
    http.post.return_value = (
        {"created": 2, "total": 2, "version_conflicts": 1, "failures": []},
        200,
    )
    with pytest.raises(ValueError, match="Incomplete reindex"):
        setup.ElasticIndex("video").reindex(4, {"obsolete"}, 2)
    body = http.post.call_args.kwargs["data"]
    assert body["dest"] == {"index": "ta_video_v4"}
    assert body["source"] == {"index": "ta_video"}
    assert body["script"]["source"] == "ctx._source.remove('obsolete');"
    http.delete.assert_not_called()


@pytest.mark.parametrize("failed", [True, False])
def test_reset_skips_absent_index_and_aborts_on_rejected_delete(
    client, failed
):
    wrapper = setup.ElasticIndexWrap()
    wrapper.index_config = [
        dict(index_name=name, expected_map={}, expected_set={})
        for name in ("video", "playlist")
    ]
    http = client.return_value
    http.get.side_effect = [({"ta_video_v2": {}}, 200)] * 3 + [({}, 404)] * 3
    http.delete.return_value = ({}, 403 if failed else 200)
    http.put.return_value = ({"acknowledged": True}, 201)
    if failed:
        with pytest.raises(ValueError, match="delete failed"):
            wrapper.reset()
        client.assert_called_with("ta_video_v2")
        http.put.assert_not_called()
    else:
        wrapper.reset()
        assert http.put.call_count == 2
    http.delete.assert_called_once_with()


@pytest.mark.parametrize("snapshot", [True, False])
def test_failed_backup_prevents_rebuild_then_one_backup_covers_all_indexes(
    monkeypatch, snapshot
):
    wrapper = setup.ElasticIndexWrap()
    wrapper.index_config = wrapper.index_config[:2]
    index = Mock(exists=True)
    index.validate.return_value = setup.MappingAction.REINDEX, {"legacy"}
    monkeypatch.setattr(setup, "ElasticIndex", Mock(return_value=index))
    config = Mock()
    config.return_value.config = {"application": {"enable_snapshot": snapshot}}
    monkeypatch.setattr("appsettings.src.config.AppConfig", config)
    snaps = Mock()
    backups = Mock()
    monkeypatch.setattr("appsettings.src.snapshot.ElasticSnapshot", snaps)
    monkeypatch.setattr("appsettings.src.backup.ElasticBackup", backups)
    selected = (
        snaps.return_value.take_snapshot_now
        if snapshot
        else backups.return_value.backup_all_indexes
    )
    selected.side_effect = [OSError("disk full"), None]
    with pytest.raises(OSError, match="disk full"):
        wrapper._update_mappings()
    assert not wrapper.backup_run
    index.rebuild_index.assert_not_called()
    wrapper._update_mappings()
    assert selected.call_count == 2 and index.rebuild_index.call_count == 2
    if snapshot:
        selected.assert_called_with(wait=True)
        backups.assert_not_called()
    else:
        backups.assert_called_with(reason="update")
        snaps.assert_not_called()


@pytest.mark.parametrize(
    "old,new,action",
    [
        ({"type": "text"}, {"type": "text"}, "NOOP"),
        ({"type": "text"}, {"type": "keyword"}, "REINDEX"),
        ({"type": "keyword"}, {"type": "keyword", "index": False}, "REINDEX"),
        ({"type": "keyword", "index": False}, {"type": "keyword"}, "REINDEX"),
        (
            {"type": "date"},
            {"type": "date", "format": "epoch_second"},
            "REINDEX",
        ),
        (
            {"type": "text"},
            {"type": "text", "meta": {"unit": "s"}},
            "PUT_MAPPING",
        ),
    ],
)
def test_schema_changes_preserve_the_removal_plan(client, old, new, action):
    previous = {"title": old, "retired": {"type": "keyword"}}
    current = {"mappings": {"properties": previous}}
    client.return_value.get.return_value = ({"ta_video_v8": current}, 200)
    handler = setup.ElasticIndex("video", {"title": new})
    assert handler.validate() == (setup.MappingAction[action], {"retired"})
    client.return_value.delete.assert_not_called()
    client.return_value.put.assert_not_called()


@pytest.mark.parametrize(
    "expected,action",
    [
        ({"number_of_replicas": "2"}, "NOOP"),
        ({"number_of_shards": "1"}, "NOOP"),
        ({"number_of_shards": "2"}, "REINDEX"),
        ({"refresh_interval": "5s"}, "REINDEX"),
    ],
)
def test_index_settings_only_rebuild_for_material_changes(
    client, expected, action
):
    settings = {"number_of_replicas": "0", "number_of_shards": "1"}
    current = {"settings": {"index": settings}}
    client.return_value.get.return_value = ({"ta_video": current}, 200)
    handler = setup.ElasticIndex("video", {}, expected)
    assert handler.validate() == (setup.MappingAction[action], set())


@pytest.mark.parametrize("snapshots", [True, False])
def test_backup_failure_is_retried_before_any_migration(
    monkeypatch, snapshots
):
    from appsettings.src import backup, config, snapshot

    settings = {"application": {"enable_snapshot": snapshots}}
    monkeypatch.setattr(config.AppConfig, "get_config", lambda self: settings)
    manual, automatic = Mock(), Mock()
    monkeypatch.setattr(backup, "ElasticBackup", manual)
    monkeypatch.setattr(snapshot, "ElasticSnapshot", automatic)
    target = (
        automatic.return_value.take_snapshot_now
        if snapshots
        else manual.return_value.backup_all_indexes
    )
    target.side_effect = [RuntimeError("storage full"), None]
    wrapper = setup.ElasticIndexWrap()
    with pytest.raises(RuntimeError, match="storage full"):
        wrapper._check_backup()
    assert not wrapper.backup_run
    wrapper._check_backup()
    wrapper._check_backup()
    assert wrapper.backup_run
    assert target.call_count == 2
    if snapshots:
        target.assert_called_with(wait=True)
        manual.assert_not_called()
    else:
        manual.assert_called_with(reason="update")
        automatic.assert_not_called()
