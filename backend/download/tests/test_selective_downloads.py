"""Capped downloads and durable exclusions with no network or live media."""

# flake8: noqa: E402
import json
import os
from unittest.mock import MagicMock, patch

import django
import pytest

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()

from channel import policy_api
from channel.models import VideoExclusion
from channel.src import admission, policies, selection
from common.src.env_settings import EnvironmentSettings
from common.src.es_connect import ElasticWrap
from download.src.queue import PendingList
from download.src.queue_interact import PendingInteract
from download.src.yt_dlp_handler import VideoDownloader
from rest_framework.test import APIRequestFactory, force_authenticate
from video.src.index import YoutubeVideo

pytestmark = pytest.mark.django_db
CID = "UC" + "a" * 22
OTHER = "UC" + "b" * 22
VID = "12345678901"


def assign(**changes):
    return policies.update(
        dict(
            action="assign",
            channel=CID,
            profile="",
            overrides=changes,
            revision=policies.read_book()["revision"],
        )
    )


def entry(vid=VID, channel=CID):
    return dict(youtube_id=vid, channel_id=channel, status="pending")


def exclude(vid=VID):
    return VideoExclusion.objects.create(
        channel_id=CID, video_id=vid, title="Deleted"
    )


def request(**kwargs):
    factory = APIRequestFactory()
    req = (
        factory.post("/", kwargs, format="json")
        if kwargs
        else factory.get("/?exclusions=1")
    )
    force_authenticate(req, user=MagicMock(is_staff=True))
    return policy_api.PolicyView.as_view()(req)


def test_cap_and_delete_do_not_backfill():
    rules = policies.effective(assign(saved_limit=10), CID)
    uploads = [
        dict(id=str(i), vid_type="videos", timestamp=1000 - i)
        for i in range(12)
    ]
    saved = [entry(str(i)) for i in range(10)]
    known = selection.catalog(saved, [], [])
    assert not selection.choose(rules, uploads, known, 2000)[0]
    known = selection.catalog(
        saved[1:] + [entry("unrelated", OTHER)], [], [], {"0"}
    )
    selected, report = selection.choose(rules, uploads, known, 2000)
    assert not selected
    assert report[0]["reason"] == admission.EXCLUDED
    assert report[10]["reason"] == "Outside newest limit"
    new = dict(id="future", vid_type="videos", timestamp=1100)
    assert selection.choose(rules, uploads + [new], known, 2000, CID)[0] == [
        new
    ]
    known["reserved"] = dict(_state="Queued", channel_id=CID)
    assert not selection.choose(rules, uploads + [new], known, 2000, CID)[0]
    assert policies.effective(assign(saved_limit=0), CID)["saved_limit"] == 0


@pytest.mark.parametrize("bad", [-1, True, 0.5, "3", 100001])
def test_invalid_limit(bad):
    with pytest.raises(policies.InputError):
        assign(saved_limit=bad)


def test_one_time_preview_only_queues_selected_in_preview_order():
    assign(saved_limit=4, published_from="2020-01-01")
    rev = policies.read_book()["revision"]
    uploads = [
        dict(id=str(i), vid_type="videos", timestamp=1700000000 - i)
        for i in range(6)
    ]
    with (
        patch.object(
            policy_api,
            "get_channel",
            return_value={"channel_tabs": ["videos"]},
        ),
        patch.object(policy_api, "IndexPaginate") as page,
        patch.object(policy_api, "AppConfig") as config,
        patch.object(
            selection, "get_last_channel_videos", return_value=uploads[::-1]
        ) as fetch,
        patch("task.tasks.extrac_dl.delay") as delay,
    ):
        config.return_value.config = {"subscriptions": {"channel_size": 10}}
        page.return_value.get_results.return_value = []
        delay.return_value.id = "job"
        for invalid in (False, 0, 501, 1.3):
            assert (
                request(
                    action="newest", channel=CID, count=invalid
                ).status_code
                == 400
            )
        response = request(action="newest", channel=CID, count=3)
        assert response.status_code == 200
        assert [
            r["id"] for r in response.data["rows"] if r["reason"] == "New"
        ] == ["0", "1", "2"]
        token = response.data["token"]

        def submit(ids, key=token):
            return request(action="queue_newest", token=key, ids=ids)

        for ids in ([], ["0", "0"], ["3"], ["99"]):
            assert submit(ids).status_code == 400
        assert submit(["1"], token + "x").status_code == 400
        exclude("1")
        assert submit(["1"]).status_code == 400
        delay.assert_not_called()
        assert submit(["2", "0"]).data == {"task_id": "job"}
        items = delay.call_args.args[0]
        assert [i["url"] for i in items] == ["0", "2"]
        assert all(i["expected_channel"] == CID for i in items)
        assert delay.call_args.kwargs == {"auto_start": False}
        fetch.assert_called_once()
        assert policies.read_book()["revision"] == rev
        assign(saved_limit=1)
        assert submit(["0"]).status_code == 400
        delay.assert_called_once()


def test_exclude_only_after_intentional_successful_delete(
    tmp_path, monkeypatch
):
    monkeypatch.setattr(EnvironmentSettings, "MEDIA_DIR", str(tmp_path))
    folder = tmp_path / CID
    folder.mkdir()
    path = folder / (VID + ".mp4")
    video = object.__new__(YoutubeVideo)
    video.youtube_id = VID
    video.json_data = dict(
        channel={"channel_id": CID},
        title="Episode",
        media_url=f"{CID}/{VID}.mp4",
    )
    for name in (
        "get_from_es",
        "del_in_playlists",
        "del_in_es",
        "delete_subtitles",
        "delete_comments",
    ):
        setattr(video, name, MagicMock())
    video.delete_media_file(exclude=True)
    assert not admission.excluded_ids()
    path.touch()
    video.delete_media_file()
    assert not admission.excluded_ids()
    path.touch()
    with (
        patch("pathlib.Path.unlink", side_effect=PermissionError),
        pytest.raises(PermissionError),
    ):
        video.delete_media_file(exclude=True)
    assert not admission.excluded_ids()
    video.delete_media_file(exclude=True)
    assert not path.exists()
    assert admission.excluded_ids() == {VID}
    row = request().data["rows"][0]
    assert row["title"] == "Episode"
    assert (
        request(action="restore", id=row["id"], video_id="other").status_code
        == 400
    )
    assert (
        request(action="restore", id=row["id"], video_id=VID).status_code
        == 200
    )
    assert not admission.excluded_ids()


def test_queue_reservations_and_playlist_exclusion(tmp_path, monkeypatch):
    monkeypatch.setattr(EnvironmentSettings, "CACHE_DIR", str(tmp_path))
    assign(saved_limit=10)
    exclude()
    queue = object.__new__(PendingList)
    queue.task = None
    queue.auto_start = False
    queue.missing_videos = [
        entry(),
        entry("new"),
        entry("extra"),
        entry("other", OTHER),
    ]
    with (
        patch.object(
            ElasticWrap,
            "get",
            side_effect=[({"count": 8}, 200), ({"count": 1}, 200)],
        ),
        patch.object(ElasticWrap, "post", return_value=({}, 200)) as post,
    ):
        assert queue.add_to_pending() == 2
        lines = post.call_args.args[0].strip().splitlines()
        assert [json.loads(line)["youtube_id"] for line in lines[1::2]] == [
            "new",
            "other",
        ]
    with (
        patch.object(admission, "count", return_value=None),
        admission.admit([entry("unknown")]) as (rows, _),
    ):
        assert not rows
    queue.to_skip = list(admission.excluded_ids())
    queue.excluded = admission.excluded_ids()
    queue.force = True
    with (
        patch("download.src.queue.YoutubePlaylist") as playlist,
        patch.object(queue, "_parse_video") as parse,
    ):
        playlist.return_value.youtube_meta = {"entries": [{"id": VID}]}
        queue._parse_playlist("different-playlist", None)
        assert queue._add_video(VID, None) is None
        parse.assert_not_called()


def test_retry_and_manual_start_recheck(tmp_path, monkeypatch):
    monkeypatch.setattr(EnvironmentSettings, "CACHE_DIR", str(tmp_path))
    assign(saved_limit=10)
    worker = object.__new__(VideoDownloader)
    worker.task = MagicMock()
    worker.task.is_stopped.return_value = False
    worker._transfer = MagicMock()
    worker.paused_channels = set()
    worker.skipped_ids = set()
    with (
        patch.object(PendingInteract, "get_item", return_value=(entry(), 200)),
        patch.object(admission, "count", return_value=10),
    ):
        assert not worker.run_one(VID)
        assert worker._download(entry(), None) is None
        assert CID in worker.paused_channels
        exclude()
        assert worker._download(entry(), None) is None
        assert VID in worker.skipped_ids
        worker._transfer.assert_not_called()
    with patch.object(admission, "count", return_value=9):
        worker._download(entry("new"), None)
        worker._transfer.assert_called_once()


def test_bulk_unignore_respects_caps_and_exclusions(tmp_path, monkeypatch):
    monkeypatch.setattr(EnvironmentSettings, "CACHE_DIR", str(tmp_path))
    assign(saved_limit=2)
    exclude()
    with (
        patch("download.src.queue_interact.IndexPaginate") as page,
        patch.object(admission, "count", side_effect=[1, 0]),
        patch.object(ElasticWrap, "post") as post,
    ):
        page.return_value.get_results.return_value = [
            entry(),
            entry("new"),
            entry("old"),
        ]
        PendingInteract(status="ignore").update_bulk(None, None, "priority")
        assert post.call_args.args[0]["query"]["bool"]["must"][-1] == {
            "ids": {"values": ["new"]}
        }


@pytest.mark.parametrize("allow", [False, True])
def test_delete_api_defaults_to_exclusion(allow):
    from video.views import VideoApiView

    url = "/?allow_redownload=true" if allow else "/"
    req = APIRequestFactory().delete(url)
    force_authenticate(req, user=MagicMock(is_staff=True))
    with patch("video.views.YoutubeVideo") as video:
        result = VideoApiView.as_view()(req, video_id=VID)
        assert result.status_code == 204
        video.return_value.delete_media_file.assert_called_once_with(
            exclude=not allow
        )


def test_full_channel_and_exclusion_do_not_stall_other_downloads(
    tmp_path, monkeypatch
):
    monkeypatch.setattr(EnvironmentSettings, "CACHE_DIR", str(tmp_path))
    assign(saved_limit=1)
    exclude()
    worker = object.__new__(VideoDownloader)
    worker.task = MagicMock()
    worker.task.is_stopped.return_value = False
    worker._transfer = MagicMock(return_value=True)
    worker._post_process = MagicMock()
    worker._reset_auto = MagicMock()
    with (
        patch(
            "download.src.yt_dlp_handler.download_window", return_value=None
        ),
        patch("download.src.yt_dlp_handler.observe_window"),
        patch("download.src.channel_order.RedisQueue") as queue,
        patch(
            "download.src.channel_order.subscribed_videos",
            return_value=[VID, "full", "open"],
        ),
        patch.object(admission, "count", return_value=1),
        patch.object(ElasticWrap, "get") as get,
    ):
        queue.return_value.get_all.return_value = []
        other = entry("open", OTHER)
        get.side_effect = [
            ({"hits": {"hits": [{"_source": row}]}}, 200)
            for row in (entry(), entry("full"), other)
        ] + [({"hits": {"hits": []}}, 200)] * 2
        assert worker.run_queue() == (1, 0)
        query = get.call_args_list[2].kwargs["data"]["query"]["bool"]
        eligible, membership = query["filter"]
        assert membership == {"ids": {"values": [VID, "full", "open"]}}
        filters = eligible["bool"]["must_not"]
        assert {"terms": {"channel_id": [CID]}} in filters
        assert {"ids": {"values": [VID]}} in filters
        worker._transfer.assert_called_once()
        assert worker._transfer.call_args.args[0] == other


def test_queue_labels_and_unavailable_counts():
    from requests.exceptions import Timeout

    assign(saved_limit=1)
    exclude()
    rows = [entry(), entry("another"), entry("unlimited", OTHER)]
    with patch(
        "channel.src.inventory._buckets", return_value={CID: {"doc_count": 1}}
    ):
        admission.annotate(rows)
    assert rows[0]["blocked_reason"] == admission.EXCLUDED
    assert rows[1]["blocked_reason"] == admission.FULL
    assert "blocked_reason" not in rows[2]
    with patch.object(ElasticWrap, "get", side_effect=Timeout):
        assert admission.blocked(rows[1], 1) == admission.UNAVAILABLE
        assert admission.blocked(rows[2], 0) == ""


def test_lock_only_one_transfer_per_capped_channel(tmp_path, monkeypatch):
    monkeypatch.setattr(EnvironmentSettings, "CACHE_DIR", str(tmp_path))
    with admission.lock("transfer-" + CID) as acquired:
        assert acquired
        with admission.lock("transfer-" + CID, wait=False) as another:
            assert not another
    with admission.lock("transfer-" + CID, wait=False) as released:
        assert released
