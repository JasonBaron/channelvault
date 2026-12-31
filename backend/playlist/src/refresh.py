"""Plan playlist metadata work independently of local video matching."""

from itertools import batched
from time import time

from common.src.es_connect import ElasticWrap


def _recent(row, settings, now):
    key = (
        "playlist_refresh_hours"
        if row.get("playlist_subscribed")
        else "channel_playlist_refresh_hours"
    )
    hours = settings.get(key)
    last = row.get("playlist_last_refresh")
    if not hours or not row.get("playlist_active"):
        return False
    return type(last) is int and 0 < last <= now < last + hours * 3600


def due_ids(candidates, config):
    """Include new IDs and keep source order for restart cursors."""
    ids = list(dict.fromkeys(candidates))
    settings = config.get("subscriptions", {})
    if not (
        settings.get("playlist_refresh_hours")
        or settings.get("channel_playlist_refresh_hours")
    ):
        return ids

    now = int(time())
    recent = set()
    for group in batched(ids, 500):
        data = {
            "size": len(group),
            "query": {"terms": {"playlist_id": list(group)}},
            "_source": [
                "playlist_id",
                "playlist_subscribed",
                "playlist_active",
                "playlist_last_refresh",
            ],
        }
        result, status = ElasticWrap("ta_playlist/_search").get(data=data)
        if status != 200:
            raise RuntimeError("Could not check playlist refresh times.")
        for hit in result["hits"]["hits"]:
            row = hit["_source"]
            if _recent(row, settings, now):
                recent.add(row["playlist_id"])
    return [pid for pid in ids if pid not in recent]
