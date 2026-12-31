"""Exercise local caption files and the documents sent for search indexing."""

import json
import os
from types import SimpleNamespace
from unittest.mock import Mock

import django
import pytest

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()

from video.src import subtitle as sub  # noqa: E402


def event(start, text, duration=750):
    return {
        "tStartMs": start,
        "dDurationMs": duration,
        "segs": [{"utf8": text}],
    }


def track(language, source="user"):
    return {
        "name": language,
        "ext": "json3",
        "url": f"https://example.invalid/{source}/{language}",
    }


@pytest.fixture
def captions(tmp_path, monkeypatch):
    monkeypatch.setattr(sub.EnvironmentSettings, "MEDIA_DIR", str(tmp_path))
    monkeypatch.setattr(sub, "rand_sleep", Mock())
    monkeypatch.setattr(sub, "ElasticWrap", Mock())
    sub.ElasticWrap.return_value.post.return_value = ({}, 200)
    monkeypatch.setattr(sub, "YtWrap", Mock())
    return sub.YoutubeSubtitle(
        SimpleNamespace(
            youtube_id="abcdefghijk",
            json_data={
                "title": "Demo",
                "media_url": "UCdemo/abcdefghijk.mp4",
                "channel": {"channel_id": "UCdemo", "channel_name": "Example"},
            },
            config={
                "downloads": {
                    "subtitle": "all",
                    "subtitle_source": "auto",
                    "subtitle_index": True,
                }
            },
            youtube_meta={
                "subtitles": {
                    "en": [track("en")],
                    "live_chat": [track("chat")],
                    "es": [],
                    "it": [{"ext": "srt"}],
                },
                "automatic_captions": {
                    "fr": [track("fr", "auto")],
                    "en": [track("en", "auto")],
                },
            },
        )
    )


@pytest.mark.parametrize(
    "choice,source,expected",
    [
        ("", "auto", False),
        ("all", "user", [("en", "user")]),
        ("all", "auto", [("en", "user"), ("fr", "auto")]),
        ("all, -en", "auto", [("fr", "auto")]),
        ("f.*", "auto", [("fr", "auto")]),
    ],
)
def test_caption_selection(captions, choice, source, expected):
    captions.video.config["downloads"].update(
        subtitle=choice, subtitle_source=source
    )
    result = captions.get_subtitles()
    if expected is False:
        assert result is False
        return
    assert [(t["lang"], t["source"]) for t in result] == expected
    for t in result:
        assert t["media_url"] == "UCdemo/abcdefghijk." + t["lang"] + ".vtt"


def test_invalid_language_pattern_never_fetches(captions):
    captions.video.config["downloads"]["subtitle"] = "["
    with pytest.raises(ValueError, match="regex"):
        captions.get_subtitles()
    sub.YtWrap.assert_not_called()


def test_caption_refresh_indexes_only_successful_language(captions, tmp_path):
    events = [event(i * 1000, f"line {i}") for i in range(7)]
    sub.YtWrap.return_value.fetch_text.side_effect = [
        (json.dumps({"events": events}), None),
        (None, "offline"),
    ]
    saved = captions.download_subtitles(captions.get_subtitles())
    assert [item["lang"] for item in saved] == ["en"]
    path = tmp_path / saved[0]["media_url"]
    assert path.read_text().startswith("WEBVTT\nKind: captions\nLanguage: en")
    assert "00:00:06.000 --> 00:00:06.750\nline 6" in path.read_text()
    assert not path.with_name("abcdefghijk.fr.vtt").exists()
    remove, write = sub.ElasticWrap.return_value.post.call_args_list
    assert remove.kwargs["data"]["query"]["bool"]["must"] == [
        {"term": {"youtube_id": {"value": "abcdefghijk"}}},
        {"term": {"subtitle_lang": {"value": "en"}}},
    ]
    assert write.kwargs["ndjson"]
    first, body, second, tail = map(
        json.loads, write.kwargs["data"].strip().splitlines()
    )
    assert first["index"] == {
        "_index": "ta_subtitle",
        "_id": "abcdefghijk-en-1",
    }
    assert second["index"]["_id"] == "abcdefghijk-en-2"
    assert body["subtitle_channel_id"] == "UCdemo"
    assert (
        body["subtitle_line"].split()
        == "line 0 line 1 line 2 line 3 line 4".split()
    )
    assert tail["subtitle_start"] == "00:00:05.000"
    assert tail["subtitle_end"] == "00:00:06.750"
    assert tail["subtitle_line"].strip() == "line 5 line 6"
    captions.video.json_data["subtitles"] = saved
    sibling = path.with_name("neighbor.en.vtt")
    sibling.write_text("keep")
    captions.delete()
    captions.delete(saved)
    assert not path.exists()
    assert sibling.read_text() == "keep"


def test_auto_overlap_and_unindexed_file(captions, tmp_path):
    captions.video.config["downloads"]["subtitle_index"] = False
    start = 3600123
    events = [
        {},
        event(0, " "),
        event(start, "first"),
        event(start + 250, "second"),
        event(start + 1200, "third"),
    ]
    sub.YtWrap.return_value.fetch_text.return_value = (
        json.dumps({"events": events}),
        None,
    )
    saved = captions.download_subtitles(captions.get_subtitles()[1:])
    text = (tmp_path / saved[0]["media_url"]).read_text()
    assert "01:00:00.123 --> 01:00:00.873\nfirst\nsecond" in text
    assert text.count("-->") == 2
    sub.ElasticWrap.assert_not_called()


@pytest.mark.parametrize("events", [[], [{}], [event(0, " ")], [{"segs": []}]])
def test_empty_refresh_preserves_existing_captions(captions, tmp_path, events):
    selection = captions.get_subtitles()[:1]
    file = tmp_path / selection[0]["media_url"]
    file.parent.mkdir()
    file.write_text("existing")
    sub.YtWrap.return_value.fetch_text.return_value = (
        json.dumps({"events": events}),
        None,
    )
    assert captions.download_subtitles(selection) == []
    assert file.read_text() == "existing"
    sub.ElasticWrap.assert_not_called()
