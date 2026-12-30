"""Run via check-catalog.sh against its disposable Elasticsearch instance."""

import json
import os
import time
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


def exercise():
    import django

    django.setup()
    from appsettings.src.backup import ElasticBackup
    from appsettings.src.cutover import CatalogReplacement, resolve
    from appsettings.src.index_setup import ElasticIndex, ElasticIndexWrap
    from appsettings.src.snapshot import ElasticSnapshot
    from common.src.env_settings import EnvironmentSettings
    from common.src.es_connect import ElasticWrap

    base = EnvironmentSettings.ES_URL
    if not base.startswith("https://127.0.0.1:"):
        raise RuntimeError("Only a local disposable node is supported")
    client = requests.Session()
    client.auth = (EnvironmentSettings.ES_USER, EnvironmentSettings.ES_PASS)
    wait_for_cluster(client, base)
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
        {"type": "fs", "settings": {"location": "/usr/share/elasticsearch/cv-snapshots"}},
    )

    def save(name):
        result = put(
            f"_snapshot/ta_snapshot/{name}?wait_for_completion=true",
            {"indices": snap.all_indices, "include_global_state": False},
        )
        assert result["snapshot"]["state"] == "SUCCESS"

    save("first")
    snap.create_policy()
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

    # Simulate process exit without running the ExitStack callbacks.
    interrupted = CatalogReplacement(["ta_video"])
    with interrupted.exclusive():
        interrupted.freeze(interrupted.sources["ta_video"])
        callbacks = interrupted.stack.pop_all()
    with CatalogReplacement([]).exclusive():
        pass
    put("ta_video/_doc/test?refresh=true", {"title": "recovered"})
    assert title() == "recovered" and callbacks
    print("Interrupted write block recovery passed")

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
    assert title() == "recovered"
    print("Missing alias guard and manual recovery passed")


if __name__ == "__main__":
    exercise()
