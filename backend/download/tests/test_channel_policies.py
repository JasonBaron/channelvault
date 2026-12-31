"""Policy integration with isolated SQLite, synthetic YouTube and ES records."""

# flake8: noqa: E402
import os
from unittest.mock import MagicMock, patch

import django
import pytest

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()
from channel import policy_api
from channel.src import policies as p
from channel.src import selection as s
from channel.src.index import YoutubeChannel
from django_celery_beat.models import PeriodicTask
from download.src import yt_dlp_handler as worker
from download.src.queue import PendingList
from rest_framework.test import APIRequestFactory, force_authenticate
from video.src.constants import VideoTypeEnum as Kind
from video.src.index import YoutubeVideo

CID = "UC" + "a" * 22
OTHER = "UC" + "b" * 22
NOW = 1800000000
pytestmark = pytest.mark.django_db


def action(op, **kwargs):
    return p.update(
        dict(action=op, revision=p.read_book()["revision"], **kwargs)
    )


def assign(profile="gaming", cid=CID, **kw):
    return action("assign", profile=profile, channel=cid, overrides=kw)


def follow(enabled):
    return action(
        "assign", profile="", channel=CID, overrides={}, future_only=enabled
    )


def test_follow_start_is_server_owned_and_per_channel():
    with patch.object(p.timezone, "now") as clock:
        clock.return_value.timestamp.return_value = NOW
        book = follow(True)
        assert p.assigned(book, CID)
        assert p.scan_rules(p.read_book(), CID)["follow_since"] == NOW
        assert "follow_since" not in p.scan_rules(book, OTHER)
        clock.return_value.timestamp.return_value = NOW + 60
        follow(True)
        assign("gaming", limit=5)
        book = action("apply", channels=[CID, OTHER], profile="news")
        assert p.scan_rules(book, CID)["follow_since"] == NOW
        assert p.scan_rules(book, CID)["limit"] == 5
        assert "follow_since" not in p.scan_rules(book, OTHER)
        assert "follow_since" not in p.effective(book, CID)
        assert not p.assigned(follow(False), CID)
        assert p.scan_rules(follow(True), CID)["follow_since"] == NOW + 60
    with pytest.raises(p.InputError):
        follow("false")
    with pytest.raises(p.InputError):
        assign(follow_since=1)


def test_follow_without_profile_selects_channel_policy_scan():
    book = follow(True)
    q = object.__new__(PendingList)
    q.task = None
    q.youtube_ids = [
        dict(type="channel", url=CID, vid_type=Kind.VIDEOS, limit=10)
    ]
    q.all_pending = q.all_videos = q.all_ignored = []
    q._group_policies()
    rules, _ = q.policy_groups[CID]
    assert rules["follow_since"] == book["links"][CID]["follow_since"]


def test_future_preview_and_scan_confirm_dates_without_backfill():
    since = 1700000000
    entries = [
        dict(id=name, vid_type="videos", timestamp=estimate)
        for name, estimate in (
            ("before", since + 30),
            ("at", since),
            ("after", since - 1800),
            ("after", since),
            ("missing", since + 10),
            ("other", since + 50),
            ("old", since - 90000),
            ("undated", None),
            ("deleted", since + 20),
        )
    ]
    actual = {
        "before": since - 1,
        "at": since,
        "after": since + 1,
        "other": since + 5,
    }

    def verify(url):
        key = url.split("=")[1]
        return {
            "id": key,
            "channel_id": OTHER if key == "other" else CID,
            "timestamp": actual.get(key),
        }, None

    with (
        patch.object(s, "get_last_channel_videos", return_value=entries),
        patch.object(s, "YtWrap") as wrap,
        patch.object(
            policy_api,
            "get_channel",
            return_value={"channel_tabs": ["videos"]},
        ),
        patch.object(policy_api, "IndexPaginate") as page,
        patch.object(
            policy_api.admission, "excluded_ids", return_value={"deleted"}
        ),
        patch.object(policy_api, "AppConfig") as config,
        patch.object(p.timezone, "now") as clock,
    ):
        page.return_value.get_results.return_value = []
        config.return_value.config = {"subscriptions": {"channel_size": 10}}
        clock.return_value.timestamp.return_value = since
        wrap.return_value.extract.side_effect = verify
        draft = policy_api.preview(
            p.read_book(),
            dict(
                action="preview", channel=CID, rules=p.BASE, future_only=True
            ),
        )
        assert p.read_book()["revision"] == 0
        assert wrap.return_value.extract.call_count == 5
        assert wrap.call_args.args[0]["skip_download"]
        assert wrap.call_args.args[0]["simulate"]
        book = follow(True)
        chosen, report = s.discover(
            CID,
            [(Kind.VIDEOS, 10)],
            {},
            p.scan_rules(book, CID),
            s.catalog([], [], [], ["deleted"]),
        )
        assert report == draft
        assert [(i["id"], i["timestamp"]) for i in chosen] == [
            ("after", since + 1)
        ]
        assert [r["id"] for r in report if r["reason"] == "New"] == ["after"]
        assert (
            policy_api.newest(
                book,
                dict(
                    action="newest", channel=CID, count=10, future_only=False
                ),
            )["rows"]
            == report
        )
        wrap.reset_mock()
        normal = policy_api.preview(
            book, dict(action="preview", channel=CID, future_only=False)
        )
        assert len([row for row in normal if row["reason"] == "New"]) > 1
        wrap.assert_not_called()
        assert p.scan_rules(p.read_book(), CID)["follow_since"] == since


def test_gaming_and_general():
    book = assign()
    rules = p.effective(book, CID)
    assert (rules["days"], rules["retention"]["value"], rules["format"]) == (
        30,
        90,
        p.HD,
    )
    assert book["retention"] == p.KEEP
    default = dict(p.KEEP, mode="days", value=45)
    book = action("default", retention=default)
    assert book["retention"] == default
    assert p.effective(book, CID)["retention"]["value"] == 90
    assert p.effective(book, OTHER)["retention"] is None


def test_reset_preserves_links_and_overrides():
    assign(days=7)
    assign(cid=OTHER)
    rules = {**p.BUILTINS["gaming"]["rules"], "days": 60}
    book = action("profile", id="gaming", name="Games", rules=rules)
    assert p.effective(book, CID)["days"] == 7
    assert p.effective(book, OTHER)["days"] == 60
    book = action("reset", id="gaming")
    assert p.effective(book, OTHER)["days"] == 30
    assert p.effective(book, CID)["days"] == 7
    assert not p.assigned(assign(""), CID)


def test_custom_creation_reset_and_conflict():
    book = action("profile", name="My show", rules=p.BASE)
    key = book["saved"]
    action("profile", id=key, name="New name", rules={**p.BASE, "limit": 3})
    book = action("reset", id=key)
    assert book["profiles"][key] == {"rules": p.BASE, "name": "My show"}
    assign(key)
    with pytest.raises(ValueError):
        action("remove", id=key)
    with pytest.raises(p.Conflict):
        p.update({"action": "reset", "id": "gaming", "revision": 0})
    assign("")
    assert key not in action("remove", id=key)["profiles"]


@pytest.mark.parametrize(
    "bad",
    [
        {"days": -1},
        {"limit": True},
        {"members": 1},
        {"retention": {}},
        {"minimum": 40, "maximum": 10},
        {"videos": False, "streams": False, "shorts": False},
        {"schedule": {"mode": "window", "start": "22:00", "end": "22:00"}},
    ],
)
def test_invalid_does_not_clobber(bad):
    before = assign()
    with pytest.raises(ValueError):
        assign(**bad)
    assert p.read_book()["revision"] == before["revision"]
    assert p.read_book()["links"] == before["links"]


def test_selection_repeat_scan():
    rows = [
        dict(
            id=str(i),
            timestamp=NOW - i * 100,
            vid_type="videos" if i % 2 else "shorts",
        )
        for i in range(500)
    ]
    known = {
        str(i): {"_state": "Saved" if i < 12 else "Queued"} for i in range(15)
    }
    rule = dict(p.BASE, limit=30)
    selected, report = s.choose(rule, rows[::-1] + rows, known, NOW)
    assert len(report) == 500
    assert [v["id"] for v in selected] == list(map(str, range(15, 30)))
    known.update({v["id"]: {"_state": "Queued"} for v in selected})
    assert not s.choose(rule, rows, known, NOW)[0]


def test_conditions():
    rule = dict(
        p.BASE,
        days=30,
        minimum=15,
        include="ocean,rain",
        exclude="trailer",
        skip_watched=True,
    )
    valid = dict(
        timestamp=NOW - 1800, title="Rain", duration=1200, vid_type="videos"
    )
    changes = [
        {},
        {"availability": "subscriber_only"},
        {"title": "Ocean trailer"},
        {"duration": 80},
        {"timestamp": None},
        {"timestamp": NOW - 86400 * 40},
        {"live_status": "is_live"},
        {"title": "Books"},
        {},
        {"availability": "private"},
    ]
    rows = [dict(valid, id=str(i)) | v for i, v in enumerate(changes)]
    known = {"8": {"player": {"watched": True}, "_state": "Saved"}}
    assert [r["id"] for r in s.choose(rule, rows, known, NOW)[0]] == ["0"]
    rule["members"] = True
    assert len(s.choose(rule, rows, known, NOW)[0]) == 2


def test_grouped_channel_scan():
    assign(limit=2, shorts=False)
    items = [
        dict(type="channel", url=CID, vid_type=k, limit=10)
        for k in Kind.known()
    ]
    items.append(
        dict(type="channel", url=OTHER, vid_type=Kind.VIDEOS, limit=4)
    )
    q = object.__new__(PendingList)
    q.task = None
    q.youtube_ids = items
    q.all_pending = q.all_videos = q.all_ignored = []
    q._group_policies()
    assert len(q.youtube_ids) == 2 and OTHER not in q.policy_groups
    rules, queries = q.policy_groups[CID]
    with patch.object(s, "get_last_channel_videos", return_value=[]) as fetch:
        s.discover(CID, queries, {}, rules, {})
        assert [
            call.kwargs["query_filter"] for call in fetch.call_args_list
        ] == [Kind.VIDEOS, Kind.STREAMS]
    assign(schedule={**p.BASE["schedule"], "mode": "manual"})
    q.youtube_ids = items
    q._group_policies()
    assert q.youtube_ids == [items[-1]]


def test_queue_and_daily_wake():
    start = "01:00"
    assign(schedule={"mode": "window", "start": start, "end": "06:00"})
    assert PeriodicTask.objects.get(name=p.PREFIX + start).crontab.hour == "1"
    obj = object.__new__(worker.VideoDownloader)
    with (
        patch.object(
            worker.channel_order, "next_item", return_value=False
        ) as select,
        patch.object(p, "blocked", return_value=[CID]),
    ):
        assert obj._get_next(False) is False
        query = select.call_args.args[0]["bool"]
        assert {"terms": {"channel_id": [CID]}} in query["must_not"]
        obj.policy_start = start
        obj._get_next(False)
        query = select.call_args.args[0]["bool"]
        assert {"terms": {"channel_id": [CID]}} in query["must"]
    assign("")
    assert not PeriodicTask.objects.filter(name__startswith=p.PREFIX).exists()


def test_no_overwrite_loss():
    obj = object.__new__(worker.VideoDownloader)
    obj.channel_overwrites = {
        CID: {"download_format": "custom", "autodelete_days": 45}
    }
    opts = {}
    obj._set_overwrites(opts, CID)
    assert opts["format"] == "custom"
    assign()
    obj._set_overwrites(opts, CID)
    assert opts["format"] == p.HD
    assign("")
    obj._set_overwrites(opts, CID)
    assert opts["format"] == "custom"
    assert obj.channel_overwrites[CID]["autodelete_days"] == 45


def test_archive_survives_reset_detach_and_legacy_cleanup():
    assign()
    action("archive", channel=CID, archive=True)
    action("reset", id="gaming")
    assert p.archived(assign(""), CID)
    rows = [
        {
            "channel": {"channel_id": cid},
            "youtube_id": str(i),
            "vid_type": "videos",
        }
        for i, cid in enumerate([CID, OTHER])
    ]
    with (
        patch.object(worker, "IndexPaginate") as page,
        patch.object(worker, "YoutubeVideo") as video,
        patch.object(worker, "PendingList") as queue,
    ):
        page.return_value.get_results.return_value = rows
        worker.DownloadPostProcess._auto_delete_watched({})
        video.assert_called_once_with("1")
        assert [i["url"] for i in queue.call_args.kwargs["youtube_ids"]] == [
            "1"
        ]
    assert not p.archived(action("archive", channel=CID, archive=False), CID)


@pytest.mark.parametrize("mode", ["days", "watched", "count", "gb"])
def test_retention_preview(mode):
    rule = {"mode": mode, "value": 1, "protect": True}
    data = [
        {
            "youtube_id": str(i),
            "date_downloaded": NOW - i * 86400,
            "media_size": 800000000,
            "player": {"watched": i < 2, "watched_date": NOW - i * 86400},
        }
        for i in range(3)
    ]
    out = s.retention(data, rule, False, NOW)
    # Protected files consume the budget even if they are oldest.
    first = "Review" if mode == "gb" else "Keep"
    assert [row["reason"] for row in out] == [first, "Review", "Unwatched"]
    if mode == "gb":
        rule["value"] = 2
        assert [v["reason"] for v in s.retention(data, rule, False, NOW)] == [
            "Keep",
            "Review",
            "Unwatched",
        ]
    assert all(
        row["reason"] == "Archive protected"
        for row in s.retention(data, rule, True, NOW)
    )


def test_access_and_update():
    factory = APIRequestFactory()
    api = policy_api.PolicyView.as_view()
    for staff, code in [(False, 403), (True, 200)]:
        req = factory.get("/")
        force_authenticate(
            req,
            user=MagicMock(
                is_staff=staff, is_authenticated=True, groups=MagicMock()
            ),
        )
        req._force_auth_user.groups.filter.return_value.exists.return_value = (
            False
        )
        assert api(req).status_code == code
    req = factory.post(
        "/",
        dict(
            action="assign",
            channel=CID,
            profile="gaming",
            overrides={},
            revision=0,
        ),
        format="json",
    )
    force_authenticate(req, user=MagicMock(is_staff=True))
    with patch.object(policy_api, "get_channel"):
        response = api(req)
    assert response.status_code == 200
    assert response.data["revision"] == 1


def test_bulk_keeps_individual_settings():
    assign(days=7)
    action("archive", channel=CID, archive=True)
    book = action("apply", channels=[CID, OTHER], profile="podcasts")
    assert p.archived(book, CID)
    assert p.effective(book, CID)["days"] == 7
    assert p.effective(book, OTHER)["format"] == p.AAC
    with pytest.raises(ValueError):
        action("apply", channels=[CID, "invalid"], profile="archive")
    assert p.read_book()["links"] == book["links"]


def test_playlist_filter():
    rules = dict(p.BASE, playlists="Ocean")
    items = [dict(id=i, vid_type="videos") for i in ("first", "second")]
    with (
        patch.object(s, "IndexPaginate") as page,
        patch.object(s, "get_last_channel_videos", return_value=items),
    ):
        page.return_value.get_results.return_value = [
            dict(
                playlist_channel_id=CID,
                playlist_id="PL1",
                playlist_name="Ocean",
                playlist_entries=[dict(youtube_id="first")],
            )
        ]
        chosen, _ = s.discover(CID, [(Kind.VIDEOS, 10)], {}, rules, {})
        assert [i["id"] for i in chosen] == ["first"]


def test_channel_schedule_cannot_escape_global():
    with patch.object(
        p, "download_window", return_value={"start": "23:00", "end": "07:00"}
    ):
        with pytest.raises(ValueError, match="overlap"):
            assign(
                schedule={"mode": "window", "start": "07:00", "end": "23:00"}
            )
        assert not p.assigned(p.read_book(), CID)
        assign(schedule={"mode": "window", "start": "22:00", "end": "03:00"})
        assert p.assigned(p.read_book(), CID)


def test_api_preview_does_not_save_or_enqueue():
    with (
        patch.object(
            policy_api,
            "get_channel",
            return_value={"channel_tabs": ["videos"]},
        ),
        patch.object(policy_api, "IndexPaginate") as page,
        patch.object(policy_api, "AppConfig") as config,
        patch.object(
            s,
            "get_last_channel_videos",
            return_value=[dict(id="entry", vid_type="videos")],
        ),
    ):
        page.return_value.get_results.return_value = []
        config.return_value.config = {"subscriptions": {"channel_size": 10}}
        result = policy_api.preview(
            p.read_book(), dict(action="preview", channel=CID, rules=p.BASE)
        )
        assert result[0]["reason"] == "New"
        assert p.read_book()["revision"] == 0


def test_missing_tab_does_not_look_like_empty_channel():
    from channel.src.remote_query import (
        ScanUnavailable,
        get_last_channel_videos,
    )

    with patch("channel.src.remote_query.YtWrap") as wrap:
        wrap.return_value.extract.return_value = None, "Failed"
        args = (CID, {}, 10, Kind.VIDEOS)
        assert get_last_channel_videos(*args) == []
        with pytest.raises(ScanUnavailable):
            get_last_channel_videos(*args, policy_scan=True)
        wrap.return_value.extract.return_value = {"entries": []}, None
        assert get_last_channel_videos(*args, policy_scan=True) == []


def test_indexed_calendar_dates_count_towards_limit():
    when = s.published({"upload_date": "20261218"}, {})
    assert when > 0
    rows = [
        {"id": "older", "vid_type": "videos", "timestamp": when - 86400},
        {"id": "saved", "vid_type": "videos"},
    ]
    known = {"saved": {"published": "2026-12-18", "_state": "Saved"}}
    selected, report = s.choose(
        dict(p.BASE, limit=1, days=30), rows, known, when
    )
    assert not selected
    assert [row["reason"] for row in report] == [
        "Saved",
        "Outside newest limit",
    ]


def test_fixed_cutoff_inclusive_persistent_and_combined_with_newest():
    assign(days=0, published_from="2026-12-01", limit=2)
    rule = p.effective(p.read_book(), CID)
    assert p.effective(p.read_book(), OTHER)["published_from"] == ""
    with patch.object(s.EnvironmentSettings, "TZ", "America/New_York"):
        midnight = 1796101200  # December 1 at 00:00 Eastern
        rows = [
            dict(id="old", vid_type="videos", timestamp=midnight - 1),
            dict(id="first", vid_type="videos", upload_date="20261201"),
            dict(id="new", vid_type="videos", timestamp=midnight + 86400),
            dict(id="unknown", vid_type="videos"),
        ]
        chosen, report = s.choose(rule, rows, {}, midnight + 2 * 86400)
        assert [item["id"] for item in chosen] == ["new", "first"]
        assert [item["reason"] for item in report] == [
            "New",
            "New",
            "Before publication cutoff",
            "Unknown upload date",
        ]
        rule["days"] = 1
        chosen, _ = s.choose(rule, rows, {}, midnight + 2 * 86400)
        assert [item["id"] for item in chosen] == ["new"]


def test_old_profiles_still_work_and_cutoffs_can_be_cleared():
    legacy = dict(p.BASE)
    del legacy["published_from"]
    assert p.validate(legacy) == p.BASE
    book = action(
        "profile", name="Test", rules=dict(p.BASE, published_from="2024-02-29")
    )
    book = assign(profile=book["saved"], published_from="")
    assert p.effective(book, CID)["published_from"] == ""


@pytest.mark.parametrize("invalid", ["2025-02-29", "20261201", "yesterday", 1])
def test_reject_invalid_cutoff(invalid):
    with pytest.raises(p.InputError):
        assign(published_from=invalid)


def test_bulk_archive_preserves_channel_rules_and_is_atomic():
    follow(True)
    before = assign(limit=12)
    book = action("bulk_archive", channels=[CID, OTHER], archive=True)
    assert all(p.archived(book, cid) for cid in (CID, OTHER))
    assert p.scan_rules(before, CID) == p.scan_rules(book, CID)
    persisted = p.read_book()
    for ids, value in (
        ([CID, "invalid"], False),
        ([CID], 1),
        ([], True),
        ([CID] * 101, True),
    ):
        with pytest.raises(p.InputError):
            action("bulk_archive", channels=ids, archive=value)
        assert p.read_book() == persisted
    after = action("bulk_archive", channels=[CID, OTHER], archive=False)
    assert OTHER not in after["links"]
    assert not p.archived(after, CID)
    assert p.scan_rules(before, CID) == p.scan_rules(after, CID)


@pytest.mark.parametrize("default", [True, False])
def test_sponsorblock_explicit_and_inherited(default):
    channel = object.__new__(YoutubeChannel)
    channel.json_data = {"channel_overwrites": {"autodelete_days": 45}}
    video = object.__new__(YoutubeVideo)
    video.config = {"downloads": {"integrate_sponsorblock": default}}
    video.json_data = {"channel": channel.json_data}
    key = "integrate_sponsorblock"
    channel.json_data["channel_overwrites"][key] = None
    assert video._check_get_sb() is default
    for value in (True, False, None, None):
        channel.set_overwrites({key: value})
        assert video._check_get_sb() is (default if value is None else value)
    assert channel.json_data["channel_overwrites"] == {"autodelete_days": 45}


def test_preview_uses_draft_scan_depth_only_for_read_only_preview():
    key = "subscriptions_channel_size"
    shorts = "subscriptions_shorts_channel_size"
    doc = {
        "channel_tabs": ["videos", "shorts"],
        "channel_overwrites": {key: 7, shorts: 8},
    }
    book = p.read_book()
    data = dict(action="preview", channel=CID, rules=p.BASE)
    with (
        patch.object(policy_api, "get_channel", return_value=doc),
        patch.object(policy_api, "IndexPaginate") as page,
        patch.object(policy_api, "AppConfig") as config,
        patch.object(
            policy_api, "discover", return_value=([], [])
        ) as discover,
    ):
        page.return_value.get_results.return_value = []
        config.return_value.config = {"subscriptions": {"channel_size": 10}}
        policy_api.preview(book, dict(data, depths={key: None, shorts: 0}))
        assert discover.call_args.args[1] == [(Kind.VIDEOS, 10)]
        policy_api.preview(book, dict(data, depths={key: 15}))
        assert discover.call_args.args[1] == [
            (Kind.VIDEOS, 15),
            (Kind.SHORTS, 8),
        ]
        policy_api.preview(
            book, dict(data, action="newest", count=1, depths={key: 15})
        )
        assert discover.call_args.args[1] == [
            (Kind.VIDEOS, 7),
            (Kind.SHORTS, 8),
        ]
        for invalid in (
            {key: -1},
            {key: True},
            {key: 100001},
            {"autodelete_days": 1},
            [],
        ):
            with pytest.raises(p.InputError):
                policy_api.preview(book, dict(data, depths=invalid))
        assert doc["channel_overwrites"] == {key: 7, shorts: 8}


@pytest.fixture
def policy_request():
    factory = APIRequestFactory()
    view = policy_api.PolicyView.as_view()

    def request(method="post", **data):
        req = getattr(factory, method)("/", data, format="json")
        force_authenticate(req, user=MagicMock(is_staff=True))
        return view(req)

    return request


def test_policy_api_rejects_missing_channel_and_stale_edits(policy_request):
    change = dict(
        action="assign",
        revision=0,
        channel=CID,
        profile="gaming",
        comment_limit=20,
        overrides={"saved_limit": 5},
    )
    with patch.object(policy_api, "ElasticWrap") as es:
        read = es.return_value.get
        read.return_value = ({"_source": {"channel_id": OTHER}}, 200)
        assert policy_request(**change).status_code == 400
        assert p.read_book()["revision"] == 0
        read.return_value = ({"_source": {"channel_id": CID}}, 200)
        saved = policy_request(**change)
        assert saved.status_code == 200
        assert saved.data["comment_limits"] == {CID: 20}
        change["comment_limit"] = 0
        assert policy_request(**change).status_code == 409
    assert p.read_book()["comment_limits"] == {CID: 20}
    assert policy_request(action="unknown", revision=1).status_code == 400
    assert p.read_book()["revision"] == 1


def test_bulk_archive_is_atomic_if_a_channel_disappears(policy_request):
    channels = [{"channel_id": CID, "channel_name": "Channel"}]
    with patch.object(policy_api, "get_channels", return_value=channels):
        available = policy_request("get", channels="1")
        assert available.data["channels"] == channels
        change = dict(action="bulk_archive", archive=True, revision=0)
        bad = policy_request(channels=[CID, OTHER], **change)
        assert bad.status_code == 400
        assert p.read_book()["links"] == {}
        saved = policy_request(channels=[CID], **change)
        assert saved.status_code == 200
        assert p.archived(p.read_book(), CID)


def test_exclusion_paging_and_restoration_are_scoped(policy_request):
    model = policy_api.admission.VideoExclusion
    model.objects.bulk_create(
        [model(channel_id=CID, video_id=f"clip-{n}") for n in range(51)]
    )
    model.objects.create(channel_id=OTHER, video_id="other")
    model.objects.create(provider="local", channel_id=CID, video_id="local")
    query = dict(channel=CID, exclusions="1")
    first = policy_request("get", **query)
    assert first["Cache-Control"] == "private, no-store"
    assert first.data["more"]
    rows = first.data["rows"]
    assert len(rows) == 50
    second = policy_request("get", before=rows[-1]["id"], **query)
    assert not second.data["more"]
    assert len(second.data["rows"]) == 1
    combined = rows + second.data["rows"]
    assert {r["video_id"] for r in combined} == {
        f"clip-{n}" for n in range(51)
    }
    assert policy_request("get", before="-1", **query).status_code == 400
    restore = dict(action="restore", id=rows[0]["id"])
    assert policy_request(video_id="other", **restore).status_code == 400
    expected = rows[0]["video_id"]
    assert policy_request(video_id=expected, **restore).data == {
        "restored": expected
    }
    assert policy_request(video_id=expected, **restore).status_code == 400
    assert model.objects.count() == 52


def test_newest_queue_rechecks_exclusions_and_policy_revision(policy_request):
    ids = ["a" * 11, "b" * 11, "c" * 11]
    rows = [{"id": vid, "reason": "New"} for vid in ids]
    rows.append({"id": "saved", "reason": "Saved"})
    with patch.object(policy_api, "preview", return_value=rows):
        response = policy_request(action="newest", channel=CID, count=4)
    selection = dict(action="queue_newest", token=response.data["token"])
    with (
        patch.object(policy_api, "get_channel"),
        patch("task.tasks.extrac_dl.delay") as enqueue,
    ):
        enqueue.return_value.id = "job"
        for invalid in ([], ["saved"], [ids[0], ids[0]]):
            assert policy_request(ids=invalid, **selection).status_code == 400
        policy_api.admission.VideoExclusion.objects.create(
            channel_id=CID, video_id=ids[1]
        )
        assert policy_request(ids=ids, **selection).status_code == 400
        enqueue.assert_not_called()
        chosen = [ids[2], ids[0]]
        assert policy_request(ids=chosen, **selection).data == {
            "task_id": "job"
        }
        items = enqueue.call_args.args[0]
        assert [item["url"] for item in items] == chosen[::-1]
        assert all(item["expected_channel"] == CID for item in items)
        assert enqueue.call_args.kwargs == {"auto_start": False}
        assign()
        assert policy_request(ids=chosen, **selection).status_code == 400
        enqueue.assert_called_once()
