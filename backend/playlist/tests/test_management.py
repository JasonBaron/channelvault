"""Account-specific filters and metadata-only removal of imports."""

# flake8: noqa: E402
import json
import os
from unittest.mock import patch

import django
import pytest

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()

from common.src.es_connect import ElasticWrap
from django.contrib.auth import get_user_model
from playlist import management_api as api
from playlist.models import HiddenPlaylist
from playlist.views import PlaylistApiListView
from rest_framework.test import APIRequestFactory, force_authenticate

pytestmark = pytest.mark.django_db
PID = "PLtest123"
CID = "UC" + "a" * 22


@pytest.fixture
def viewer():
    return get_user_model().objects.create(name="viewer")


@pytest.fixture
def admin():
    return get_user_model().objects.create(name="owner", is_staff=True)


@pytest.fixture
def doc():
    playlist = {
        "playlist_type": "regular",
        "playlist_subscribed": True,
        "playlist_id": PID,
        "playlist_name": "Example",
        "playlist_channel_id": CID,
        "playlist_channel": "Example owner",
        "playlist_entries": [{"youtube_id": "A", "downloaded": True}] * 2
        + [{"youtube_id": "B", "downloaded": False}],
    }
    index = {"_source": playlist, "_seq_no": 7, "_primary_term": 1}
    with patch.object(ElasticWrap, "get", return_value=(index, 200)):
        yield index


def change(user, kind="playlist", target=PID, hide=True):
    req = APIRequestFactory().post(
        "/",
        {"kind": kind, "target": target, "hide": hide, "playlist": PID},
        format="json",
    )
    force_authenticate(req, user=user)
    return api.VisibilityView.as_view()(req)


def listing(user, **params):
    def fetch(view, request):
        view.response = {"data": [], "paginate": None}
        queries.append(view.data["query"]["bool"])

    queries = []
    req = APIRequestFactory().get("/", params)
    force_authenticate(req, user=user)
    with patch.object(PlaylistApiListView, "get_document_list", fetch):
        response = PlaylistApiListView.as_view()(req)
    assert response.status_code == 200
    return queries[0], response.data.get("hidden_rules")


def test_rules_are_personal_and_applied_before_paging(viewer, admin, doc):
    assert change(viewer).status_code == 204
    assert change(viewer).status_code == 204
    assert change(viewer, "channel", CID).status_code == 204
    assert HiddenPlaylist.objects.count() == 2
    query, rules = listing(
        viewer, visibility="visible", page=2, channel=CID, subscribed="true"
    )
    assert len(rules) == 2
    assert query["must_not"] == [
        {"terms": {"playlist_id": [PID]}},
        {"terms": {"playlist_channel_id": [CID]}},
    ]
    assert len(query["must"]) == 2
    assert listing(admin, visibility="visible") == ({"must": []}, [])
    assert listing(viewer) == ({"must": []}, None)
    assert listing(viewer, visibility="all") == ({"must": []}, rules)
    assert change(viewer, "channel", CID, False).status_code == 204
    assert listing(viewer, visibility="visible")[0]["must_not"] == [
        {"terms": {"playlist_id": [PID]}}
    ]
    assert doc["_source"]["playlist_subscribed"]


def test_visibility_validates_owner_and_restores_deleted_rules(viewer, doc):
    assert change(viewer, "channel", "other").status_code == 400
    assert change(viewer).status_code == 204
    with patch.object(ElasticWrap, "get", side_effect=AssertionError):
        assert change(viewer, hide=False).status_code == 204
    assert not HiddenPlaylist.objects.exists()


def remove(user, **body):
    req = APIRequestFactory().post(
        "/", body or {"action": "preview"}, format="json"
    )
    force_authenticate(req, user=user)
    return api.RemoveImportView.as_view()(req, playlist_id=PID)


def test_preview_and_confirm_only_remove_membership_and_import(admin, doc):
    with patch.object(ElasticWrap, "post", autospec=True) as post:
        result = remove(admin)
        assert result.data["saved"] == 1 and result.data["entries"] == 3
        assert result.data["subscribed"]
        post.assert_not_called()
        post.side_effect = [
            ({"updated": 1, "failures": []}, 200),
            ({"errors": False, "items": [{"delete": {"status": 200}}]}, 200),
        ]
        assert (
            remove(
                admin, action="remove", token=result.data["token"]
            ).status_code
            == 204
        )
        links, delete = post.call_args_list
        assert links.args[0].url.endswith(
            "ta_video/_update_by_query?refresh=true"
        )
        assert links.args[1]["query"] == {"term": {"playlist.keyword": PID}}
        assert links.args[1]["script"]["params"] == {"id": PID}
        assert "removeAll" in links.args[1]["script"]["source"]
        assert delete.args[0].url.endswith("_bulk?refresh=true")
        assert json.loads(delete.kwargs["data"]) == {
            "delete": {
                "_index": "ta_playlist",
                "_id": PID,
                "if_seq_no": 7,
                "if_primary_term": 1,
            }
        }


def test_reject_unsafe_removal(admin, viewer, doc):
    with patch.object(ElasticWrap, "post") as post:
        assert remove(viewer).status_code == 403
        token = remove(admin).data["token"]
        assert (
            remove(
                admin, action="remove", token=token, delete_videos=True
            ).status_code
            == 409
        )
        assert remove(admin, action="remove").status_code == 409
        viewer.is_staff = True
        assert remove(viewer, action="remove", token=token).status_code == 409
        doc["_seq_no"] += 1
        assert remove(admin, action="remove", token=token).status_code == 409
        doc["_source"]["playlist_type"] = "custom"
        assert remove(admin).status_code == 400
        post.assert_not_called()


def test_failed_unlink_keeps_playlist_for_retry(admin, doc):
    token = remove(admin).data["token"]
    with patch.object(
        ElasticWrap,
        "post",
        return_value=({"updated": 1, "version_conflicts": 1}, 200),
    ) as post:
        assert remove(admin, action="remove", token=token).status_code == 503
        assert post.call_count == 1
