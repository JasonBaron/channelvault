"""Regression tests for service readiness and interrupted scratch writes."""

# flake8: noqa: E402
import json
import os
import sqlite3
import subprocess
import sys
import time
from io import StringIO
from pathlib import Path
from unittest.mock import Mock, patch

import django
import pytest

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()

from common.src import readiness, staging
from common.views import readiness as probe
from django.test import RequestFactory
from task.celery import worker_heartbeat
from task.scheduler import Scheduler


@pytest.fixture
def paths(tmp_path, monkeypatch):
    for name in ("cache", "media", "runtime"):
        (tmp_path / name).mkdir()
    (tmp_path / "media" / "channel").mkdir()
    monkeypatch.setattr(staging.Env, "CACHE_DIR", str(tmp_path / "cache"))
    monkeypatch.setattr(staging.Env, "MEDIA_DIR", str(tmp_path / "media"))
    monkeypatch.setenv("CV_RUNTIME_DIR", str(tmp_path / "runtime"))
    db = tmp_path / "db"
    monkeypatch.setitem(
        readiness.settings.DATABASES["default"], "NAME", str(db)
    )
    with sqlite3.connect(db) as conn:
        conn.execute("CREATE TABLE django_migrations (i INTEGER)")
        conn.execute("INSERT INTO django_migrations VALUES (1)")
    conn.close()
    return tmp_path


def test_probe(paths):
    request = RequestFactory().get("/api/ready/")
    with patch.object(readiness, "broker", return_value=True), patch.object(
        readiness, "catalog", return_value=True
    ) as catalog:
        assert probe(request).status_code == 503
        worker_heartbeat()
        with patch("task.scheduler.DatabaseScheduler.tick", return_value=5):
            assert Scheduler.tick(object.__new__(Scheduler)) == 5
        response = probe(request)
        assert response.status_code == 200
        assert "no-store" in response["Cache-Control"]
        catalog.side_effect = ValueError("private test detail")
        response = probe(request)
        assert response.status_code == 503
        assert b"private" not in response.content
        assert json.loads(response.content)["catalog"] is False
        catalog.side_effect = None
        old = time.time() - 45
        os.utime(paths / "runtime" / "worker", (old, old))
        assert probe(request).status_code == 503
        worker_heartbeat()
        (paths / "runtime" / "draining").touch()
        assert probe(request).status_code == 503


def test_missing_database_not_created(paths):
    (paths / "db").unlink()
    with pytest.raises(sqlite3.OperationalError):
        readiness.database()
    assert not (paths / "db").exists()


@pytest.mark.parametrize(
    "status,ok,total,expected",
    [
        (200, 1, 1, True),
        (200, 1, 2, False),
        (200, 0, 0, False),
        (500, 1, 1, False),
    ],
)
def test_catalog_shards(status, ok, total, expected):
    with patch.object(
        readiness.ElasticWrap,
        "get",
        return_value=({"_shards": {"successful": ok, "total": total}}, status),
    ):
        assert readiness.catalog() is expected


def test_crashed_process(paths):
    code = """
import os
from pathlib import Path
from common.src.staging import Env,stage_file,stage_folder
with stage_file(Path(Env.MEDIA_DIR)/'channel','embed') as file:
    file.write_bytes(b'incomplete')
    with stage_folder(Env.CACHE_DIR,'cut') as folder:
        (folder/'sample.mp4').write_bytes(b'partial')
        os._exit(27)
"""
    result = subprocess.run(
        [sys.executable, "-c", code],
        cwd=Path(__file__).resolve().parents[2],
        env=dict(
            os.environ,
            TA_CACHE_DIR=str(paths / "cache"),
            TA_MEDIA_DIR=str(paths / "media"),
        ),
        timeout=15,
        check=False,
    )
    assert result.returncode == 27
    channel = paths / "media" / "channel"
    [stage] = channel.iterdir()
    other = channel / ".cv-embed-abcdefgh.part"
    other.touch()
    assert staging.sweep() == 2
    assert not stage.exists() and other.exists()
    assert not list((paths / "cache").glob(".cv-cut-*"))
    assert staging.sweep() == 0


def test_active_and_published(paths):
    channel = paths / "media" / "channel"
    with staging.stage_file(channel, "archive") as file:
        with staging.stage_folder(paths / "cache", "audio") as folder:
            assert staging.sweep() == 0
            assert file.exists() and folder.exists()
            file.replace(channel / "video.mp4")
    assert not list((paths / "cache").iterdir())
    assert (channel / "video.mp4").exists()


@pytest.mark.parametrize(
    "case",
    [
        "link",
        "hardlink",
        "replace",
        "stray",
        "outside",
        "wrong",
        "malformed",
        "resume",
    ],
)
def test_untrusted_receipts(paths, case):
    path = paths / "media" / "channel" / ".cv-embed-abcdefgh.part"
    kind = "embed"
    if case == "stray":
        kind = "cut"
        path = paths / "cache" / ".cv-cut-abcdefgh"
        path.mkdir()
        (path / "other").touch()
    elif case == "outside":
        path = paths / path.name
        path.touch()
    elif case == "link":
        path.symlink_to(paths / "db")
    elif case == "hardlink":
        os.link(paths / "db", path)
    elif case == "resume":
        path = paths / "cache" / "download" / "video.f137.mp4.part"
        path.parent.mkdir()
        path.touch()
    else:
        path.touch()
    info = path.lstat()
    if case == "replace":
        path.rename(path.with_suffix(".original"))
        path.touch()
    data = [
        "unknown" if case == "wrong" else kind,
        str(path),
        info.st_dev,
        info.st_ino,
    ]
    receipt = (paths / "cache") / ".cv-stage-abcdefgh.json"
    receipt.write_text("{" if case == "malformed" else json.dumps(data))
    assert staging.sweep() == 0
    assert path.exists() and receipt.exists()


@pytest.mark.parametrize(
    "kind", ["embed", "archive", "import", "audio", "cut"]
)
def test_reap_only_known_names(paths, kind):
    cache = paths / "cache"
    (cache / "import").mkdir()
    source = cache / "import" / "keep.mp4"
    source.write_bytes(b"keep")
    if kind in ("embed", "archive"):
        path = paths / "media" / "channel" / f".cv-{kind}-abcdefgh.part"
        path.touch()
    else:
        parent = cache / "import" if kind == "import" else cache
        path = parent / f".cv-{kind}-abcdefgh"
        path.mkdir()
        for name in staging._FOLDERS[kind]:
            (path / name).write_bytes(b"partial")
    info = path.lstat()
    receipt = cache / ".cv-stage-abcdefgh.json"
    receipt.write_text(json.dumps([kind, str(path), info.st_dev, info.st_ino]))
    assert staging.sweep() == 1
    assert not receipt.exists() and not path.exists()
    assert source.read_bytes() == b"keep"


def test_broker_timeout_and_ping():
    with patch.object(readiness.Redis, "from_url") as connect:
        client = connect.return_value.__enter__.return_value
        client.ping.return_value = True
        assert readiness.broker()
        assert connect.call_args.kwargs["socket_timeout"] == 1
        assert connect.call_args.kwargs["socket_connect_timeout"] == 1
        connect.return_value.__exit__.assert_called_once()


def test_missing_bind(paths):
    assert not readiness.storage(paths / "missing")
    with (
        patch.object(Path, "exists", return_value=True),
        patch.object(Path, "is_dir", return_value=True),
        patch.object(os, "access", return_value=True),
        patch(
            "builtins.open",
            return_value=StringIO("30 10 1:2 /path /cache rw\n"),
        ),
    ):
        assert not readiness.storage("/youtube")


def test_invalid_and_vanished_stages(paths, monkeypatch):
    cache = paths / "cache"
    for context in (staging.stage_file, staging.stage_folder):
        with pytest.raises(ValueError), context(cache, "unknown"):
            pytest.fail("Unrecognized operation")
    path = cache / "download" / ".cv-embed-12345678.part"
    staging.discard("embed", path, 0, 0)
    with pytest.raises(ValueError):
        staging.discard("unknown", cache / ".cv-unknown-abcdefgh", 0, 0)
    link = cache / ".cv-stage-abcdefgh.json"
    link.symlink_to(paths / "db")
    assert not staging.reap(link)
    monkeypatch.setattr(Path, "glob", Mock(side_effect=PermissionError))
    assert staging.sweep() == 0


def test_no_runtime_directory(monkeypatch):
    monkeypatch.delenv("CV_RUNTIME_DIR", raising=False)
    readiness.heartbeat("worker")
    assert not readiness.recent("worker")
