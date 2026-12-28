"""Channel comment policies and scoped purges, without a live library."""

# flake8: noqa: E402
import json
import os
from unittest.mock import MagicMock, patch

import django
import pytest

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()

from appsettings.src.reindex import Reindex
from channel import comment_api as api
from channel import policy_api
from channel.src import policies
from common.src.env_settings import EnvironmentSettings
from common.src.es_connect import ElasticWrap
from rest_framework.test import APIRequestFactory, force_authenticate
from video.src import comments as c

CID = "UC" + "a" * 22
OTHER = "UC" + "b" * 22
VIDEO = "abcdefghijk"
OWNER = {"channel": {"channel_id": CID}}
pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def cache(tmp_path, monkeypatch):
    monkeypatch.setattr(EnvironmentSettings, "CACHE_DIR", str(tmp_path))


def assign(**extra):
    return policies.update(
        {
            "action": "assign",
            "channel": CID,
            "profile": "",
            "overrides": {},
            "revision": policies.read_book()["revision"],
            **extra,
        }
    )


@pytest.mark.parametrize("limit", [-1, 100001, True, "10", 0.5])
def test_invalid_limits(limit):
    with pytest.raises(policies.InputError):
        assign(comment_limit=limit)
    assert policies.read_book()["revision"] == 0


def test_save_and_read_back_via_channel_editor():
    req = APIRequestFactory().post(
        "/",
        {
            "action": "assign",
            "profile": "",
            "overrides": {},
            "revision": 0,
            "channel": CID,
            "comment_limit": 0,
        },
        format="json",
    )
    force_authenticate(req, user=MagicMock(pk=1, is_staff=True))
    with patch.object(
        policy_api, "get_channel", return_value={"channel_id": CID}
    ):
        response = policy_api.PolicyView.as_view()(req)
    assert response.status_code == 200
    assert response.data["comment_limits"] == {CID: 0}
    assert policies.read_book()["comment_limits"] == {CID: 0}


def test_independent_of_profile_and_other_channels():
    assign(comment_limit=0)
    assert CID not in policies.read_book()["links"]
    assign(profile="gaming")
    assert c.comment_limit(CID, "25") is None
    assert c.comment_limit(OTHER, "25") == "25"
    assign(comment_limit=40)
    assert c.comment_limit(CID, None) == "40"
    assign(comment_limit=None)
    assert c.comment_limit(CID, "10, 3, 2") == "10, 3, 2"


def config(limit="50, 20, 2"):
    return {"downloads": {"comment_max": limit, "comment_sort": "top"}}


@pytest.mark.parametrize(
    "timestamp,expected", [(0, "1970-01-01"), (3660, "1970-01-01 01:01")]
)
def test_comment_timestamp_uses_utc(timestamp, expected):
    comment = c.Comments(VIDEO, config()).clean_comment(
        {
            "id": "sample",
            "text": "test",
            "author_id": "author",
            "author_thumbnail": "",
            "parent": "root",
            "timestamp": timestamp,
        }
    )
    assert comment["comment_time_text"] == expected
    assert comment["comment_timestamp"] == timestamp


def test_inherit_extractor_options_and_disable_before_write():
    obj = c.Comments(VIDEO, config())
    with patch.object(
        ElasticWrap, "get", return_value=({"_source": OWNER}, 200)
    ), patch.object(c, "YtWrap") as wrap, patch.object(obj, "_write") as write:
        wrap.return_value.extract.return_value = (
            {"channel_id": CID, "comments": []},
            None,
        )
        obj.build_json()
        assert wrap.call_args.args[0]["extractor_args"]["youtube"] == {
            "max_comments": ["50", "20", "2"],
            "comment_sort": ["top"],
        }
        assign(comment_limit=0)
        obj.upload_comments()
        obj.reindex_comments()
        obj.build_json(upload=True)
        assert wrap.call_count == 1
        write.assert_not_called()


def test_channel_opt_in_with_global_off_and_queued_opt_out():
    assign(comment_limit=20)
    with patch.object(c, "AppConfig") as app, patch.object(
        c, "RedisQueue"
    ) as queue, patch.object(c, "rand_sleep") as sleep, patch.object(
        c, "video_fields", return_value=OWNER
    ), patch.object(
        c, "YtWrap"
    ) as wrap:
        app.return_value.config = config(None)
        group = c.CommentList()
        group.add([VIDEO])
        queue.return_value.add_list.assert_called_once_with([VIDEO])
        obj = c.Comments(VIDEO, group.config)
        obj.check_config()
        assert obj.build_yt_obs()["extractor_args"]["youtube"][
            "max_comments"
        ] == ["20"]
        assert group.config == config(None)
        assign(comment_limit=0)
        queue.return_value.get_next.side_effect = [(VIDEO, 1), (None, None)]
        group.index()
        wrap.assert_not_called()
        sleep.assert_not_called()


def test_restore_and_reindex_respect_current_owner_and_limit():
    obj = c.Comments(VIDEO, config())
    obj.json_data = {"comment_channel_id": CID, "comment_comments": [{}, {}]}
    with patch.object(c, "video_fields", return_value=OWNER), patch.object(
        ElasticWrap, "put", return_value=({}, 201)
    ) as put, patch.object(
        ElasticWrap, "post", return_value=({}, 200)
    ) as post:
        assign(comment_limit=0)
        obj.upload_comments(restore=True)
        put.assert_not_called()
        assign(comment_limit=1)
        obj.upload_comments(restore=True)
        assert len(put.call_args.args[0]["comment_comments"]) == 1
        post.assert_called_once_with(data={"doc": {"comment_count": 1}})
        with patch.object(obj, "get_yt_comments", return_value=([], OTHER)):
            obj.reindex_comments()
        assert put.call_count == 1


@pytest.mark.parametrize("fields", [OWNER, {**OWNER, "comment_count": 23}])
def test_video_refresh_respects_latest_count_even_after_purge(fields):
    video = MagicMock(youtube_id=VIDEO, json_data={"comment_count": 3})
    with patch("appsettings.src.reindex.video_fields", return_value=fields):
        Reindex._save_video(video, OWNER)
    assert video.json_data.get("comment_count") == fields.get("comment_count")


def call(cid=CID, user=1, admin=True, **body):
    req = APIRequestFactory().post(
        "/", body or {"action": "preview"}, format="json"
    )
    who = MagicMock(pk=user, is_staff=admin)
    who.groups.filter.return_value.exists.return_value = False
    force_authenticate(req, user=who)
    return api.ChannelCommentsView.as_view()(req, channel_id=cid)


@pytest.fixture
def index(monkeypatch):
    state = {"version": 4, "batch": [], "fail": False, "comments": 2}
    monkeypatch.setattr(api, "BATCH", 1)
    monkeypatch.setattr(
        api, "get_channel", lambda cid: {"channel_name": "Example"}
    )

    def post(self, data=None, ndjson=False):
        if self.url.endswith("_refresh"):
            return {"_shards": {"failed": 0}}, 200
        if self.url.endswith("_search"):
            comments = self.url.endswith("ta_comment/_search")
            if comments:
                assert data["query"] == {"term": {"comment_channel_id": CID}}
            else:
                assert data["query"]["bool"]["filter"] == [
                    {"term": {"channel.channel_id": CID}},
                    {"exists": {"field": "comment_count"}},
                ]
            total = state["comments"] if comments else 1
            i = int(data.get("search_after", [-1])[0]) + 1
            hit = {
                "_id": str(i),
                "_seq_no": state["version"],
                "_primary_term": 1,
                "sort": [str(i)],
            }
            return {
                "hits": {
                    "total": {"value": total},
                    "hits": [hit] if i < total else [],
                },
                "aggregations": {"comments": {"value": total * 5}},
            }, 200
        assert self.url.endswith("_bulk?refresh=true") and ndjson
        lines = [json.loads(line) for line in data.splitlines()]
        state["batch"].append(lines)
        action = next(iter(lines[0]))
        return {
            "errors": state["fail"],
            "items": [{action: {"status": 200}}],
        }, 200

    monkeypatch.setattr(ElasticWrap, "post", post)
    return state


def test_admin_only_and_preview_required(index):
    assert call(admin=False).status_code == 403
    assert call(cid="bad").status_code == 400
    assert call(action="purge").status_code == 400
    token = call().data["token"]
    assert call(action="purge", token=token, user=2).status_code == 409
    assert call(action="purge", token=token, cid=OTHER).status_code == 409
    assert call(action="purge", token=token + "x").status_code == 409
    with patch("django.core.signing.time.time", return_value=5000000000):
        assert call(action="purge", token=token).status_code == 409
    index["version"] += 1
    assert call(action="purge", token=token).status_code == 409
    assert not index["batch"]


def test_scoped_preview_and_conditional_purge(index):
    data = call().data
    assert (
        data["records"] == 2 and data["comments"] == 10 and data["videos"] == 1
    )
    assert not index["batch"]
    assert call(action="purge", token=data["token"]).status_code == 200
    first, second, update = index["batch"]
    for i, batch in enumerate((first, second)):
        assert batch == [
            {
                "delete": {
                    "_index": "ta_comment",
                    "_id": str(i),
                    "if_seq_no": 4,
                    "if_primary_term": 1,
                }
            }
        ]
    assert update[0]["update"]["_index"] == "ta_video"
    assert (
        update[1]["script"]["source"] == "ctx._source.remove('comment_count')"
    )


def test_purge_rejects_incomplete_index_and_video_deletes(index):
    with patch.object(
        ElasticWrap, "post", return_value=({"_shards": {"failed": 1}}, 200)
    ):
        assert call().status_code == 502
    with pytest.raises(api.IndexFailure):
        api.apply_batch([{"_index": "ta_video"}], "delete")
    assert not index["batch"]


def test_partial_purge_requires_new_preview_and_repairs_counts(index):
    token = call().data["token"]
    index["fail"] = True
    assert call(action="purge", token=token).status_code == 502
    assert len(index["batch"]) == 1
    index.update(fail=False, comments=0)
    assert call(action="purge", token=token).status_code == 409
    token = call().data["token"]
    assert call(action="purge", token=token).status_code == 200
    assert "update" in index["batch"][-1][0]
