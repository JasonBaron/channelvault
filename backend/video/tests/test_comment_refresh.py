"""Comment policy and refresh behavior at the extractor and catalog edges."""

# flake8: noqa: E402
import os
from contextlib import nullcontext
from unittest.mock import Mock, patch

import django
import pytest

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()

from video.src import comments


@pytest.fixture
def catalog(monkeypatch):
    client = Mock()
    monkeypatch.setattr(comments, "ElasticWrap", client)
    client.return_value.get.return_value = {
        "_source": {"channel": {"channel_id": "owner"}}
    }, 200
    client.return_value.put.return_value = {}, 201
    client.return_value.post.return_value = {}, 200
    monkeypatch.setattr(comments, "lock", lambda key: nullcontext())
    monkeypatch.setattr(comments, "read_book", lambda: {})
    monkeypatch.setattr(
        comments,
        "AppConfig",
        Mock(return_value=Mock(config={"downloads": {"comment_max": "5"}})),
    )
    return client.return_value


@pytest.fixture
def extraction(monkeypatch):
    wrap = Mock()
    monkeypatch.setattr(comments, "YtWrap", wrap)
    raw = {
        "id": "first",
        "text": "a\xa0b",
        "author_id": "author",
        "author_thumbnail": "photo",
        "parent": "root",
        "timestamp": 0,
    }
    result = {
        "channel_id": "owner",
        "comments": [
            {},
            raw,
            {
                **raw,
                "id": "reply",
                "timestamp": 3600,
                "parent": "first",
                "author": "name",
            },
        ],
    }
    wrap.return_value.extract.return_value = result, None
    return wrap.return_value.extract


def test_refresh_discards_empty_text_and_counts_stored_comments(
    catalog, extraction
):
    comments.Comments("video").reindex_comments()
    extraction.assert_called_once_with("video")
    catalog.put.assert_called_once()
    rows = catalog.put.call_args.args[0]["comment_comments"]
    assert [r["comment_id"] for r in rows] == ["first", "reply"]
    assert rows[0]["comment_text"] == "ab"
    assert rows[0]["comment_author"] == "author"
    assert rows[0]["comment_time_text"] == "1970-01-01"
    assert rows[1]["comment_author"] == "name"
    assert rows[1]["comment_parent"] == "first"
    assert rows[1]["comment_time_text"] == "1970-01-01 01:00"
    catalog.post.assert_called_once_with(data={"doc": {"comment_count": 2}})
    catalog.delete.assert_not_called()


@pytest.mark.parametrize(
    "result",
    [
        None,
        {"channel_id": "other", "comments": [{"text": "bad"}]},
        {"channel_id": "owner", "comments": [{}]},
    ],
)
def test_unusable_refresh_preserves_previous_comments(
    catalog, extraction, result
):
    extraction.return_value = result, None
    comments.Comments("video").reindex_comments()
    catalog.put.assert_not_called()
    catalog.post.assert_not_called()
    catalog.delete.assert_not_called()


@pytest.mark.parametrize("second", [{}, {"channel": {"channel_id": "other"}}])
def test_owner_changed_while_extracting(catalog, extraction, second):
    catalog.get.side_effect = [
        catalog.get.return_value,
        ({"_source": second}, 200),
    ]
    comments.Comments("video").build_json(upload=True)
    extraction.assert_called_once()
    catalog.put.assert_not_called()
    catalog.post.assert_not_called()


def test_policy_revoked_before_upload(monkeypatch, catalog, extraction):
    monkeypatch.setattr(
        comments,
        "read_book",
        Mock(side_effect=[{}, {"comment_limits": {"owner": 0}}]),
    )
    comments.Comments("video").build_json(upload=True)
    extraction.assert_called_once()
    catalog.put.assert_not_called()
    catalog.post.assert_not_called()


def test_missing_video_skips_extraction_but_catalog_outage_fails(
    catalog, extraction
):
    catalog.get.side_effect = [({}, 404), ({}, 503)]
    comment = comments.Comments("video")
    comment.build_json(upload=True)
    with pytest.raises(ValueError, match="Cannot read video"):
        comment.build_json(upload=True)
    extraction.assert_not_called()
    catalog.put.assert_not_called()


def test_failed_index_does_not_set_count(catalog, extraction):
    catalog.put.return_value = {}, 503
    with pytest.raises(ValueError, match="Could not index"):
        comments.Comments("video").build_json(upload=True)
    catalog.post.assert_not_called()


def test_failed_count_is_reported(catalog, extraction):
    catalog.post.return_value = {}, 503
    with pytest.raises(ValueError, match="Could not update"):
        comments.Comments("video").build_json(upload=True)
    catalog.put.assert_called_once()


def test_comment_queue_processes_only_enabled_videos(catalog, extraction):
    task = Mock()
    with patch.object(comments, "RedisQueue") as queue, patch.object(
        comments, "rand_sleep"
    ) as sleep:
        queue.return_value.max_score.return_value = 2
        queue.return_value.get_next.side_effect = [
            ("missing", 1),
            ("enabled", 2),
            (None, None),
        ]
        catalog.get.side_effect = [
            ({}, 404),
            catalog.get.return_value,
            catalog.get.return_value,
        ]
        jobs = comments.CommentList(task)
        jobs.add([])
        queue.assert_not_called()
        jobs.index()
        extraction.assert_called_once_with("enabled")
        catalog.put.assert_called_once()
        assert catalog.put.call_args.args[0]["youtube_id"] == "enabled"
        assert [
            c.kwargs["progress"] for c in task.send_progress.call_args_list
        ] == [0.5, 1.0]
        sleep.assert_called_once_with(jobs.config)


def test_comment_lookup_and_explicit_delete(catalog):
    item = comments.Comments("video")
    catalog.get.side_effect = [
        ({}, 404),
        ({"_source": {"youtube_id": "video"}}, 200),
    ]
    assert item.get_es_comments() is False
    assert item.get_es_comments() == {"youtube_id": "video"}
    catalog.delete.return_value = {}, 200
    item.delete_comments()
    catalog.delete.assert_called_once_with(refresh=True, print_error=False)
