"""Summarize the local indexes for one page without contacting YouTube."""

import logging

from common.src.es_connect import ElasticWrap
from requests.exceptions import RequestException

LOGGER = logging.getLogger(__name__)


def _buckets(index, field, ids, metrics):
    query = {
        "size": 0,
        "query": {"terms": {field: ids}},
        "aggs": {
            "channels": {
                "terms": {"field": field, "size": len(ids)},
                "aggs": metrics,
            }
        },
    }
    try:
        result, code = ElasticWrap(f"{index}/_search").get(
            data=query, timeout=3, print_error=False
        )
    except RequestException:
        LOGGER.warning("Channel totals unavailable for %s", index)
        return None
    if (
        code != 200
        or result.get("timed_out")
        or result.get("_shards", {}).get("failed")
    ):
        return None

    group = result.get("aggregations", {}).get("channels", {})
    if "buckets" not in group or group.get("sum_other_doc_count"):
        return None
    return {row["key"]: row for row in group["buckets"]}


def add_inventory(channels, include_queue):
    """Missing buckets mean zero only after a successful aggregation."""
    if not channels:
        return
    ids = [row["channel_id"] for row in channels]
    library = _buckets(
        "ta_video",
        "channel.channel_id",
        ids,
        {
            "bytes": {"sum": {"field": "media_size"}},
            "sized": {"value_count": {"field": "media_size"}},
            "latest": {"max": {"field": "date_downloaded"}},
        },
    )
    queue = None
    if include_queue:
        queue = _buckets(
            "ta_download",
            "channel_id",
            ids,
            {
                "queued": {"filter": {"term": {"status": "pending"}}},
                "ignored": {"filter": {"term": {"status": "ignore"}}},
            },
        )

    for channel in channels:
        cid = channel["channel_id"]
        totals = {}
        if library is not None:
            row = library.get(cid)
            totals["saved"] = row["doc_count"] if row else 0
            if not row or row["sized"]["value"] == row["doc_count"]:
                totals["media_size"] = int(row["bytes"]["value"]) if row else 0
            if row and row["latest"]["value"] is not None:
                # Elasticsearch date metrics return milliseconds.
                totals["last_download_ms"] = int(row["latest"]["value"])
        if queue is not None:
            row = queue.get(cid)
            for name in ("queued", "ignored"):
                totals[name] = row[name]["doc_count"] if row else 0
        channel["inventory"] = totals
