"""Rotate eligible channels within priority tiers."""

from common.src.es_connect import ElasticWrap
from common.src.ta_redis import RedisQueue

TURNS = "download:channel-turns"
REQUESTS = "download:individual-requests"


def remember_request(video):
    requests = RedisQueue(REQUESTS)
    requests.add(video)
    requests.conn.expire(requests.key, 30 * 86400)


def started(channel, video):
    """Charge a turn only after checking the window and stop signal."""
    RedisQueue(TURNS).add(channel)
    requests = RedisQueue(REQUESTS)
    requests.conn.zrem(requests.key, video)


def search(body):
    result, code = ElasticWrap("ta_download/_search").get(data=body)
    if (
        code != 200
        or result.get("timed_out")
        or result.get("_shards", {}).get("failed")
    ):
        raise RuntimeError("Could not read the complete download queue.")
    return result


def candidates(query, labels=False):
    """Read one bucket per eligible channel. Only the editor needs names."""
    group = {
        "size": 500,
        "sources": [{"id": {"terms": {"field": "channel_id"}}}],
    }
    metrics = {"first": {"min": {"field": "timestamp"}}}
    if labels:
        metrics["errors"] = {"filter": {"exists": {"field": "message"}}}
        metrics["sample"] = {
            "top_hits": {"size": 1, "_source": ["channel_name"]}
        }
    while True:
        result = search(
            {
                "size": 0,
                "query": query,
                "aggs": {"channels": {"composite": group, "aggs": metrics}},
            }
        )["aggregations"]["channels"]
        for entry in result["buckets"]:
            row = {
                "id": entry["key"]["id"],
                "count": entry["doc_count"],
                "first": entry["first"]["value"] or 0,
            }
            if labels:
                row["errors"] = entry.get("errors", {}).get("doc_count", 0)
                row["count"] -= row["errors"]
                hit = entry["sample"]["hits"]["hits"][0]
                row["name"] = hit["_source"].get("channel_name") or row["id"]
            yield row
        if (
            not result.get("after_key")
            or len(result["buckets"]) < group["size"]
        ):
            return
        group["after"] = result["after_key"]


def options(order, cid):
    channel = order["channels"].get(cid, {})
    return channel.get("priority", 2), channel.get("order", order["default"])


def rank(rows, order, previous):
    turns = {cid: i for i, cid in enumerate(previous)}

    def key(row):
        cid = row["id"]
        priority, _ = options(order, cid)
        return priority, turns.get(cid, -1), row["first"], cid

    return sorted(rows, key=key)


def pick(query, filters, sort):
    scoped = {"bool": {"filter": [query, *filters]}}
    hits = search({"size": 1, "query": scoped, "sort": sort})["hits"]["hits"]
    return hits[0]["_source"] if hits else None


def next_item(query, order):
    # Individual requests keep the same eligibility rules as other jobs.
    manual = RedisQueue(REQUESTS).get_all()
    if manual:
        requested = [
            {"ids": {"values": manual}},
            {"term": {"auto_start": True}},
        ]
        item = pick(query, requested, ["timestamp", "youtube_id"])
        if item:
            return item

    rows = rank(candidates(query), order, RedisQueue(TURNS).get_all())
    for row in rows:
        cid = row["id"]
        _, direction = options(order, cid)
        sort = [
            {
                "published": {
                    "order": "desc" if direction == "newest" else "asc",
                    "missing": "_last",
                }
            },
            "timestamp",
            "youtube_id",
        ]
        item = pick(query, [{"term": {"channel_id": cid}}], sort)
        if item:
            return item
    return False


def overview(channels, order):
    """Include queued channels even before their first archived video."""
    # Count both categories in the same snapshot. Worker selection is separate.
    query = {"term": {"status": "pending"}}
    found = {r["id"]: r for r in candidates(query, labels=True)}
    for channel in channels:
        cid = channel["channel_id"]
        found.setdefault(
            cid,
            {
                "id": cid,
                "count": 0,
                "first": 0,
                "name": channel.get("channel_name") or cid,
            },
        )
        found[cid]["subscribed"] = channel.get("channel_subscribed")
    for cid in order["channels"]:
        found.setdefault(cid, {"id": cid, "count": 0, "first": 0, "name": cid})
    return sorted(
        found.values(), key=lambda row: (-row["count"], row["name"].casefold())
    )
