"""Playlist owner choices and query filters span pages and subscriptions."""

# flake8: noqa: E402
import os
from unittest.mock import MagicMock, patch

import django
import pytest

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()

from playlist import views
from requests.exceptions import Timeout
from rest_framework.test import APIRequestFactory, force_authenticate


def viewer(params):
    request = APIRequestFactory().get("/", params)
    force_authenticate(request, user=MagicMock(is_staff=False))
    return request


@pytest.mark.parametrize(
    "params, expected",
    [
        ({}, []),
        (
            {"channel": "single"},
            [{"terms": {"playlist_channel_id": ["single"]}}],
        ),
        (
            {"subscribed": "false", "channel": ["One", "Two"], "page": 2},
            [
                {"terms": {"playlist_channel_id": ["One", "Two"]}},
                {"match": {"playlist_subscribed": False}},
            ],
        ),
        ({"subscribed": "true"}, [{"match": {"playlist_subscribed": True}}]),
    ],
)
def test_list_filters_before_pagination(params, expected):
    def page(view, request):
        assert view.data["query"]["bool"]["must"] == expected
        view.response = {"data": [], "paginate": None}

    with patch.object(views.PlaylistApiListView, "get_document_list", page):
        response = views.PlaylistApiListView.as_view()(viewer(params))
        assert response.status_code == 200


def test_options_by_id_and_cursor(monkeypatch):
    monkeypatch.setattr(views.PlaylistChannelsView, "page_size", 3)

    def owner(cid, name):
        hit = {"_source": {"playlist_channel": name}}
        return {"key": {"id": cid}, "latest": {"hits": {"hits": [hit]}}}

    owners = {
        "after_key": {"id": "C"},
        "buckets": [owner("A", "Same"), owner("B", "Same"), owner("C", None)],
    }
    result = {"aggregations": {"owners": owners}}
    with patch.object(
        views.ElasticWrap, "get", return_value=(result, 200)
    ) as get:
        response = views.PlaylistChannelsView.as_view()(
            viewer({"after": "previous"})
        )
        assert response.status_code == 200
        assert response.data == {
            "channels": [
                {"id": "A", "name": "Same"},
                {"id": "B", "name": "Same"},
                {"id": "C", "name": "C"},
            ],
            "after": "C",
        }
        data = get.call_args.kwargs["data"]
        assert data["size"] == 0 and "query" not in data
        groups = data["aggs"]["owners"]
        assert groups["composite"]["after"] == {"id": "previous"}
        assert groups["composite"]["sources"] == [
            {"id": {"terms": {"field": "playlist_channel_id"}}}
        ]
        assert groups["aggs"]["latest"]["top_hits"]["_source"] == [
            "playlist_channel"
        ]


def test_partial_results_are_not_an_empty_catalog():
    with patch.object(
        views.ElasticWrap,
        "get",
        side_effect=[
            Timeout(),
            ({"timed_out": True}, 200),
            ({"_shards": {"failed": 1}}, 200),
            ({"aggregations": {"owners": {"buckets": []}}}, 200),
        ],
    ):
        view = views.PlaylistChannelsView.as_view()
        for _ in range(3):
            assert view(viewer({})).status_code == 503
        assert view(viewer({})).data == {"channels": [], "after": None}


def test_channel_options_require_sign_in():
    with patch.object(views.ElasticWrap, "get") as get:
        result = views.PlaylistChannelsView.as_view()(
            APIRequestFactory().get("/")
        )
        assert result.status_code in (401, 403)
        get.assert_not_called()
