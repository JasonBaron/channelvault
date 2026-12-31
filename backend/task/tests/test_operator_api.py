"""Check operator and viewer behavior through the real API routes."""

# flake8: noqa: E402
import os
import secrets
from unittest.mock import patch

import django
import pytest

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()

from common.src.searching import SearchUnavailable
from rest_framework.test import APIClient
from user.models import Account

pytestmark = pytest.mark.django_db
NOTIFY = "/api/task/notification/"
QUEUE = "/api/task/by-name/download_pending/"
URL = "https://example.invalid/private-destination"


@pytest.fixture
def client(settings):
    settings.TA_START = "0"
    with patch("config.middleware.record_api"):
        yield APIClient()


@pytest.fixture
def operator(client):
    user = Account.objects.create_user("operator", secrets.token_urlsafe(24))
    user.is_staff = True
    user.save(update_fields=["is_staff"])
    client.force_authenticate(user)
    return client


def test_first_login_visibility(client, settings):
    assert client.get("/api/health/").json() == "OK"
    assert client.get("/api/ping/").status_code == 403
    viewer = Account.objects.create_user("viewer", secrets.token_urlsafe(24))
    client.force_authenticate(viewer)
    data = client.get("/api/ping/").json()
    assert data["user"] == viewer.pk
    assert data["version"] == settings.TA_VERSION
    assert data["response"] == "pong"


@pytest.mark.parametrize("viewer", [False, True])
def test_operator_urls_and_queue_are_private(client, viewer):
    if viewer:
        client.force_authenticate(
            Account.objects.create_user("viewer", secrets.token_urlsafe(24))
        )
    data = {"task_name": "download_pending", "url": URL}
    with (
        patch("task.views.TaskCommand.start") as start,
        patch("task.views.Notifications") as notify,
        patch("task.views.get_all_notifications") as listing,
    ):
        for path in (QUEUE, NOTIFY, "/api/refresh/", "/api/task/schedule/"):
            assert client.get(path).status_code == 403
        for path in (QUEUE, NOTIFY, NOTIFY + "test/"):
            assert client.post(path, data, format="json").status_code == 403
        assert client.delete(NOTIFY, data, format="json").status_code == 403
        start.assert_not_called()
        notify.assert_not_called()
        listing.assert_not_called()


def test_queue_dispatch_only_for_supported_tasks(operator):
    with patch("task.views.TaskCommand.start") as start:
        start.return_value = {"task_id": "run-42"}
        unknown = "/api/task/by-name/unknown/"
        assert operator.get(unknown).status_code == 404
        for path in (unknown, "/api/task/by-name/extract_download/"):
            assert operator.post(path).status_code == 404
        start.assert_not_called()
        assert operator.post(QUEUE).json() == {"task_id": "run-42"}
        start.assert_called_once_with("download_pending")


def test_notification_list_and_delete_use_opaque_handles(operator):
    task = "download_pending"
    doc = {"_source": {task: [URL, "https://example.invalid/keep"]}}
    with (
        patch("task.src.notify.notification_document", return_value=doc),
        patch("task.src.notify.save_notifications") as save,
    ):
        response = operator.get(NOTIFY)
        handles = response.json()[task]["urls"]
        assert URL.encode() not in response.content
        assert handles[0] != handles[1]
        data = {"task_name": task, "url": handles[0]}
        assert operator.delete(NOTIFY, data, format="json").status_code == 204
        assert doc["_source"][task] == ["https://example.invalid/keep"]
        save.assert_called_once_with(doc)
        operator.delete(NOTIFY, data, format="json")
        assert save.call_count == 1
        del data["url"]
        assert operator.delete(NOTIFY, data, format="json").status_code == 204
        assert doc["_source"] == {}
        assert save.call_count == 2


@pytest.mark.parametrize(
    "accepted,delivered,status",
    [
        (False, False, 400),
        (True, True, 200),
        (True, False, 400),
        (True, RuntimeError(URL), 400),
    ],
)
def test_test_notification_never_echoes_url(
    operator, accepted, delivered, status
):
    with patch("task.src.notify.apprise.Apprise") as service:
        adapter = service.return_value
        adapter.add.return_value = accepted
        adapter.notify.side_effect = [delivered]
        response = operator.post(NOTIFY + "test/", {"url": URL}, format="json")
        assert response.status_code == status
        assert response.json()["success"] is (status == 200)
        assert URL.encode() not in response.content
        adapter.add.assert_called_once_with(URL)
        assert adapter.notify.call_count == int(accepted)


def test_refresh_progress_rejects_untyped_ids(operator):
    path = "/api/refresh/"
    progress = dict(
        id="x",
        state="in_queue",
        total_queued=5,
        queue_type="video",
        queue_position=3,
    )
    with patch("common.views.ReindexProgress") as query:
        assert operator.get(path, {"id": "x"}).status_code == 400
        query.assert_not_called()
        query.return_value.get_progress.return_value = progress
        params = {"id": "x", "type": "video"}
        assert operator.get(path, params).json() == progress
        query.assert_called_once_with(request_type="video", request_id="x")
        query.return_value.get_progress.side_effect = ValueError
        assert operator.get(path, params).status_code == 400


def test_search_failure_does_not_look_like_empty_library(operator):
    with patch("common.views.SearchForm.multi_search") as search:
        assert operator.get("/api/search/?query=%20").status_code == 400
        search.assert_not_called()
        search.side_effect = SearchUnavailable()
        result = operator.get("/api/search/?query=sample")
        assert result.status_code == 503
        assert result.json() == {"error": "Search unavailable"}


@pytest.mark.parametrize("group", ["channel", "download", "settings", None])
def test_notification_scope(operator, group):
    path = "/api/notification/"
    with patch("common.views.RedisArchivist") as store:
        store.return_value.list_items.return_value = []
        assert operator.get(path, {"filter": "unknown"}).status_code == 400
        store.assert_not_called()
        params = {"filter": group} if group else {}
        assert operator.get(path, params).json() == []
        key = f"message:{group}" if group else "message"
        store.return_value.list_items.assert_called_once_with(key)


@pytest.fixture
def destinations(tmp_path, monkeypatch):
    from common.src import credentials
    from common.src.env_settings import EnvironmentSettings

    monkeypatch.delenv(credentials.KEY, raising=False)
    monkeypatch.delenv(credentials.KEY + "_FILE", raising=False)
    monkeypatch.setattr(EnvironmentSettings, "CACHE_DIR", str(tmp_path))
    with patch("task.src.notify.ElasticWrap") as store:
        yield store


def test_notification_round_trip_and_repeat(operator, destinations):
    from common.src.credentials import PREFIX
    from task.src.notify import Notifications

    task = "download_pending"
    payload = {"task_name": task, "url": URL}
    db = destinations.return_value
    doc = {"_source": {}, "_seq_no": 6, "_primary_term": 2}
    db.get.side_effect = [({"found": False}, 404), (doc, 200)]
    db.post.return_value = ({}, 201)

    def persist(groups, print_error):
        assert not print_error
        doc["_source"] = groups
        return {}, 201

    db.post.side_effect = persist
    created = operator.post(NOTIFY, payload, format="json")
    assert created.status_code == 200
    assert URL.encode() not in created.content
    assert URL not in str(doc)
    assert doc["_source"][task][0].startswith(PREFIX)
    destinations.assert_any_call("ta_config/_create/notify")
    db.get.side_effect = None
    db.get.return_value = doc, 200
    repeated = operator.post(NOTIFY, payload, format="json")
    assert repeated.json() == created.json()
    db.post.assert_called_once()

    with (
        patch("task.src.notify.apprise.Apprise") as transport,
        patch("task.src.notify.TaskManager") as tasks,
    ):
        tasks.return_value.get_task.return_value = {
            "status": "SUCCESS",
            "result": "Complete",
        }
        Notifications(task).send("run", "Download")
        transport.return_value.add.assert_called_once_with(URL)
        transport.return_value.notify.assert_called_once()
        message = transport.return_value.notify.call_args.kwargs
        assert message["body"] == "Complete"
        assert "SUCCESS" in message["title"]
        assert URL not in str(message)

    db.post.side_effect = None
    payload["url"] = created.json()[task]["urls"][0]
    assert operator.delete(NOTIFY, payload, format="json").status_code == 204
    destinations.assert_called_with(
        "ta_config/_update/notify?if_seq_no=6&if_primary_term=2"
    )
    update = db.post.call_args.args[0]
    assert update["script"]["params"]["groups"] == {}


@pytest.mark.parametrize("status", [404, 409, 503])
def test_notification_outages_never_overwrite_or_echo(
    operator, destinations, status, capsys
):
    db = destinations.return_value
    if status == 409:
        db.get.return_value = (
            {"_source": {}, "_seq_no": 7, "_primary_term": 1},
            200,
        )
        db.post.return_value = ({"reason": URL}, status)
    else:
        db.get.return_value = ({"reason": URL}, status)
    data = {"task_name": "download_pending", "url": URL}
    response = operator.post(NOTIFY, data, format="json")
    assert response.status_code == 500
    assert URL.encode() not in response.content
    assert URL not in str(capsys.readouterr())
    if status == 409:
        db.post.assert_called_once()
        assert db.post.call_args.kwargs["print_error"] is False
    else:
        db.post.assert_not_called()
