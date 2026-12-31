"""Channel subscription and metadata lifecycle with local service doubles."""

# flake8: noqa: E402
import os
from unittest.mock import Mock, call, patch

import django
import pytest

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()

from channel import views
from channel.src import index
from common.src import index_generic
from rest_framework.test import APIRequestFactory, force_authenticate

CID = "UC" + "a" * 22
OTHER = "UC" + "b" * 22


@pytest.fixture
def services(monkeypatch):
    fake = Mock()
    fake.config.return_value.config = {"downloads": {"extractor_lang": ""}}
    fake.store.return_value.get.return_value = ({}, 404)
    fake.store.return_value.put.return_value = ({}, 201)
    fake.sync.return_value.post.return_value = ({}, 200)
    for module, dependencies in [
        (
            index_generic,
            {
                "AppConfig": fake.config,
                "ElasticWrap": fake.store,
                "YtWrap": fake.provider,
            },
        ),
        (
            index,
            {
                "ThumbManager": fake.art,
                "get_last_channel_videos": fake.tabs,
                "ElasticWrap": fake.sync,
            },
        ),
        (
            index.public_metadata,
            {
                "fetch_header": fake.header,
                "save": fake.save,
            },
        ),
    ]:
        for name, dependency in dependencies.items():
            monkeypatch.setattr(module, name, dependency)
    return fake


@pytest.mark.parametrize("uncropped", [True, False])
def test_first_subscription_syncs_public_metadata_and_available_tabs(
    services, uncropped
):
    def tab(channel_id, config, limit, query_filter, on_tab, detect_removal):
        assert detect_removal is False
        assert channel_id == CID
        assert limit == 1
        on_tab({"channel_follower_count": 123})
        return [] if query_filter.value == "streams" else ["video"]

    services.tabs.side_effect = tab
    services.header.return_value = {}
    thumbnails = [
        {"width": 120, "height": 120, "url": "avatar"},
        {"width": 800, "height": 100, "url": "banner"},
        {"width": 160, "height": 90, "url": "wide"},
        {"url": "unsized"},
    ]
    if uncropped:
        thumbnails.append({"id": "banner_uncropped", "url": "tv"})
    services.provider.return_value.extract.return_value = (
        {"uploader": "Channel", "thumbnails": thumbnails, "tags": ["Games"]},
        None,
    )
    channel = index.YoutubeChannel(CID)
    row = channel.change_subscribe(True)
    assert row["channel_tabs"] == ["videos", "shorts"]
    assert row["channel_subs"] == 123
    assert row["channel_name"] == "Channel"
    assert row["channel_tags"] == ["Games"]
    assert row["channel_active"] and row["channel_subscribed"]
    services.art.return_value.download.assert_called_once_with(
        ("avatar", "banner", "tv" if uncropped else "wide")
    )
    services.store.return_value.put.assert_called_once_with(row, refresh=True)
    services.save.assert_called_once()
    assert services.save.call_args.args[0]["count"] == 123
    assert channel.observation is None
    services.sync.assert_called_once_with("ta_video/_update_by_query")
    update = services.sync.return_value.post.call_args.args[0]
    assert update["query"] == {"term": {"channel.channel_id": {"value": CID}}}
    assert update["script"]["params"]["channel"] == row


def test_video_fallback_does_not_activate_a_missing_channel(services):
    services.provider.return_value.extract.side_effect = OSError("offline")
    channel = index.YoutubeChannel(CID)
    with pytest.raises(OSError):
        channel.build_json(upload=True)
    services.store.return_value.put.assert_not_called()
    channel.build_json(upload=True, fallback={"uploader": "Offline"})
    assert channel.json_data["channel_name"] == "Offline"
    assert not channel.json_data["channel_active"]
    assert not channel.json_data["channel_subscribed"]
    services.art.assert_not_called()
    services.save.assert_called_once()


def test_missing_metadata_cannot_create_a_subscription(services):
    services.provider.return_value.extract.return_value = (None, "missing")
    with pytest.raises(ValueError, match="Failed to get metadata"):
        index.YoutubeChannel(CID).change_subscribe(True)
    services.store.return_value.put.assert_not_called()
    services.sync.assert_not_called()


def test_clear_one_override_without_erasing_others(services):
    doc = {
        "channel_id": CID,
        "channel_subscribed": True,
        "channel_overwrites": {
            "index_playlists": True,
            "download_format": "best",
        },
    }
    services.store.return_value.get.return_value = ({"_source": doc}, 200)
    index.channel_overwrites(
        CID, {"download_format": None, "subscriptions_shorts_channel_size": 0}
    )
    channel = index.YoutubeChannel(CID)
    channel.build_json()
    assert channel.get_overwrites() == {
        "index_playlists": True,
        "subscriptions_shorts_channel_size": 0,
    }
    with pytest.raises(ValueError, match="invalid overwrite"):
        index.channel_overwrites(CID, {"unexpected": True})
    services.store.return_value.put.assert_called_once()
    services.sync.return_value.post.assert_called_once()
    services.provider.assert_not_called()


@pytest.fixture
def submit():
    factory = APIRequestFactory()

    def post(data, channel=None):
        request = factory.post("/", data, format="json")
        force_authenticate(request, user=Mock(is_staff=True))
        if channel:
            return views.ChannelApiView.as_view()(request, channel_id=channel)
        return views.ChannelApiListView.as_view()(request)

    return post


@pytest.mark.parametrize(
    "scan,review", [(True, False), (False, True), (False, False)]
)
def test_bulk_subscriptions_dispatch_once_and_preserve_unsubscribed_settings(
    services, submit, scan, review
):
    doc = {
        "channel_id": CID,
        "channel_subscribed": True,
        "channel_overwrites": {"index_playlists": True},
    }
    services.store.return_value.get.return_value = ({"_source": doc}, 200)
    data = [
        {"channel_id": CID, "channel_subscribed": False},
        {"channel_id": OTHER, "channel_subscribed": True},
        {"channel_id": "@another", "channel_subscribed": True},
    ]
    with patch.object(views.subscribe_to, "delay") as queue:
        queue.return_value.id = "job"
        response = submit({"data": data, "scan": scan, "review": review})
    assert response.status_code == 200
    assert response.data.get("task_id") == ("job" if scan or review else None)
    opts = {"scan": True} if scan else {}
    queue.assert_called_once_with(
        OTHER + " @another", expected_type="channel", **opts
    )
    assert doc["channel_subscribed"] is False
    assert doc["channel_overwrites"] == {"index_playlists": True}
    services.sync.return_value.post.assert_called_once()
    services.provider.assert_not_called()


@pytest.mark.parametrize(
    "payload", [{}, {"data": [], "scan": 1}, {"data": [], "review": "false"}]
)
def test_malformed_subscription_request_never_dispatches(submit, payload):
    with patch.object(views.subscribe_to, "delay") as queue:
        assert submit(payload).status_code == 400
    queue.assert_not_called()


def test_discovery_cannot_be_combined_with_subscription_edits(submit):
    with (
        patch.object(
            views.ChannelApiView, "get_document", autospec=True
        ) as read,
        patch.object(
            views, "request_discovery", return_value="discovery"
        ) as discover,
        patch.object(views, "channel_overwrites") as save,
    ):

        def found(view, channel_id):
            view.response = {"channel_id": channel_id}

        read.side_effect = found
        settings = {"channel_overwrites": {"index_playlists": True}}
        mixed = submit({"scan_playlists": True, **settings}, CID)
        assert mixed.status_code == 400
        save.assert_not_called()
        discover.assert_not_called()
        assert submit(settings, CID).status_code == 200
        save.assert_called_once_with(CID, settings["channel_overwrites"])
        response = submit({"scan_playlists": True}, CID)
        assert response.status_code == 202
        assert response.data == {"task_id": "discovery"}
        assert discover.call_args_list == [call(CID), call(CID)]


@pytest.mark.django_db
def test_deleted_channel_excludes_only_its_catalogued_media(
    tmp_path, monkeypatch, services
):
    from channel.models import VideoExclusion

    monkeypatch.setattr(index.EnvironmentSettings, "MEDIA_DIR", str(tmp_path))
    directory = tmp_path / CID
    directory.mkdir()
    video = "a" * 11
    (directory / f"{video}.mp4").write_bytes(b"video")
    (directory / f"{video}.en.vtt").write_text("WEBVTT")
    external = tmp_path / "outside.mp4"
    external.write_bytes(b"outside")
    (directory / "link.mp4").symlink_to(external)
    services.store.return_value.get.return_value = (
        {"_source": {"channel_id": CID}},
        200,
    )
    services.store.return_value.delete.return_value = ({}, 200)
    with (
        patch.object(index, "IndexPaginate") as read,
        patch("playlist.src.index.YoutubePlaylist") as playlist,
    ):
        read.return_value.get_results.side_effect = [
            [
                {
                    "youtube_id": video,
                    "title": "Clip",
                    "media_url": f"{CID}/{video}.mp4",
                }
            ],
            [{"playlist_id": "playlist"}],
        ]
        index.YoutubeChannel(CID).delete_channel()
    assert not directory.exists()
    assert external.read_bytes() == b"outside"
    exclusion = VideoExclusion.objects.get()
    assert (exclusion.video_id, exclusion.channel_id, exclusion.title) == (
        video,
        CID,
        "Clip",
    )
    playlist.assert_called_once_with("playlist")
    playlist.return_value.delete_metadata.assert_called_once()
    for posted, field in zip(
        services.sync.return_value.post.call_args_list,
        ["channel.channel_id", "comment_channel_id", "subtitle_channel_id"],
        strict=True,
    ):
        assert posted.args[0]["query"]["term"] == {field: {"value": CID}}
    services.store.return_value.delete.assert_called_once_with(refresh=True)


def test_unknown_channel_has_no_deletion_or_discovery_side_effects(services):
    channel = index.YoutubeChannel(CID)
    with pytest.raises(FileNotFoundError):
        channel.delete_channel()
    channel.index_channel_playlists({})
    services.sync.assert_not_called()
    services.provider.assert_not_called()


def test_discovery_checkpoints_after_each_unique_playlist(services):
    services.store.return_value.get.return_value = (
        {"_source": {"channel_id": CID, "channel_name": "Sample"}},
        200,
    )
    task = Mock()
    task.request.id = "job"
    task.is_stopped.return_value = False
    ids = ["p1", "p2", "p1"]
    with (
        patch.object(index, "YtWrap") as provider,
        patch.object(index.discovery, "checkpoint") as checkpoint,
        patch.object(index, "rand_sleep"),
        patch("playlist.src.index.YoutubePlaylist") as playlist,
    ):
        provider.return_value.extract.return_value = (
            {"entries": [{"id": item, "title": item} for item in ids]},
            None,
        )
        index.YoutubeChannel(CID, task=task).index_channel_playlists(
            {"next": 0}
        )
    assert playlist.call_args_list == [call("p1"), call("p2")]
    assert checkpoint.call_args_list == [
        call(CID, "job", ids=["p1", "p2"]),
        call(CID, "job", next=1),
        call(CID, "job", next=2),
    ]


def channel_request(view, method="get", params=None, detail=True):
    req = getattr(APIRequestFactory(), method)("/", params or {})
    force_authenticate(req, user=Mock(is_staff=True, is_authenticated=True))
    return view.as_view()(req, **({"channel_id": CID} if detail else {}))


@pytest.mark.parametrize("method", ["get", "post", "delete"])
def test_missing_channel_never_mutates_library(services, method):
    with patch.object(views.ChannelApiView, "get_document"):
        response = channel_request(views.ChannelApiView, method)
    assert response.status_code == 404
    services.sync.assert_not_called()
    services.store.return_value.delete.assert_not_called()


@pytest.mark.parametrize("found", [True, False])
def test_lookup_resolves_only_channels(found):
    def read(view, channel_id):
        view.status_code = 200
        view.response = (
            {
                "channel_id": channel_id,
                "channel_name": "Example",
                "channel_active": True,
                "channel_subscribed": False,
                "channel_last_refresh": "1234",
            }
            if found
            else None
        )

    search = views.ChannelApiSearchView
    with patch.object(
        search, "get_document", autospec=True, side_effect=read
    ) as lookup:
        wrong_type = channel_request(
            search, params={"q": "a" * 11}, detail=False
        )
        assert wrong_type.status_code == 400
        lookup.assert_not_called()
        result = channel_request(search, params={"q": CID}, detail=False)
        assert result.status_code == (200 if found else 404)
        if found:
            assert result.data["channel_id"] == CID
            assert not result.data["channel_subscribed"]


@pytest.mark.parametrize("state", ["subscribed", "unsubscribed"])
def test_channel_filter_is_applied_before_inventory_lookup(state):
    def read(view, request):
        query = view.data["query"]["bool"]["must"]
        assert query == [
            {"term": {"channel_subscribed": {"value": state == "subscribed"}}}
        ]
        view.response = {
            "data": [],
            "paginate": {
                "page_size": 25,
                "page_from": 0,
                "prev_pages": None,
                "current_page": 1,
                "max_hits": False,
                "params": "",
                "last_page": 1,
                "next_pages": None,
                "total_hits": 0,
            },
        }

    with (
        patch.object(
            views.ChannelApiListView,
            "get_document_list",
            autospec=True,
            side_effect=read,
        ),
        patch.object(views, "add_inventory") as inventory,
    ):
        response = channel_request(
            views.ChannelApiListView,
            params={"filter": state, "inventory": "1"},
            detail=False,
        )
        assert response.status_code == 200
        assert response.data["data"] == []
        inventory.assert_called_once_with([], True)


def test_channel_navigation_distinguishes_pending_and_ignored():
    def query(data):
        term = data["query"]
        if "bool" in term:
            status, channel = term["bool"]["must"]
            assert channel["term"]["channel_id"]["value"] == CID
            hits = (
                [{}] if status["term"]["status"]["value"] == "pending" else []
            )
            return {"hits": {"hits": hits}}, 200
        if "aggs" in data:
            assert term["term"]["channel.channel_id"]["value"] == CID
            buckets = [{"key": k} for k in ("videos", "streams", "shorts")]
            return {
                "aggregations": {"unique_values": {"buckets": buckets}}
            }, 200
        assert term["term"]["playlist_channel_id"]["value"] == CID
        return {"hits": {"hits": [{}]}}, 200

    with patch("channel.src.nav.ElasticWrap") as catalog:
        catalog.return_value.get.side_effect = query
        result = channel_request(views.ChannelNavApiView)
    assert result.data == {
        "has_videos": True,
        "has_streams": True,
        "has_shorts": True,
        "has_pending": True,
        "has_ignored": False,
        "has_playlists": True,
    }


def test_channel_statistics_only_count_selected_channel():
    def aggregate(view):
        assert view.data["query"]["term"]["channel.channel_id"] == {
            "value": CID
        }
        assert view.data["aggs"]["total_size"] == {
            "sum": {"field": "media_size"}
        }
        view.response = {
            "total_items": {"value": 2},
            "total_duration": {"value": 90},
            "total_size": {"value": 4096},
        }

    with patch.object(
        views.ChannelAggsApiView,
        "get_aggs",
        autospec=True,
        side_effect=aggregate,
    ):
        result = channel_request(views.ChannelAggsApiView)
    assert result.data["total_size"]["value"] == 4096
    assert result.data["total_items"]["value"] == 2


def test_resubscribe_clears_suspension_and_keeps_channel_data(services):
    channel = index.YoutubeChannel("UC" + "a" * 22)
    channel.json_data = {
        "channel_subscribed": True,
        "channel_scan_suspended": True,
        "channel_name": "Saved",
        "channel_overwrites": {"download_format": "best"},
    }
    row = channel.change_subscribe(True)
    assert row == {
        "channel_subscribed": True,
        "channel_name": "Saved",
        "channel_overwrites": {"download_format": "best"},
    }
