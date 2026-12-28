"""Stage maintenance work outside the live namespace, then switch together."""

import re
from contextlib import ExitStack, contextmanager
from uuid import uuid4

from common.src.env_settings import EnvironmentSettings
from common.src.es_connect import ElasticWrap
from common.src.file_paths import child_path
from common.src.helper import get_mapping


def checked(result):
    """HTTP success alone does not guarantee complete shard operations."""
    data, status = result
    if (
        status not in (200, 201)
        or data.get("error")
        or data.get("errors")
        or data.get("acknowledged") is False
        or data.get("timed_out")
        or data.get("failures")
        or data.get("_shards", {}).get("failed")
    ):
        raise ValueError("Incomplete Elasticsearch maintenance operation")
    return data


def count(name):
    checked(ElasticWrap(f"{name}/_refresh").post())
    response = checked(ElasticWrap(f"{name}/_count").get())
    shards = response["_shards"]
    if not shards["total"] or shards["successful"] != shards["total"]:
        raise ValueError("Incomplete index count")
    return response["count"]


def resolve(name):
    """Refuse to guess if a namespace resolves to multiple indexes."""
    data, status = ElasticWrap(name).get(print_error=False)
    if (
        status == 404
        and data.get("error", {}).get("type") == "index_not_found_exception"
    ):
        return None
    checked((data, status))
    if len(data) != 1:
        raise ValueError("Expected a single live index")
    physical, details = next(iter(data.items()))
    if not re.fullmatch(rf"{name}(?:_v[0-9]+)?", physical):
        raise ValueError("Unexpected index version")
    aliases = details["aliases"]
    if physical == name and aliases:
        raise ValueError("Cannot replace an index with other aliases")
    if physical != name and name not in aliases:
        raise ValueError("Missing live alias")
    if details["settings"]["index"].get("blocks", {}).get("write") in (
        "true",
        True,
    ):
        raise ValueError(f"{physical} already has a write block")
    return physical


class CatalogReplacement:
    """One operation gets fresh names even after a failed or killed attempt."""

    def __init__(self, names):
        self.version = uuid4().int
        self.targets = {name: f"{name}_v{self.version}" for name in names}
        self.sources = {}
        self.frozen = set()
        self.stack = ExitStack()

    @contextmanager
    def exclusive(self):
        # The shared lock module imports Django models.
        from channel.src.admission import lock

        with lock("catalog-replacement", wait=False) as acquired:
            if not acquired:
                raise ValueError("Another catalog operation is running")
            self._recover_blocks()
            self.sources = {name: resolve(name) for name in self.targets}
            with self.stack:
                yield self

    @staticmethod
    def _journal():
        directory = child_path(EnvironmentSettings.CACHE_DIR, "catalog-blocks")
        directory.mkdir(mode=0o700, exist_ok=True)
        return directory

    def _recover_blocks(self):
        # Only recover our own markers under the shared maintenance lock.
        names = {"ta_" + row["index_name"] for row in get_mapping()}
        for marker in self._journal().iterdir():
            source, _, uuid = marker.name.partition(".")
            if (
                re.sub(r"_v[0-9]+$", "", source) in names
                and re.fullmatch(r"[a-zA-Z0-9_-]+", uuid)
                and not marker.is_symlink()
                and marker.is_file()
            ):
                self._unfreeze(source, uuid, marker)

    def freeze(self, source):
        """Finish outstanding writes before cloning or reindexing."""
        if source in self.frozen:
            return
        settings = checked(ElasticWrap(source).get())[source]["settings"][
            "index"
        ]
        if settings.get("blocks", {}).get("write") in ("true", True):
            raise ValueError("Source already blocked")
        uuid = settings["uuid"]
        marker = child_path(self._journal(), f"{source}.{uuid}")
        marker.touch(exist_ok=False)
        self.frozen.add(source)
        self.stack.callback(self._unfreeze, source, uuid, marker)
        data = checked(ElasticWrap(f"{source}/_block/write").put(None))
        if not data.get("acknowledged") or not data.get("shards_acknowledged"):
            raise ValueError("Write block not confirmed")

    @staticmethod
    def _unfreeze(source, uuid, marker):
        # Do not change settings through a new alias after cutover.
        data = checked(ElasticWrap(source).get())
        if (
            source in data
            and data[source]["settings"]["index"]["uuid"] == uuid
        ):
            checked(
                ElasticWrap(f"{source}/_settings").put(
                    {"index.blocks.write": None}
                )
            )

        marker.unlink()

    def _preserve_concrete(self, name):
        """An alias cannot coexist with the legacy index of the same name."""
        self.freeze(name)
        safety = f"{name}_v{uuid4().int}"
        checked(
            ElasticWrap(
                f"{name}/_clone/{safety}?wait_for_active_shards=1"
            ).post(
                data={
                    "settings": {
                        "index.blocks.write": False,
                        "index.number_of_replicas": 0,
                    }
                }
            )
        )
        if count(name) != count(safety):
            raise ValueError("Safety copy count mismatch")
        print(f"[{name}] retained previous data in {safety}")

    def publish(self, expected):
        if not self.targets or self.targets.keys() != expected.keys():
            raise ValueError("Incomplete replacement")
        for name, target in self.targets.items():
            if count(target) != expected[name]:
                raise ValueError(f"Replacement count mismatch for {name}")

        actions = []
        for name, target in self.targets.items():
            current = self.sources[name]
            if current == name:
                self._preserve_concrete(name)
                actions.append({"remove_index": {"index": name}})
            elif current:
                # Detach only. Keep the previous physical index for recovery.
                actions.append(
                    {
                        "remove": {
                            "index": current,
                            "alias": name,
                            "must_exist": True,
                        }
                    }
                )
                print(f"[{name}] retained previous data in {current}")
            actions.append(
                {
                    "add": {
                        "index": target,
                        "alias": name,
                        "is_write_index": True,
                    }
                }
            )
        data = checked(ElasticWrap("_aliases").post(data={"actions": actions}))
        if not data.get("acknowledged"):
            raise ValueError("Catalog switch was not acknowledged")
