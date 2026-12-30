"""Exercise real local backup rotation and the restore batch boundary."""

# flake8: noqa: E402
import io
import json
import os
from types import SimpleNamespace
from unittest.mock import patch

import django
import pytest

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()

from appsettings.src import backup


@pytest.fixture
def archive(tmp_path, monkeypatch):
    folder = tmp_path / "backup"
    folder.mkdir()
    monkeypatch.setattr(backup.ElasticBackup, "CACHE_DIR", str(tmp_path))
    monkeypatch.setattr(backup.ElasticBackup, "BACKUP_DIR", str(folder))
    return folder


@pytest.mark.parametrize("keep", [None, 0, 1, 2, 3, 4])
def test_only_older_automatic_archives_rotate(archive, keep):
    automatic = [f"ta_backup-2026120{i}-auto.zip" for i in (3, 2, 1)]
    protected = [
        "ta_backup-20261201.zip",
        "ta_backup-20261202-manual.zip",
        "ta_backup-20261201-upgrade.zip",
        "ta_backup-20261201-auto.zip.partial",
        "ta_invalid.zip",
    ]
    for name in automatic + protected:
        (archive / name).write_bytes(b"preserve")
    manager = backup.CustomPeriodicTask.objects
    with patch.object(manager, "get") as get:
        if keep is None:
            get.side_effect = backup.CustomPeriodicTask.DoesNotExist
        else:
            get.return_value = SimpleNamespace(task_config={"rotate": keep})
        backup.ElasticBackup().rotate_backup()
        get.assert_called_once_with(name="run_backup")
    expected = protected + automatic[: keep or None]
    assert {f.name: f.read_bytes() for f in archive.iterdir()} == {
        name: b"preserve" for name in expected
    }


def record(identifier):
    action = {"index": {"_index": "ta_video", "_id": str(identifier)}}
    return json.dumps(action) + "\n" + json.dumps({"n": identifier}) + "\n"


@pytest.mark.parametrize(
    "count, sizes", [(499, [499]), (500, [500]), (501, [500, 1])]
)
def test_restore_creates_each_document_once_in_staging(count, sizes):
    sent = []

    def bulk(*, data, ndjson, print_error):
        assert ndjson and data.endswith("\n")
        lines = [json.loads(line) for line in data.splitlines()]
        sent.append(list(zip(lines[::2], lines[1::2], strict=True)))
        return {
            "errors": False,
            "items": [{"create": {"status": 201}}] * len(sent[-1]),
        }, 200

    data = "".join(record(n) for n in range(count)).encode()
    with patch.object(backup, "ElasticWrap") as client:
        client.return_value.post.side_effect = bulk
        backup.ElasticBackup._stage_bulk(
            io.BytesIO(data), {"ta_video": "staged"}
        )
        client.assert_called_with("_bulk")
    assert list(map(len, sent)) == sizes
    assert [pair for batch in sent for pair in batch] == [
        ({"create": {"_index": "staged", "_id": str(i)}}, {"n": i})
        for i in range(count)
    ]


@pytest.mark.parametrize(
    "reply",
    [
        {"errors": True, "items": [{"create": {"status": 201}}]},
        {"errors": False, "items": []},
        {"errors": False, "items": [{"create": {"status": 409}}]},
    ],
)
def test_restore_stops_before_next_batch_on_partial_failure(reply):
    data = "".join(record(n) for n in range(501)).encode()
    with patch.object(backup, "ElasticWrap") as client:
        post = client.return_value.post
        if reply["items"]:
            reply["items"] *= 500
        expected = (
            "Incomplete Elasticsearch"
            if reply["errors"]
            else "Backup restore failed"
        )
        post.return_value = reply, 200
        with pytest.raises(ValueError, match=expected):
            backup.ElasticBackup._stage_bulk(
                io.BytesIO(data), {"ta_video": "staged"}
            )
        post.assert_called_once()


@pytest.mark.parametrize(
    "action",
    [
        {"delete": {"_index": "ta_video", "_id": "1"}},
        {"index": {"_index": "ta_video", "_id": ""}},
    ],
)
def test_reject_invalid_record_before_sending(action):
    data = (json.dumps(action) + "\n{}\n").encode()
    with patch.object(backup, "ElasticWrap") as client:
        with pytest.raises(ValueError):
            backup.ElasticBackup._stage_bulk(
                io.BytesIO(data), {"ta_video": "staged"}
            )
        client.assert_not_called()
