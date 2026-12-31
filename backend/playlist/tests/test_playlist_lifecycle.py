"""Archive membership, edits and playback through incomplete playlists."""

import os
from unittest.mock import Mock

import django
import pytest

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()


from playlist.serializers import PlaylistSerializer  # noqa: E402
from playlist.src import index as store  # noqa: E402


@pytest.fixture
def playlist(monkeypatch):
    monkeypatch.setattr("common.src.index_generic.AppConfig", Mock())
    monkeypatch.setattr("channel.src.index.YoutubeChannel", Mock())
    monkeypatch.setattr(store, "IndexPaginate", Mock())
    monkeypatch.setattr(store, "ThumbManager", Mock())
    obj = store.YoutubePlaylist("PLlocal")
    obj.get_from_es = Mock()
    obj.upload_to_es = Mock()
    obj.get_from_youtube = Mock()
    obj.youtube_meta = {
        "title": "Mix",
        "channel": "Owner",
        "channel_id": "UC1",
        "thumbnails": [],
        "entries": [{"id": k, "title": k.upper()} for k in "abcd"],
    }
    store.IndexPaginate.return_value.get_results.return_value = [
        {"youtube_id": k} for k in "acd"
    ]
    return obj


def ids(obj):
    entries = obj.json_data["playlist_entries"]
    assert [e["idx"] for e in entries] == list(range(len(entries)))
    return "".join(e["youtube_id"] for e in entries)


@pytest.mark.parametrize(
    "vid,previous,following",
    [("a", None, "c"), ("c", "a", "d"), ("d", "c", None)],
)
def test_navigation_skips_unavailable_but_preserves_slot(
    playlist, vid, previous, following
):
    playlist.build_json()
    playlist.build_nav(vid)
    nav = playlist.nav
    assert nav["playlist_meta"]["current_idx"] == "abcd".index(vid)
    for key, expected in (
        ("playlist_previous", previous),
        ("playlist_next", following),
    ):
        if expected:
            assert nav[key]["youtube_id"] == expected
            assert nav[key]["vid_thumb"].endswith(f"/{expected}.jpg")
        else:
            assert nav[key] is None


def test_refresh_and_local_match_preserve_subscription(playlist):
    playlist.json_data = {
        "playlist_subscribed": True,
        "playlist_sort_order": "bottom",
    }
    playlist.build_json(scrape=True)
    playlist.get_from_youtube.assert_called_once_with(
        obs_overwrite={"playlist_items": "::-1"}
    )
    assert playlist.json_data["playlist_subscribed"]
    playlist.build_nav("b")
    assert not playlist.nav
    store.IndexPaginate.return_value.get_results.return_value = [
        {
            "youtube_id": "b",
            "title": "local",
            "channel": {"channel_name": "source"},
        }
    ]
    playlist.match_local()
    assert ids(playlist) == "abcd"
    playlist.build_nav("a")
    assert playlist.nav["playlist_next"]["title"] == "local"
    assert playlist.nav["playlist_next"]["uploader"] == "source"
    playlist.change_subscribe(False)
    assert not playlist.json_data["playlist_subscribed"]
    playlist.get_from_youtube.assert_called_once()


def test_failed_scrape_and_empty_index_preserve_existing_archive(playlist):
    store.IndexPaginate.return_value.get_results.return_value = []
    assert playlist.update_playlist(skip_on_empty=True)
    playlist.youtube_meta = None
    assert not playlist.update_playlist()
    playlist.upload_to_es.assert_not_called()
    store.ThumbManager.assert_not_called()


@pytest.fixture
def custom(playlist, monkeypatch):
    videos = {}
    for k in "abcd":
        videos[k] = Mock(
            json_data={
                "youtube_id": k,
                "title": k,
                "channel": {"channel_name": "owner"},
                "player": {"watched": k == "b"},
                "date_downloaded": 1,
            }
        )
    videos["b"].json_data["playlist"] = ["unrelated"]
    monkeypatch.setattr(store.ta_video, "YoutubeVideo", videos.__getitem__)
    store.ThumbManager.side_effect = lambda key, **kw: Mock(
        vid_thumb_path=lambda: None if key == "a" else key + ".jpg"
    )
    playlist.create("local mix")
    for k in "abcd":
        playlist.add_video_to_playlist(k)
    return playlist, videos


@pytest.mark.parametrize(
    "key,action,hide,expected",
    [
        ("a", "up", False, "abcd"),
        ("d", "down", False, "abcd"),
        ("c", "up", True, "cabd"),
        ("a", "down", True, "bcad"),
        ("c", "up", False, "acbd"),
        ("a", "down", False, "bacd"),
        ("d", "top", False, "dabc"),
        ("b", "bottom", False, "acdb"),
        ("b", "remove", False, "acd"),
    ],
)
def test_edits_keep_contiguous_slots_and_other_memberships(
    custom, key, action, hide, expected
):
    obj, videos = custom
    assert obj.json_data["playlist_thumbnail"] == "b.jpg"
    assert obj.move_video(key, action, hide)
    assert ids(obj) == expected
    expected_links = ["unrelated"] + (
        [] if action == "remove" else ["PLlocal"]
    )
    assert videos["b"].json_data["playlist"] == expected_links
    assert (
        obj.json_data["playlist_thumbnail"] == expected.lstrip("a")[0] + ".jpg"
    )


def test_repeated_add_and_sort_are_idempotent(custom, monkeypatch):
    obj, videos = custom
    obj.add_video_to_playlist("a")
    videos["a"].upload_to_es.assert_called_once()
    assert ids(obj) == "abcd"
    monkeypatch.setattr(store, "YoutubePlaylist", lambda key: obj)
    for order, expected in (
        ("bottom", "dcba"),
        ("bottom", "dcba"),
        ("top", "abcd"),
    ):
        obj.change_sort_order(order)
        assert ids(obj) == expected
    obj.json_data["playlist_entries"] *= 2
    obj.del_video("b")
    assert not obj.playlist_entries_contains("b")
    assert len(obj.json_data["playlist_entries"]) == 6


def test_restored_playlist_artwork_fallback_is_response_only(playlist):
    playlist.build_json()
    source = playlist.json_data
    source.pop("playlist_thumbnail")
    response = PlaylistSerializer(source).data
    assert (
        response["playlist_thumbnail"] == "/media/thumb/playlist/PLlocal.jpg"
    )
    assert "playlist_thumbnail" not in source
    source["playlist_thumbnail"] = "/media/thumb/video/saved.jpg"
    assert (
        PlaylistSerializer(source).data["playlist_thumbnail"]
        == source["playlist_thumbnail"]
    )


def test_refresh_deduplicates_work_without_collapsing_slots(playlist):
    rows = playlist.youtube_meta["entries"]
    playlist.youtube_meta["entries"] = [rows[0], rows[1], rows[0], rows[2]]
    playlist.get_playlist_videos = Mock(
        return_value=[{"youtube_id": "a"}, {"youtube_id": "retired"}]
    )
    playlist._write_links = Mock()
    assert playlist.update_playlist()
    assert ids(playlist) == "abac"
    assert [
        e["downloaded"] for e in playlist.json_data["playlist_entries"]
    ] == [True, False, True, True]
    terms = store.IndexPaginate.call_args.args[1]["query"]["terms"]
    assert terms["youtube_id"] == ["a", "b", "c"]
    assert [c.args[0] for c in playlist._write_links.call_args_list] == [
        ["c"],
        ["retired"],
    ]


def test_quick_refresh_matches_new_save_then_skips_unchanged(playlist):
    playlist.build_json()
    playlist.get_playlist_videos = Mock(
        return_value=[{"youtube_id": k} for k in "acd"]
    )
    playlist._write_links = Mock()
    store.IndexPaginate.return_value.get_results.return_value = [
        {
            "youtube_id": k,
            "title": k.upper(),
            "channel": {"channel_name": "owner"},
        }
        for k in "abcd"
    ]
    playlist.match_local()
    assert playlist._write_links.call_args.args[0] == ["b"]
    assert all(e["downloaded"] for e in playlist.json_data["playlist_entries"])
    playlist.get_playlist_videos.return_value.append({"youtube_id": "b"})
    playlist.match_local()
    playlist._write_links.assert_called_once()
    playlist.upload_to_es.assert_called_once()


def test_changed_links_are_bounded_and_unique(playlist, monkeypatch):
    import json

    applied = []

    def post(payload, *, ndjson, print_error):
        assert ndjson and not print_error and payload.endswith("\n")
        lines = payload.splitlines()
        actions = [json.loads(x)["update"] for x in lines[::2]]
        assert all(a["_index"] == "ta_video" for a in actions)
        applied.append([a["_id"] for a in actions])
        return {"errors": False, "items": [{} for _ in actions]}, 200

    api = Mock()
    api.return_value.post.side_effect = post
    monkeypatch.setattr(store, "ElasticWrap", api)
    playlist.get_playlist_videos = Mock(return_value=[])
    keys = [str(i) for i in range(1110)]
    playlist.json_data = {
        "playlist_entries": [{"youtube_id": k} for k in keys + keys[:10]]
    }
    playlist.sync_video_memberships(keys + ["other"])
    assert list(map(len, applied)) == [500, 500, 110]
    assert [v for batch in applied for v in batch] == sorted(keys)


@pytest.mark.parametrize(
    "response",
    [
        ({"errors": True, "items": [{"update": {"status": 409}}]}, 200),
        ({"errors": False, "items": []}, 200),
        ({}, 503),
    ],
)
def test_failed_link_batch_is_not_success(playlist, monkeypatch, response):
    api = Mock()
    api.return_value.post.return_value = response
    monkeypatch.setattr(store, "ElasticWrap", api)
    playlist.get_playlist_videos = Mock(return_value=[])
    playlist.json_data = {"playlist_entries": [{"youtube_id": "one"}]}
    with pytest.raises(RuntimeError, match="membership update incomplete"):
        playlist.sync_video_memberships({"one"})


def test_art_cache_only_reuses_recent_unchanged_files(playlist, tmp_path):
    thumb = store.ThumbManager.return_value
    art = tmp_path / "cover.jpg"
    thumb.playlist_art_path.return_value = str(art)
    playlist.json_data = {"playlist_thumbnail": "cover"}
    playlist._previous_thumbnail = "cover"
    playlist.get_playlist_art(reuse=True)
    thumb.download.assert_called_once_with("cover")
    art.write_bytes(b"image")
    playlist.get_playlist_art(reuse=True)
    thumb.download.assert_called_once()
    playlist.get_playlist_art()
    playlist.json_data["playlist_thumbnail"] = "new"
    playlist.get_playlist_art(reuse=True)
    playlist._previous_thumbnail = "new"
    os.utime(art, (1, 1))
    playlist.get_playlist_art(reuse=True)
    assert [c.args[0] for c in thumb.download.call_args_list] == [
        "cover",
        "cover",
        "new",
        "new",
    ]
