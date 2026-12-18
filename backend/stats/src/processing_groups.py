"""Local, advisory show groups. Never change a channel on lookup."""

from functools import lru_cache
from pathlib import Path

from channel.src.policies import archived, assigned, require
from common.src.es_connect import ElasticWrap

GROUPS = {
    "Gaming": ("gaming", "gameplay", "let's play", "esports"),
    "Workshop": ("diy", "woodworking", "workshop", "home improvement"),
    "Cooking": ("cooking", "recipes", "baking"),
    "Sleep": ("sleep", "sleep sounds", "white noise", "asmr"),
    "Talk": ("podcast", "podcasts", "interview", "interviews"),
    "Education": ("education", "science & technology", "tutorial"),
    "News": ("news", "news & politics"),
    "Entertainment": (
        "entertainment",
        "film and animation",
        "film & animation",
        "comedy",
    ),
    "Music": ("music",),
    "Sports": ("sports",),
    "How-to": ("howto & style", "how-to", "howto"),
    "Travel": ("travel & events", "travel"),
    "Vehicles": ("autos & vehicles",),
    "Animals": ("pets & animals",),
    "Vlogs": ("people & blogs", "vlog"),
    "Community": ("nonprofits & activism",),
    "Other": (),
}
DEFAULTS = {
    "Gaming": "gaming",
    "Talk": "podcasts",
    "Sleep": "sleep",
    "Education": "education",
    "News": "news",
    "Entertainment": "entertainment",
}


@lru_cache(maxsize=1)
def catalog():
    path = Path(__file__).parents[1] / "catalog" / "youtube.tsv"
    return {
        ("youtube", cid): category
        for cid, category in (
            line.split("\t") for line in path.read_text().splitlines()
        )
    }


def match(values):
    if isinstance(values, str):
        values = [values]
    terms = {
        term.strip().casefold()
        for term in values or []
        if isinstance(term, str)
    }
    hits = [
        name for name, tokens in GROUPS.items() if terms.intersection(tokens)
    ]
    if len(hits) > 1:
        return "Other"
    return hits[0] if hits else None


def suggest(video, provider="youtube"):
    cid = video["channel"]["channel_id"]
    for field, source in (("tags", "Tag"), ("category", "Category")):
        group = match(video.get(field))
        if group:
            return group, source if group != "Other" else "Mixed signals"
    category = catalog().get((provider, cid))
    if category:
        return match(category) or "Other", f"YouNiverse · {category}"
    return "Other", "Unclassified"


def search(term, book):
    require(isinstance(term, str) and len(term) <= 100)
    query = {
        "multi_match": {
            "query": term,
            "type": "bool_prefix",
            "fields": ["title^3", "channel.channel_name", "tags", "category"],
        }
    }
    data = {
        "size": 20,
        "_source": [
            "youtube_id",
            "title",
            "tags",
            "category",
            "channel.channel_name",
            "channel.channel_id",
        ],
        "query": (
            {"bool": {"should": [query, {"ids": {"values": [term]}}]}}
            if term
            else {"match_all": {}}
        ),
    }
    if not term:
        data["sort"] = [{"date_downloaded": "desc"}]
    result, code = ElasticWrap("ta_video/_search").get(data)
    require(code == 200, "Library search unavailable.")
    rows = []
    for hit in result["hits"]["hits"]:
        doc = hit["_source"]
        channel = doc["channel"]
        cid = channel["channel_id"]
        group, source = suggest(doc)
        rows.append(
            dict(
                video=doc["youtube_id"],
                title=doc["title"],
                group=group,
                source=source,
                channel=cid,
                name=channel["channel_name"],
                protected=archived(book, cid)
                or book["links"].get(cid, {}).get("profile") == "archive",
                assigned=assigned(book, cid),
            )
        )
    return rows
