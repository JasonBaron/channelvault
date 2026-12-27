"""Administrator profile editing and preview."""

from appsettings.src.config import AppConfig
from channel.src import admission
from channel.src.inventory import add_inventory
from channel.src.policies import (
    BASE,
    DEFAULT_QUEUE,
    KEEP,
    Conflict,
    InputError,
    archived,
    check_channel,
    effective,
    read_book,
    require,
    scan_rules,
    update,
)
from channel.src.remote_query import (
    ScanUnavailable,
    VideoQueryBuilder,
    channel_video_types,
)
from channel.src.selection import catalog, discover, retention
from common.src.es_connect import ElasticWrap, IndexPaginate
from common.src.helper import get_channels
from common.views_base import AdminOnly, ApiBaseView
from django.core import signing
from django.utils import timezone
from download.src.channel_order import overview
from requests.exceptions import RequestException
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from task.src.download_window import download_window


def get_channel(cid):

    check_channel(cid)
    doc, code = ElasticWrap(f"ta_channel/_doc/{cid}").get()
    require(
        code == 200 and doc.get("_source", {}).get("channel_id") == cid,
        "Channel unavailable. Reload and try again.",
    )
    return doc["_source"]


def preview(book, data):
    cid = data.get("channel")
    doc = get_channel(cid)
    draft = None if data["action"] == "newest" else data
    rules = scan_rules(book, cid, draft)
    if data["action"] == "newest":
        count = data.get("count")
        require(
            type(count) is int and 1 <= count <= 500,
            "Choose 1 to 500 uploads.",
        )
        rules["limit"] = min(count, rules["limit"] or count)
    saved = IndexPaginate(
        "ta_video",
        {
            "query": {"term": {"channel.channel_id": cid}},
            "_source": [
                "youtube_id",
                "title",
                "player",
                "media_size",
                "date_downloaded",
                "published",
                "pinned",
                "favorite",
            ],
        },
    ).get_results()
    if data["action"] == "retention":
        rule = rules["retention"] or book["retention"] or KEEP
        return retention(saved, rule, archived(book, cid))
    queue = IndexPaginate(
        "ta_download",
        {
            "query": {"term": {"channel_id": cid}},
            "_source": ["youtube_id", "published", "status", "title"],
        },
    ).get_results()
    known = catalog(
        saved,
        [v for v in queue if v["status"] == "pending"],
        [v for v in queue if v["status"] == "ignore"],
        admission.excluded_ids(),
    )
    config = AppConfig().config
    tabs = channel_video_types(doc)
    options = dict(doc.get("channel_overwrites") or {})
    if data["action"] == "preview":
        depths = data.get("depths", {})
        allowed = {
            v["overwrite_key"] for v in VideoQueryBuilder.MAPPING.values()
        }
        require(isinstance(depths, dict) and depths.keys() <= allowed)
        for key, value in depths.items():
            require(
                value is None or (type(value) is int and 0 <= value <= 100000),
                "Use a scan depth from 0 to 100000 or leave it blank.",
            )
        options.update(depths)
    queries = VideoQueryBuilder(config, options).build_queries(tabs)
    _, report = discover(cid, queries, config, rules, known)
    return report


PREVIEW_SALT = "channel.newest"


def newest(book, data):
    rows = preview(book, data)
    ids = [r["id"] for r in rows if r["reason"] == "New"]
    token = signing.dumps(
        [data["channel"], book["revision"], ids],
        salt=PREVIEW_SALT,
        compress=True,
    )
    return {"rows": rows, "token": token}


def queue_newest(book, data):
    from task.tasks import extrac_dl

    token = data.get("token")
    require(isinstance(token, str))
    try:
        cid, revision, allowed = signing.loads(
            token, salt=PREVIEW_SALT, max_age=900
        )
    except signing.BadSignature as exc:
        raise InputError("Preview expired or invalid. Preview again.") from exc
    require(revision == book["revision"], "Policies changed. Preview again.")
    ids = data.get("ids")
    require(isinstance(ids, list) and 0 < len(ids) <= len(allowed))
    require(all(isinstance(i, str) and i in allowed for i in ids))
    selected = set(ids)
    require(len(selected) == len(ids))
    require(
        not admission.exclusions().filter(video_id__in=ids).exists(),
        "A selected video was deleted. Preview again.",
    )
    get_channel(cid)
    items = [
        {
            "type": "video",
            "url": vid,
            "vid_type": None,
            "expected_channel": cid,
        }
        for vid in allowed
        if vid in selected
    ]
    job = extrac_dl.delay(items, auto_start=False)
    return {"task_id": job.id}


class PolicyView(ApiBaseView):
    """Manage policy settings and preview subscription scans."""

    permission_classes = [IsAuthenticated, AdminOnly]

    def get(self, request):
        if cid := request.query_params.get("suggestion"):
            from stats.src import processing
            from stats.src.processing_groups import channel_suggestion

            try:
                channel = get_channel(cid)
                with processing.state(write=False) as state:
                    groups = state["plan"]["groups"]
                suggestion = channel_suggestion(
                    channel, groups, read_book()["profiles"]
                )
                return Response(
                    suggestion, headers={"Cache-Control": "private, no-store"}
                )
            except (ValueError, RequestException, OSError, KeyError):
                return Response(
                    {"error": "Profile suggestions unavailable."}, status=400
                )
        if request.query_params.get("exclusions") == "1":
            entries = admission.exclusions().order_by("-pk")
            if cid := request.query_params.get("channel"):
                entries = entries.filter(channel_id=cid)
            if before := request.query_params.get("before"):
                if (
                    not before.isascii()
                    or not before.isdigit()
                    or len(before) > 18
                ):
                    return Response({"error": "Invalid page."}, status=400)
                entries = entries.filter(pk__lt=int(before))
            rows = list(
                entries.values(
                    "id", "channel_id", "video_id", "title", "created_at"
                )[:51]
            )
            return Response(
                {"rows": rows[:50], "more": len(rows) > 50},
                headers={"Cache-Control": "private, no-store"},
            )
        if request.query_params.get("queue") == "1":
            book = read_book()
            order = book.get("queue_order", DEFAULT_QUEUE)
            channels = get_channels(
                False, ["channel_id", "channel_name", "channel_subscribed"]
            )
            return Response(
                {
                    "revision": book["revision"],
                    "order": order,
                    "channels": overview(channels, order),
                },
                headers={"Cache-Control": "private, no-store"},
            )
        if request.query_params.get("channels") == "1":
            channels = get_channels(False, ["channel_id", "channel_name"])
            return Response({"channels": channels})
        usage = {}
        if cid := request.query_params.get("inventory"):
            try:
                check_channel(cid)
            except InputError as exc:
                return Response({"error": exc.public_message}, status=400)
            channel = {"channel_id": cid}
            add_inventory([channel], include_queue=True)
            usage = channel["inventory"]
        return Response(
            {
                **read_book(),
                "inventory": usage,
                "base": BASE,
                "window": download_window(),
                "zone": str(timezone.get_default_timezone()),
            }
        )

    def post(self, request):
        try:
            data = request.data
            require(isinstance(data, dict))
            if data.get("action") == "scan":
                from task.tasks import update_subscribed

                cid = data.get("channel")
                require(
                    get_channel(cid).get("channel_subscribed"),
                    "Subscribe before scanning or use Download newest videos once.",
                )
                rules = effective(read_book(), cid)
                require(
                    rules["schedule"]["mode"] != "manual",
                    "Manual imports only. Use Download newest videos once.",
                )
                task = update_subscribed.delay(channel_id=cid)
                return Response({"task_id": task.id})
            if data.get("action") == "newest":
                return Response(newest(read_book(), data))
            if data.get("action") == "queue_newest":
                return Response(queue_newest(read_book(), data))
            if data.get("action") == "restore":
                require(type(data.get("id")) is int and 0 < data["id"] < 2**63)
                require(isinstance(data.get("video_id"), str))
                removed, _ = (
                    admission.exclusions()
                    .filter(pk=data["id"], video_id=data["video_id"])
                    .delete()
                )
                require(removed == 1, "Exclusion changed. Reload the list.")
                return Response({"restored": data["video_id"]})
            if data.get("action") in ("preview", "retention"):
                return Response({"rows": preview(read_book(), data)})
            if data.get("action") in ("apply", "bulk_archive"):
                ids = data.get("channels")
                require(isinstance(ids, list) and 0 < len(ids) <= 100)
                available = {
                    c["channel_id"]
                    for c in get_channels(False, ["channel_id"])
                }
                require(
                    all(isinstance(c, str) and c in available for c in ids),
                    "Reload the channel list.",
                )
            if data.get("action") in ("archive", "assign"):
                get_channel(data.get("channel"))
                if data["action"] == "assign" and "comment_limit" in data:
                    with admission.lock(f"comments-{data['channel']}"):
                        return Response(update(data))
            return Response(update(data))
        except ScanUnavailable:
            return Response(
                {"error": "Could not read channel uploads. Try again later."},
                status=502,
            )
        except Conflict:
            return Response(
                {"error": "Settings changed elsewhere. Reload before saving."},
                status=409,
            )
        except InputError as exc:
            return Response({"error": exc.public_message}, status=400)
        except ValueError:
            return Response({"error": "Invalid channel settings."}, status=400)
