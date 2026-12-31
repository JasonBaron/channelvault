"""tests for helper functions"""

from unittest.mock import ANY, patch

import pytest
import requests
from common.src.helper import (
    calc_is_watched,
    check_stylesheet,
    date_parser,
    get_channel_overwrites,
    get_channels,
    get_duration_sec,
    get_duration_str,
    get_mapping,
    get_playlists,
    ignore_filelist,
    is_missing,
    is_shorts,
    randomizor,
    ta_host_parser,
    time_parser,
)


def test_randomizor_with_positive_length():
    """test randomizer"""
    length = 10
    result = randomizor(length)
    assert len(result) == length
    assert result.isalnum()


def test_date_parser_with_int():
    """unix timestamp"""
    timestamp = 1621539600
    expected_date = "2021-05-20T19:40:00+00:00"
    assert date_parser(timestamp) == expected_date


def test_date_parser_with_digit():
    """unix timestamp"""
    timestamp = "1621539600"
    expected_date = "2021-05-20T19:40:00+00:00"
    assert date_parser(timestamp) == expected_date


def test_date_parser_with_float():
    """iso timestamp"""
    date_float = 1766210400.0
    expected_date = "2025-12-20T06:00:00+00:00"
    assert date_parser(date_float) == expected_date


def test_date_parser_with_str():
    """iso timestamp"""
    date_str = "2021-05-21"
    expected_date = "2021-05-21T00:00:00+00:00"
    assert date_parser(date_str) == expected_date


def test_date_parser_with_invalid_input():
    """invalid type"""
    invalid_input = [1621539600]
    with pytest.raises(TypeError):
        date_parser(invalid_input)


def test_date_parser_with_invalid_string_format():
    """invalid date string"""
    invalid_date_str = "21/05/2021"
    with pytest.raises(ValueError):
        date_parser(invalid_date_str)


def test_time_parser_with_numeric_string():
    """as number"""
    timestamp = "100"
    expected_seconds = 100
    assert time_parser(timestamp) == expected_seconds


def test_time_parser_with_hh_mm_ss_format():
    """to seconds"""
    timestamp = "01:00:00"
    expected_seconds = 3600.0
    assert time_parser(timestamp) == expected_seconds


def test_time_parser_with_empty_string():
    """handle empty"""
    timestamp = ""
    assert time_parser(timestamp) is False


def test_time_parser_with_invalid_format():
    """not enough to unpack"""
    timestamp = "01:00"
    with pytest.raises(ValueError):
        time_parser(timestamp)


def test_time_parser_with_non_numeric_input():
    """non numeric"""
    timestamp = "1a:00:00"
    with pytest.raises(ValueError):
        time_parser(timestamp)


def test_get_mapping():
    """test mappint"""
    index_config = get_mapping()
    assert isinstance(index_config, list)
    assert all(isinstance(i, dict) for i in index_config)


@pytest.mark.parametrize(
    "status, expected",
    [(200, True), (303, False), (404, False), (429, False)],
)
def test_is_shorts(status, expected):
    """Exercise the response contract without contacting YouTube."""
    with patch("common.src.helper.requests.head") as head:
        head.return_value.status_code = status
        assert is_shorts("example1234") is expected
    head.assert_called_once_with(
        "https://www.youtube.com/shorts/example1234",
        cookies={"SOCS": "CAI"},
        headers=ANY,
        timeout=10,
    )


def test_is_shorts_timeout():
    """Keep the regular video fallback when the provider is unreachable."""
    with patch(
        "common.src.helper.requests.head", side_effect=requests.Timeout
    ):
        assert is_shorts("example1234") is False


def test_get_duration_str():
    """only seconds"""
    assert get_duration_str(None) == "NA"
    assert get_duration_str(5) == "5s"
    assert get_duration_str(10) == "10s"
    assert get_duration_str(500) == "8m 20s"
    assert get_duration_str(1000) == "16m 40s"
    assert get_duration_str(5000) == "1h 23m 20s"
    assert get_duration_str(500000) == "5d 18h 53m 20s"
    assert get_duration_str(5000000) == "57d 20h 53m 20s"
    assert get_duration_str(50000000) == "1y 213d 16h 53m 20s"


@pytest.mark.parametrize(
    "duration, threshold", [(30, 15), (60, 54), (900, 810), (3600, 3420)]
)
def test_watched_threshold(duration, threshold):
    """Count a view at the boundary, never one second early."""
    assert not calc_is_watched(duration, threshold - 1)
    assert calc_is_watched(duration, threshold)


@pytest.mark.parametrize("duration", [0, -1])
def test_unknown_duration_stays_unwatched(duration):
    """Playback progress alone cannot confirm completion."""
    assert not calc_is_watched(duration, 20)


@pytest.mark.parametrize("output, expected", [(b"N/A\n", 0), (b"90.9\n", 90)])
def test_duration_probe(output, expected):
    """Keep a path with spaces intact and handle unknown duration."""
    with patch("common.src.helper.subprocess.run") as probe:
        probe.return_value.stdout = output
        assert get_duration_sec("clip one.mp4") == expected
        assert probe.call_args.args[0][-1] == "clip one.mp4"
        assert probe.call_args.kwargs["check"]


def test_host_origins():
    """An explicit HTTPS origin retains its port without adding HTTP."""
    hosts, origins = ta_host_parser(
        "https://archive.example:8443  http://localhost:8000"
    )
    assert hosts[-2:] == ["archive.example", "localhost"]
    assert origins == [
        "http://localhost",
        "http://tubearchivist",
        "https://archive.example:8443",
        "http://localhost:8000",
    ]


def test_legacy_host_origin():
    """A bare local address remains compatible with existing installations."""
    hosts, origins = ta_host_parser("nas.local")
    assert hosts[-1] == "nas.local"
    assert all("nas.local" not in origin for origin in origins)


def test_host_trust_requires_an_explicit_scheme():
    hosts, origins = ta_host_parser(
        "archive.example:8443 https://[::1]:8443 http://nas.local:8000"
    )
    assert hosts[-3:] == ["archive.example", "[::1]", "nas.local"]
    assert origins[2:] == ["https://[::1]:8443", "http://nas.local:8000"]


@pytest.mark.parametrize(
    "host", ["ftp://nas", "https://", "nas:bad", "http://user@nas", "[::"]
)
def test_invalid_host_does_not_echo_settings(host):
    with pytest.raises(ValueError, match="Invalid CV_HOST") as error:
        ta_host_parser(host)
    assert host not in str(error.value)


def test_media_listing_skips_system_files():
    """Preserve visible media order and skip hidden staging files."""
    entries = ["b.mp4", ".stage", "@eaDir", "Temporary Items", "a.mp4"]
    assert ignore_filelist(entries) == ["b.mp4", "a.mp4"]


def test_stylesheet_fallback():
    """Accept bundled themes and reject paths outside the set."""
    assert check_stylesheet("midnight.css") == "midnight.css"
    for theme in ("fjord.css", "ember.css", "linen.css"):
        assert check_stylesheet(theme) == theme
    assert check_stylesheet("../theme.css") == "dark.css"


@patch("common.src.helper.IndexPaginate")
def test_missing_skips_queued_and_saved_in_order(index):
    """Keep discovery order across both stores."""
    index.return_value.get_results.return_value = [
        {"youtube_id": "saved"},
        {"youtube_id": "queued"},
    ]
    ids = ["queued", "b", "saved", "a"]
    assert is_missing(ids) == ["b", "a"]
    index.assert_called_once_with(
        "ta_video,ta_download",
        data={
            "query": {"terms": {"youtube_id": ids}},
            "_source": ["youtube_id"],
        },
    )
    index.return_value.get_results.return_value = []
    assert is_missing("single") == ["single"]


@patch("common.src.helper.IndexPaginate")
def test_channel_overwrite_mapping(index):
    """Keep each override with its channel."""
    index.return_value.get_results.return_value = [
        {"channel_id": "a", "channel_overwrites": {"limit": 3}},
        {"channel_id": "b", "channel_overwrites": {}},
    ]
    assert get_channel_overwrites() == {"a": {"limit": 3}, "b": {}}


@patch("common.src.helper.IndexPaginate")
def test_discovery_filters(index):
    """Discovery only includes active playlists, even outside subscriptions."""
    get_playlists(False)
    active = {"term": {"playlist_active": {"value": True}}}
    name, filters = index.call_args.args
    assert name == "ta_playlist"
    assert filters["query"]["bool"]["must"] == [active]
    assert "_source" not in filters
    get_playlists(True, ["playlist_id"])
    filters = index.call_args.args[1]
    assert filters["_source"] == ["playlist_id"]
    assert filters["query"]["bool"]["must"] == [
        active,
        {"term": {"playlist_subscribed": {"value": True}}},
    ]


@patch("common.src.helper.IndexPaginate")
def test_channel_filters(index):
    """Only the subscription scan should filter out other channels."""
    get_channels(False)
    assert index.call_args.args[1]["query"] == {"match_all": {}}
    get_channels(True, ["channel_id"])
    name, filters = index.call_args.args
    assert name == "ta_channel"
    assert filters["_source"] == ["channel_id"]
    assert filters["query"] == {
        "term": {"channel_subscribed": {"value": True}}
    }
