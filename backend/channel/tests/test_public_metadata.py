"""No network, credentials or real library data required."""

# flake8: noqa: E402
import json
import os
from unittest.mock import MagicMock, patch

import django
import pytest

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()

from channel.serializers import ChannelSerializer
from channel.src import public_metadata as meta
from channel.views import ChannelApiListView
from common.src.search_processor import SearchProcess
from rest_framework.test import APIRequestFactory, force_authenticate
from stats.src.processing_groups import DEFAULTS, channel_suggestion

CID = "UC" + "a" * 22
OTHER = "UC" + "b" * 22


@pytest.mark.parametrize(
    "label,expected",
    [
        ("559 thousand subscribers, 5.2K videos", 559000),
        ("21.5 million subscribers, 1.8K videos", 21500000),
        ("12.3K subscribers", 12300),
        ("1 subscriber", 1),
        ("0 subscribers", 0),
        ("1,234 subscribers", 1234),
        ("559K5.2K", None),
        ("5.2K videos", None),
        ("hidden", None),
        ("1,23K subscribers", None),
        ("1.5 subscribers", None),
        (None, None),
    ],
)
def test_labeled_count(label, expected):
    assert meta.count_label(label) == expected


def header(parts, store_id=CID):
    redirect = "https://www.youtube.com/redirect?event=channel&q=https%3A%2F%2Fpatreon.com%2Fsample%3Fref%3Dchannel"
    commands = [
        {"onTap": {"innertubeCommand": {"urlEndpoint": {"url": url}}}}
        for url in (
            redirect,
            "javascript:alert(1)",
            "https://user@store.example/",
        )
    ]
    view = {
        "metadata": {
            "contentMetadataViewModel": {
                "metadataRows": [{"metadataParts": parts}]
            }
        },
        "attribution": {
            "attributionViewModel": {"text": {"commandRuns": commands}}
        },
    }
    endpoint = {
        "browseEndpoint": {"browseId": store_id},
        "commandMetadata": {"webCommandMetadata": {"url": "/@creator/store"}},
    }
    doc = {
        "metadata": {"channelMetadataRenderer": {"externalId": CID}},
        "header": {
            "pageHeaderRenderer": {"content": {"pageHeaderViewModel": view}}
        },
        "contents": {
            "twoColumnBrowseResultsRenderer": {
                "tabs": [{"tabRenderer": {"endpoint": endpoint}}]
            }
        },
    }
    return "var ytInitialData = " + json.dumps(doc) + ";"


def test_matching_header_and_store_only():
    text = header(
        [
            {
                "text": {"content": "559K5.2K"},
                "accessibilityLabel": "559 thousand subscribers, 5.2K videos",
            }
        ]
    )
    assert meta.parse_header(text, CID) == {
        "count": 559000,
        "links": [
            "https://www.youtube.com/@creator/store",
            "https://patreon.com/sample?ref=channel",
        ],
    }
    assert meta.parse_header(text, OTHER) == {}
    assert meta.parse_header("no header", CID) == {}
    conflict = header(
        [
            {"accessibilityLabel": "3 subscribers"},
            {"text": {"content": "8 subscribers"}},
        ],
        OTHER,
    )
    result = meta.parse_header(conflict, CID)
    assert result["count"] is None
    assert result["links"] == ["https://patreon.com/sample?ref=channel"]


@pytest.mark.parametrize("total", [0, 559000])
def test_api_keeps_original_observation(tmp_path, monkeypatch, total):
    monkeypatch.setattr(meta.EnvironmentSettings, "CACHE_DIR", str(tmp_path))
    seen = meta.observe(CID, None, 0, {"count": total}, 1000)
    meta.save(seen)
    doc = dict(
        channel_id=CID,
        channel_last_refresh=1000,
        channel_subs=total,
        channel_active=True,
        channel_subscribed=True,
        channel_name="Test",
    )
    later = meta.observe(CID, doc, None, {}, 2000)
    meta.save(later)
    doc["channel_last_refresh"] = 2000
    result = SearchProcess(
        {"_source": doc.copy(), "_index": "ta_channel"}
    ).process()
    value = ChannelSerializer(result).data
    assert value["channel_subs"] == total
    assert value["channel_observation"]["retained"] is True
    assert value["channel_observation"]["observed_at"] == 1000
    assert value["channel_observation"]["source"] == "header"
    assert meta.previous(CID, dict(doc, channel_subs=100)) == {}
    assert meta.previous(CID, dict(doc, channel_last_refresh=1000)) == {}
    fresh = meta.observe(CID, doc, 879, {"count": 112}, 3000)
    assert (
        fresh["count"] == 879
        and fresh["observed_at"] == 3000
        and not fresh["retained"]
    )


def test_no_fabricated_timestamp_or_legacy_zero(tmp_path, monkeypatch):
    monkeypatch.setattr(meta.EnvironmentSettings, "CACHE_DIR", str(tmp_path))
    assert meta.observe(CID, {"channel_subs": 0}, 0, {}, 2000)["count"] is None
    remembered = meta.observe(CID, {"channel_subs": 111}, None, {}, 2000)
    assert remembered["count"] == 111 and remembered["observed_at"] is None
    with patch.object(meta, "YtWrap") as wrapper:
        wrapper.return_value.fetch_text.return_value = (
            "var ytInitialData = invalid",
            None,
        )
        assert meta.fetch_header(CID) == {}
        assert meta.fetch_header("../bad") == {}
        wrapper.return_value.fetch_text.assert_called_once()


def test_bad_cache_cannot_confirm_zero_or_break_links(tmp_path, monkeypatch):
    monkeypatch.setattr(meta.EnvironmentSettings, "CACHE_DIR", str(tmp_path))
    seen = meta.observe(CID, None, 0, {"count": 0}, 1000)
    for error in (dict(links=[None]), dict(observed_at=1001)):
        meta.save(dict(seen, **error))
        doc = dict(channel_id=CID, channel_last_refresh=1000, channel_subs=0)
        meta.annotate(doc)
        assert doc["channel_subs"] is None
        assert "channel_observation" not in doc


def test_profile_advice_reuses_mapping_and_rejects_mixed_matches():
    doc = dict(
        channel_id=CID, channel_name="Example", channel_tags=["gameplay"]
    )
    profiles = {"news": {"name": "Custom"}}

    def suggest():
        return channel_suggestion(doc, dict(DEFAULTS, Gaming="news"), profiles)

    with patch("stats.src.processing_groups.ElasticWrap") as es, patch(
        "stats.src.processing_groups.catalog",
        return_value={("youtube", CID): "Gaming"},
    ):
        hits = [
            {"_source": {"channel": {"channel_id": OTHER}, "tags": ["sleep"]}}
        ]
        es.return_value.get.return_value = {"hits": {"hits": hits}}, 200
        assert suggest()["profile_name"] == "Custom"
        assert suggest()["matches"] == [
            {"group": "Gaming", "reason": "Channel tag · gameplay"}
        ]
        hits.append(
            {
                "_source": {
                    "channel": {"channel_id": CID},
                    "category": ["Music"],
                }
            }
        )
        assert suggest()["profile"] is None
        assert len(suggest()["matches"]) == 2
        doc["channel_tags"] = []
        assert suggest()["profile"] is None
        hits.clear()
        assert (
            suggest()["matches"][0]["reason"]
            == "Historical YouNiverse category · Gaming"
        )
        es.return_value.get.return_value = {"timed_out": True}, 200
        with pytest.raises(ValueError):
            suggest()


def test_review_subscription_returns_job_without_starting_a_scan():
    request = APIRequestFactory().post(
        "/",
        {
            "data": [{"channel_id": CID, "channel_subscribed": True}],
            "review": True,
        },
        format="json",
    )
    force_authenticate(request, user=MagicMock(is_staff=True))
    with patch("channel.views.subscribe_to.delay") as delay:
        delay.return_value.id = "trial"
        assert ChannelApiListView.as_view()(request).data["task_id"] == "trial"
        delay.assert_called_once_with(CID, expected_type="channel")


def test_observation_warnings_do_not_include_request_data():
    with patch.object(meta, "LOG") as log, patch.object(
        meta, "YtWrap", side_effect=OSError
    ):
        assert meta.fetch_header(CID) == {}
        log.warning.assert_called_once_with(
            "Could not read public channel header"
        )
        meta.save({"id": "invalid"})
        log.warning.assert_called_with("Could not save channel observation")
