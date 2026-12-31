"""
functionality:
- wrapper around requests to call elastic search
- reusable search_after to extract total index
"""

import json
import re
from typing import Any
from urllib.parse import quote

import requests
import urllib3
from common.src.env_settings import EnvironmentSettings

# These are application routes, not arbitrary Elasticsearch URLs. Keep
# maintenance endpoints separate from document and snapshot identifiers.
_FIXED = frozenset(
    {
        "/",
        "_aliases",
        "_bulk",
        "_mget?_source=false",
        "_mget?_source=status",
        "_mget?_source=status,player.watched",
        "_mget?_source=status,player.watched,channel.channel_id,media_url",
        "_bulk?refresh=true",
        "_nodes/_all/settings",
        "_pit",
        "_search",
        "_reindex?refresh=true",
        "_snapshot/ta_snapshot",
        "_snapshot/ta_snapshot/*?sort=start_time&order=desc",
        "_slm/policy/ta_daily",
        "_slm/policy/ta_daily/_execute",
        (
            "_cluster/health?wait_for_status=yellow&timeout=60s"
            "&wait_for_active_shards=1"
        ),
        "ta_video/_mget?_source=title,player.duration",
        "ta_video/_mget?_source=published,player.duration",
        "ta_config/_create/notify",
    }
)
_INDEX = r"ta_[a-z0-9_]+"
_ROUTES = (
    rf"{_INDEX}_v\*/_settings\?expand_wildcards=all&allow_no_indices=true",
    r"ta_config/_update/notify\?if_seq_no=[0-9]+&if_primary_term=[0-9]+",
    rf"{_INDEX}(?:,{_INDEX})*/_(?:search/?|pit\?keep_alive=[1-9][0-9]*m)",
    rf"{_INDEX}(?:/_(?:alias|count|mapping|refresh|block/write|settings))?",
    rf"{_INDEX}/_clone/{_INDEX}\?wait_for_active_shards=1",
    rf"{_INDEX}/_(?:doc|update)/[A-Za-z0-9_-]+/?(?:\?refresh=true)?",
    (
        rf"{_INDEX}/_(?:update|delete)_by_query"
        r"(?:\?(?:refresh=true|wait_for_completion=true))?"
    ),
    r"ta_video/_doc/[A-Za-z0-9_-]+\?_source=channel\.channel_id,comment_count",
    r"ta_video/_update_by_query\?pipeline=watch_[A-Za-z0-9_-]+"
    r"(?:&refresh=true)?",
    r"_ingest/pipeline/watch_[A-Za-z0-9_-]+",
    r"_snapshot/ta_snapshot/[A-Za-z0-9_-][A-Za-z0-9_.-]*"
    r"(?:/_restore(?:\?wait_for_completion=true)?)?",
)


def _endpoint(path: str) -> str:
    """Keep the configured proxy prefix and reject unexpected routes."""
    base = EnvironmentSettings.ES_URL.rstrip("/")
    for route in _FIXED:
        if path == route:
            return base + "/" + route.lstrip("/")
    for pattern in _ROUTES:
        if re.fullmatch(pattern, path):
            return base + "/" + quote(path, safe="/,?=&")
    raise ValueError("Unsupported Elasticsearch request path")


class ElasticWrap:
    """makes all calls to elastic search
    returns response json and status code tuple
    """

    def __init__(self, path: str):
        self.url: str = _endpoint(path)
        # Bound connect and idle read time separately. A timeout does not
        # cancel a server-side write, so never retry it automatically.
        maintenance = (
            "_reindex",
            "_snapshot/",
            "_update_by_query",
            "_delete_by_query",
        )
        self.write_timeout = (
            5,
            1800 if any(op in path for op in maintenance) else 120,
        )
        self.auth: tuple[str, str] = (
            EnvironmentSettings.ES_USER,
            EnvironmentSettings.ES_PASS,
        )

        if EnvironmentSettings.ES_DISABLE_VERIFY_SSL:
            urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

    def get(
        self,
        data: bool | dict = False,
        timeout: int = 10,
        print_error: bool = True,
    ) -> tuple[dict, int]:
        """get data from es"""

        kwargs: dict[str, Any] = {
            "auth": self.auth,
            "timeout": timeout,
        }

        if EnvironmentSettings.ES_DISABLE_VERIFY_SSL:
            kwargs["verify"] = False

        if data:
            kwargs["json"] = data

        response = requests.get(self.url, allow_redirects=False, **kwargs)

        if print_error and not response.ok:
            print(f"Elasticsearch GET failed (HTTP {response.status_code})")

        return response.json(), response.status_code

    def post(
        self,
        data: bool | dict | str = False,
        ndjson: bool = False,
        print_error: bool = True,
    ) -> tuple[dict, int]:
        """post data to es"""

        kwargs: dict[str, Any] = {"auth": self.auth}

        if ndjson and data:
            kwargs.update(
                {
                    "headers": {"Content-type": "application/x-ndjson"},
                    "data": data,
                }
            )
        elif data:
            kwargs.update(
                {
                    "headers": {"Content-type": "application/json"},
                    "data": json.dumps(data),
                }
            )

        if EnvironmentSettings.ES_DISABLE_VERIFY_SSL:
            kwargs["verify"] = False

        response = requests.post(
            self.url,
            allow_redirects=False,
            timeout=self.write_timeout,
            **kwargs,
        )

        if print_error and not response.ok:
            print(f"Elasticsearch POST failed (HTTP {response.status_code})")

        return response.json(), response.status_code

    def put(
        self,
        data: bool | dict | None = False,
        refresh: bool = False,
    ) -> tuple[dict, Any]:
        """put data to es"""

        url = f"{self.url}/?refresh=true" if refresh else self.url

        kwargs: dict[str, Any] = {
            "json": data,
            "auth": self.auth,
        }

        if EnvironmentSettings.ES_DISABLE_VERIFY_SSL:
            kwargs["verify"] = False

        response = requests.put(
            url, allow_redirects=False, timeout=self.write_timeout, **kwargs
        )

        if not response.ok:
            print(f"Elasticsearch PUT failed (HTTP {response.status_code})")
            raise ValueError("failed to add item to index")

        return response.json(), response.status_code

    def delete(
        self,
        data: bool | dict = False,
        refresh: bool = False,
        print_error: bool = True,
    ) -> tuple[dict, Any]:
        """delete document from es"""

        url = f"{self.url}/?refresh=true" if refresh else self.url

        kwargs: dict[str, Any] = {"auth": self.auth}

        if data:
            kwargs["json"] = data

        if EnvironmentSettings.ES_DISABLE_VERIFY_SSL:
            kwargs["verify"] = False

        response = requests.delete(
            url, allow_redirects=False, timeout=self.write_timeout, **kwargs
        )

        if print_error and not response.ok:
            print(f"Elasticsearch DELETE failed (HTTP {response.status_code})")

        return response.json(), response.status_code


class IndexPaginate:
    """use search_after to go through whole index
    kwargs:
    - size: int, overwrite DEFAULT_SIZE
    - keep_source: bool, keep _source key from es results
    - callback: obj, Class implementing run method callback for every loop
    - task: task object to send notification
    - total: int, total items in index for progress message
    - timeout: int, overwrite timeout in get request
    - pit_keep_alive: int, overwrite pit valid
    """

    DEFAULT_SIZE = 500

    def __init__(self, index_name, data, **kwargs):
        self.index_name = index_name
        self.data = data
        self.pit_id = False
        self.kwargs = kwargs

    def get_results(self):
        """get all results, add task and total for notifications"""
        self.get_pit()
        self.validate_data()
        all_results = self.run_loop()
        self.clean_pit()
        return all_results

    def get_pit(self):
        """get pit for index"""
        keep_alive = self.kwargs.get("pit_keep_alive", 15)
        path = f"{self.index_name}/_pit?keep_alive={keep_alive}m"
        response, _ = ElasticWrap(path).post()
        self.pit_id = response["id"]

    def validate_data(self):
        """add pit and size to data"""
        if not self.data:
            self.data = {}

        if "query" not in self.data.keys():
            self.data.update({"query": {"match_all": {}}})

        if "sort" not in self.data.keys():
            self.data.update({"sort": [{"_doc": {"order": "desc"}}]})

        self.data["size"] = self.kwargs.get("size") or self.DEFAULT_SIZE
        self.data["pit"] = {"id": self.pit_id, "keep_alive": "15m"}

    def run_loop(self):
        """loop through results until last hit"""
        all_results = []
        counter = 0
        while True:
            get_kwargs = {"data": self.data}
            if timeout_overwrite := self.kwargs.get("timeout"):
                get_kwargs.update({"timeout": timeout_overwrite})

            response, _ = ElasticWrap("_search").get(**get_kwargs)
            all_hits = response["hits"]["hits"]
            if not all_hits:
                break

            for hit in all_hits:
                if self.kwargs.get("keep_source"):
                    all_results.append(hit)
                else:
                    all_results.append(hit["_source"])

            if self.kwargs.get("callback"):
                self.kwargs.get("callback")(
                    all_hits, self.index_name, counter=counter
                ).run()

            if self.kwargs.get("task"):
                print(f"{self.index_name}: processing page {counter}")
                self._notify(len(all_results))

            counter += 1

            # update search_after with last hit data
            self.data["search_after"] = all_hits[-1]["sort"]

        return all_results

    def _notify(self, processed):
        """send notification on task"""
        total = self.kwargs.get("total")
        progress = processed / total
        index_clean = self.index_name.lstrip("ta_").title()
        message = [f"Processing {index_clean}s {processed}/{total}"]
        from task.src.job_log import record

        task = self.kwargs.get("task")
        record(
            task,
            "processed",
            index=self.index_name.removeprefix("ta_"),
            current=processed,
            total=total,
        )
        task.send_progress(message, progress=progress)

    def clean_pit(self):
        """delete pit from elastic search"""
        ElasticWrap("_pit").delete(data={"id": self.pit_id})
