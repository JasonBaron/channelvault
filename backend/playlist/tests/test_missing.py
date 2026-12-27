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


def test_selected_subset_and_watched_state(playlist, tmp_path, monkeypatch):
    monkeypatch.setattr(views.EnvironmentSettings, "MEDIA_DIR", str(tmp_path))
    (tmp_path / "UCtest").mkdir()
    media = tmp_path / "UCtest" / "00000000001.mp4"
    media.write_bytes(b"video")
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
                    _source={
                        "player": {"watched": True},
                        "channel": {"channel_id": "UCtest"},
                        "media_url": "UCtest/00000000001.mp4",
                    },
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
    rows = [{"playlist_entries": [{"youtube_id": i} for i in [vid, gap, vid]]}]
    views.add_counts(rows)
    assert rows[0]["playlist_counts"] == dict(
        downloaded=2, total=3, watched=2, unwatched=0
    )
    media.unlink()
    views.add_counts(rows)
    assert rows[0]["playlist_counts"]["downloaded"] == 0
    assert (
        views.PlaylistMissingView.availability([{"youtube_id": vid}], {})[vid]
        == "unavailable"
    )
    assert selected([vid]).status_code == 204


def test_playlist_membership_and_order_share_snapshot():
    from video.src import query_building

    with patch.object(query_building, "YoutubePlaylist") as source:
        source.return_value.json_data = {
            "playlist_entries": [
                dict(youtube_id="00000000002", idx=0, downloaded=False),
                dict(youtube_id="00000000001", idx=1, downloaded=True),
            ]
        }
        query = query_building.QueryBuilder(1, playlist=PID).build_data()
        source.return_value.get_from_es.assert_called_once()
    assert query["query"]["bool"]["must"] == [
        {"ids": {"values": ["00000000002", "00000000001"]}}
    ]
    assert (
        query["sort"][0]["_script"]["script"]["params"]["scores"][
            "00000000002"
        ]
        == 0
    )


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


def test_readiness_checks_membership_without_starting_jobs(playlist):
    _, lookup, worker = playlist

    def get(vid):
        request = APIRequestFactory().get("/")
        force_authenticate(request, user=MagicMock(is_staff=True))
        return views.PlaylistMissingView.as_view()(
            request, playlist_id=PID, video_id=vid
        )

    assert get("11111111111").status_code == 404
    lookup.assert_not_called()
    lookup.return_value = ({"docs": []}, 200)
    assert get("00000000001").status_code == 503
    lookup.side_effect = lambda body: (
        {"docs": [dict(r, found=False) for r in body["docs"]]},
        200,
    )
    assert get("00000000001").data == {"availability": "missing"}
    worker.delay.assert_not_called()


def test_playlist_watched_uses_current_members_only():
    from common.src.watched import WatchState

    with (
        patch("playlist.src.index.YoutubePlaylist") as source,
        patch.object(WatchState, "_reset_list") as reset,
    ):
        source.return_value.json_data = {
            "playlist_entries": [
                {"youtube_id": "a"},
                {"youtube_id": "b"},
                {"youtube_id": "a"},
            ]
        }
        watch = WatchState(PID, True, 1)
        ids = watch.reset_playlist_progress()
        reset.assert_called_once_with({"a", "b"})
        scope = watch._build_update_data(ids)["query"]["bool"]["must"][0]
        assert scope == {"ids": {"values": ["a", "b"]}}


def test_comments_404_identifies_missing_comments():
    from video.views import VideoCommentView

    request = APIRequestFactory().get("/")
    force_authenticate(request, user=MagicMock(is_staff=True))
    with patch.object(ElasticWrap, "get", return_value=({}, 404)):
        result = VideoCommentView.as_view()(request, video_id="00000000001")
    assert result.status_code == 404
    assert result.data == {"error": "No indexed comments for this video."}
