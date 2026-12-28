"""Exercise media removal against temporary files and a test database."""

# flake8: noqa: E402
import os
from time import time
from unittest.mock import MagicMock, patch

import django
import pytest

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()

from channel import cleanup_api as api
from channel.src import admission
from common.src.env_settings import EnvironmentSettings
from rest_framework.test import APIRequestFactory, force_authenticate

pytestmark = pytest.mark.django_db
CID = "UC" + "a" * 22
VID = "abcdefghijk"
OTHER = "01234567890"
FILTERS = dict(
    action="preview", types=["videos"], days=5, keep=0, watched_only=True
)


def request(user=1, cid=CID, **data):
    req = APIRequestFactory().post("/", data, format="json")
    account = MagicMock(pk=user, is_staff=bool(user))
    account.groups.filter.return_value.exists.return_value = False
    force_authenticate(req, user=account)
    return api.ChannelCleanupView.as_view()(req, channel_id=cid)


def delete(token, ids=None, **kwargs):
    return request(
        action="delete",
        token=token,
        ids=[VID] if ids is None else ids,
        **kwargs,
    )


@pytest.fixture
def library(tmp_path, monkeypatch):
    monkeypatch.setattr(EnvironmentSettings, "MEDIA_DIR", str(tmp_path))
    monkeypatch.setattr(EnvironmentSettings, "CACHE_DIR", str(tmp_path))
    directory = tmp_path / CID
    directory.mkdir()
    rows = {}
    for i, vid in enumerate([VID, OTHER]):
        path = directory / (vid + ".mp4")
        path.write_bytes(b"sample" * 2000)
        rows[vid] = dict(
            channel={"channel_id": CID},
            title=vid,
            youtube_id=vid,
            media_url=CID + "/" + path.name,
            vid_type="videos",
            date_downloaded=int(time()) - (10 + i) * 86400,
            player={"watched": True},
        )
    video = api.YoutubeVideo
    with (
        patch.object(api, "get_channel"),
        patch.object(api, "pending", return_value=[]),
        patch.object(api, "RedisArchivist") as redis,
        patch.object(api, "inventory", return_value=rows.values()),
        patch.object(
            api.ElasticWrap, "get", return_value=({"found": False}, 404)
        ),
        patch("common.src.index_generic.AppConfig"),
        patch.object(
            video,
            "get_from_es",
            lambda obj: setattr(obj, "json_data", rows[obj.youtube_id]),
        ),
        patch.object(video, "del_in_es"),
        patch.object(video, "delete_subtitles"),
        patch.object(video, "delete_comments"),
    ):
        redis.return_value.conn.scan_iter.return_value = []
        yield rows, directory / (VID + ".mp4"), redis.return_value.conn


def test_preview_and_selection(library):
    _, path, _ = library
    first = request(**FILTERS).data
    assert [r["id"] for r in first["rows"]] == [OTHER, VID]
    assert first["rows"][1]["bytes"] == path.stat().st_blocks * 512
    assert path.exists() and not admission.excluded_ids()
    token = first["token"]
    assert delete(token, user=2).status_code == 409
    assert delete(token, cid="UC" + "b" * 22).status_code == 409
    assert delete(token + "x").status_code == 409
    for ids in ([], [VID, VID], ["../other"], [VID] * 21):
        assert delete(token, ids).status_code == 400
    assert request(user=0, **FILTERS).status_code == 403
    assert path.exists()
    result = delete(token)
    assert result.data == {"deleted": [VID]}
    assert not path.exists() and (path.parent / (OTHER + ".mp4")).exists()
    assert admission.excluded_ids() == {VID}
    assert delete(token).status_code == 409


def test_preview_filters(library):
    rows, path, redis = library

    def ids(**changes):
        preview = request(**{**FILTERS, **changes})
        return [row["id"] for row in preview.data["rows"]]

    rows[VID]["streams"] = [{"type": "audio"}]
    rows[OTHER]["streams"] = [{"type": "video"}, {"type": "audio"}]
    assert ids(tracks="video") == [OTHER]
    assert ids(tracks="audio") == [VID]
    assert ids(keep=1) == [OTHER]
    assert ids(days=12) == []
    rows[OTHER]["vid_type"] = "shorts"
    assert ids(types=["shorts"]) == [OTHER]
    rows[VID]["player"]["watched"] = False
    assert ids() == []
    assert ids(watched_only=False) == [VID]
    rows[VID]["favorite"] = True
    assert ids(watched_only=False) == []
    rows[VID]["favorite"] = False
    redis.scan_iter.return_value = ["user:progress:" + VID]
    assert ids(watched_only=False) == []
    redis.scan_iter.return_value = []
    backup = path.with_suffix(".bak")
    os.link(path, backup)
    assert ids(watched_only=False) == []
    path.unlink()
    path.symlink_to(backup)
    assert ids(watched_only=False) == []


def test_revalidate_before_unlink(library):
    rows, path, _ = library
    token = request(**FILTERS).data["token"]
    with admission.lock("transfer-" + CID):
        assert delete(token).status_code == 400
    with patch.object(api.policies, "archived", return_value=True):
        assert delete(token).status_code == 400
        assert request(**FILTERS).status_code == 400
    with patch.object(
        api.ElasticWrap,
        "get",
        return_value=({"_source": {"status": "pending"}}, 200),
    ):
        assert delete(token).status_code == 502
    rows[VID]["pinned"] = True
    assert delete(token).status_code == 409
    rows[VID]["pinned"] = False
    path.write_bytes(b"replacement")
    assert delete(token).status_code == 409
    assert path.exists() and not admission.excluded_ids()


def test_incomplete_inventory_rejected():
    hit = {"_id": VID, "_source": {"youtube_id": VID}, "sort": [VID]}
    page = {"hits": {"total": {"value": 2}, "hits": [hit]}}
    with patch.object(api, "checked", return_value=page):
        with pytest.raises(api.IndexFailure):
            api.inventory(CID)


def test_pending_replacement_and_invalid_queue():
    hit = {"_id": VID, "found": True, "_source": {"status": "pending"}}
    with patch.object(api, "checked", return_value={"docs": [hit]}):
        assert list(api.pending([VID])) == [VID]
        hit["_source"]["status"] = "ignore"
        assert not list(api.pending([VID]))
        with pytest.raises(api.IndexFailure):
            list(api.pending([OTHER]))


@pytest.mark.parametrize(
    "name", ["queue", "comments-" + CID, "transfer-UC_Aa9"]
)
def test_lock_keeps_existing_filename(tmp_path, monkeypatch, name):
    monkeypatch.setattr(EnvironmentSettings, "CACHE_DIR", str(tmp_path))
    with admission.lock(name) as acquired:
        assert acquired
        assert (tmp_path / "channel-locks" / name).is_file()
        with admission.lock(name, wait=False) as other:
            assert not other


@pytest.mark.parametrize("case", ["directory", "file", "hardlink", "invalid"])
def test_lock_rejects_ambiguous_paths(tmp_path, monkeypatch, case):
    monkeypatch.setattr(EnvironmentSettings, "CACHE_DIR", str(tmp_path))
    directory = tmp_path / "channel-locks"
    target = tmp_path / "other"
    target.write_bytes(b"unchanged")
    if case == "directory":
        directory.symlink_to(tmp_path, target_is_directory=True)
    else:
        directory.mkdir()
        if case == "file":
            (directory / "queue").symlink_to(target)
        elif case == "hardlink":
            (directory / "queue").hardlink_to(target)
    with pytest.raises((OSError, ValueError)):
        with admission.lock("bad/name" if case == "invalid" else "queue"):
            pytest.fail("Unexpected lock acquisition")
    assert target.read_bytes() == b"unchanged"
