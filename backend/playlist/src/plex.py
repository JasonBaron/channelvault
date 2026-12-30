"""One Plex TV library, scoped to the token owner's account."""

import os
import re
from collections import Counter, defaultdict
from urllib.parse import urlsplit

import requests
from common.src.credentials import CredentialError, secret
from django.core.management.base import CommandError


def require(ok, message):
    if not ok:
        raise CommandError(message)


def numeric(value):
    text = str(value)
    require(re.fullmatch("[1-9][0-9]*", text), "Invalid Plex identifier.")
    return text


class Plex:
    def __init__(self):
        self.url = os.environ.get("CV_PLEX_URL", "").rstrip("/")
        parsed = urlsplit(self.url)
        require(
            parsed.scheme in ("https", "http")
            and parsed.hostname
            and not (
                parsed.username
                or parsed.password
                or parsed.query
                or parsed.fragment
            ),
            "Set CV_PLEX_URL to the server address.",
        )
        try:
            token = secret("CV_PLEX_TOKEN")
        except CredentialError as error:
            raise CommandError(str(error)) from None
        require(token, "Set CV_PLEX_TOKEN_FILE or CV_PLEX_TOKEN.")
        self.headers = {
            "X-Plex-Token": token,
            "Accept": "application/json",
            "X-Plex-Client-Identifier": "channelvault-playlists",
        }

    def call(self, path, method="GET", **params):
        try:
            result = requests.request(
                method,
                self.url + path,
                params=params,
                headers=self.headers,
                timeout=(5, 30),
                allow_redirects=False,
            )
            require(
                200 <= result.status_code < 300,
                f"Plex returned HTTP {result.status_code} for {path}.",
            )
            if method in ("PUT", "DELETE"):
                return {}
            return result.json()["MediaContainer"]
        except (requests.RequestException, ValueError, KeyError):
            raise CommandError(
                f"Could not read Plex response for {path}."
            ) from None

    def pages(self, path, **params):
        start = 0
        total = None
        while True:
            page = self.call(
                path,
                **params,
                **{
                    "X-Plex-Container-Start": start,
                    "X-Plex-Container-Size": 250,
                },
            )
            rows = page.get("Metadata", [])
            size = page["size"]
            expected = page.get("totalSize", size)
            require(
                size == len(rows)
                and page.get("offset", 0) == start
                and total in (None, expected)
                and start + size <= expected,
                "Incomplete or changing Plex results.",
            )
            yield from rows
            total = expected
            start += size
            if start == total:
                return
            require(size, "Incomplete Plex page.")

    def library(self):
        section = numeric(os.environ.get("CV_PLEX_SECTION"))
        # Episode paths end with the stable uploader/video pair on both hosts.
        rows = self.pages(f"/library/sections/{section}/all", type=4)
        return match_files(rows)

    def items(self, key):
        rows = self.pages(f"/playlists/{numeric(key)}/items")
        items = [
            (numeric(r["ratingKey"]), numeric(r["playlistItemID"]))
            for r in rows
        ]
        require(
            len({item for _, item in items}) == len(items),
            "Repeated Plex slot ID.",
        )
        return items

    def target(self, suffix, target):
        matches = [
            r
            for r in self.pages("/playlists", playlistType="video")
            if r["title"].endswith(suffix)
        ]
        require(len(matches) <= 1, "Multiple Plex playlists have this ID.")
        if not matches:
            require(
                not target, "The selected Plex playlist no longer matches."
            )
            return None
        row = matches[0]
        key = numeric(row["ratingKey"])
        require(
            not row.get("smart")
            and row["playlistType"] == "video"
            and (not target or key == target),
            "Unexpected Plex playlist.",
        )
        return key


def match_files(rows):
    matches = defaultdict(list)
    for row in rows:
        paths = {
            part.get("file", "").replace("\\", "/")
            for media in row.get("Media", [])
            for part in media.get("Part", [])
        }
        for path in paths:
            tail = "/".join(path.split("/")[-2:])
            if re.fullmatch(
                r"[A-Za-z0-9_-]{1,200}/[A-Za-z0-9_-]{11}\.mp4", tail
            ):
                # A multi-file episode cannot identify one local video safely.
                matches[tail].append(row if len(paths) == 1 else None)
    return {
        path: rows[0] if len(rows) == 1 else None
        for path, rows in matches.items()
    }


def changes(items, desired):
    """Keep each occurrence distinct, including repeated videos."""
    current = Counter(rating for rating, _ in items)
    add = list((Counter(desired) - current).elements())
    keep = Counter(desired)
    remove = []
    for rating, slot in items:
        if keep[rating]:
            keep[rating] -= 1
        else:
            remove.append(slot)
    return add, remove


def moves(items, desired):
    """Only move out-of-place slots. Plex uses slot IDs, not rating keys."""
    ordered = list(items)
    for index, rating in enumerate(desired):
        if ordered[index][0] == rating:
            continue
        pos = next(
            i
            for i in range(index + 1, len(ordered))
            if ordered[i][0] == rating
        )
        ordered.insert(index, ordered.pop(pos))
        yield ordered[index][1], ordered[index - 1][1] if index else None


def append(plex, key, title, additions):
    machine = plex.call("/")["machineIdentifier"]
    prefix = (
        f"server://{machine}/com.plexapp.plugins.library/library/metadata/"
    )
    for start in range(0, len(additions), 100):
        end = start + 100
        uri = prefix + ",".join(additions[start:end])
        if key:
            plex.call(f"/playlists/{key}/items", "PUT", uri=uri)
        else:
            created = plex.call(
                "/playlists",
                "POST",
                type="video",
                smart=0,
                title=title,
                uri=uri,
            )
            key = numeric(created["Metadata"][0]["ratingKey"])
    return key


def desired_keys(library, data):
    desired = []
    for row in data["entries"]:
        episode = library.get(row["media_path"])
        require(
            episode,
            f"No unique Plex match at slot {row['position']}. Rescan Plex.",
        )
        desired.append(numeric(episode["ratingKey"]))
    return desired


def sync_playlist(
    plex,
    library,
    data,
    target=None,
    apply=False,
    allow_empty=False,
    *,
    guard=None,
):
    suffix = f" [CV:{data['playlist_id']}]"
    title = data["playlist_name"] + suffix
    desired = desired_keys(library, data)
    key = plex.target(suffix, target)
    old = plex.items(key) if key else []
    add, remove = changes(old, desired)
    current = [rating for rating, _ in old]
    summary = (
        f"Plex {key or 'new'}: {len(desired)} slots, add {len(add)}, "
        f"remove {len(remove)}, skipped {data['omitted']}."
    )
    if guard is not None:
        guard(current, desired)
    if current == desired:
        return summary + " Already in order."
    if not apply:
        return summary + " Preview only. Order will follow ChannelVault."
    require(
        not key or target == key,
        "Confirm the existing playlist with --target KEY.",
    )
    require(
        desired or allow_empty,
        "Empty result. Review and use --allow-empty to clear membership.",
    )
    if guard is not None:
        require(
            plex.items(key) == old,
            "Plex changed during preparation. Preview again.",
        )
    if add:
        key = append(plex, key, title, add)
    # Never prune existing slots if Plex rejected an addition or duplicate.
    items = plex.items(key)
    require(
        set(old).issubset(items)
        and Counter(r for r, _ in items) == Counter(current) + Counter(add),
        "Membership changed or Plex refused a repeat. Preview again.",
    )
    for slot in remove:
        plex.call(f"/playlists/{key}/items/{slot}", "DELETE")
    removed = set(remove)
    kept = [item for item in items if item[1] not in removed]
    for slot, after in moves(kept, desired):
        plex.call(f"/playlists/{key}/items/{slot}/move", "PUT", after=after)
    require(
        [r for r, _ in plex.items(key)] == desired,
        "Plex order did not verify. Run preview again.",
    )
    return summary + f" Verified playlist {key}."
