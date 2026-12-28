"""Private playlist playback state and invalid bookmarks."""

# flake8: noqa: E402
import os
from unittest.mock import patch

import django
import pytest

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()

from common.views_base import ApiBaseView
from playlist.views import PlaylistApiView, PlaylistResumeView
from rest_framework.test import APIRequestFactory, force_authenticate

pytestmark = pytest.mark.django_db
MARK = dict(
    video="11111111111", position=0, seconds=4, audio=True, shuffled=False
)


def playlist(view, playlist_id):
    view.response = dict(
        playlist_id=playlist_id,
        playlist_active=True,
        playlist_channel="Owner",
        playlist_channel_id="UC123",
        playlist_entries=[
            dict(
                youtube_id=MARK["video"],
                title="One",
                uploader="Owner",
                idx=0,
                downloaded=False,
            )
        ],
        playlist_name="Example",
        playlist_last_refresh="2026-01-01",
        playlist_sort_order="top",
        playlist_type="regular",
        playlist_thumbnail="poster.jpg",
        playlist_subscribed=False,
    )


def request_resume(user, method, pid="PL1", **changes):
    factory = APIRequestFactory()
    if method == "post":
        request = factory.post("/", {**MARK, **changes}, format="json")
    elif method == "get":
        request = factory.get("/?availability=1")
    else:
        request = factory.delete("/")
    if user:
        force_authenticate(request, user=user)
    view = PlaylistApiView if method == "get" else PlaylistResumeView
    with patch.object(ApiBaseView, "get_document", playlist), patch(
        "playlist.views.PlaylistMissingView.availability", return_value={}
    ), patch("playlist.views.add_saved_upload_dates"):
        return view.as_view()(request, playlist_id=pid)


def test_private_bookmark(django_user_model):
    alice = django_user_model.objects.create(name="alice")
    bob = django_user_model.objects.create(name="bob")
    assert request_resume(alice, "post").status_code == 204
    assert request_resume(alice, "get").data["resume"] == MARK
    assert "resume" not in request_resume(bob, "get").data
    assert "resume" not in request_resume(alice, "get", "PL2").data
    assert request_resume(alice, "post", seconds=9).status_code == 204
    assert request_resume(bob, "delete").status_code == 204
    assert request_resume(alice, "get").data["resume"]["seconds"] == 9
    assert request_resume(alice, "delete").status_code == 204
    assert "resume" not in request_resume(alice, "get").data


def test_invalid_bookmark(django_user_model):
    user = django_user_model.objects.create(name="viewer")
    assert request_resume(None, "post").status_code in (401, 403)
    assert request_resume(user, "post", seconds=-1).status_code == 400
    assert request_resume(user, "post", order=[]).status_code == 400
    wrong = request_resume(user, "post", video="22222222222")
    assert wrong.status_code == 404
    assert "resume" not in request_resume(user, "get").data
