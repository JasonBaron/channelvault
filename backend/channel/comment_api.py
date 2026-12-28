"""Preview and purge indexed comments for a single channel."""

import hashlib
import json

from channel.policy_api import get_channel
from channel.src.admission import lock
from channel.src.policies import InputError, check_channel, require
from common.src.es_connect import ElasticWrap
from common.views_base import AdminOnly, ApiBaseView
from django.core import signing
from requests.exceptions import RequestException
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

SALT = "channel-comment-purge"
BATCH = 500


class IndexFailure(Exception):
    """An incomplete index response cannot establish success."""


def checked(path, **kwargs):
    result, code = ElasticWrap(path).post(**kwargs)
    if (
        code != 200
        or result.get("timed_out")
        or result.get("_shards", {}).get("failed")
        or result.get("errors")
    ):
        raise IndexFailure
    return result


def records(index, query):
    """Collect only IDs and versions. No comment text enters the preview."""
    checked(f"{index}/_refresh")
    body = {
        "query": query,
        "size": BATCH,
        "sort": ["youtube_id"],
        "seq_no_primary_term": True,
        "track_total_hits": True,
        "_source": False,
    }
    if index == "ta_comment":
        body["aggs"] = {
            "comments": {
                "value_count": {"field": "comment_comments.comment_id"}
            }
        }
    rows = []
    while True:
        response = checked(f"{index}/_search", data=body)
        if "search_after" not in body:
            total = response["hits"]["total"]["value"]
            count = (
                response["aggregations"]["comments"]["value"]
                if "aggs" in body
                else 0
            )
            body.pop("aggs", None)
            body["track_total_hits"] = False
        hits = response["hits"]["hits"]
        for hit in hits:
            rows.append(
                {
                    "_index": index,
                    "_id": hit["_id"],
                    "if_seq_no": hit["_seq_no"],
                    "if_primary_term": hit["_primary_term"],
                }
            )
        if len(rows) >= total or not hits:
            break
        body["search_after"] = hits[-1]["sort"]
    if len(rows) != total or len({row["_id"] for row in rows}) != total:
        raise IndexFailure
    return rows, count


def apply_batch(rows, action):
    expected = {"delete": "ta_comment", "update": "ta_video"}[action]
    if any(row["_index"] != expected for row in rows):
        raise IndexFailure
    for start in range(0, len(rows), BATCH):
        end = start + BATCH
        batch = rows[start:end]
        lines = []
        for row in batch:
            lines.append(json.dumps({action: row}))
            if action == "update":
                lines.append(
                    json.dumps(
                        {
                            "script": {
                                "source": "ctx._source.remove('comment_count')"
                            }
                        }
                    )
                )
        result = checked(
            "_bulk?refresh=true", data="\n".join(lines) + "\n", ndjson=True
        )
        if len(result["items"]) != len(batch) or any(
            item[action]["status"] != 200 for item in result["items"]
        ):
            raise IndexFailure


def review(request, cid):
    confirmed = None
    if request.data["action"] == "purge":
        token = request.data.get("token")
        require(
            isinstance(token, str) and bool(token), "Preview the purge first."
        )
        confirmed = signing.loads(token, salt=SALT, max_age=300)
        if confirmed[:2] != [request.user.pk, cid]:
            raise signing.BadSignature
    channel = get_channel(cid)
    comments, count = records(
        "ta_comment", {"term": {"comment_channel_id": cid}}
    )
    videos, _ = records(
        "ta_video",
        {
            "bool": {
                "filter": [
                    {"term": {"channel.channel_id": cid}},
                    {"exists": {"field": "comment_count"}},
                ]
            }
        },
    )
    digest = hashlib.sha256(
        json.dumps([comments, videos]).encode()
    ).hexdigest()
    snapshot = [request.user.pk, cid, digest]
    summary = {
        "channel": channel["channel_name"],
        "records": len(comments),
        "comments": count,
        "videos": len(videos),
    }
    if request.data["action"] == "preview":
        return Response(
            {**summary, "token": signing.dumps(snapshot, salt=SALT)}
        )
    if confirmed != snapshot:
        return Response(
            {"error": "Records changed. Preview again."}, status=409
        )

    # Only delete comment documents. A retry can repair leftover video counts.
    apply_batch(comments, "delete")
    apply_batch(videos, "update")
    return Response(summary)


class ChannelCommentsView(ApiBaseView):
    """Administrator-only, local index maintenance."""

    permission_classes = [IsAuthenticated, AdminOnly]

    def post(self, request, channel_id):
        try:
            check_channel(channel_id)
            require(
                isinstance(request.data, dict)
                and request.data.get("action") in ("preview", "purge")
            )
            with lock(f"comments-{channel_id}", wait=False) as acquired:
                if not acquired:
                    return Response(
                        {"error": "Comments are busy. Try again."}, status=409
                    )
                return review(request, channel_id)
        except InputError as exc:
            return Response({"error": exc.public_message}, status=400)
        except signing.BadSignature:
            return Response(
                {"error": "Confirmation invalid or expired. Preview again."},
                status=409,
            )
        except (RequestException, IndexFailure, KeyError, OSError, ValueError):
            return Response(
                {
                    "error": "Index check failed. Changes may be partial. "
                    "Preview again before retrying."
                },
                status=502,
            )
