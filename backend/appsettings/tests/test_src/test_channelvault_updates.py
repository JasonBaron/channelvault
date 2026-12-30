"""Exercise GitHub evidence, channel selection and the admin API offline."""

import os
from unittest.mock import Mock

import django
import pytest

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()

from appsettings.serializers import AppConfigSerializer  # noqa: E402
from appsettings.src import updates  # noqa: E402
from rest_framework.test import APIClient  # noqa: E402
from user.models import Account  # noqa: E402

SHA = "a" * 40
BUILD = "cv-41.2-" + SHA[:12]


@pytest.fixture
def feed(monkeypatch):
    monkeypatch.setenv("CHANNELVAULT_CHANNEL", "develop")
    monkeypatch.setenv("CHANNELVAULT_BUILD", "cv-40.1-000000000000")
    config = {"update_channel": "auto"}
    monkeypatch.setattr(
        updates, "AppConfig", lambda: Mock(config={"application": config})
    )
    store = {}
    cache = Mock()
    cache.get_message_dict.side_effect = store.get
    cache.set_message.side_effect = lambda key, data, expire: store.update(
        {key: data}
    )
    monkeypatch.setattr(updates, "RedisArchivist", lambda: cache)
    workflows = {
        path: dict(
            path=path,
            id=104,
            head_sha=SHA,
            event="push",
            head_branch="develop",
            status="completed",
            conclusion="success",
            run_number=41,
            run_attempt=2,
        )
        for path in updates.WORKFLOWS
    }
    jobs = [
        dict(name=name, conclusion="success") for name in updates.REQUIRED_JOBS
    ]

    def github(url, *, params, **kwargs):
        if url.endswith("/commits/develop"):
            body = {"sha": SHA}
        elif url.endswith("/actions/runs"):
            assert params == {
                "branch": "develop",
                "event": "push",
                "head_sha": SHA,
            }
            body = {"workflow_runs": list(workflows.values())}
        else:
            assert url.endswith("/actions/runs/104/attempts/2/jobs")
            body = {"jobs": jobs}
        response = Mock(status_code=200)
        response.json.return_value = body
        return response

    monkeypatch.setattr(updates.requests, "get", Mock(side_effect=github))
    return config, workflows, jobs


def test_cached_result_is_bound_to_channel_and_installed_build(
    feed, monkeypatch
):
    config, _, _ = feed
    assert updates.update_status()["state"] == "unknown"
    updates.requests.get.assert_not_called()
    result = updates.update_status(refresh=True)
    assert (result["state"], result["version"], result["run"]) == (
        "ready",
        BUILD,
        104,
    )
    assert updates.update_status() == result
    config["update_channel"] = "main"
    assert updates.update_status()["state"] == "unknown"
    config["update_channel"] = "off"
    assert updates.update_status(refresh=True)["state"] == "off"
    assert updates.requests.get.call_count == 3
    config["update_channel"] = "auto"
    monkeypatch.setenv("CHANNELVAULT_BUILD", BUILD)
    assert updates.update_status()["state"] == "unknown"
    assert updates.update_status(refresh=True)["state"] == "current"
    monkeypatch.delenv("CHANNELVAULT_CHANNEL")
    assert updates.update_status()["channel"] == "main"


@pytest.mark.parametrize(
    "override,expected",
    [
        ({"event": "pull_request"}, "pending"),
        ({"head_branch": "main"}, "pending"),
        ({"head_sha": "b" * 40}, "pending"),
        ({"status": "in_progress", "conclusion": None}, "pending"),
        ({"conclusion": "cancelled"}, "failed"),
        ({"conclusion": "failure"}, "failed"),
    ],
)
def test_incomplete_build_evidence_never_advertises_an_image(
    feed, override, expected
):
    _, runs, _ = feed
    runs[updates.PUBLISH].update(override)
    result = updates.update_status(refresh=True)
    assert result["state"] == expected and "version" not in result


@pytest.mark.parametrize("missing", sorted(updates.REQUIRED_JOBS))
def test_skipped_publish_or_recovery_never_advertised(feed, missing):
    _, _, jobs = feed
    for job in jobs:
        if job["name"] == missing:
            job["conclusion"] = "skipped"
    assert updates.update_status(refresh=True)["state"] == "unverified"


def test_rate_limit_replaces_old_ready_notice(feed):
    assert updates.update_status(refresh=True)["state"] == "ready"
    updates.requests.get.side_effect = None
    updates.requests.get.return_value.status_code = 403
    assert updates.update_status(refresh=True)["state"] == "unavailable"
    assert "version" not in updates.update_status()


@pytest.mark.django_db
def test_check_requires_admin_and_reading_does_not_refresh(feed, settings):
    settings.TA_START = "0"
    client = APIClient()
    url = "/api/appsettings/updates/"
    user = Account.objects.create_user("viewer", "demo")
    client.force_authenticate(user)
    assert client.post(url).status_code == 403
    assert client.get(url).status_code == 403
    user.is_staff = True
    assert client.get(url).data["state"] == "unknown"
    updates.requests.get.assert_not_called()
    assert client.post(url).data["version"] == BUILD
    assert client.get(url).data["state"] == "ready"


def test_update_channel_cannot_be_an_arbitrary_url():
    serializer = AppConfigSerializer(
        data={"application": {"update_channel": "https://outside.invalid"}},
        partial=True,
    )
    assert not serializer.is_valid()
    assert "update_channel" in serializer.errors["application"]


@pytest.mark.django_db
def test_upgrade_adds_auto_once_and_preserves_admin_choice(
    monkeypatch, settings
):
    from copy import deepcopy

    from appsettings.src import config

    settings.TA_START = "0"
    saved = deepcopy(config.AppConfig.CONFIG_DEFAULTS)
    del saved["application"]["update_channel"]
    saved["application"]["enable_snapshot"] = False
    saved["downloads"]["limit_speed"] = 1500
    baseline = deepcopy(saved)
    index = Mock()
    index.get.side_effect = lambda: ({"_source": deepcopy(saved)}, 200)

    def write(document):
        saved.clear()
        saved.update(deepcopy(document))
        return {}, 200

    index.post.side_effect = write
    monkeypatch.setattr(config, "ElasticWrap", lambda path: index)
    config.AppConfig().add_new_defaults()
    baseline["application"]["update_channel"] = "auto"
    assert saved == baseline
    client = APIClient()
    payload = {"application": {"update_channel": "develop"}}
    client.force_authenticate(Account(name="viewer", pk=1))
    url = "/api/appsettings/config/"
    assert client.post(url, payload, format="json").status_code == 403
    assert saved == baseline
    client.force_authenticate(Account(name="operator", is_staff=True))
    assert client.post(url, payload, format="json").status_code == 200
    assert config.AppConfig().add_new_defaults() == []
    assert config.AppConfig().clear_old_keys() == []
    baseline["application"]["update_channel"] = "develop"
    assert saved == baseline
    assert client.get(url).data["application"]["update_channel"] == "develop"
    assert index.post.call_count == 2


@pytest.mark.parametrize("bad_response", [None, {}, {"sha": "invalid"}])
def test_unexpected_github_response_is_not_an_update(feed, bad_response):
    response = Mock(status_code=200)
    response.json.return_value = bad_response
    updates.requests.get.side_effect = [response]
    assert updates.update_status(refresh=True)["state"] == "unavailable"
    assert "version" not in updates.update_status()
