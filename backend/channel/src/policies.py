"""Reusable channel defaults. Never write to the existing channel settings."""

import json
import re
from copy import deepcopy
from datetime import date
from typing import LiteralString
from uuid import uuid4

from channel.models import PolicyBook
from django.db import transaction
from django.utils import timezone
from django_celery_beat.models import PeriodicTask
from task.src.config_schedule import ScheduleBuilder
from task.src.download_window import download_window, is_open

MAXIMUM = "bv*+ba/b"
AAC = "ba[ext=m4a][acodec^=mp4a]"
HD = "bv[height<=1080]+ba/b[height<=1080]"
KEEP = {"mode": "forever", "value": 0, "protect": True}
BASE = {
    "days": 0,
    "published_from": "",
    "saved_limit": 0,
    "limit": 0,
    "videos": True,
    "shorts": True,
    "streams": True,
    "members": False,
    "skip_watched": False,
    "include": "",
    "playlists": "",
    "exclude": "",
    "minimum": 0,
    "maximum": 0,
    "format": "",
    "retention": None,
    "schedule": {"mode": "global", "start": "23:00", "end": "07:00"},
}


def preset(name, fmt, days=0, limit=0, keep=0, mode="days", **extra):
    retention = {**KEEP, "mode": mode, "value": keep} if keep else KEEP
    return {
        "name": name,
        "rules": {
            **BASE,
            "format": fmt,
            "days": days,
            "limit": limit,
            "retention": retention,
            **extra,
        },
    }


BUILTINS = {
    "archive": preset("Archive", MAXIMUM),
    "news": preset("Daily news", HD.replace("1080", "720"), limit=10, keep=7),
    "podcasts": preset("Podcasts", AAC, limit=30, keep=90, shorts=False),
    "sleep": preset(
        "Sleep sounds", AAC, shorts=False, streams=False, minimum=60
    ),
    "education": preset("Educational", MAXIMUM, shorts=False),
    "entertainment": preset(
        "Entertainment", HD, limit=30, keep=14, mode="watched"
    ),
    "gaming": preset("Gaming", HD, days=30, keep=90),
}
PREFIX = "cv-policy-open:"
# The API and workers in this release are for YouTube. Reserve other
# rows for independent provider settings and non-YouTube source IDs.
YOUTUBE_BOOK = 1


def check_channel(channel):
    require(
        isinstance(channel, str)
        and re.fullmatch(r"UC[A-Za-z0-9_-]{22}", channel),
        "Invalid YouTube channel ID.",
    )


def read_book():
    row = PolicyBook.objects.filter(pk=YOUTUBE_BOOK).first()
    if row:
        return {**row.settings, "revision": row.revision}
    return {
        "revision": 0,
        "profiles": deepcopy(BUILTINS),
        "links": {},
        "originals": {},
        "retention": dict(KEEP),
    }


class InputError(ValueError):
    """Validation feedback authored by the application for display."""

    def __init__(self, message: LiteralString):
        super().__init__(message)
        self.public_message = message


def require(condition, message: LiteralString = "Invalid policy."):
    if not condition:
        raise InputError(message)


def validate_retention(value):
    require(isinstance(value, dict) and set(value) == set(KEEP))
    require(value["mode"] in ("forever", "days", "watched", "count", "gb"))
    require(type(value["protect"]) is bool)
    number = value["value"]
    require(
        type(number) is int
        and (
            number == 0
            if value["mode"] == "forever"
            else 1 <= number <= 100000
        ),
        "Enter a positive retention limit.",
    )


def validate(rules):
    require(isinstance(rules, dict))
    # Fill in fields added after the initial policy release.
    rules = {"published_from": "", "saved_limit": 0, **rules}
    require(set(rules) == set(BASE))
    for key, initial in BASE.items():
        value = rules[key]
        if key == "retention":
            if value is not None:
                validate_retention(value)
            continue
        require(type(value) is type(initial))
        if type(initial) is int:
            require(
                0 <= value <= 100000, "Use whole numbers from 0 to 100000."
            )
        if isinstance(initial, str):
            require(len(value) <= 1024 and (not value or value.strip()))
    require(
        any(rules[k] for k in ("videos", "shorts", "streams")),
        "Choose a content type.",
    )
    require(
        not rules["maximum"] or rules["minimum"] <= rules["maximum"],
        "Check the duration range.",
    )
    if cutoff := rules["published_from"]:
        try:
            valid_date = date.fromisoformat(cutoff).isoformat() == cutoff
        except ValueError:
            valid_date = False
        require(valid_date, "Use a valid publication date (YYYY-MM-DD).")
    s = rules["schedule"]
    require(
        set(s) == set(BASE["schedule"])
        and s["mode"] in ("global", "manual", "window")
    )
    for k in ("start", "end"):
        require(
            isinstance(s[k], str)
            and re.fullmatch(r"([01][0-9]|2[0-3]):[0-5][0-9]", s[k])
        )
    require(
        s["mode"] != "window" or s["start"] != s["end"],
        "Choose different start and end times.",
    )
    return rules


def effective(book, channel):
    link = book["links"].get(channel, {})
    source = (
        book["profiles"][link["profile"]]["rules"]
        if link.get("profile")
        else BASE
    )
    return {**BASE, **source, **link.get("overrides", {})}


def assigned(book, channel):
    link = book["links"].get(channel, {})
    return bool(
        link.get("profile")
        or link.get("overrides")
        or link.get("follow_since")
    )


def follow_since(book, channel, data):
    """Only the server sets the start time. Draft previews never save it."""
    since = book["links"].get(channel, {}).get("follow_since")
    enabled = data.get("future_only", bool(since))
    require(type(enabled) is bool)
    if enabled:
        return since or int(timezone.now().timestamp())
    return None


def scan_rules(book, channel, draft=None):
    """Keep per-channel start times independent of reusable profiles."""
    rules = effective(book, channel)
    if draft and "rules" in draft:
        rules = validate(draft["rules"])
    since = follow_since(book, channel, draft or {})
    return {**rules, "follow_since": since} if since else rules


def archived(book, channel):
    return bool(book["links"].get(channel, {}).get("archive"))


def save_profile(book, data):
    profiles = book["profiles"]
    key = data.get("id")
    require(key is None or isinstance(key, str) and key in profiles)
    name = data.get("name")
    require(
        isinstance(name, str) and 0 < len(name.strip()) <= 60,
        "Enter a profile name.",
    )
    name = name.strip()
    require(
        all(
            k == key or row["name"].casefold() != name.casefold()
            for k, row in profiles.items()
        ),
        "Profile name already exists.",
    )
    new = {"name": name, "rules": validate(data.get("rules"))}
    if not key:
        key = uuid4().hex
        book["originals"][key] = deepcopy(new)
    profiles[key] = new
    return key


def change_link(book, data):
    channel = data.get("channel")
    check_channel(channel)
    link = book["links"].setdefault(channel, {})
    if data["action"] == "archive":
        require(type(data.get("archive")) is bool)
        link["archive"] = data["archive"]
    else:
        profile = data.get("profile")
        require(
            isinstance(profile, str)
            and (not profile or profile in book["profiles"])
        )
        overrides = data.get("overrides")
        require(
            isinstance(overrides, dict) and overrides.keys() <= BASE.keys()
        )
        since = follow_since(book, channel, data)
        if since:
            link["follow_since"] = since
        else:
            link.pop("follow_since", None)
        # This setting belongs to the channel even without a profile.
        if "comment_limit" in data:
            limit = data["comment_limit"]
            limits = book.setdefault("comment_limits", {})
            if limit is None:
                limits.pop(channel, None)
            else:
                require(
                    type(limit) is int and 0 <= limit <= 100000,
                    "Choose Off or a limit of 1 to 100,000 comments.",
                )
                limits[channel] = limit
        link.update(profile=profile, overrides=overrides)
        validate(effective(book, channel))
    if not assigned(book, channel) and not archived(book, channel):
        del book["links"][channel]


DEFAULT_QUEUE = {"enabled": False, "default": "newest", "channels": {}}


def validate_order(order):
    directions = ("newest", "oldest")
    require(isinstance(order, dict) and set(order) == set(DEFAULT_QUEUE))
    require(type(order["enabled"]) is bool and order["default"] in directions)
    require(isinstance(order["channels"], dict))
    for cid, prefs in order["channels"].items():
        check_channel(cid)
        require(
            isinstance(prefs, dict) and prefs.keys() <= {"priority", "order"}
        )
        require(prefs.get("order", order["default"]) in directions)
        priority = prefs.get("priority", 2)
        require(type(priority) is int and priority in (1, 2, 3))
    return order


def change(book, data):
    action = data.get("action")
    key = data.get("id")
    if action == "queue_order":
        book["queue_order"] = validate_order(data.get("queue_order"))
        return None
    if action == "profile":
        return save_profile(book, data)
    if action in ("reset", "remove"):
        require(isinstance(key, str) and key in book["profiles"])
        if action == "reset":
            origin = BUILTINS if key in BUILTINS else book["originals"]
            book["profiles"][key] = deepcopy(origin[key])
        else:
            require(
                key not in BUILTINS, "Built-in profiles can only be reset."
            )
            require(
                all(v.get("profile") != key for v in book["links"].values()),
                "Detach this profile from its channels first.",
            )
            del book["originals"][key]
            del book["profiles"][key]
    elif action in ("apply", "bulk_archive"):
        ids = data.get("channels")
        require(isinstance(ids, list) and 0 < len(ids) <= 100)
        if action == "apply":
            require(data.get("profile"))
        for cid in ids:
            require(isinstance(cid, str))
            if action == "bulk_archive":
                change_link(
                    book,
                    {
                        "action": "archive",
                        "channel": cid,
                        "archive": data.get("archive"),
                    },
                )
                continue
            changes = book["links"].get(cid, {}).get("overrides", {})
            change_link(
                book,
                {
                    "action": "assign",
                    "profile": data["profile"],
                    "channel": cid,
                    "overrides": changes,
                },
            )
    elif action in ("assign", "archive"):
        change_link(book, data)
    elif action == "default":
        validate_retention(data.get("retention"))
        book["retention"] = data["retention"]
    else:
        raise InputError("Unknown operation.")
    return None


def windows(book):
    return {
        cid: effective(book, cid)["schedule"]
        for cid in book["links"]
        if effective(book, cid)["schedule"]["mode"] == "window"
    }


def blocked(book):
    clock = timezone.localtime(
        timezone=timezone.get_default_timezone()
    ).strftime("%H:%M")
    return [cid for cid, w in windows(book).items() if not is_open(w, clock)]


def sync_triggers(book):
    """Wake only the matching channels. Never edit the global trigger."""
    starts = {s["start"] for s in windows(book).values()}
    keep = [PREFIX + start for start in starts]
    PeriodicTask.objects.filter(name__startswith=PREFIX).exclude(
        name__in=keep
    ).delete()
    for start in starts:
        hour, minute = map(int, start.split(":"))
        cron = ScheduleBuilder.get_set_cron_tab(f"{minute} {hour} *")
        PeriodicTask.objects.update_or_create(
            name=PREFIX + start,
            defaults={
                "task": "download_pending",
                "crontab": cron,
                "kwargs": json.dumps({"policy_start": start}),
                "enabled": True,
            },
        )


class Conflict(Exception):
    """The editor's version has changed."""


@transaction.atomic
def update(data):
    require(isinstance(data, dict) and type(data.get("revision")) is int)
    # Take SQLite's write lock before reading the current revision.
    rev = data["revision"]
    updated = PolicyBook.objects.filter(pk=YOUTUBE_BOOK, revision=rev).update(
        revision=rev + 1
    )
    if not updated and (
        rev or PolicyBook.objects.filter(pk=YOUTUBE_BOOK).exists()
    ):
        raise Conflict
    book = read_book()
    book.pop("revision")
    old = windows(book)
    key = change(book, data)
    for channel in book["links"]:
        validate(effective(book, channel))
    new = windows(book)
    if new != old:
        global_gate = download_window()
        for cid, gate in new.items():
            if global_gate and gate != old.get(cid):
                require(
                    is_open(global_gate, gate["start"])
                    or is_open(gate, global_gate["start"]),
                    "Channel hours must overlap the global download window.",
                )
        sync_triggers(book)
    PolicyBook.objects.update_or_create(
        pk=YOUTUBE_BOOK, defaults={"settings": book, "revision": rev + 1}
    )
    return {**book, "revision": rev + 1, "saved": key}
