"""Playback links and result isolation across archive indexes."""

import os
from unittest.mock import Mock

import django
import pytest

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()


from common.src import search_processor as processor  # noqa: E402
from common.src import searching  # noqa: E402

VID = "0123456789a"
CID = "UC" + "1" * 22


def hit(kind, **doc):
    return {"_index": "ta_" + kind + "_v2", "_source": doc, "_score": 1.259}


def clip(vid):
    return hit(
        "video",
        youtube_id=vid,
        channel={
            "channel_id": CID,
            "channel_last_refresh": 10,
            "channel_banner_url": "remote",
            "channel_tvart_url": "remote",
            "channel_thumb_url": "remote",
        },
        published=100,
        vid_last_refresh=200,
        media_url="clips/a & b.mp4",
        player={"duration": 120},
    )


def test_progress_only_for_active_account_and_unfinished_items(monkeypatch):
    cache = Mock()
    cache.list_items.return_value = [
        {"youtube_id": VID, "position": 30},
        {"youtube_id": "b", "position": 120, "watched": True},
    ]
    monkeypatch.setattr(processor, "RedisArchivist", lambda: cache)
    first = clip(VID)
    first["_source"]["subtitles"] = [{"media_url": "captions.vtt"}]
    data = {"hits": {"hits": [first, clip("b")]}}
    active, done = processor.SearchProcess(data, 42).process()
    cache.list_items.assert_called_once_with("42:progress:*")
    assert active["player"] == {
        "duration": 120,
        "position": 30,
        "progress": 25,
    }
    assert active["media_url"] == "/media/stream/clips/a%20%26%20b.mp4"
    assert (
        active["subtitles"][0]["media_url"] == "/media/subtitle/captions.vtt"
    )
    assert active["channel"]["channel_tvart_url"].endswith("/tvart.jpg")
    assert "position" not in done["player"] and not done["subtitles"]
    cache.list_items.return_value = []
    assert (
        "progress"
        not in processor.SearchProcess(clip(VID), 7).process()["player"]
    )


def test_cache_artwork_removed_between_searches(tmp_path, monkeypatch):
    monkeypatch.setattr(processor.ThumbManager, "CACHE_DIR", tmp_path)
    path = processor.video_thumbnail(tmp_path, VID)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.touch()

    def search():
        playlist = hit(
            "playlist",
            playlist_last_refresh=1,
            playlist_id="PL1",
            playlist_entries=[{"downloaded": True, "youtube_id": VID}],
        )
        queue = hit(
            "download", published=1, youtube_id=VID, vid_thumb_url="remote"
        )
        return processor.SearchProcess(
            {"hits": {"hits": [playlist, queue]}}
        ).process()

    playlist, queue = search()
    assert (
        playlist["playlist_thumbnail"]
        == queue["vid_thumb_url"]
        == f"/media/thumb/video/{VID}.jpg"
    )
    path.unlink()
    playlist, queue = search()
    assert playlist["playlist_thumbnail"] == "/media/thumb/playlist/PL1.jpg"
    assert queue["vid_thumb_url"] is None


def test_reply_before_parent_and_missing_parent_do_not_corrupt_thread():
    rows = [
        {"comment_id": child, "comment_parent": parent}
        for child, parent in (
            ("reply", "parent"),
            ("orphan", "gone"),
            ("parent", "root"),
        )
    ]
    tree = processor.SearchProcess(
        hit("comment", comment_comments=rows)
    ).process()
    assert len(tree) == 1 and tree[0]["comment_id"] == "parent"
    assert [r["comment_id"] for r in tree[0]["comment_replies"]] == ["reply"]
    assert "comment_replies" not in rows[0]


@pytest.mark.parametrize(
    "scope,kind",
    [
        ("channel", "channel"),
        ("playlist", "playlist"),
        ("video", "video"),
        ("full", "subtitle"),
    ],
)
def test_scoped_queries_stay_in_index(monkeypatch, scope, kind):
    es = Mock()
    monkeypatch.setattr(searching, "ElasticWrap", es)
    es.return_value.get.return_value = ({"hits": {"hits": []}}, 200)
    result = searching.SearchForm().multi_search(
        scope + ":work active:yes subscribed:yes"
    )
    assert result["queryType"] == scope
    assert es.call_args.args[0].startswith("ta_" + kind + "/")
    assert not any(result["results"].values())


def test_mixed_results_and_repeated_caption_context(monkeypatch):
    es = Mock()
    monkeypatch.setattr(searching, "ElasticWrap", es)
    monkeypatch.setattr(
        "channel.src.public_metadata.previous", lambda *args: {}
    )
    moment = hit("subtitle", youtube_id=VID, subtitle_line="intro")
    moment["highlight"] = {"subtitle_line": ["**intro**"]}
    rows = [
        clip(VID),
        hit("channel", channel_id=CID, channel_last_refresh=1),
        hit("playlist", playlist_id="PL1", playlist_last_refresh=1),
        moment,
        hit("subtitle", youtube_id=VID, subtitle_line="next"),
    ]
    docs = [
        {
            "found": True,
            "_id": VID,
            "_source": {"published": 10, "player": {"duration": 61}},
        }
    ]
    es.return_value.get.side_effect = [
        ({"hits": {"hits": rows}}, 200),
        ({"docs": docs}, 200),
    ]
    data = searching.SearchForm().multi_search("intro", {"context": "1"})[
        "results"
    ]
    assert sorted(map(len, data.values())) == [1, 1, 1, 2]
    es.return_value.get.assert_called_with(data={"ids": [VID]}, timeout=3)
    a, b = data["fulltext_results"]
    assert a["subtitle_line"] == "**intro**" and b["subtitle_line"] == "next"
    assert a["duration_str"] == b["duration_str"] == "1m 01s"
    assert a["_score"] == 1.26


@pytest.mark.parametrize(
    "failure",
    [({}, 503), ({"timed_out": True}, 200), searching.RequestException()],
)
def test_search_failure_does_not_look_like_empty_results(monkeypatch, failure):
    es = Mock()
    monkeypatch.setattr(searching, "ElasticWrap", es)
    es.return_value.get.side_effect = [failure]
    with pytest.raises(searching.SearchUnavailable):
        searching.SearchForm().multi_search("work")
