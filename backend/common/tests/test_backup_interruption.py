"""Check interrupted ZIP exports against a private cache and catalog."""

# flake8: noqa: E402
import json
import os
import subprocess
import sys
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

import django
import pytest

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()

from appsettings.src.backup import ElasticBackup
from common.src import staging
from common.src.env_settings import EnvironmentSettings as Env
from common.src.es_connect import ElasticWrap, IndexPaginate


def export(title, count=5, duplicate=False):
    backup = ElasticBackup(reason="manual")
    backup.index_config = [
        item for item in backup.index_config if item["index_name"] == "video"
    ]
    assert backup.index_config

    def pages(paginator):
        docs = [
            {
                "_index": "ta_video_v1",
                "_id": str(number),
                "_source": {"title": title},
            }
            for number in range(5)
        ]
        if duplicate:
            docs[-1]["_id"] = docs[0]["_id"]
        for number, page in enumerate((docs[:3], docs[3:])):
            paginator.kwargs["callback"](
                page, paginator.index_name, counter=number
            ).run()
        return docs

    with (
        patch.object(backup, "index_exists", return_value=True),
        patch.object(backup, "_get_total", return_value=count),
        patch.object(IndexPaginate, "get_results", pages),
    ):
        backup.backup_all_indexes()
    return backup


def interrupted(point):
    if point == "export":
        with patch.object(
            ElasticBackup, "zip_it", side_effect=lambda *a, **k: os._exit(27)
        ):
            export("interrupted")
    else:
        write = ZipFile.write

        def first_member(archive, *args, **kwargs):
            write(archive, *args, **kwargs)
            os._exit(27)

        with patch.object(ZipFile, "write", first_member):
            export("interrupted")


def restore_records(backup, name):
    restored = {}

    def bulk(*, data, **kwargs):
        lines = iter(data.splitlines())
        items = []
        for line in lines:
            action = json.loads(line)["create"]
            key = action["_id"]
            assert key not in restored, f"duplicate video {key}"
            restored[key] = json.loads(next(lines))
            items.append({"create": {"status": 201}})
        return {"items": items, "errors": False}, 200

    with (
        patch("appsettings.src.backup.ElasticIndex"),
        patch("appsettings.src.backup.CatalogReplacement") as replacement,
        patch.object(ElasticWrap, "post", side_effect=bulk),
    ):
        change = (
            replacement.return_value.exclusive.return_value.__enter__.return_value
        )
        change.targets = {"ta_video": "ta_video_v2"}
        change.version = 2
        backup.restore(name)
        change.publish.assert_called_once_with({"ta_video": 5})
    return restored


@pytest.fixture
def cache(tmp_path, monkeypatch):
    folder = tmp_path / "backup"
    folder.mkdir()
    monkeypatch.setattr(Env, "CACHE_DIR", str(tmp_path))
    monkeypatch.setattr(ElasticBackup, "CACHE_DIR", str(tmp_path))
    monkeypatch.setattr(ElasticBackup, "BACKUP_DIR", str(folder))
    return folder


@pytest.mark.parametrize("point", ["export", "zip"])
def test_killed_backup_can_be_retried(cache, point):
    export("original")
    [archive] = cache.glob("*.zip")
    original = archive.read_bytes()
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            "from common.tests.test_backup_interruption import interrupted\n"
            "import sys\n"
            "interrupted(sys.argv[1])",
            point,
        ],
        cwd=Path(__file__).resolve().parents[2],
        env=dict(os.environ, TA_CACHE_DIR=str(cache.parent)),
        timeout=30,
        check=False,
    )
    assert result.returncode == 27
    assert archive.read_bytes() == original
    fresh = export("fresh")
    assert restore_records(fresh, archive.name) == {
        str(i): {"title": "fresh"} for i in range(5)
    }
    assert staging.sweep() == 1
    assert list(cache.iterdir()) == [archive]


def test_stale_legacy_pages_never_join_a_new_export(cache):
    stale = cache / "es_video-20260101-0.json"
    stale.write_text("incomplete", encoding="utf-8")
    backup = export("fresh")
    [archive] = cache.glob("*.zip")
    assert len(restore_records(backup, archive.name)) == 5
    assert stale.read_text(encoding="utf-8") == "incomplete"


def test_invalid_export_does_not_replace_good_archive(cache):
    export("original")
    [archive] = cache.glob("*.zip")
    original = archive.read_bytes()
    with pytest.raises(ValueError, match="count changed"):
        export("partial", count=6)
    with pytest.raises(ValueError, match="Duplicate"):
        export("duplicate", duplicate=True)
    with patch.object(ZipFile, "write", side_effect=OSError("disk full")):
        with pytest.raises(OSError):
            export("short")
    with patch("appsettings.src.backup.os.replace", side_effect=OSError):
        with pytest.raises(OSError):
            export("rename")
    assert archive.read_bytes() == original
    assert list(cache.iterdir()) == [archive]


def test_missing_zip_member_blocks_publication(cache):
    write = ZipFile.write

    def omit_second(archive, part, name):
        if name.endswith("-0.json"):
            write(archive, part, name)

    with patch.object(ZipFile, "write", omit_second):
        with pytest.raises(ValueError, match="Incomplete backup"):
            export("missing")
    assert not list(cache.iterdir())


def test_index_outage_is_not_an_absent_index(cache):
    missing = {"error": {"type": "index_not_found_exception"}}
    with patch.object(ElasticWrap, "get", return_value=(missing, 404)):
        assert not ElasticBackup.index_exists("video")
    with patch.object(ElasticWrap, "get", return_value=({}, 503)):
        with pytest.raises(ValueError, match="Incomplete Elasticsearch"):
            ElasticBackup("manual").backup_all_indexes()
    assert not list(cache.iterdir())
