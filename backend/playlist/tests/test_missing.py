"""One regular queue job from the full indexed playlist."""

# flake8: noqa: E402
import os
from unittest.mock import MagicMock, patch

import django
import pytest

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()

from channel.models import VideoExclusion
from common.src.es_connect import ElasticWrap
from playlist import views
from rest_framework.test import APIRequestFactory, force_authenticate

pytestmark = pytest.mark.django_db
PID = "PL12345"


def submit(admin=True):
    request = APIRequestFactory().post(
        "/", {"ids": ["notallowed1"]}, format="json"
    )
    user = MagicMock(is_staff=admin)
    user.groups.filter.return_value.exists.return_value = False
    force_authenticate(request, user=user)
    return views.PlaylistMissingView.as_view()(request, playlist_id=PID)


@pytest.fixture
def playlist():
    data = {
        "playlist_id": PID,
        "playlist_type": "regular",
        "playlist_last_refresh": 1700000000,
        "playlist_entries": [
            {"youtube_id": str(i).zfill(11), "downloaded": i == 3}
            for i in (1, 2, 3, 3, 4, 5)
        ],
    }
    with (
        patch.object(
            ElasticWrap,
            "get",
            side_effect=lambda: (
                {"_index": "ta_playlist", "_source": data.copy()},
                200,
            ),
        ),
        patch.object(ElasticWrap, "post") as lookup,
        patch.object(views, "extrac_dl") as worker,
    ):
        worker.delay.return_value.id = "task"
        yield data, lookup, worker


def test_missing_filters_real_indexes_and_exclusions(playlist):
    data, lookup, worker = playlist
    data["playlist_entries"].append({"youtube_id": "invalid"})
    VideoExclusion.objects.create(video_id="00000000004", channel_id="channel")

    def check(body):
        return {
            "docs": [
                dict(
                    row,
                    found=(row["_index"], row["_id"])
                    in {
                        ("ta_video", "00000000001"),
                        ("ta_download", "00000000002"),
                    },
                )
                for row in body["docs"]
            ]
        }, 200

    lookup.side_effect = check
    result = submit()
    assert result.status_code == 202
    assert result.data["count"] == 2
    worker.delay.assert_called_once_with(
        [
            {"url": key, "vid_type": None, "type": "video"}
            for key in ("00000000003", "00000000005")
        ],
        auto_start=False,
    )


def test_no_work_and_incomplete_lookup(playlist):
    _, lookup, worker = playlist
    lookup.side_effect = lambda body: (
        {"docs": [dict(row, found=True) for row in body["docs"]]},
        200,
    )
    assert submit().status_code == 204
    lookup.side_effect = None
    lookup.return_value = ({"docs": []}, 200)
    assert submit().status_code == 503
    worker.delay.assert_not_called()


def test_admin_and_regular_only(playlist):
    data, lookup, worker = playlist
    assert submit(False).status_code == 403
    data["playlist_type"] = "custom"
    assert submit().status_code == 400
    lookup.assert_not_called()
    worker.delay.assert_not_called()


def test_full_playlist_across_batches(playlist):
    data, lookup, worker = playlist
    data["playlist_entries"] = [
        {"youtube_id": str(i).zfill(11), "downloaded": False}
        for i in range(501)
    ]
    lookup.side_effect = lambda body: (
        {"docs": [dict(row, found=False) for row in body["docs"]]},
        200,
    )
    assert submit().data["count"] == 501
    assert lookup.call_count == 2
    assert worker.delay.call_args.args[0][-1]["url"] == "00000000500"
