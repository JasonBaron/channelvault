"""Private viewer ratings and bounded video refresh."""

# flake8: noqa: E402
import os
from unittest.mock import MagicMock, patch

import django
import pytest

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()

from appsettings.src import reindex
from common.views import RefreshView
from rest_framework.test import APIRequestFactory, force_authenticate
from video.models import VideoRating
from video.views import VideoApiView, VideoRatingView

pytestmark = pytest.mark.django_db
VID = "FEHVGybM-SU"


def vote(user, value):
    request = APIRequestFactory().post("/", {"rating": value}, format="json")
    if user:
        force_authenticate(request, user=user)
    return VideoRatingView.as_view()(request, video_id=VID)


def read_vote(user):
    request = APIRequestFactory().get("/")
    force_authenticate(request, user=user)

    def stub(view, *args, **kwargs):
        view.response = {
            "youtube_id": VID,
            "title": "Test",
            "media_size": 1,
            "media_url": "channel/sample.mp4",
            "category": [],
            "tags": [],
            "player": {
                "duration": 20,
                "duration_str": "0:20",
                "watched": False,
            },
            "active": True,
            "stats": dict(
                like_count=0, average_rating=0, view_count=0, dislike_count=0
            ),
            "streams": [],
            "date_downloaded": 1,
            "published": "2024-01-01",
            "vid_last_refresh": "1",
            "vid_thumb_url": "poster.jpg",
            "vid_type": "videos",
        }

    with patch.object(VideoApiView, "get_document", stub), patch(
        "video.views.storyboard.available", return_value=None
    ):
        return VideoApiView.as_view()(request, video_id=VID).data["my_rating"]


def test_private_votes(django_user_model):
    a = django_user_model.objects.create(name="alice")
    b = django_user_model.objects.create(name="bob")
    assert vote(None, "like").status_code in (401, 403)
    assert vote(a, "bad").status_code == 400
    with patch("video.src.comments.video_fields", return_value={}) as fields:
        assert vote(a, "like").status_code == 404
        fields.return_value = {"channel": {"channel_id": "channel"}}
        assert vote(a, "like").data == {"rating": "like"}
        assert read_vote(b) == "none"
        assert vote(b, "like").status_code == 200
        assert vote(a, "dislike").status_code == 200
        assert VideoRating.objects.count() == 2
        assert read_vote(a) == "dislike"
        assert vote(a, "none").status_code == 200
        assert read_vote(a) == "none"
        assert read_vote(b) == "like"


def refresh(scope, admin=True, **body):
    request = APIRequestFactory().post(
        "/?scope=" + scope, body or {"video": [VID]}, format="json"
    )
    user = MagicMock(is_staff=admin)
    user.groups.filter.return_value.exists.return_value = False
    force_authenticate(request, user=user)
    return RefreshView.as_view()(request)


def test_refresh_validation():
    with patch("common.views.check_reindex") as worker, patch(
        "video.src.comments.Comments.check_config"
    ):
        assert refresh("details", admin=False).status_code == 403
        assert refresh("details", channel=[VID]).status_code == 400
        assert refresh("bad").status_code == 400
        assert refresh("comments", video=[VID, VID]).status_code == 400
        assert refresh("comments").status_code == 409
        worker.delay.assert_not_called()
        worker.delay.return_value.id = "job"
        assert refresh("details").status_code == 200
        assert worker.delay.call_args.kwargs["scope"] == "details"
        assert refresh("all").status_code == 200
        assert "scope" not in worker.delay.call_args.kwargs


@pytest.fixture
def worker():
    job = object.__new__(reindex.Reindex)
    job.config = {"downloads": {"cookie_import": False}}
    job.task = MagicMock()
    with patch.object(reindex, "record"):
        yield job


def test_partial_details(worker):
    with patch.object(reindex, "YoutubeVideo") as video, patch.object(
        reindex, "ElasticWrap"
    ) as es, patch.object(reindex, "Comments") as comments:
        video.return_value.youtube_meta = {
            "id": VID,
            "title": "New",
            "like_count": None,
            "view_count": 0,
            "media_url": "other",
        }
        es.return_value.post.return_value = ({}, 200)
        worker.refresh_fields(VID, "details")
        doc = es.return_value.post.call_args.kwargs["data"]["doc"]
        assert doc.pop("vid_last_refresh") > 0
        assert doc == {"stats": {"view_count": 0}, "title": "New"}
        comments.assert_not_called()
        video.return_value.youtube_meta = {"id": "another"}
        with pytest.raises(ValueError):
            worker.refresh_fields(VID, "details")
        es.return_value.post.assert_called_once()


def test_comments_only(worker):
    with patch.object(reindex, "YoutubeVideo") as video, patch.object(
        reindex, "Comments"
    ) as comments:
        worker.refresh_fields(VID, "comments")
        comments.return_value.reindex_comments.assert_called_once()
        video.assert_not_called()
