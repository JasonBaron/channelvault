"""Exercise Plex sync against synthetic API responses and a temporary library."""

# flake8: noqa: E402
import os
from datetime import datetime, timezone
from unittest.mock import MagicMock, patch

import django
import pytest

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()

from channel.models import VideoExclusion
from common.src.env_settings import EnvironmentSettings
from common.src.es_connect import ElasticWrap
from django.core.management import call_command
from django.core.management.base import CommandError
from playlist.models import HiddenPlaylist
from playlist.src import plex_push
from playlist.src.plex import Plex, match_files, sync_playlist
from playlist.sync import PlaylistSyncView
from rest_framework.test import APIRequestFactory, force_authenticate
from stats.src import processing
from stats.src.aggs import WatchProgress
from stats.views import StatWatchProgress
from video.models import PlexPlayback, VideoRating
from video.src import plex_playback as playback
from video.tests.test_playback_actions import read_vote, vote

pytestmark = pytest.mark.django_db
A, B, C, D, E, F = ["FEHVGybM-SU"] + [str(n) * 11 for n in range(2, 7)]


def media(vid):
    return f"uploader/{vid}.mp4"


def episode(vid, key, **kwargs):
    return {
        "ratingKey": str(key),
        "Media": [{"Part": [{"file": "/library/" + media(vid)}]}],
        **kwargs,
    }


@pytest.fixture
def user(django_user_model):
    return django_user_model.objects.create(name="viewer")


@pytest.fixture
def catalog(tmp_path, monkeypatch):
    monkeypatch.setattr(EnvironmentSettings, "MEDIA_DIR", str(tmp_path))
    (tmp_path / "uploader").mkdir()
    for vid in [A, B, C, D]:
        (tmp_path / media(vid)).write_bytes(b"saved")
    VideoExclusion.objects.create(video_id=C, channel_id="uploader")
    source = dict(
        playlist_id="PL1",
        playlist_name="Example",
        playlist_channel_id="creator",
        playlist_entries=[dict(youtube_id=v) for v in [B, C, D, E, A, F, B]],
    )

    def lookup(body):
        hits = []
        for item in body["docs"]:
            vid = item["_id"]
            if item["_index"] == "ta_download":
                found = vid in (D, E)
                doc = {"status": "ignore" if vid == D else "pending"}
            else:
                found = vid in (A, B, C, D)
                doc = {
                    "channel": {"channel_id": "uploader"},
                    "media_url": media(vid),
                }
            hits.append(
                dict(
                    item,
                    _index=item["_index"] + "_v3",
                    found=found,
                    _source=doc,
                )
            )
        return {"docs": hits}, 200

    with patch.object(
        ElasticWrap, "get", return_value=({"_source": source}, 200)
    ), patch.object(ElasticWrap, "post", side_effect=lookup) as reads:
        yield source, reads


def export(user):
    req = APIRequestFactory().get("/")
    if user:
        force_authenticate(req, user=user)
    return PlaylistSyncView.as_view()(req, playlist_id="PL1")


def test_order_visibility_and_exclusions(catalog, user, django_user_model):
    source, reads = catalog
    assert export(None).status_code in (401, 403)
    data = export(user).data
    assert [e["youtube_id"] for e in data["entries"]] == [B, A, B]
    assert [e["position"] for e in data["entries"]] == [1, 5, 7]
    assert data["omitted"] == dict(queued=1, ignored=1, excluded=1, missing=1)
    assert len(reads.call_args.args[0]["docs"]) == 12
    source["playlist_entries"] = [dict(youtube_id=A), dict(youtube_id=B)]
    source["playlist_type"] = "custom"
    assert export(user).data["entries"][0]["youtube_id"] == A
    for kind, target in [("playlist", "PL1"), ("channel", "creator")]:
        rule = HiddenPlaylist.objects.create(
            user=user, kind=kind, target=target, label="hide"
        )
        assert export(user).status_code == 404
        rule.delete()
    assert export(user).status_code == 200


def test_offline_and_partial_reads(catalog, user, tmp_path):
    source, reads = catalog
    (tmp_path / media(A)).write_bytes(b"")
    assert export(user).status_code == 503
    source["playlist_entries"] = [
        dict(youtube_id=str(i).zfill(11)) for i in range(501)
    ]
    assert export(user).data["omitted"] == {"missing": 501}
    assert len(reads.call_args.args[0]["docs"]) == 2
    reads.side_effect = lambda body: ({"docs": []}, 200)
    assert export(user).status_code == 503


@pytest.mark.parametrize(
    "raw,expected",
    [
        (None, ""),
        (0, ""),
        (1, "dislike"),
        (5, "dislike"),
        (6, "like"),
        (10, "like"),
    ],
)
def test_star_conversion(raw, expected):
    assert playback.vote(raw) == expected


def test_private_idempotent_playback(catalog, user, django_user_model):
    other = django_user_model.objects.create(name="other")
    lib = match_files(
        [
            episode(A, 11, viewCount=2, userRating=6),
            episode(B, 22, viewOffset=50000, rating=9),
            episode(C, 33, viewCount=4),
            episode(D, 44, userRating=2),
        ]
    )
    assert "2 changes" in playback.pull(user, lib)
    assert not PlexPlayback.objects.exists()
    playback.pull(user, lib, True)
    assert "0 changes" in playback.pull(user, lib, True)
    assert PlexPlayback.objects.count() == 2
    assert read_vote(user) == "like"
    assert read_vote(other) == "none"
    assert PlexPlayback.objects.get(video_id=B).plays == 0
    assert not PlexPlayback.objects.get(video_id=B).rating
    assert not VideoRating.objects.exists()
    lib[media(A)].pop("userRating")
    playback.pull(user, lib, True)
    assert read_vote(user) == "none"
    lib[media(A)]["userRating"] = 4
    playback.pull(user, lib, True)
    assert read_vote(user) == "dislike"
    with patch(
        "video.src.comments.video_fields", return_value={"channel": {}}
    ):
        vote(user, "like")
    assert read_vote(user) == "like"
    vote(user, "none")
    lib[media(A)]["viewCount"] = 3
    playback.pull(user, lib, True)
    assert read_vote(user) == "none"
    assert PlexPlayback.objects.get(video_id=A).plays == 3


def test_plex_progress_union(user):
    PlexPlayback.objects.create(user=user, video_id=A, plays=5)
    PlexPlayback.objects.create(user=user, video_id=B, offset_ms=200)
    req = APIRequestFactory().get("/")
    force_authenticate(req, user=user)

    def bucket(n):
        return {
            "watch_docs": {
                "true_count": {"value": n},
                "duration": {"value": n * 60},
            }
        }

    aggs = {
        "watch_progress": {"buckets": {"true": bucket(1), "false": bucket(1)}},
        "total_duration": {"value": 120},
        "total_vids": {"value": 2},
    }
    with patch.object(
        WatchProgress, "get", autospec=True, return_value=aggs
    ) as get:
        data = StatWatchProgress.as_view()(req).data
    query = get.call_args.args[0].data["aggs"]["watch_progress"]["filters"][
        "filters"
    ]
    assert query["true"]["bool"]["should"] == [
        {"term": {"player.watched": True}},
        {"ids": {"values": [A]}},
    ]
    assert query["false"]["bool"]["must_not"] == query["true"]
    assert "filters" not in WatchProgress().data["aggs"]["watch_progress"]
    assert data["plex_plays"] == 5
    assert data["watched"]["items"] == 1
    assert data["watched"]["progress"] == 0.5


def test_planner_runs_once_across_midnight(tmp_path, monkeypatch, user):
    monkeypatch.setattr(EnvironmentSettings, "CACHE_DIR", str(tmp_path))
    monkeypatch.setenv("CV_PLEX_USER", user.name)
    with processing.state() as state:
        state["plan"]["enabled"] = True
    with patch.object(playback, "Plex"), patch.object(
        playback, "pull"
    ) as pull, patch.object(playback.timezone, "localtime") as now:
        for day, hour in ((1, 15), (1, 23), (2, 2), (2, 9), (2, 23)):
            now.return_value = datetime(
                2026, 12, day, hour, tzinfo=timezone.utc
            )
            playback.scheduled_pull()
        assert pull.call_count == 2
        assert pull.call_args.kwargs["apply"]


class FakePlex(Plex):
    def __init__(self):
        self.saved = []
        self.writes = []
        self.key = None
        self.slot = 0

    def call(self, path, method="GET", **kw):
        if method == "GET":
            if path == "/":
                return {"machineIdentifier": "test"}
            if path == "/playlists":
                return {
                    "size": int(bool(self.key)),
                    "Metadata": (
                        [
                            {
                                "title": "Example [CV:PL1]",
                                "ratingKey": self.key,
                                "playlistType": "video",
                            }
                        ]
                        if self.key
                        else []
                    ),
                }
            assert path == "/playlists/10/items"
            return {
                "size": len(self.saved),
                "Metadata": [
                    {"ratingKey": k, "playlistItemID": slot}
                    for k, slot in self.saved
                ],
            }
        self.writes.append((path, method))
        if "uri" in kw:
            self.key = "10"
            for rating in kw["uri"].split("/")[-1].split(","):
                self.slot += 1
                self.saved.append((rating, str(self.slot)))
            return {"Metadata": [{"ratingKey": "10"}]}
        assert path.startswith("/playlists/10/items/")
        slots = dict((slot, k) for k, slot in self.saved)
        slot = path.split("/")[4]
        self.saved.remove((slots[slot], slot))
        if method == "PUT":
            assert path.endswith("/move")
            after = kw["after"]
            pos = 1 + self.saved.index((slots[after], after)) if after else 0
            self.saved.insert(pos, (slots[slot], slot))
        else:
            assert method == "DELETE"


def test_apply_verify_repeat_and_reorder(user, catalog, monkeypatch):
    plex = FakePlex()
    lib = match_files([episode(A, 11), episode(B, 22), episode(F, 33)])
    data = export(user).data
    assert "Preview" in sync_playlist(plex, lib, data)
    assert not plex.writes
    sync_playlist(plex, lib, data, apply=True)
    assert [k for k, _ in plex.saved] == ["22", "11", "22"]
    plex.writes.clear()
    sync_playlist(plex, lib, data, apply=True)
    assert not plex.writes
    data["entries"] = [
        dict(media_path=media(v), position=i) for i, v in enumerate([F, B, A])
    ]
    with pytest.raises(CommandError):
        sync_playlist(plex, lib, data, "99", True)
    assert not plex.writes
    sync_playlist(plex, lib, data, "10", True)
    assert [k for k, _ in plex.saved] == ["33", "22", "11"]
    data["entries"] = []
    with pytest.raises(CommandError):
        sync_playlist(plex, lib, data, "10", True)
    assert len(plex.saved) == 3
    sync_playlist(plex, lib, data, "10", True, True)
    assert not plex.saved


def test_missing_or_ambiguous_match(catalog, user):
    plex = FakePlex()
    data = export(user).data
    lib = match_files([episode(A, 11), episode(B, 22), episode(B, 33)])
    with pytest.raises(CommandError):
        sync_playlist(plex, lib, data, apply=True)
    assert not plex.writes


def test_management_command_and_paging(user, catalog, monkeypatch):
    monkeypatch.setenv("CV_PLEX_USER", user.name)
    monkeypatch.setenv("CV_PLEX_URL", "https://plex.test")
    monkeypatch.setenv("CV_PLEX_TOKEN", "example")
    monkeypatch.setenv("CV_PLEX_SECTION", "3")

    def page(n):
        result = MagicMock(status_code=200)
        result.json.return_value = {
            "MediaContainer": {
                "size": 1,
                "totalSize": 2,
                "offset": n,
                "Metadata": [episode((A, B)[n], n + 1, viewCount=2)],
            }
        }
        return result

    with patch(
        "playlist.src.plex.requests.request", side_effect=[page(0), page(1)]
    ) as http:
        assert "4 plays" in call_command("plex_sync", "--playback")
        assert http.call_args.kwargs["params"]["X-Plex-Container-Start"] == 1
        assert http.call_args.kwargs["allow_redirects"] is False
    assert not PlexPlayback.objects.exists()
    with patch(
        "playlist.src.plex.requests.request", side_effect=[page(0), page(0)]
    ):
        with pytest.raises(CommandError):
            call_command("plex_sync", "--playback", "--apply")
    assert not PlexPlayback.objects.exists()


def test_paused_or_disabled_does_not_pull(tmp_path, monkeypatch):
    monkeypatch.setattr(EnvironmentSettings, "CACHE_DIR", str(tmp_path))
    with patch.object(playback, "Plex") as client:
        playback.scheduled_pull()
        with processing.state() as data:
            data["plan"]["enabled"] = True
            data["paused"] = True
        playback.scheduled_pull()
        client.assert_not_called()


def test_rejected_duplicate_does_not_prune(catalog, user):
    data = export(user).data
    lib = match_files([episode(A, 11), episode(B, 22)])
    plex = FakePlex()
    plex.key = "10"
    plex.saved = [("22", "41"), ("11", "42"), ("33", "43")]
    with patch("playlist.src.plex.append", return_value="10"):
        with pytest.raises(CommandError):
            sync_playlist(plex, lib, data, "10", True)
    assert not plex.writes
    assert len(plex.saved) == 3


@pytest.fixture
def paired(catalog, user, monkeypatch, tmp_path):
    monkeypatch.setattr(EnvironmentSettings, "CACHE_DIR", str(tmp_path))
    monkeypatch.setenv("CV_PLEX_USER", user.name)
    monkeypatch.setenv("CV_PLEX_PUSH", "PL1:10")
    plex = FakePlex()
    plex.url = "https://plex.test"
    plex.library = MagicMock(
        return_value=match_files([episode(A, 11), episode(B, 22)])
    )
    sync_playlist(
        plex, plex.library.return_value, export(user).data, apply=True
    )
    plex.writes.clear()
    with patch(
        "config.management.commands.plex_sync.Plex", return_value=plex
    ), patch.object(plex_push, "Plex", return_value=plex):
        yield plex


def test_push_enroll_reorder_remove_and_repeat(paired, catalog):
    source, _ = catalog
    assert "Already in order" in call_command("plex_sync", "--push")
    with processing.state(False) as state:
        assert "plex_baselines" not in state
    call_command("plex_sync", "--push", "--apply")
    assert not paired.writes
    source["playlist_entries"] = [dict(youtube_id=v) for v in (A, C, B, D, E)]
    assert "Preview" in call_command("plex_sync", "--push")
    assert not paired.writes
    call_command("plex_sync", "--push", "--apply")
    assert [rating for rating, _ in paired.saved] == ["11", "22"]
    assert paired.writes
    paired.writes.clear()
    call_command("plex_sync", "--push", "--apply")
    assert not paired.writes


@pytest.mark.parametrize(
    "value", ["", "PL1", "PL1:0", "../PL1:10", "PL1:10,PL1:9", "PL1:10,PL2:10"]
)
def test_push_invalid_mapping_rejects_batch(paired, monkeypatch, value):
    monkeypatch.setenv("CV_PLEX_PUSH", value)
    with pytest.raises(CommandError):
        call_command("plex_sync", "--push", "--apply")
    paired.library.assert_not_called()
    assert not paired.writes


@pytest.mark.parametrize("args", [["--allow-empty"], ["--target", "10"]])
def test_push_no_overrides(paired, args):
    with pytest.raises(CommandError):
        call_command("plex_sync", "--push", "--apply", *args)
    assert not paired.writes


def test_hold_first_conflict_then_external_edit(paired, catalog):
    original = paired.saved.copy()
    paired.saved.pop()
    with pytest.raises(CommandError, match="Held"):
        call_command("plex_sync", "--push", "--apply")
    paired.saved = original
    call_command("plex_sync", "--push", "--apply")
    paired.saved.append(("55", "99"))
    with pytest.raises(CommandError, match="Held"):
        call_command("plex_sync", "--push", "--apply")
    assert not paired.writes
    assert paired.saved[-1] == ("55", "99")


def test_hold_hidden_empty_wrong_and_unmatched(
    paired, catalog, user, monkeypatch
):
    source, _ = catalog
    call_command("plex_sync", "--push", "--apply")
    rule = HiddenPlaylist.objects.create(
        user=user, kind="playlist", target="PL1", label="hide"
    )
    with pytest.raises(CommandError, match="Held"):
        call_command("plex_sync", "--push", "--apply")
    rule.delete()
    monkeypatch.setenv("CV_PLEX_PUSH", "PL1:999")
    with pytest.raises(CommandError, match="Held"):
        call_command("plex_sync", "--push", "--apply")
    monkeypatch.setenv("CV_PLEX_PUSH", "PL1:10")
    paired.library.return_value.pop(media(A))
    with pytest.raises(CommandError, match="Held"):
        call_command("plex_sync", "--push", "--apply")
    source["playlist_entries"] = []
    with pytest.raises(CommandError, match="Held"):
        call_command("plex_sync", "--push", "--apply")
    assert not paired.writes


def test_hold_edit_during_push(paired, catalog, user):
    call_command("plex_sync", "--push", "--apply")
    catalog[0]["playlist_entries"] = [dict(youtube_id=A)]
    with patch.object(
        plex_push, "snapshot", side_effect=[export(user).data, {}]
    ):
        with pytest.raises(CommandError, match="Held"):
            call_command("plex_sync", "--push", "--apply")
    with patch.object(paired, "items", side_effect=[paired.saved, []]):
        with pytest.raises(CommandError, match="Held"):
            call_command("plex_sync", "--push", "--apply")
    assert not paired.writes


def test_push_once_across_midnight_and_queue_during_run(paired, monkeypatch):
    monkeypatch.delenv("CV_PLEX_PULL", raising=False)
    with patch.object(plex_push.timezone, "localtime") as now:
        now.return_value = datetime(2026, 12, 1, 23, tzinfo=timezone.utc)
        processing.dispatch()
        with processing.state() as state:
            state["plan"]["enabled"] = True
            state["paused"] = True
        processing.dispatch()
        with processing.state() as state:
            state["paused"] = False
        with processing.lock("plex"):
            processing.dispatch()
        now.return_value = datetime(2026, 12, 1, 16, tzinfo=timezone.utc)
        processing.dispatch()
        paired.library.assert_not_called()
        now.return_value = datetime(2026, 12, 1, 23, tzinfo=timezone.utc)
        processing.dispatch()
        now.return_value = datetime(2026, 12, 2, 1, tzinfo=timezone.utc)
        processing.dispatch()
        paired.library.assert_called_once()
        plex_push.queue_push()
        plex_push.queue_push()

        def overlap():
            plex_push.queue_push()
            return paired.library.return_value

        paired.library.side_effect = overlap
        processing.dispatch()
        paired.library.side_effect = None
        processing.dispatch()
        assert paired.library.call_count == 2
        now.return_value = datetime(2026, 12, 2, 1, 5, tzinfo=timezone.utc)
        processing.dispatch()
        processing.dispatch()
        assert paired.library.call_count == 3
        now.return_value = datetime(2026, 12, 2, 23, tzinfo=timezone.utc)
        processing.dispatch()
        assert paired.library.call_count == 4
    assert not paired.writes


def test_wait_for_plex_index_then_retry(paired, catalog, caplog):
    with processing.state() as state:
        state["plan"]["enabled"] = True
    with patch.object(plex_push.timezone, "localtime") as now:
        now.return_value = datetime(2026, 12, 1, 23, tzinfo=timezone.utc)
        plex_push.scheduled_push()
        catalog[0]["playlist_entries"] = [dict(youtube_id=A)]
        plex_push.queue_push()
        now.return_value = datetime(2026, 12, 1, 23, 5, tzinfo=timezone.utc)
        row = paired.library.return_value.pop(media(A))
        plex_push.scheduled_push()
        assert "deferred" in caplog.text
        paired.library.return_value[media(A)] = row
        now.return_value = datetime(2026, 12, 1, 23, 19, tzinfo=timezone.utc)
        plex_push.scheduled_push()
        assert not paired.writes
        now.return_value = datetime(2026, 12, 1, 23, 20, tzinfo=timezone.utc)
        plex_push.scheduled_push()
        assert [r for r, _ in paired.saved] == ["11"]


def test_failed_notification_keeps_transfer_success_private(caplog):
    with patch.object(processing, "state", side_effect=OSError("PRIVATE")):
        plex_push.queue_push()
    assert "notification failed" in caplog.text
    assert "PRIVATE" not in caplog.text


@pytest.mark.parametrize(
    "enabled,success", [(True, True), (True, False), (False, True)]
)
def test_only_completed_transfers_trigger_push(
    paired, monkeypatch, enabled, success
):
    from download.src import yt_dlp_handler as handler

    monkeypatch.delenv("CV_PLEX_PULL", raising=False)
    if not enabled:
        monkeypatch.delenv("CV_PLEX_PUSH")
    worker = MagicMock(rotating=False)
    worker._dl_single_vid.return_value = success
    video = dict(youtube_id=A, channel_id="uploader", vid_type="videos")
    with (
        patch.object(handler, "record"),
        patch.object(handler.scheduled, "discard"),
        patch.object(handler, "Attempt"),
        patch.object(handler, "index_new_video"),
    ):
        result = handler.VideoDownloader._transfer(worker, video, None, True)
    assert result is success
    paired.library.assert_not_called()
    with processing.state() as state:
        assert state.get("plex_generation", 0) == int(enabled and success)
        state["plan"]["enabled"] = True
        state["plex_pushed"] = plex_push.due(
            {**state, "plex_generation": 0},
            datetime(2026, 12, 1, 23, tzinfo=timezone.utc),
        )
    with patch.object(
        plex_push.timezone,
        "localtime",
        return_value=datetime(2026, 12, 1, 23, tzinfo=timezone.utc),
    ):
        processing.dispatch()
    assert paired.library.call_count == int(enabled and success)


def test_unavailable_pair_does_not_block_next_pair(
    paired, catalog, monkeypatch
):
    call_command("plex_sync", "--push", "--apply")
    catalog[0]["playlist_entries"] = [dict(youtube_id=B)]
    monkeypatch.setenv("CV_PLEX_PUSH", "PLmissing:42,PL1:10")
    with pytest.raises(CommandError, match="1 checked. Held Plex targets: 42"):
        call_command("plex_sync", "--push", "--apply")
    assert [k for k, _ in paired.saved] == ["22"]
