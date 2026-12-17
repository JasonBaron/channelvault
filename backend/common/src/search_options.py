"""Optional library filters on top of the original search syntax."""

DURATIONS = {
    "short": {"lt": 1800},
    "medium": {"gte": 1800, "lte": 3600},
    "long": {"gt": 3600},
}
SORTS = {
    "newest": {"published": "desc"},
    "oldest": {"published": "asc"},
    "shortest": {"player.duration": "asc"},
}


def apply_options(query, kind, options):
    """Change only the term clause. Preserve filters and highlighting."""
    filters = query["query"]["bool"]
    if options.get("exact") == "1":
        for clause in filters["must"]:
            match = clause.get("multi_match")
            if match and not match["fields"][0].startswith(
                ("channel.", "subtitle_channel")
            ):
                fields = [
                    field
                    for field in match["fields"]
                    if "._2gram" not in field and "._3gram" not in field
                ]
                clause["multi_match"] = {
                    "query": match["query"],
                    "type": "phrase",
                    "slop": 0,
                    "fields": fields,
                }
            if "subtitle_line" in clause.get("match", {}):
                term = clause.pop("match")["subtitle_line"]["query"]
                clause["match_phrase"] = {
                    "subtitle_line": {"query": term, "slop": 0}
                }

    channel = options.get("creator", "").strip()
    if channel and kind in ("video", "full"):
        field = (
            "subtitle_channel"
            if kind == "full"
            else "channel.channel_name.search_as_you_type"
        )
        filters.setdefault("filter", []).append(
            {
                "match_bool_prefix": {
                    field: {"query": channel, "operator": "and"}
                }
            }
        )

    if kind == "video":
        if duration := DURATIONS.get(options.get("duration")):
            filters.setdefault("filter", []).append(
                {"range": {"player.duration": duration}}
            )
        if sort := SORTS.get(options.get("order")):
            query["sort"] = [sort]
