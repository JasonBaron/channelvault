"""Only reconcile explicitly paired, previously verified Plex playlists."""

import hashlib
import json
import logging
import os
from datetime import timedelta

from common.src.file_paths import media_id
from django.core.management.base import CommandError
from django.utils import timezone
from playlist.src.plex import (
    Plex,
    desired_keys,
    numeric,
    require,
    sync_playlist,
)
from playlist.sync import snapshot, visible_playlist
from stats.src import processing
from video.src.plex_playback import account

LOG = logging.getLogger(__name__)


def pairs():
    """Validate the entire mapping before the first remote update."""
    selected = {}
    for mapping in os.getenv("CV_PLEX_PUSH", "").split(","):
        pid, _, target = mapping.strip().partition(":")
        require(
            pid
            and target
            and pid not in selected
            and target not in selected.values(),
            "Set CV_PLEX_PUSH to unique playlist_id:plex_key pairs.",
        )
        selected[media_id(pid)] = numeric(target)
    return selected


def fingerprint(value):
    return hashlib.sha256(json.dumps(value).encode()).hexdigest()


def reconcile(plex, user, library, pid, target, apply):
    data = snapshot(visible_playlist(user, pid))
    require(data["entries"], "Automatic push cannot empty a playlist.")
    scope = fingerprint(
        [plex.url, os.getenv("CV_PLEX_SECTION"), user.pk, pid, target]
    )
    with processing.state(False) as state:
        baseline = state.get("plex_baselines", {}).get(scope)

    def guard(current, desired):
        # A first run or a lost checkpoint requires a matching pair. If a
        # previous write completed just before a crash, adopt the exact match.
        require(
            current == desired or fingerprint(current) == baseline,
            "Plex differs from the last verified order. Review this pair.",
        )
        if apply:
            require(
                snapshot(visible_playlist(user, pid)) == data,
                "Playlist changed during sync.",
            )

    message = sync_playlist(plex, library, data, target, apply, guard=guard)
    if apply:
        # sync_playlist verifies the final sequence, including repeat slots.
        order = desired_keys(library, data)
        with processing.state() as state:
            state.setdefault("plex_baselines", {})[scope] = fingerprint(order)
    return message


def push(plex, user, apply):
    """Use the shared Plex lock. Continue past individual conflicts."""
    selected = pairs()
    library = plex.library()
    messages = []
    held = []
    for pid, target in selected.items():
        try:
            message = reconcile(plex, user, library, pid, target, apply)
        except Exception as exc:
            # Response bodies and source metadata may contain private details.
            held.append(f"{target} ({type(exc).__name__})")
        else:
            messages.append(message)
    if held:
        raise CommandError(
            f"{len(messages)} checked. Held Plex targets: {', '.join(held)}. "
            "Check visibility, file matches and the individual previews."
        )
    return "\n".join(messages)


def queue_push():
    """Coalesce successful downloads. Do no remote work in the downloader."""
    try:
        with processing.state() as state:
            state["plex_generation"] = state.get("plex_generation", 0) + 1
    except Exception as exc:
        LOG.warning("Plex push notification failed (%s).", type(exc).__name__)


def due(state, now):
    plan = state["plan"]
    if (
        state["paused"]
        or not plan["enabled"]
        or not processing.active(plan, now)
    ):
        return None
    day = now.date()
    if now.strftime("%H:%M") < plan["start"]:
        day -= timedelta(days=1)
    # Never acknowledge a download which arrived during this reconciliation.
    ticket = [
        str(day),
        state.get("plex_generation", 0),
        fingerprint(
            [
                os.getenv(k)
                for k in (
                    "CV_PLEX_PUSH",
                    "CV_PLEX_USER",
                    "CV_PLEX_SECTION",
                    "CV_PLEX_URL",
                )
            ]
        ),
    ]
    if (
        state.get("plex_pushed") == ticket
        or state.get("plex_next", 0) > now.timestamp()
    ):
        return None
    return ticket


def scheduled_push():
    """Reconcile nightly and after downloads during an open planner window."""
    now = timezone.localtime(timezone=timezone.get_default_timezone())
    with processing.lock("plex", False) as acquired:
        if not acquired:
            return
        with processing.state(False) as state:
            ticket = due(state, now)
        if ticket is None:
            return
        try:
            push(Plex(), account(), True)
        except Exception as exc:
            LOG.warning(
                "Plex push deferred (%s). Check plex_sync --push.",
                type(exc).__name__,
            )
            with processing.state() as state:
                state["plex_next"] = int(now.timestamp()) + 900
        else:
            LOG.info("Plex push verified.")
            with processing.state() as state:
                state["plex_pushed"] = ticket
                state["plex_next"] = int(now.timestamp()) + 300
