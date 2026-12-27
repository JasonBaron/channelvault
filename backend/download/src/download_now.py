"""Serialize immediate requests with the active download worker in Redis."""

import json
from uuid import uuid4

from common.src.ta_redis import RedisArchivist


class DownloadRun:
    """One owner, one active video and an ordered list of explicit requests."""

    KEY = "download:immediate"

    def __init__(self, job=None):
        cache = RedisArchivist()
        self.db = cache.conn
        self.key = cache.NAME_SPACE + self.KEY
        self.job = job

    def _update(self, edit):
        # WATCH retries concurrent clicks and the worker's final empty check.
        def update(pipe):
            state = json.loads(pipe.get(self.key) or "{}")
            result = edit(state)
            pipe.multi()
            if state:
                pipe.set(self.key, json.dumps(state), ex=86400)
            else:
                pipe.delete(self.key)
            return result

        return self.db.transaction(update, self.key, value_from_callable=True)

    def request(self, video):
        """Reserve the idle worker or append to its FIFO exactly once."""

        def enqueue(state):
            if not state:
                state.update(
                    job=str(uuid4()), active=video, waiting=[], reserved=True
                )
                return state["job"], "requested"
            if state["active"] == video:
                return state["job"], "active"
            if video not in state["waiting"]:
                state["waiting"].append(video)
            return state["job"], "queued"

        self.job, status = self._update(enqueue)
        return status

    def start(self, video, followups):
        """Claim a reservation or open a scheduled run or retry."""

        def claim(state):
            if state and (
                state["job"] != self.job or not state.get("reserved")
            ):
                return False
            if not state:
                state.update(
                    job=self.job, active=video, waiting=followups or []
                )
            state.pop("reserved", None)
            return True

        return self._update(claim)

    def take(self, candidate=None, close=False):
        """Prefer an explicit request to the next scheduled selection."""

        def select(state):
            if state.get("job") != self.job:
                raise RuntimeError("Download worker lost ownership")
            if state["waiting"]:
                state["active"] = state["waiting"].pop(0)
                return state["active"]
            if close:
                state.clear()
            else:
                state["active"] = candidate
            return None

        return self._update(select)

    def release(self):
        """A stopped or failed worker may only release its own run."""

        def finish(state):
            if state.get("job") != self.job:
                return []
            waiting = state["waiting"]
            state.clear()
            return waiting

        return self._update(finish)

    def positions(self):
        state = json.loads(self.db.get(self.key) or "{}")
        return {vid: i for i, vid in enumerate(state.get("waiting", []), 1)}
