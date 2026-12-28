"""Durable, ordered immediate requests shared by the API and worker."""

from uuid import uuid4

from common.src.ta_redis import RedisArchivist, TaskRedis
from django.db import transaction
from download.models import DownloadRunState


def shift_selection(order, selected, action):
    """Shift selected runs one place without reversing their order."""
    step = -1 if action == "up" else 1
    indices = (
        range(1, len(order)) if step < 0 else range(len(order) - 2, -1, -1)
    )
    for i in indices:
        j = i + step
        if order[i] in selected and order[j] not in selected:
            order[i], order[j] = order[j], order[i]


class DownloadRun:
    """Only explicitly selected videos can restart outside the schedule."""

    def __init__(self, job=None):
        self.job = job

    @staticmethod
    def snapshot(key=1):
        return (
            DownloadRunState.objects.filter(pk=key)
            .values_list("state", flat=True)
            .first()
            or {}
        )

    @staticmethod
    @transaction.atomic
    def _update(edit, key=1):
        # SQLite has no row locks. Make the first statement a write so
        # concurrent API clicks and the worker cannot read the same old FIFO.
        DownloadRunState.objects.bulk_create(
            [DownloadRunState(pk=key)], ignore_conflicts=True
        )
        row = DownloadRunState.objects.select_for_update().get(pk=key)
        result = edit(row.state)
        row.save(update_fields=["state"])
        return result

    @classmethod
    def prepare_restart(cls):
        """Detach interrupted work before startup cleanup."""
        cache = RedisArchivist()
        legacy_key = "download:immediate"
        legacy = cache.get_message_dict(legacy_key)
        state = cls.snapshot() or legacy
        if not state:
            return None
        job = state["job"]
        stopped = TaskRedis().get_single(job).get("command") in (
            "STOP",
            "KILL",
        )
        active = state.get("active")
        manual = state.get("manual", False)
        if active and "manual" not in state:
            # The previous build identified manual transfers in Activity.
            message = cache.get_message_dict(
                "message:download:run:" + job.split("-")[0]
            )
            transfer = message.get("transfer") or {}
            manual = state.get("reserved") or (
                transfer.get("single") and transfer.get("video_id") == active
            )

        def restore(current):
            if (current or legacy) != state:
                raise RuntimeError("Download run changed during startup")
            waiting = list(state["waiting"])
            if manual and active:
                waiting.insert(0, active)
            retry = state.get("retry")
            current.clear()
            # Older leases lack the selection policy. Never widen them to
            # the whole queue. Retain only their explicit requests.
            scheduled = "scope" in state
            if stopped or (not scheduled and not waiting):
                return None
            pending = list(dict.fromkeys(waiting))
            current.update(
                job=job if retry else str(uuid4()),
                active=None if scheduled else pending.pop(0),
                manual=not scheduled,
                waiting=pending,
                reserved=True,
                recovered=True,
            )
            if scheduled:
                current["scope"] = state["scope"]
                current["interrupted"] = (
                    active
                    if active and not manual
                    else state.get("interrupted")
                )
            if retry:
                current["retry"] = retry
            return current.copy()

        recovered = cls._update(restore)
        if legacy:
            cache.del_message(legacy_key)
        return recovered

    def request(self, video):
        """Reserve the idle worker or append to its FIFO exactly once."""

        def enqueue(state):
            if not state:
                state.update(
                    job=str(uuid4()),
                    active=video,
                    manual=True,
                    waiting=[],
                    reserved=True,
                )
                return state["job"], "requested"
            if state["active"] == video:
                return state["job"], "active"
            if video not in state["waiting"]:
                state["waiting"].append(video)
            return state["job"], "queued"

        self.job, status = self._update(enqueue)
        return status

    def start(
        self, video, followups, resume=None, *, scope=None, recovered=False
    ):
        """A recovered delivery must consume its own reservation once."""

        def claim(state):
            if recovered and (
                not state.get("recovered") or state.get("scope") != scope
            ):
                return False
            if state:
                if not self._claim(state, video, resume):
                    return False
            elif video and not resume:
                # A stale broker delivery must not reopen a completed run.
                return False
            else:
                state.update(job=self.job, waiting=followups or [])
            if scope is not None:
                state["scope"] = scope
            self.interrupted = state.get("interrupted")
            state.update(active=video, manual=bool(video))
            return True

        return self._update(claim)

    def _claim(self, state, video, resume):
        if state["job"] != self.job or not state.get("reserved"):
            return False
        if state.get("retry", {}).get("key") != resume:
            return False
        if state.get("manual") and state["active"] != video:
            if not resume or video or "scope" not in state:
                return False
            state["waiting"].insert(0, state["active"])
        state.pop("reserved")
        state.pop("retry", None)
        return True

    def edit_group(self, ids, action, snapshot=None, visible=None):
        """Move a waiting selection atomically, preserving request order."""
        chosen = set(ids)

        def edit(state):
            waiting = state.get("waiting", [])
            if [v for v in waiting if v in chosen] != ids:
                return False
            if action in ("up", "down"):
                if snapshot is not None and snapshot != waiting:
                    return False
                return self._shift_waiting(waiting, chosen, action, visible)
            rest = [v for v in waiting if v not in chosen]
            if action == "top":
                rest = ids + rest
            elif action == "bottom":
                rest.extend(ids)
            elif action != "remove":
                return False
            state["waiting"] = rest
            return True

        return self._update(edit)

    @staticmethod
    def _shift_waiting(waiting, chosen, action, visible):
        # Ignore hidden/tombstoned rows without dropping pending requests.
        if visible is None:
            visible = set(waiting)
        if not chosen.issubset(visible):
            return False
        slots = [i for i, vid in enumerate(waiting) if vid in visible]
        order = [waiting[i] for i in slots]
        shift_selection(order, chosen, action)
        for i, vid in zip(slots, order):
            waiting[i] = vid
        return True

    def edit_waiting(self, video, action, anchor=None):
        """Edit only waiting IDs, under the same lock as worker selection."""

        def edit(state):
            waiting = state.get("waiting", [])
            if video not in waiting:
                return False
            if action == "remove":
                waiting.remove(video)
                return True
            if anchor not in waiting or anchor == video:
                return False
            # Use the visible neighbour, since ignored IDs may be hidden.
            # Reject stale moves if another editor already reversed the pair.
            before = waiting.index(video) < waiting.index(anchor)
            if (action, before) not in (("before", False), ("after", True)):
                return False
            waiting.remove(video)
            offset = 1 if action == "after" else 0
            waiting.insert(waiting.index(anchor) + offset, video)
            return True

        return self._update(edit)

    def take(self, candidate=None, close=False):
        """Prefer an explicit request to the next scheduled selection."""

        def select(state):
            if state.get("job") != self.job:
                raise RuntimeError("Download worker lost ownership")
            if state["waiting"]:
                state["manual"] = True
                state["active"] = state["waiting"].pop(0)
                return state["active"]
            if close:
                state.clear()
            elif candidate is not None:
                state.pop("interrupted", None)
                state.update(active=candidate, manual=False)
            else:
                state.update(active=None, manual=False)
            return None

        return self._update(select)

    def defer(self, key, due, interrupted):
        """Preserve explicit requests during a scheduled verification retry."""

        def pause(state):
            if state.get("job") != self.job:
                return []
            waiting = list(state["waiting"])
            if interrupted:
                state.update(active=interrupted, manual=True)
            if state["manual"] or waiting or "scope" in state:
                state.update(retry={"key": key, "due": due}, reserved=True)
            else:
                state.clear()
            return waiting

        return self._update(pause)

    def release(self, cancel=False):
        """A stopped or failed worker may only release its own run."""

        def finish(state):
            if state.get("job") != self.job or (
                "retry" in state and not cancel
            ):
                return []
            waiting = state["waiting"]
            state.clear()
            return waiting

        return self._update(finish)

    def positions(self):
        state = self.snapshot()
        return {vid: i for i, vid in enumerate(state.get("waiting", []), 1)}
