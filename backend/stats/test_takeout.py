"""Exercise local ID matching without a server or real watch history."""

# flake8: noqa: E402
import os
from unittest.mock import Mock, patch

import django
import pytest

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()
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


def test_admin_only():
    view = TakeoutInventoryView.as_view()
    req = APIRequestFactory().get("/")
    assert view(req).status_code in (401, 403)
    user = Mock(is_authenticated=True, is_staff=False)
    user.groups.filter.return_value.exists.return_value = False
    force_authenticate(req, user=user)
    assert view(req).status_code == 403
    user.is_staff = True
    with patch("stats.takeout_view.inventory", return_value={}):
        assert view(req)["Cache-Control"] == "private, no-store"
    post = APIRequestFactory().post("/")
    force_authenticate(post, user=user)
    assert view(post).status_code == 405
