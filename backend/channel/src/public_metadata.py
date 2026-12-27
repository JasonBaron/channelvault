"""Public channel observations. No cookies, media requests or inferred URLs."""

import json
import logging
import os
import re
from decimal import Decimal
from tempfile import NamedTemporaryFile
from urllib.parse import parse_qs, urlsplit

from common.src.env_settings import EnvironmentSettings
from common.src.file_paths import child_path
from download.src.yt_dlp_base import YtWrap

LOG = logging.getLogger(__name__)
CID = re.compile(r"UC[\w-]{22}", re.ASCII)
UNITS = {
    "": 1,
    "k": 1000,
    "thousand": 1000,
    "m": 10**6,
    "million": 10**6,
    "b": 10**9,
    "billion": 10**9,
}


def count_label(label):
    """Parse only explicitly named subscriber counts, never video totals."""
    if not isinstance(label, str):
        return None
    label = " ".join(label.lower().split())
    match = re.match(
        r"^((?:\d{1,3}(?:,\d{3})+|\d{1,12})(?:\.\d{1,3})?)"
        r"\s*(k|m|b|thousand|million|billion)? subscribers?\b",
        label,
        re.ASCII,
    )
    if not match:
        return None
    number, unit = match.groups()
    value = Decimal(number.replace(",", "")) * UNITS[unit or ""]
    if value == int(value) and value <= 10**10:
        return int(value)
    return None


def get(obj, *keys):
    for key in keys:
        if not isinstance(obj, dict):
            return None
        obj = obj.get(key)
    return obj


def items(obj, *keys):
    value = get(obj, *keys)
    return value if isinstance(value, list) else []


def published_links(data, view, cid):
    """Only inspect the creator attribution and this channel's navigation."""
    links = []
    tabs = items(data, "contents", "twoColumnBrowseResultsRenderer", "tabs")
    for tab in tabs:
        endpoint = get(tab, "tabRenderer", "endpoint")
        path = get(endpoint, "commandMetadata", "webCommandMetadata", "url")
        if (
            get(endpoint, "browseEndpoint", "browseId") == cid
            and isinstance(path, str)
            and re.fullmatch(
                r"/(?:@[\w.%-]+|channel/" + re.escape(cid) + r")/store/?", path
            )
        ):
            links.append("https://www.youtube.com" + path)
    for run in items(
        view, "attribution", "attributionViewModel", "text", "commandRuns"
    ):
        command = get(run, "onTap", "innertubeCommand")
        url = get(command, "urlEndpoint", "url") or get(
            command, "commandMetadata", "webCommandMetadata", "url"
        )
        if not isinstance(url, str) or len(url) > 4096:
            continue
        try:
            parsed = urlsplit(url)
            if (
                parsed.netloc in ("www.youtube.com", "youtube.com", "")
                and parsed.path == "/redirect"
            ):
                url = parse_qs(parsed.query).get("q", [""])[0]
                parsed = urlsplit(url)
            if (
                parsed.scheme == "https"
                and parsed.hostname
                and not parsed.username
                and not parsed.password
                and not parsed.port
                and "\\" not in url
                and not re.search(r"\s", url)
                and url not in links
            ):
                links.append(url)
        except ValueError:
            continue
    return links[:10]


def parse_header(text, cid):
    marker = re.search(r"\bvar ytInitialData\s*=\s*", text)
    if not marker:
        return {}
    data, _ = json.JSONDecoder().raw_decode(text[marker.end() :])
    if get(data, "metadata", "channelMetadataRenderer", "externalId") != cid:
        return {}
    view = get(
        data, "header", "pageHeaderRenderer", "content", "pageHeaderViewModel"
    )
    if not isinstance(view, dict):
        return {}
    found = set()
    for row in items(
        view, "metadata", "contentMetadataViewModel", "metadataRows"
    ):
        for part in items(row, "metadataParts"):
            for label in (
                get(part, "accessibilityLabel"),
                get(part, "text", "content"),
            ):
                count = count_label(label)
                if count is not None:
                    found.add(count)
    return {
        "count": found.pop() if len(found) == 1 else None,
        "links": published_links(data, view, cid),
    }


def fetch_header(cid):
    if not CID.fullmatch(cid):
        return {}
    try:
        text, _ = YtWrap(
            {
                "http_headers": {"Accept-Language": "en-US,en;q=0.5"},
                "socket_timeout": 8,
                "retries": 0,
            }
        ).fetch_text("https://www.youtube.com/channel/" + cid)
        return parse_header(text, cid) if text else {}
    except (ValueError, OSError, RecursionError):
        LOG.warning("Could not read public channel header for %s", cid)
        return {}


def snapshot_path(cid):
    if not CID.fullmatch(cid):
        raise ValueError("Invalid channel ID")
    return child_path(
        EnvironmentSettings.CACHE_DIR, "channel-details", cid + ".json"
    )


def previous(cid, doc):
    """Do not attach evidence to a different revision or a restored count."""
    if not doc:
        return {}
    try:
        saved = json.loads(snapshot_path(cid).read_text(encoding="utf-8"))
        if (
            isinstance(saved, dict)
            and saved.get("id") == cid
            and saved.get("refresh") == doc.get("channel_last_refresh")
            and saved.get("count") == doc.get("channel_subs")
            and isinstance(saved.get("links"), list)
            and all(isinstance(url, str) for url in saved["links"])
            and (
                saved.get("observed_at") is None
                or (
                    type(saved["observed_at"]) is int
                    and saved.get("source") in ("extractor", "header")
                    and type(saved.get("refresh")) is int
                    and 0 < saved["observed_at"] <= saved["refresh"]
                )
            )
        ):
            return saved
    except (OSError, ValueError):
        pass
    return {}


def observe(cid, old, count, header, now):
    # Legacy zero and extractor zero are ambiguous without a labeled zero.
    prior = previous(cid, old)
    if type(count) is int and 0 < count <= 10**10:
        source = "extractor"
    elif header.get("count") is not None:
        count = header["count"]
        source = "header"
    else:
        count = (old or {}).get("channel_subs")
        if (
            type(count) is not int
            or count < 0
            or (count == 0 and not prior.get("observed_at"))
        ):
            count = None
        source = None
    return {
        "id": cid,
        "refresh": now,
        "count": count,
        "observed_at": now if source else prior.get("observed_at"),
        "source": source or prior.get("source"),
        "retained": count is not None and not source,
        "links": header.get("links", []),
    }


def save(snapshot):
    """Keep optional evidence in the mounted cache, outside TA index mappings."""
    try:
        path = snapshot_path(snapshot["id"])
        path.parent.mkdir(parents=True, exist_ok=True)
        with NamedTemporaryFile(
            dir=path.parent, mode="w", encoding="utf-8", delete=False
        ) as tmp:
            try:
                json.dump(snapshot, tmp)
                tmp.flush()
                os.replace(tmp.name, path)
            finally:
                if os.path.exists(tmp.name):
                    os.unlink(tmp.name)
    except (OSError, ValueError):
        LOG.warning("Channel observation unavailable for %s", snapshot["id"])


def annotate(doc):
    saved = previous(doc["channel_id"], doc)
    if saved:
        doc["channel_observation"] = {
            key: saved.get(key)
            for key in ("observed_at", "source", "retained", "links")
        }
    if doc.get("channel_subs") == 0 and not saved.get("observed_at"):
        doc["channel_subs"] = None
