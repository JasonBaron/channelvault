"""Pull the token owner's playback without changing shared retention flags."""

import logging
import os
from collections import Counter
from datetime import timedelta

from django.db import transaction
from django.utils import timezone
from playlist.src.plex import Plex, require
from playlist.views import PlaylistMissingView
from user.models import Account
from video.models import PlexPlayback

LOG = logging.getLogger(__name__)


def account():
    user = Account.objects.filter(name=os.getenv("CV_PLEX_USER") or "").first()
    require(
        user and user.is_active,
        "Set CV_PLEX_USER to an active ChannelVault account.",
    )
    return user


def vote(raw):
    # Only use the viewer's own score, on Plex's ten-point scale.
    if raw is None:
        return ""
    score = float(raw)
    require(0 <= score <= 10, "Invalid Plex user rating.")
    if score == 0:
        return ""
    return "like" if score >= 6 else "dislike"


def observation(row):
    values = dict(
        plays=int(row.get("viewCount") or 0),
        offset_ms=int(row.get("viewOffset") or 0),
        last_viewed=int(row.get("lastViewedAt") or 0),
    )
    require(min(values.values()) >= 0, "Invalid Plex playback data.")
    values["rating"] = vote(row.get("userRating"))
    return values


def observations(library, previous):
    by_id = {}
    for path, row in library.items():
        if not row:
            continue
        vid = path.split("/")[1][:-4]
        values = observation(row)
        if any(values.values()) or vid in previous:
            by_id[path] = (vid, values)
    paths = {}
    rows = [{"youtube_id": v} for v, _ in by_id.values()]
    states = PlaylistMissingView.availability(rows, sync_paths=paths)
    require(
        states is not None, "Incomplete library check. No playback imported."
    )
    for path, (vid, values) in by_id.items():
        if states[vid] == "saved" and paths.get(vid) == path:
            yield vid, values


def pull(user, library, apply=False):
    previous = {p.video_id: p for p in PlexPlayback.objects.filter(user=user)}
    changed = []
    totals = Counter()
    for vid, values in observations(library, previous):
        totals["videos"] += 1
        totals["plays"] += values["plays"]
        totals[values["rating"] or "unrated"] += 1
        old = previous.get(vid)
        if not old or any(getattr(old, k) != v for k, v in values.items()):
            changed.append(PlexPlayback(user=user, video_id=vid, **values))
    if apply and changed:
        with transaction.atomic():
            PlexPlayback.objects.bulk_create(
                changed,
                update_conflicts=True,
                unique_fields=["user", "video_id"],
                update_fields=["plays", "offset_ms", "last_viewed", "rating"],
                batch_size=100,
            )
    return (
        f"Plex playback: {totals['videos']} matched, {totals['plays']} plays, "
        f"{totals['like']} up, {totals['dislike']} down, "
        f"{totals['unrated']} unrated, "
        f"{len(changed)} changes. "
        + ("Applied." if apply else "Preview only.")
    )


def scheduled_pull():
    """Run once per open planner session, even across midnight and restarts."""
    from stats.src import processing

    now = timezone.localtime(timezone=timezone.get_default_timezone())
    with processing.state(False) as data:
        plan = data["plan"]
        if (
            data["paused"]
            or not plan["enabled"]
            or not processing.active(plan, now)
        ):
            return
        day = now.date()
        if now.strftime("%H:%M") < plan["start"]:
            day -= timedelta(days=1)
        if (
            data.get("plex_day") == str(day)
            or data.get("plex_retry", 0) > now.timestamp()
        ):
            return
    try:
        with processing.lock("plex", False) as acquired:
            if not acquired:
                return
            message = pull(account(), Plex().library(), apply=True)
    except Exception as exc:
        # Keep credentials and response bodies out of logs and planner state.
        LOG.warning(
            "Plex pull failed (%s). Retry in 30 minutes.", type(exc).__name__
        )
        with processing.state() as data:
            data["plex_retry"] = int(now.timestamp()) + 1800
    else:
        LOG.info("%s", message)
        with processing.state() as data:
            data["plex_day"] = str(day)
            data.pop("plex_retry", None)
