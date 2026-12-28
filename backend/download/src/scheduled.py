"""Persist scheduled positions independently of the immediate FIFO."""

from download.src import channel_order
from download.src.download_now import DownloadRun, shift_selection

# Row 1 is the worker lease. Its release must never clear scheduled edits.
ORDER = 2


def read():
    return DownloadRun.snapshot(ORDER) or {
        "first": [],
        "last": [],
        "revision": 0,
    }


def sort(state):
    first, last = state["first"], state["last"]
    if not first and not last:
        return []
    scores = dict(zip(first, range(-len(first), 0)))
    scores.update({vid: n for n, vid in enumerate(last, 1)})
    script = {
        "lang": "painless",
        "source": (
            "return params.ranks.getOrDefault(" "doc['youtube_id'].value, 0);"
        ),
        "params": {"ranks": scores},
    }
    return [{"_script": {"type": "number", "order": "asc", "script": script}}]


def _step(first, last, ids, action):
    """The automatic queue occupies one slot between First and Last."""
    selected = set(ids)
    pinned = set(first) | set(last)
    automatic = [vid for vid in ids if vid not in pinned]
    # A selected run moving across the inner edge returns to rotation.
    if action == "up":
        shift_selection(first, selected, action)
        first.extend(automatic)
        tail = [None, *last]
        shift_selection(tail, selected, action)
        start = tail.index(None) + 1
        last[:] = tail[start:]
    else:
        shift_selection(last, selected, action)
        last[:0] = automatic
        head = [*first, None]
        shift_selection(head, selected, action)
        first[:] = head[: head.index(None)]


def move(state, ids, action):
    """Move the selection atomically across scheduled priority groups."""
    first = state.setdefault("first", [])
    last = state.setdefault("last", [])
    if action in ("up", "down"):
        _step(first, last, ids, action)
    else:
        selected = set(ids)
        first[:] = [v for v in first if v not in selected]
        last[:] = [v for v in last if v not in selected]
        if action == "top":
            first[:0] = ids
        elif action == "bottom":
            last.extend(ids)
    state["revision"] = state.get("revision", 0) + 1


def edit(ids, action, revision):
    def update(state):
        run = DownloadRun.snapshot()
        protected = set(run.get("waiting", [])) | {run.get("active")}
        if state.get("revision", 0) != revision or protected.intersection(ids):
            return False
        move(state, ids, action)
        return True

    return DownloadRun._update(update, ORDER)


def discard(video):
    state = read()
    if video in state["first"] or video in state["last"]:
        DownloadRun._update(lambda s: move(s, [video], "auto"), ORDER)


def prune():
    """Retire overrides removed by a filtered bulk edit."""
    state = read()
    ordered = state["first"] + state["last"]
    if not ordered:
        return
    stale = set(ordered)
    for start in range(0, len(ordered), 500):
        end = start + 500
        batch = ordered[start:end]
        filters = [{"ids": {"values": batch}}, {"term": {"status": "pending"}}]
        result = channel_order.search(
            {
                "query": {"bool": {"filter": filters}},
                "_source": False,
                "size": len(batch),
            }
        )
        stale.difference_update(hit["_id"] for hit in result["hits"]["hits"])
    if stale:
        edit(sorted(stale), "auto", state["revision"])


def next_item(query, order, state):
    """Keep the worker's original eligibility filters in all three groups."""
    first, last = state["first"], state["last"]
    if first:
        item = channel_order.pick(
            query, [{"ids": {"values": first}}], sort(state)
        )
        if item:
            return item
    if not last:
        return channel_order.next_item(query, order)
    tail = {"ids": {"values": last}}
    middle = {"bool": {"filter": [query], "must_not": [tail]}}
    return (
        channel_order.next_item(middle, order)
        or channel_order.pick(query, [tail], sort(state))
        or False
    )
