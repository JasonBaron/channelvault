"""Explicit, previewed deletion of selected local channel media."""

import hashlib
import json
import re
import stat
from time import time

from channel.comment_api import IndexFailure, checked
from channel.policy_api import get_channel
from channel.src import admission, policies, selection
from channel.src.policies import require
from common.src.env_settings import EnvironmentSettings
from common.src.es_connect import ElasticWrap
from common.src.file_paths import indexed_video
from common.src.ta_redis import RedisArchivist
from common.views_base import AdminOnly, ApiBaseView
from django.core import signing
from django.db import DatabaseError
from redis.exceptions import RedisError
from requests.exceptions import RequestException
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from stats.src import processing
from video.src.index import YoutubeVideo

SALT = "channel-media-cleanup-v1"
LIMIT = 20


def filters(data):
    types = data.get("types")
    require(isinstance(types, list) and 1 <= len(types) <= 3)
    require(all(t in ("videos", "shorts", "streams") for t in types))
    tracks = data.get("tracks", "all")
    require(tracks in ("all", "video", "audio"))
    days, keep = data.get("days"), data.get("keep")
    for n in (days, keep):
        require(type(n) is int and 0 <= n <= 100000)
    require(isinstance(data.get("watched_only"), bool))
    return {
        "types": types,
        "tracks": tracks,
        "cutoff": int(time()) - days * 86400,
        "keep": keep,
        "protect": data["watched_only"],
    }


def inventory(cid):
    """Read the complete channel before applying the newest count."""
    query = {
        "query": {"term": {"channel.channel_id": cid}},
        "size": 500,
        "sort": ["youtube_id"],
        "track_total_hits": True,
        "_source": [
            "youtube_id",
            "channel.channel_id",
            "date_downloaded",
            "title",
            "vid_type",
            "player",
            "pinned",
            "favorite",
            "media_url",
            "streams.type",
        ],
    }
    rows = {}
    total = None
    while total is None or len(rows) < total:
        result = checked("ta_video/_search", data=query)["hits"]
        if total is None:
            total = result["total"]["value"]
        if total != result["total"]["value"]:
            raise IndexFailure
        hits = result["hits"]
        if not hits:
            break
        for hit in hits:
            row = hit["_source"]
            vid = row["youtube_id"]
            if vid in rows or hit["_id"] != vid:
                raise IndexFailure
            rows[vid] = row
        query["search_after"] = hits[-1]["sort"]
    if len(rows) != total:
        raise IndexFailure
    return rows.values()


def downloaded(row):
    return selection.timestamp(row.get("date_downloaded"))


def track_type(row):
    types = {s.get("type") for s in row.get("streams") or []}
    if "video" in types:
        return "video"
    return "audio" if "audio" in types else "unknown"


def inspect_file(row, cid, path):
    if row["channel"]["channel_id"] != cid:
        raise IndexFailure
    info = path.lstat()
    if (
        not stat.S_ISREG(info.st_mode)
        or info.st_nlink != 1
        or not info.st_size
    ):
        raise ValueError
    return {
        "id": row["youtube_id"],
        "title": row.get("title") or row["youtube_id"],
        "type": row["vid_type"],
        "tracks": track_type(row),
        "downloaded": downloaded(row),
        "watched": bool((row.get("player") or {}).get("watched")),
        "bytes": info.st_blocks * 512,
        "identity": [
            info.st_dev,
            info.st_ino,
            info.st_size,
            info.st_mtime_ns,
            info.st_ctime_ns,
        ],
    }


def pending(ids):
    """A queued replacement must not appear in the recovery estimate."""
    for start in range(0, len(ids), 500):
        end = start + 500
        batch = ids[start:end]
        docs = [{"_index": "ta_download", "_id": vid} for vid in batch]
        hits = checked("_mget?_source=status", data={"docs": docs})["docs"]
        if len(hits) != len(batch):
            raise IndexFailure
        for vid, hit in zip(batch, hits):
            if hit["_id"] != vid or type(hit.get("found")) is not bool:
                raise IndexFailure
            if hit["found"] and hit["_source"]["status"] != "ignore":
                yield vid


def candidates(cid, rules):
    rows = [
        r
        for r in inventory(cid)
        if r.get("vid_type") in rules["types"]
        and rules["tracks"] in ("all", track_type(r))
    ]
    rows.sort(key=lambda r: (-downloaded(r), r["youtube_id"]))
    redis = RedisArchivist()
    playing = {
        key.rsplit(":", 1)[-1]
        for key in redis.conn.scan_iter(
            match=redis.NAME_SPACE + "*:progress:*"
        )
    }
    matches = {}
    keep = rules["keep"]
    for row in rows[keep:]:
        vid = row["youtube_id"]
        if (
            vid in playing
            or selection.protected(row, rules)
            or not 0 < downloaded(row) <= rules["cutoff"]
            or not re.fullmatch(r"[A-Za-z0-9_-]{11}", vid)
        ):
            continue
        try:
            path = indexed_video(EnvironmentSettings.MEDIA_DIR, row, vid)
            matches[vid] = inspect_file(row, cid, path)
        except (FileNotFoundError, ValueError):
            continue
    for vid in pending(list(matches)):
        del matches[vid]
    return matches


def available(cid):
    get_channel(cid)
    require(
        not policies.archived(policies.read_book(), cid),
        "Archived channels are protected.",
    )


def snapshot(user, cid, rules, matches):
    digest = hashlib.sha256(json.dumps(matches, sort_keys=True).encode())
    return [user, cid, rules, digest.hexdigest()]


def preview(request, cid):
    available(cid)
    rules = filters(request.data)
    matches = candidates(cid, rules)
    token = signing.dumps(
        snapshot(request.user.pk, cid, rules, matches), salt=SALT
    )
    rows = []
    for match in reversed(matches.values()):
        rows.append({k: v for k, v in match.items() if k != "identity"})
    return Response({"token": token, "rows": rows, "limit": LIMIT})


def check_queue(vid):
    item, code = ElasticWrap(f"ta_download/_doc/{vid}").get(print_error=False)
    if code == 200 and item["_source"]["status"] == "ignore":
        return
    if code != 404 or item.get("found") is not False:
        raise IndexFailure


def remove(cid, vid, expected):
    def verify(row, path):
        if (
            selection.protected(row, {"protect": False})
            or inspect_file(row, cid, path) != expected
        ):
            raise IndexFailure

    available(cid)
    redis = RedisArchivist()
    if any(redis.conn.scan_iter(match=redis.NAME_SPACE + "*:progress:" + vid)):
        raise IndexFailure
    YoutubeVideo(vid).delete_media_file(exclude=True, verify=verify)
    result, code = ElasticWrap(f"ta_video/_doc/{vid}").get(print_error=False)
    if code != 404 or result.get("found") is not False:
        raise IndexFailure


def confirm(request, cid, completed):
    token, ids = request.data.get("token"), request.data.get("ids")
    require(isinstance(token, str) and 0 < len(token) < 2048)
    require(isinstance(ids, list) and 1 <= len(ids) <= LIMIT)
    require(all(isinstance(i, str) for i in ids) and len(set(ids)) == len(ids))
    signed = signing.loads(token, salt=SALT, max_age=300)
    if signed[:2] != [request.user.pk, cid]:
        raise signing.BadSignature
    available(cid)
    rules = signed[2]
    matches = candidates(cid, rules)
    if signed != snapshot(request.user.pk, cid, rules, matches):
        raise signing.BadSignature
    require(set(ids) <= matches.keys(), "Choose only previewed files.")
    for vid in ids:
        check_queue(vid)
    for vid in ids:
        remove(cid, vid, matches[vid])
        completed.append(vid)
    return Response({"deleted": completed})


class ChannelCleanupView(ApiBaseView):
    permission_classes = [IsAuthenticated, AdminOnly]

    def post(self, request, channel_id):
        completed = []
        try:
            policies.check_channel(channel_id)
            require(isinstance(request.data, dict))
            if request.data.get("action") == "preview":
                return preview(request, channel_id)
            require(request.data.get("action") == "delete")
            with (
                admission.lock("transfer-" + channel_id, False) as transfer,
                admission.lock("comments-" + channel_id, False) as comments,
                processing.lock("runner", False) as processor,
            ):
                require(
                    transfer and comments and processor,
                    "Channel or media processing busy. Preview again.",
                )
                return confirm(request, channel_id, completed)
        except policies.InputError as exc:
            return Response(
                {"error": exc.public_message, "deleted": completed}, status=400
            )
        except signing.BadSignature:
            return Response(
                {"error": "Preview expired or changed. Preview again."},
                status=409,
            )
        except (
            RequestException,
            IndexFailure,
            KeyError,
            OSError,
            DatabaseError,
            RedisError,
            ValueError,
            TypeError,
        ):
            return Response(
                {
                    "error": "Unable to verify the library or queue. "
                    "Changes may be partial. Check the library first.",
                    "deleted": completed,
                },
                status=502,
            )
