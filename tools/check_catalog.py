"""Run via check-catalog.sh against its disposable Elasticsearch instance."""

import json
import os
import subprocess
import sys
import time
from urllib.parse import urlsplit
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

import requests


def wait_for_cluster(client, base):
    """A TLS listener may be up before Elasticsearch can authenticate."""
    deadline = time.monotonic() + 120
    status = "starting"
    while time.monotonic() < deadline:
        try:
            response = client.get(base, timeout=5, allow_redirects=False)
            status = response.status_code
            if status == 200:
                if (
                    response.json().get("cluster_name")
                    != os.environ["CV_TEST_CLUSTER"]
                ):
                    raise RuntimeError("Unexpected Elasticsearch cluster")
                return
        except (requests.ConnectionError, requests.Timeout) as error:
            status = type(error).__name__
        time.sleep(1)
    raise TimeoutError(f"Test cluster not ready. Last response: {status}")


def catalog_client():
    from common.src.env_settings import EnvironmentSettings

    base = EnvironmentSettings.ES_URL
    if not base.startswith("https://127.0.0.1:"):
        raise RuntimeError("Only a local disposable node is supported")
    client = requests.Session()
    client.auth = (EnvironmentSettings.ES_USER, EnvironmentSettings.ES_PASS)
    wait_for_cluster(client, base)
    return client, base


def interrupt_migration(stage, source, uuid):
    """Exit without context manager cleanup in a separate interpreter."""
    import django

    django.setup()
    from appsettings.src.cutover import CatalogReplacement, resolve
    from appsettings.src.index_setup import ElasticIndex, ElasticIndexWrap

    client, base = catalog_client()
    with client:
        data = client.get(f"{base}/ta_video", timeout=10).json()
        assert resolve("ta_video") == source
        assert data[source]["settings"]["index"]["uuid"] == uuid

    setup = ElasticIndexWrap()
    config = next(i for i in setup.index_config if i["index_name"] == "video")
    publish = CatalogReplacement.publish

    def stop(change, expected):
        if stage == "published":
            publish(change, expected)
        os._exit(86)

    with patch.object(CatalogReplacement, "publish", stop):
        ElasticIndex(*setup._config_split(config)).rebuild_index(set())


def exercise_library():
    """Run the release fixture on the disposable catalog and temporary DB."""
    from django.contrib.auth import get_user_model
    from django.core.management import call_command
    from django.db import connections
    from common.src.env_settings import EnvironmentSettings as env
    from common.src.ta_redis import RedisArchivist
    from appsettings.src.backup import ElasticBackup
    from appsettings.src.config import AppConfig
    import drill_fixture as drill

    cache = Path(env.CACHE_DIR)
    media = cache / "media"
    if media != Path(env.MEDIA_DIR) or any(media.iterdir()):
        raise RuntimeError("Expected empty temporary media directory")
    broker = urlsplit(env.REDIS_CON)
    if broker.hostname != "127.0.0.1" or not broker.password:
        raise RuntimeError("Expected disposable local Redis")
    if RedisArchivist().conn.dbsize() or (cache / "db.sqlite3").exists():
        raise RuntimeError("Expected unused test databases")
    call_command("migrate", interactive=False, verbosity=0)
    get_user_model().objects.create(
        name="drill", is_staff=True, is_superuser=True
    )
    folder = media / drill.CHANNEL
    archive = Path(ElasticBackup.BACKUP_DIR)
    if archive != cache / "backup":
        raise RuntimeError("Unexpected backup directory")
    archive.rename(cache / "catalog-backup")
    archive.mkdir()
    with patch.multiple(
        drill,
        CACHE=cache,
        MEDIA=media,
        FOLDER=folder,
        CLIP=cache / "fixture.mp4",
        TRACK=folder / (drill.VIDEO + ".mp4"),
    ):
        drill.put(AppConfig.ES_PATH, AppConfig.CONFIG_DEFAULTS)
        drill.seed()
        drill.restore()
        print("Library, history, keys and missing media mount checks passed")
        drill.convert_credentials()
        connections.close_all()
        drill.verify_credentials()
        print(
            "Credential migration, repeat conversion and local delivery passed"
        )
        drill.private_state()
        drill.playlist_removal()
        connections.close_all()
        drill.verify_boundaries()
        print("Per-user history and playlist deletion checks passed")


def exercise():
    import django

    django.setup()
    from appsettings.src.backup import ElasticBackup
    from appsettings.src.cutover import CatalogReplacement, resolve
    from appsettings.src.index_setup import ElasticIndex, ElasticIndexWrap
    from appsettings.src.snapshot import ElasticSnapshot
    from common.src.es_connect import ElasticWrap

    client, base = catalog_client()
    indices = client.get(base + "/_cat/indices/ta_*?format=json", timeout=10)
    indices.raise_for_status()
    if indices.json() != []:
        raise RuntimeError("Expected an empty test cluster")

    def put(path, data):
        res = client.put(base + "/" + path, json=data, timeout=60)
        res.raise_for_status()
        return res.json()

    def title():
        return ElasticWrap("ta_video/_doc/test").get()[0]["_source"]["title"]

    setup = ElasticIndexWrap()
    setup.setup()
    put("ta_video/_doc/test?refresh=true", {"title": "before"})
    snap = ElasticSnapshot()
    put(
        "_snapshot/ta_snapshot",
        {
            "type": "fs",
            "settings": {"location": "/usr/share/elasticsearch/cv-snapshots"},
        },
    )

    def save(name):
        result = put(
            f"_snapshot/ta_snapshot/{name}?wait_for_completion=true",
            {"indices": snap.all_indices, "include_global_state": False},
        )
        assert result["snapshot"]["state"] == "SUCCESS"

    save("first")
    snap.create_policy()
    stats = snap.get_snapshot_stats()
    assert stats["snapshots"][0]["id"] == "first" and stats["next_exec"]
    assert not snap._needs_startup_snapshot()
    assert snap._get_policy()
    assert snap.teardown()
    assert not snap._get_policy()
    assert snap.teardown()
    assert snap.get_single_snapshot("first")["state"] == "SUCCESS"
    print("Disabling the policy twice retained the original snapshot")
    put("ta_video/_doc/test?refresh=true", {"title": "live"})
    original = ElasticWrap.post
    attempts = []

    def fail_cutover(client, *args, **kwargs):
        if client.url.endswith("/_aliases"):
            attempts.append(client.url)
            return {}, 503
        return original(client, *args, **kwargs)

    with patch.object(ElasticWrap, "post", fail_cutover):
        try:
            snap.restore_all("first")
        except ValueError:
            pass
        else:
            raise AssertionError("Injected alias failure was ignored")
    assert len(attempts) == 1 and title() == "live"
    put("ta_video/_doc/test?refresh=true", {"title": "still writable"})
    assert snap.restore_all("first")["accepted"]
    assert title() == "before"
    print("Concrete restore and failed cutover passed")
    save("versioned")
    backups = ElasticBackup()
    Path(backups.BACKUP_DIR).mkdir(exist_ok=True)
    ElasticBackup(reason="manual").backup_all_indexes()
    [export] = backups.get_all_backup_files()
    put("ta_video/_doc/test?refresh=true", {"title": "after backup"})
    backups.restore(export["filename"])
    assert title() == "before"
    print("Real ZIP round trip passed")
    filename = "ta_backup-20261228.zip"

    def write(n):
        action = {"index": {"_index": "ta_video", "_id": "test"}}
        with ZipFile(backups._archive_path(filename), "w") as archive:
            archive.writestr(
                "es_video.json",
                (json.dumps(action) + '\n{"title":"zip"}\n') * n,
            )

    write(2)
    try:
        backups.restore(filename)
    except ValueError:
        pass
    else:
        raise AssertionError("Duplicate documents were accepted")
    assert title() == "before"
    write(1)
    backups.restore(filename)
    assert title() == "zip"
    assert snap.restore_all("versioned")["accepted"]
    assert title() == "before"
    print("Versioned snapshot restore and ZIP restore passed")
    previous = resolve("ta_video")
    for index in setup.index_config:
        if index["index_name"] == "video":
            ElasticIndex(*setup._config_split(index)).rebuild_index(set())
    assert title() == "before"
    put("ta_video/_doc/test?refresh=true", {"title": "migrated"})
    assert title() == "migrated"
    print("Migration passed")

    # Switch back to the previous generation and prove its original data
    # survived. This exercises catalog rollback, not application downgrade.
    with CatalogReplacement(["ta_video"]).exclusive() as rollback:
        assert previous and previous != rollback.sources["ta_video"]
        rollback.targets["ta_video"] = previous
        rollback.publish({"ta_video": 1})
    assert title() == "before"
    print("Catalog rollback passed")

    # Hard exits leave the lock, journal and write block to startup recovery.
    for stage in ("copied", "published"):
        source = resolve("ta_video")
        data = client.get(f"{base}/ta_video", timeout=10).json()
        uuid = data[source]["settings"]["index"]["uuid"]
        marker = CatalogReplacement._journal() / f"{source}.{uuid}"
        assert not marker.exists()
        result = subprocess.run(
            [
                sys.executable,
                "-B",
                "-c",
                "import sys; from check_catalog import interrupt_migration; "
                "interrupt_migration(*sys.argv[1:])",
                stage,
                source,
                uuid,
            ],
            cwd=Path(__file__).resolve().parent,
            timeout=90,
            check=False,
        )
        assert result.returncode == 86 and marker.is_file()
        blocked = client.get(f"{base}/{source}", timeout=10).json()
        assert (
            blocked[source]["settings"]["index"]["blocks"]["write"] == "true"
        )
        setup.setup()
        assert not marker.exists()
        current = resolve("ta_video")
        assert current and (current == source) == (stage == "copied")
        assert title() == "before"
        put("ta_video/_doc/test?refresh=true", {"title": "recovered"})
        setup.setup()
        assert resolve("ta_video") == current and title() == "recovered"
        put("ta_video/_doc/test?refresh=true", {"title": "before"})
        print(f"Recovered interrupted migration at {stage}")
    previous = resolve("ta_video")

    # A legacy upgrade could lose the alias between delete and add.
    client.delete(
        base + f"/{previous}/_alias/ta_video", timeout=10
    ).raise_for_status()
    for _ in range(2):
        try:
            setup.setup()
        except ValueError as exc:
            assert "Missing live alias ta_video" in str(exc)
        else:
            raise AssertionError("Startup hid the remaining generations")
        assert resolve("ta_video") is None
    put(f"{previous}/_alias/ta_video", {})
    setup.setup()
    assert title() == "before"
    print("Missing alias guard and manual recovery passed")
    client.delete(
        base + "/ta_video/_doc/test?refresh=true", timeout=10
    ).raise_for_status()
    exercise_library()


if __name__ == "__main__":
    exercise()
