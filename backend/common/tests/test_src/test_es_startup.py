"""Authenticated cluster readiness must survive a cold Elasticsearch start."""

from unittest.mock import Mock, call

import pytest
import requests
from config.management.commands import ta_connection as startup
from django.core.management.base import CommandError


@pytest.fixture
def clock(monkeypatch):
    now = 0

    def advance(seconds):
        nonlocal now
        now += seconds

    pause = Mock(side_effect=advance)
    monkeypatch.setattr(startup, "monotonic", lambda: now)
    monkeypatch.setattr(startup, "sleep", pause)
    return pause


@pytest.mark.parametrize("color", ["yellow", "green"])
def test_recovering_cluster(clock, monkeypatch, color):
    probe = Mock(
        side_effect=[
            requests.ConnectionError(),
            ({"error": "authentication unavailable"}, 401),
            ({"error": {"type": "unavailable_shards_exception"}}, 503),
            requests.Timeout(),
            ({"status": "red", "timed_out": False}, 200),
            ({"status": "yellow", "timed_out": True}, 200),
            ({"status": color, "timed_out": False}, 200),
        ]
    )
    monkeypatch.setattr(startup.ElasticWrap, "get", probe)
    startup.Command()._es_connection_check()
    assert clock.call_args_list == [call(5)] * 6
    assert probe.call_count == 7


@pytest.mark.parametrize(
    "reply",
    [
        ({}, 200),
        (None, 200),
        ({"status": "yellow"}, 200),
        ({"status": "green", "timed_out": False}, 503),
        ({"error": "sensitive detail"}, 403),
    ],
)
def test_unavailable_cluster_blocks_startup(clock, monkeypatch, reply, capsys):
    cmd = startup.Command()
    cmd.TIMEOUT = 12
    probe = Mock(return_value=reply)
    monkeypatch.setattr(startup.ElasticWrap, "get", probe)
    with pytest.raises(CommandError, match="not ready after 12s") as error:
        cmd._es_connection_check()
    assert clock.call_args_list == [call(5), call(5), call(2)]
    assert probe.call_args_list == [
        call(timeout=sec, print_error=False) for sec in (12, 7, 2)
    ]
    assert "sensitive" not in str(error.value) + capsys.readouterr().out


def test_slow_request_uses_whole_budget(clock, monkeypatch):
    def timeout(_self, **kwargs):
        clock(kwargs["timeout"])
        raise requests.Timeout("sensitive detail")

    monkeypatch.setattr(startup.ElasticWrap, "get", timeout)
    cmd = startup.Command()
    cmd.TIMEOUT = 10
    with pytest.raises(CommandError, match="Timeout"):
        cmd._es_connection_check()
    assert clock.call_args_list == [call(10), call(0)]
