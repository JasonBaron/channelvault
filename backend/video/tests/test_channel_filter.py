"""Library choices come from saved videos and filter before pagination."""

# flake8: noqa: E402
import os
from unittest.mock import MagicMock, patch

import django
import pytest

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()

from common.channel_choices import ElasticWrap
from rest_framework.test import APIRequestFactory, force_authenticate
from video import views


def viewer(params):
    request = APIRequestFactory().get("/", params)
    force_authenticate(request, user=MagicMock(id=3, is_staff=False))
    return request


@pytest.mark.parametrize("ids", [[], ["A"], ["A", "B"]])
def test_library_filters(ids):
    def page(view, request, progress_match):
        must = view.data["query"]["bool"]["must"]
        channels = [{"terms": {"channel.channel_id": ids}}] if ids else []
        assert must == channels + [{"match": {"player.watched": False}}]
        view.response = {"data": [], "paginate": None}

    with patch.object(views.VideoApiListView, "get_document_list", page):
        response = views.VideoApiListView.as_view()(
            viewer({"channel": ids, "watch": "unwatched", "page": 2})
        )
        assert response.status_code == 200


def test_empty_continue_skips_filtered_lookup():
    with patch("video.src.query_building.RedisArchivist") as redis:
        redis.return_value.list_items.return_value = []
        response = views.VideoApiListView.as_view()(
            viewer({"channel": "A", "watch": "continue"})
        )
        assert response.data == []


def test_video_channels():
    hit = {"_source": {"channel": {"channel_name": "Music"}}}
    bucket = {"key": {"id": "A"}, "latest": {"hits": {"hits": [hit]}}}
    result = {"aggregations": {"owners": {"buckets": [bucket]}}}
    with patch.object(ElasticWrap, "get", return_value=(result, 200)) as get:
        response = views.VideoChannelsView.as_view()(viewer({"after": "0"}))
        assert response.data == {
            "channels": [{"id": "A", "name": "Music"}],
            "after": None,
        }
        groups = get.call_args.kwargs["data"]["aggs"]["owners"]
        assert groups["composite"]["sources"] == [
            {"id": {"terms": {"field": "channel.channel_id"}}}
        ]
        assert groups["composite"]["after"] == {"id": "0"}
        assert views.VideoChannelsView.index == "ta_video"
