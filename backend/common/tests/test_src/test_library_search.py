"""Library queries use existing mappings. No live index needed."""

from unittest.mock import patch

import pytest
from common.src.search_options import apply_options
from common.src.searching import SearchForm, SearchParser, SearchUnavailable


def build(text, **options):
    """Build the same query used by the search endpoint."""
    _, query, kind = SearchParser(text).run()
    apply_options(query, kind, options)
    return query


@pytest.mark.parametrize("prefix", ["", "video:", "channel:", "playlist:"])
def test_phrase(prefix):
    query = build(prefix + "night sky", exact="1")
    match = query["query"]["bool"]["must"][0]["multi_match"]
    assert match["type"] == "phrase"
    assert match["query"] == "night sky"
    assert match["slop"] == 0
    assert "fuzziness" not in match


def test_caption_filters():
    query = build(
        "full:night sky lang:en source:user channel:earth", exact="1"
    )
    clauses = query["query"]["bool"]["must"]
    assert clauses[0]["multi_match"]["type"] == "bool_prefix"
    assert clauses[1]["match_phrase"]["subtitle_line"]["query"] == "night sky"
    assert clauses[2]["term"]["subtitle_lang"]["value"] == "en"
    assert clauses[3]["term"]["subtitle_source"]["value"] == "user"
    assert "highlight" in query


def test_video_filters():
    query = build(
        "video:night active:yes",
        creator="BBC Earth",
        duration="short",
        order="newest",
    )
    filters = query["query"]["bool"]
    assert filters["must"][1]["term"]["active"]["value"]
    assert filters["filter"][1]["range"]["player.duration"]["lt"] == 1800
    assert query["sort"] == [{"published": "desc"}]


def test_defaults_and_colons():
    query = build("12:30:00 index:value")
    match = query["query"]["bool"]["must"][0]["multi_match"]
    assert match["type"] == "bool_prefix"
    assert match["query"] == "12:30:00 index:value"
    assert query["size"] == 30


def test_context():
    moments = [{"youtube_id": key} for key in ("a", "a", "b")]
    with patch("common.src.searching.ElasticWrap") as wrap:
        wrap.return_value.get.return_value = (
            {
                "docs": [
                    {
                        "_id": "a",
                        "found": True,
                        "_source": {"player": {"duration": 60}},
                    },
                    {"_id": "b", "found": False},
                ]
            },
            200,
        )
        SearchForm.add_context(moments)
        assert wrap.return_value.get.call_count == 1
        assert moments[0]["duration_str"] == moments[1]["duration_str"]
        assert "duration_str" not in moments[2]


def test_service_error():
    with patch("common.src.searching.ElasticWrap") as wrap:
        wrap.return_value.get.return_value = ({}, 503)
        with pytest.raises(SearchUnavailable):
            SearchForm().multi_search("rain")


def test_search_forwards_request_filters():
    from common.views import SearchView
    from rest_framework.request import Request
    from rest_framework.test import APIRequestFactory

    request = Request(
        APIRequestFactory().get("/api/search/", {"query": "rain", "page": 2})
    )
    with patch.object(SearchForm, "multi_search", return_value={}) as search:
        assert SearchView.get(request).status_code == 200
        search.assert_called_once_with("rain", request.query_params)
        assert request.query_params.get("page") == "2"
