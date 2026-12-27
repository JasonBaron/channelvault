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


def single(vid, mode):
    req = APIRequestFactory().post("/?mode=" + mode)
    force_authenticate(req, user=MagicMock(pk=1, is_staff=True))
    return views.PlaylistMissingView.as_view()(
        req, playlist_id=PID, video_id=vid
    )


@pytest.mark.parametrize("mode", ["now", "queue"])
def test_single_only_admits_requested_member(playlist, mode):
    _, lookup, worker = playlist
    lookup.side_effect = lambda body: (
        {"docs": [dict(row, found=False) for row in body["docs"]]},
        200,
    )
    vid = "00000000003"
    assert single(vid, "bad").status_code == 400
    assert single("aaaaaaaaaaa", mode).status_code == 409
    assert single(vid, mode).status_code == 202
    worker.delay.assert_called_once_with(
        [{"type": "video", "url": vid, "vid_type": None}],
        auto_start=False,
        immediate=mode == "now",
    )
    VideoExclusion.objects.create(video_id=vid, channel_id="channel")
    assert single(vid, mode).status_code == 409
    assert worker.delay.call_count == 1


def test_single_promotes_only_pending(playlist):
    _, lookup, worker = playlist
    vid = "00000000002"
    item = {"youtube_id": vid, "status": "ignore"}
    lookup.side_effect = lambda body: (
        {
            "docs": [
                dict(row, found=row["_index"] == "ta_download", _source=item)
                for row in body["docs"]
            ]
        },
        200,
    )
    assert single(vid, "now").status_code == 409
    item["status"] = "pending"
    assert single(vid, "queue").status_code == 409
    with (
        patch(
            "download.src.queue_interact.PendingInteract.get_item",
            return_value=(item, 200),
        ),
        patch("download.views.request_download") as promote,
    ):
        promote.return_value = views.Response({}, status=202)
        assert single(vid, "now").status_code == 202
        promote.assert_called_once_with(vid, item)
    worker.delay.assert_not_called()


def test_single_request_uses_manual_download_after_admission():
    from task import tasks

    vid = "00000000002"
    item = {"youtube_id": vid, "status": "pending"}
    with (
        patch.object(tasks, "TaskManager"),
        patch.object(tasks, "PendingList") as pending,
        patch.object(tasks, "record"),
        patch.object(tasks, "download_pending") as backlog,
        patch(
            "download.src.queue_interact.PendingInteract.get_item",
            return_value=(item, 200),
        ),
        patch("download.views.request_download") as promote,
    ):
        promote.return_value = views.Response(
            {"message": "queued"}, status=202
        )
        pending.return_value.parse_url_list.side_effect = [0, 1]
        for _ in range(2):
            tasks.extrac_dl.run(
                [{"url": vid, "type": "video"}], immediate=True
            )
        promote.assert_called_once_with(vid, item)
        backlog.delay.assert_not_called()


def test_selected_subset_and_watched_state(playlist):
    data, lookup, worker = playlist
    vid = "00000000001"
    gap = "00000000005"

    def selected(ids):
        req = APIRequestFactory().post(
            "/?mode=selected", {"ids": ids}, format="json"
        )
        force_authenticate(req, user=MagicMock(is_staff=True))
        return views.PlaylistMissingView.as_view()(req, playlist_id=PID)

    lookup.side_effect = lambda body: (
        {
            "docs": [
                dict(
                    row,
                    found=row["_index"] == "ta_video" and row["_id"] == vid,
                    _source={"player": {"watched": True}},
                )
                for row in body["docs"]
            ]
        },
        200,
    )
    assert selected([]).status_code == 400
    assert selected([vid, "11111111111"]).status_code == 400
    assert selected([vid]).status_code == 204
    assert selected([vid, gap]).status_code == 202
    worker.delay.assert_called_once_with(
        [{"url": gap, "vid_type": None, "type": "video"}], auto_start=False
    )
    watched = {}
    states = views.PlaylistMissingView.availability(
        data["playlist_entries"], watched
    )
    assert states[vid] == "saved" and watched == {vid: True}


def test_reverse_order_reindexes_positions_once():
    from playlist.src import index

    obj = object.__new__(index.YoutubePlaylist)
    obj.youtube_id = PID
    with patch.object(index, "YoutubePlaylist") as builder:
        builder.return_value.json_data = {
            "playlist_sort_order": "top",
            "playlist_entries": [{"youtube_id": v} for v in ("a", "b")],
        }
        obj.change_sort_order("bottom")
        data = obj.change_sort_order("bottom")
        assert data["playlist_entries"] == [
            {"youtube_id": "b", "idx": 0},
            {"youtube_id": "a", "idx": 1},
        ]
