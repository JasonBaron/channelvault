"""Exercise channel fallback, indexing and playback without external I/O."""

# flake8: noqa: E402
import json
import os
from pathlib import Path
from unittest.mock import patch

import django
import pytest

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()

from appsettings.src.index_setup import ElasticIndex, MappingAction
from appsettings.src.reindex import Reindex
from channel.serializers import ChannelSerializer
from channel.src.index import YoutubeChannel
from channel.src.remote_query import channel_video_types
from deepdiff import DeepDiff
from download.src.subscriptions import ChannelSubscription
from video.serializers import VideoDetailSerializer, VideoSerializer
from video.src.chapters import normalize_chapters
from video.src.constants import VideoTypeEnum
from video.src.index import YoutubeVideo
from video.src.meta_embed import IndexFromEmbed


def chapter(start, end, title="Part"):
    return {"start_time": start, "end_time": end, "title": title}


def record():
    return {
        "youtube_id": "sample",
        "title": "Test",
        "media_size": 1,
        "media_url": "channel/sample.mp4",
        "category": [],
        "tags": [],
        "player": {"duration": 20, "duration_str": "0:20", "watched": False},
        "active": True,
        "stats": dict(
            like_count=0, average_rating=0, view_count=0, dislike_count=0
        ),
        "streams": [],
        "date_downloaded": 1,
        "published": "2024-01-01",
        "vid_last_refresh": "1",
        "vid_thumb_url": "poster.jpg",
        "vid_type": "videos",
    }


def test_old_video_and_detail_only():
    data = record()
    assert VideoDetailSerializer(data).data["chapters"] == []
    data["chapters"] = [chapter(1.25, 1.85)]
    assert "chapters" not in VideoSerializer(data).data
    assert VideoDetailSerializer(data).data["chapters"] == [
        {"startTime": 1.25, "endTime": 1.85, "text": "Part"}
    ]


def test_invalid_chapters_and_overlap():
    rows = [
        chapter(10, 40, None),
        chapter(-1, 11),
        chapter(10, 11),
        chapter("NaN", 15),
        chapter(11, "inf"),
        chapter(15, 13),
        chapter(20, 30),
        chapter(True, False),
        {},
        None,
    ]
    assert normalize_chapters(rows, 20) == [
        chapter(0, 10),
        chapter(10, 20, ""),
    ]
    assert rows[1]["end_time"] == 11
    assert normalize_chapters("invalid") == []


def test_ingest_and_restore():
    video = object.__new__(YoutubeVideo)
    video.json_data = record()
    video.youtube_meta = {"chapters": [chapter(0.5, 30)]}
    with patch("video.src.index.get_duration_sec", return_value=20):
        video.add_player("test.mp4")
    assert video.json_data["chapters"] == [chapter(0.5, 20)]
    restore = object.__new__(IndexFromEmbed)
    restore.use_user_conf = False
    restore.file_path = "test.mp4"
    with patch("video.src.meta_embed.YoutubeVideo") as model:
        model.return_value.json_data = {}
        raw = {**video.json_data, "channel": {}}
        saved = restore.index_video({"video": raw}, {})
        assert saved.json_data["chapters"] == [chapter(0.5, 20)]
        saved.upload_to_es.assert_called_once()


@pytest.mark.parametrize("replacement", [True, False])
def test_refresh_preserves_cues_only_for_same_file(replacement):
    worker = object.__new__(Reindex)
    worker.processed = {"videos": 0}
    old = [chapter(0.5, 10)]
    with patch("appsettings.src.reindex.YoutubeVideo") as model:
        video = model.return_value
        video.json_data = {**record(), "chapters": old}
        video.build_json.side_effect = lambda **kw: video.json_data.update(
            chapters=[]
        )
        worker.reindex_single_video("sample", from_download=replacement)
        assert video.json_data["chapters"] == ([] if replacement else old)


def test_mapping_is_additive():
    path = Path(__file__).parents[2] / "appsettings/index_mapping.json"
    entries = json.loads(path.read_text())["index_config"]
    new = next(
        e["expected_map"] for e in entries if e["index_name"] == "video"
    )
    old = new.copy()
    props = old.pop("chapters")["properties"]
    assert props["start_time"]["type"] == props["end_time"]["type"] == "double"
    index = object.__new__(ElasticIndex)
    diff = DeepDiff(old, new, view="tree")
    assert index._classify_mapping_diff(diff) == MappingAction.PUT_MAPPING


def test_missing_channel_metadata_and_empty_tabs():
    channel = object.__new__(YoutubeChannel)
    channel.youtube_id = "sample"
    channel._video_fallback({"uploader": "Channel"})
    data = channel.json_data
    assert data.pop("channel_tabs") == VideoTypeEnum.values_known()
    assert ChannelSerializer(data).data["channel_tabs"] == []
    assert channel_video_types(data) == VideoTypeEnum.known()

    sub = object.__new__(ChannelSubscription)
    sub.config = {"subscriptions": {"shorts_channel_size": 0}}
    urls = sub._process_channel_urls([data])
    assert {x["vid_type"] for x in urls} == {
        VideoTypeEnum.STREAMS,
        VideoTypeEnum.VIDEOS,
    }
    for tabs in ([], None, ["other"]):
        data["channel_tabs"] = tabs
        assert channel_video_types(data) == []
        assert sub._process_channel_urls([data]) == []
