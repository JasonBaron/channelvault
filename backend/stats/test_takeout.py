"""Exercise local ID matching without a server or real watch history."""

# flake8: noqa: E402
import os
from unittest.mock import Mock, patch

import django
import pytest

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()
from appsettings import features
from rest_framework.test import APIRequestFactory, force_authenticate
from stats.src.processing_groups import catalog, match, suggest
from stats.src.takeout import inventory
from stats.takeout_view import TakeoutInventoryView


def page(*rows, total=None):
    hits = [
        {"sort": [key], "_source": dict(youtube_id=key, **fields)}
        for key, fields in rows
    ]
    return {
        "_shards": {"failed": 0},
        "hits": {
            "hits": hits,
            "total": {"value": len(hits) if total is None else total},
        },
    }, 200


def test_categories():
    assert all(match(group) for group in catalog().values())
    for label in ("Film and Animation", "Film & Animation"):
        assert suggest(
            {"channel": {"channel_id": "unknown"}, "category": [label]}
        ) == ("Entertainment", "Category")


def test_precedence_and_pages():
    pages = [
        page(("aaaaaaaaaaa", {"status": "ignore"}), total=2),
        page(("bbbbbbbbbbb", {"status": "pending"}), total=2),
        page(
            ("bbbbbbbbbbb", {"player": {"watched": True}}), ("ccccccccccc", {})
        ),
    ]
    with patch("stats.src.takeout.ElasticWrap.get", side_effect=pages):
        assert inventory() == {
            "aaaaaaaaaaa": "Ignored",
            "bbbbbbbbbbb": "Watched",
            "ccccccccccc": "Saved",
        }


def test_fail_closed():
    with patch(
        "stats.src.takeout.ElasticWrap.get", return_value=page(total=20)
    ), pytest.raises(ValueError):
        inventory()


def test_admin_only(monkeypatch, tmp_path):
    monkeypatch.setattr(features.Env, "CACHE_DIR", tmp_path)
    view = TakeoutInventoryView.as_view()
    req = APIRequestFactory().get("/")
    assert view(req).status_code in (401, 403)
    user = Mock(is_authenticated=True, is_staff=False)
    user.groups.filter.return_value.exists.return_value = False
    force_authenticate(req, user=user)
    assert view(req).status_code == 403
    user.is_staff = True
    with patch("stats.takeout_view.inventory", return_value={}):
        assert view(req).status_code == 404
        features.marker(features.TAKEOUT).parent.mkdir()
        features.marker(features.TAKEOUT).touch()
        assert view(req)["Cache-Control"] == "private, no-store"
    post = APIRequestFactory().post("/")
    force_authenticate(post, user=user)
    assert view(post).status_code == 405


def test_feature_flags(monkeypatch, tmp_path):
    monkeypatch.setattr(features.Env, "CACHE_DIR", tmp_path)
    view = features.FeatureFlagsView.as_view()
    client = APIRequestFactory()
    admin = Mock(is_authenticated=True, is_staff=True)
    member = Mock(is_authenticated=True, is_staff=False)
    member.groups.filter.return_value.exists.return_value = False
    key = features.TAKEOUT

    def change(data, user=admin):
        req = client.patch("/", data, format="json")
        force_authenticate(req, user=user)
        return view(req)

    assert view(client.get("/")).status_code in (401, 403)
    assert change({"key": key, "enabled": True}, member).status_code == 403
    for bad in [
        {},
        [],
        {"key": "../other", "enabled": True},
        {"key": [], "enabled": True},
        {"key": key, "enabled": "false"},
        {"key": key, "enabled": 1},
        {"key": key, "enabled": True, "x": 1},
    ]:
        assert change(bad).status_code == 400
    assert not features.enabled(key)
    assert not features.enabled("unregistered")
    assert not list(tmp_path.iterdir())
    for value in [True, True, False, False]:
        result = change({"key": key, "enabled": value})
        assert result.status_code == 200
        assert result.data[key]["enabled"] is value
        assert not result.data[features.TRIALS]["enabled"]
        assert result["Cache-Control"] == "private, no-store"
        req = client.get("/")
        force_authenticate(req, user=admin)
        assert view(req).data[key]["enabled"] is value
        with patch("stats.takeout_view.inventory", return_value={}) as load:
            result = TakeoutInventoryView.as_view()(req)
            assert result.status_code == (200 if value else 404)
            assert load.call_count == int(value)
    with patch("pathlib.Path.touch", side_effect=PermissionError):
        assert change({"key": key, "enabled": True}).status_code == 503
    assert not features.enabled(key)
