"""Rotate eligible channels within priority tiers."""

import logging

from common.src.es_connect import ElasticWrap
from common.src.ta_redis import RedisQueue
from requests import RequestException

LOGGER = logging.getLogger(__name__)

TURNS = "download:channel-turns"
REQUESTS = "download:individual-requests"


def remember_request(video):
    requests = RedisQueue(REQUESTS)
    requests.add(video)
    requests.conn.expire(requests.key, 30 * 86400)


def started(channel, video):
    """Charge a turn only after checking the window and stop signal."""
    if channel:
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


def subscribed_videos(visible=None):
    """Read distinct indexed members, independent of queue source and age."""
    field = "playlist_entries.youtube_id"
    query = {"term": {"playlist_subscribed": True}}
    if visible is not None:
        if not visible:
            return []
        # The Downloads page only needs badges for this page of results.
        aggregation = {
            "terms": {"field": field, "include": visible, "size": len(visible)}
        }
    else:
        aggregation = {
            "composite": {
                "size": 4000,
                "sources": [{"video": {"terms": {"field": field}}}],
            }
        }
    body = {"size": 0, "query": query, "aggs": {"members": aggregation}}
    members = []
    while True:
        try:
            result, code = ElasticWrap("ta_playlist/_search").get(
                data=body, print_error=False
            )
        except RequestException:
            LOGGER.warning(
                "Playlist lookup unavailable. Using normal priority."
            )
            return []
        if (
            code != 200
            or result.get("timed_out")
            or result.get("_shards", {}).get("failed")
        ):
            LOGGER.warning(
                "Incomplete playlist lookup. Using normal priority."
            )
            return []
        page = result["aggregations"]["members"]
        if visible is not None:
            return [bucket["key"] for bucket in page["buckets"]]
        members.extend(bucket["key"]["video"] for bucket in page["buckets"])
        if (
            not page.get("after_key")
            or len(page["buckets"]) < aggregation["composite"]["size"]
        ):
            return members
        aggregation["composite"]["after"] = page["after_key"]


def candidates(query, labels=False, members=None):
    """Read one bucket per eligible channel. Only the editor needs names."""
    group = {
        "size": 500,
        "sources": [{"id": {"terms": {"field": "channel_id"}}}],
    }
    metrics = {"first": {"min": {"field": "timestamp"}}}
    if members:
        metrics["playlist"] = {
            "filter": {"ids": {"values": members}},
            "aggs": {"first": metrics["first"]},
        }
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
            if members and entry["playlist"]["doc_count"]:
                row["playlist_first"] = (
                    entry["playlist"]["first"]["value"] or 0
                )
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
        if priority != 1 and "playlist_first" in row:
            return 1, turns.get(cid, -1), row["playlist_first"], cid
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

    members = subscribed_videos()
    if not order["enabled"]:
        sort = [{"auto_start": {"order": "desc"}}, "timestamp", "youtube_id"]
        if members:
            item = pick(query, [{"ids": {"values": members}}], sort)
            if item:
                return item
        return pick(query, [], sort) or False

    rows = rank(
        candidates(query, members=members), order, RedisQueue(TURNS).get_all()
    )
    for row in rows:
        cid = row["id"]
        priority, direction = options(order, cid)
        filters = [{"term": {"channel_id": cid}}]
        # Only the matched videos earned a High turn on a Normal/Low channel.
        if priority != 1 and "playlist_first" in row:
            filters.append({"ids": {"values": members}})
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
        item = pick(query, filters, sort)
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
