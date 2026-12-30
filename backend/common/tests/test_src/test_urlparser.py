"""tests for url parser"""

import os
from unittest.mock import patch

import django
import pytest

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()

from common.src.urlparser import Parser  # noqa: E402

# video id parsing
VIDEO_URL_IN = [
    "7DKv5H5Frt0",
    "https://www.youtube.com/watch?v=7DKv5H5Frt0",
    "https://www.youtube.com/watch?v=7DKv5H5Frt0&t=113&feature=shared",
    "https://www.youtube.com/watch?v=7DKv5H5Frt0&list=PL96C35uN7xGJu6skU4TBYrIWxggkZBrF5&index=1&pp=iAQB",  # noqa: E501
    "https://youtu.be/7DKv5H5Frt0",
    "https://www.youtube.com/live/7DKv5H5Frt0",
]
VIDEO_OUT = [{"type": "video", "url": "7DKv5H5Frt0", "vid_type": "unknown"}]
VIDEO_TEST_CASES = [(i, VIDEO_OUT) for i in VIDEO_URL_IN]

# shorts id parsing
SHORTS_URL_IN = [
    "https://www.youtube.com/shorts/YG3-Pw3rixU",
    "https://youtube.com/shorts/YG3-Pw3rixU?feature=shared",
]
SHORTS_OUT = [{"type": "video", "url": "YG3-Pw3rixU", "vid_type": "shorts"}]
SHORTS_TEST_CASES = [(i, SHORTS_OUT) for i in SHORTS_URL_IN]

# channel id parsing
CHANNEL_URL_IN = [
    "UCBa659QWEk1AI4Tg--mrJ2A",
    "@TomScottGo",
    "https://www.youtube.com/channel/UCBa659QWEk1AI4Tg--mrJ2A",
    "https://www.youtube.com/@TomScottGo",
]
CHANNEL_OUT = [
    {
        "type": "channel",
        "url": "UCBa659QWEk1AI4Tg--mrJ2A",
        "vid_type": "unknown",
    }
]
CHANNEL_TEST_CASES = [(i, CHANNEL_OUT) for i in CHANNEL_URL_IN]

# channel vid type parsing
CHANNEL_VID_TYPES = [
    (
        "https://www.youtube.com/@IBRACORP/videos",
        [
            {
                "type": "channel",
                "url": "UC7aW7chIafJG6ECYAd3N5uQ",
                "vid_type": "videos",
            }
        ],
    ),
    (
        "https://www.youtube.com/@IBRACORP/shorts",
        [
            {
                "type": "channel",
                "url": "UC7aW7chIafJG6ECYAd3N5uQ",
                "vid_type": "shorts",
            }
        ],
    ),
    (
        "https://www.youtube.com/@IBRACORP/streams",
        [
            {
                "type": "channel",
                "url": "UC7aW7chIafJG6ECYAd3N5uQ",
                "vid_type": "streams",
            }
        ],
    ),
]

# playlist id parsing
PLAYLIST_URL_IN = [
    "PL96C35uN7xGJu6skU4TBYrIWxggkZBrF5",
    "https://www.youtube.com/playlist?list=PL96C35uN7xGJu6skU4TBYrIWxggkZBrF5",
    "https://www.youtube.com/playlist?list=PLE6-bhDW8GWg",
]
PLAYLIST_OUT = [
    {
        "type": "playlist",
        "url": "PL96C35uN7xGJu6skU4TBYrIWxggkZBrF5",
        "vid_type": "unknown",
    },
    {
        "type": "playlist",
        "url": "PL96C35uN7xGJu6skU4TBYrIWxggkZBrF5",
        "vid_type": "unknown",
    },
    {
        "type": "playlist",
        "url": "PLE6-bhDW8GWg",
        "vid_type": "unknown",
    },
]
PLAYLIST_TEST_CASES = [
    (i, [PLAYLIST_OUT[idx]]) for idx, i in enumerate(PLAYLIST_URL_IN)
]

# personal playlists
EXPECTED_WL = [{"type": "playlist", "url": "WL", "vid_type": "unknown"}]
EXPECTED_LL = [{"type": "playlist", "url": "LL", "vid_type": "unknown"}]
PERSONAL_PLAYLISTS_TEST_CASES = [
    ("WL", EXPECTED_WL),
    ("https://www.youtube.com/playlist?list=WL", EXPECTED_WL),
    ("LL", EXPECTED_LL),
    ("https://www.youtube.com/playlist?list=LL", EXPECTED_LL),
]

# collect tests expected to pass
PASSTING_TESTS = []
PASSTING_TESTS.extend(VIDEO_TEST_CASES)
PASSTING_TESTS.extend(SHORTS_TEST_CASES)
PASSTING_TESTS.extend(CHANNEL_TEST_CASES)
PASSTING_TESTS.extend(CHANNEL_VID_TYPES)
PASSTING_TESTS.extend(PLAYLIST_TEST_CASES)
PASSTING_TESTS.extend(PERSONAL_PLAYLISTS_TEST_CASES)


@pytest.mark.parametrize("url_str, expected_result", PASSTING_TESTS)
def test_passing_parse(url_str, expected_result):
    """test parser"""
    parser = Parser(url_str, use_cache=False)
    if os.environ.get("CV_LIVE_CHANNEL_LOOKUPS") == "1":
        assert parser.parse() == expected_result
        return

    # Simulate only the provider boundary. Require the exact handle and tab.
    def lookup(url):
        site = "https://www.youtube.com"
        channels = {
            f"{site}/@TomScottGo": "UCBa659QWEk1AI4Tg--mrJ2A",
            **{
                f"{site}/@IBRACORP/{tab}": "UC7aW7chIafJG6ECYAd3N5uQ"
                for tab in ("videos", "shorts", "streams")
            },
        }
        return {"channel_id": channels[url]}, None

    with patch(
        "common.src.urlparser.YtWrap.extract", side_effect=lookup
    ) as extract:
        assert parser.parse() == expected_result
    if "@" in url_str:
        url = (
            "https://www.youtube.com/" + url_str
            if url_str.startswith("@")
            else url_str
        )
        extract.assert_called_once_with(url)
    else:
        extract.assert_not_called()


INVALID_IDS_ERRORS = [
    "aaaaa",
    "https://www.youtube.com/playlist?list=AAAA",
    "https://www.youtube.com/channel/UC9-y-6csu5WGm29I7Jiwpn",
    "https://www.youtube.com/watch?v=CK3_zarXkw",
]


@pytest.mark.parametrize("invalid_value", INVALID_IDS_ERRORS)
def test_invalid_ids(invalid_value):
    """test for invalid IDs"""
    with pytest.raises(ValueError, match="not a valid id_str"):
        parser = Parser(invalid_value, use_cache=False)
        parser.parse()


INVALID_DOMAINS = [
    "https://vimeo.com/32001208",
    "https://peertube.tv/w/8RiJE2j2nw569FVgPNjDt7",
]


@pytest.mark.parametrize("invalid_value", INVALID_DOMAINS)
def test_invalid_domains(invalid_value):
    """raise error on none YT domains"""
    parser = Parser(invalid_value, use_cache=False)
    with pytest.raises(ValueError, match="invalid domain"):
        parser.parse()


@patch("common.src.urlparser.RedisArchivist")
@patch("common.src.urlparser.YtWrap.extract")
def test_handle_cache_across_tabs(extract, redis):
    """A second tab reuses the ID without losing its video type."""
    cache = {}
    client = redis.return_value
    client.get_message_dict.side_effect = cache.get
    client.set_message.side_effect = lambda key, message, expire: cache.update(
        {key: message}
    )
    channel_id = CHANNEL_OUT[0]["url"]
    extract.return_value = {"channel_id": channel_id}, None
    base = "https://www.youtube.com/"
    parsed = Parser(f"{base}@Creator/videos {base}@creator/shorts").parse()
    assert [item["url"] for item in parsed] == [channel_id, channel_id]
    assert [item["vid_type"] for item in parsed] == ["videos", "shorts"]
    extract.assert_called_once_with(base + "@Creator/videos")
    assert client.set_message.call_args.kwargs["expire"] > 0


@patch("common.src.urlparser.RedisArchivist")
@patch("common.src.urlparser.YtWrap.extract")
def test_old_channel_redirect(extract, redis):
    """Legacy names resolve through redirects outside the handle cache."""
    channel_id = CHANNEL_OUT[0]["url"]
    extract.return_value = {
        "url": "https://www.youtube.com/channel/" + channel_id
    }, None
    assert (
        Parser("https://www.youtube.com/user/example").parse() == CHANNEL_OUT
    )
    redis.assert_not_called()


@pytest.mark.parametrize("metadata", [None, {"title": "Missing ID"}])
@patch("common.src.urlparser.RedisArchivist")
@patch("common.src.urlparser.YtWrap.extract")
def test_failed_lookup_is_not_cached(extract, redis, metadata):
    """Never cache failed requests or partial responses."""
    redis.return_value.get_message_dict.return_value = None
    extract.return_value = metadata, "lookup failed"
    with pytest.raises(ValueError):
        Parser("@Unavailable").parse()
    redis.return_value.set_message.assert_not_called()


def test_wrong_id_type():
    """A valid channel ID cannot serve as a video ID."""
    with pytest.raises(ValueError, match="not of expected type video"):
        Parser("https://youtu.be/" + CHANNEL_OUT[0]["url"]).parse()
