"""Read only the local IDs and states needed for a browser-side preview."""

import re

from common.src.es_connect import ElasticWrap


def inventory():
    result = {}
    for index, fields in (
        ("ta_download", ["youtube_id", "status"]),
        ("ta_video", ["youtube_id", "player.watched"]),
    ):
        for item in documents(index, fields):
            if index == "ta_video":
                state = (
                    "Watched"
                    if item.get("player", {}).get("watched")
                    else "Saved"
                )
            else:
                state = {"pending": "Queued", "ignore": "Ignored"}.get(
                    item.get("status"), "Other queue state"
                )
            result[item["youtube_id"]] = state
    return result


def documents(index, fields):
    """Reject incomplete results."""
    query = {
        "size": 2000,
        "sort": [{"youtube_id": "asc"}],
        "_source": fields,
        "track_total_hits": True,
    }
    count, total = 0, None
    while True:
        result, code = ElasticWrap(index + "/_search").get(
            query, print_error=False
        )
        if (
            code != 200
            or result.get("timed_out")
            or result["_shards"]["failed"]
        ):
            raise ValueError("Index unavailable")
        hits = result["hits"]
        if total is None:
            total = hits["total"]["value"]
        if hits["total"]["value"] != total or total > 250000:
            raise ValueError("Unstable or oversized inventory")
        for hit in hits["hits"]:
            key = hit["_source"]["youtube_id"]
            if not re.fullmatch("[A-Za-z0-9_-]{11}", key) or hit["sort"] != [
                key
            ]:
                raise ValueError("Invalid source ID")
            yield hit["_source"]
        count += len(hits["hits"])
        if count == total:
            return
        if (
            count > total
            or not hits["hits"]
            or hits["hits"][-1]["sort"] == query.get("search_after")
        ):
            raise ValueError("Incomplete inventory")
        query["search_after"] = hits["hits"][-1]["sort"]
