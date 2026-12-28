"""Test owner workflow entirely offline, including its write requests."""

import json
from unittest.mock import Mock

import pytest

from tools import merge_develop as merge


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    monkeypatch.setattr(
        merge.subprocess, "run", Mock(side_effect=AssertionError)
    )
    monkeypatch.setattr(merge.time, "sleep", Mock())


def row(head="head"):
    return dict(
        state="OPEN",
        number=19,
        headRefOid=head,
        reviewDecision="",
        mergeStateStatus="BLOCKED",
        mergeable="MERGEABLE",
        statusCheckRollup=[dict(name="lint", conclusion="SUCCESS")],
    )


@pytest.mark.parametrize(
    "change",
    [
        {"author": {"login": "app/dependabot"}},
        {"baseRefName": "main"},
        {"isCrossRepository": True},
        {"isDraft": True},
        {"headRefName": "main"},
    ],
)
def test_wrong_pr(monkeypatch, change):
    data = dict(
        row(),
        baseRefName="develop",
        author={"login": "JasonBaron"},
        isCrossRepository=False,
        isDraft=False,
        headRefName="topic",
    )
    monkeypatch.setattr(merge, "gh", lambda *_: json.dumps({**data, **change}))
    with pytest.raises(RuntimeError):
        merge.view(19)


def test_missing_pending_failed():
    data = row()
    assert merge.checks(data, {"compose", "lint"}) == ["compose"]
    data["statusCheckRollup"].append(dict(name="lint", conclusion=""))
    assert merge.checks(data, {"lint"}) == ["lint"]
    data["statusCheckRollup"][-1]["conclusion"] = "FAILURE"
    with pytest.raises(RuntimeError):
        merge.checks(data, {"lint"})


def test_owner_exception(monkeypatch):
    rules = [
        {"type": k, "ruleset_id": 1, "parameters": {}}
        for k in (
            "deletion",
            "non_fast_forward",
            "update",
            "pull_request",
            "required_status_checks",
        )
    ]
    rules[-1]["parameters"] = {
        "required_status_checks": [dict(context="lint", integration_id=15368)]
    }
    actors = [
        dict(actor_id=14809163, actor_type="User", bypass_mode="pull_request")
    ]
    runs = [
        dict(name=name, app={"id": app}, conclusion="success")
        for name, app in [
            ("lint", 15368),
            ("unit-tests", 15368),
            ("SonarCloud Code Analysis", 12526),
        ]
    ]
    api = {
        "rules/branches/develop": rules,
        "rulesets/1": dict(
            name="Owner-only merges to main and develop", bypass_actors=actors
        ),
        "commits/head/check-runs?per_page=100": {"check_runs": runs},
    }
    monkeypatch.setattr(merge, "api", api.__getitem__)
    required = {r["name"] for r in runs}
    with pytest.raises(RuntimeError):
        merge.owner_merge_flags(row(), required, False)
    assert merge.owner_merge_flags(row(), required, True) == ["--admin"]
    runs[0]["app"]["id"] = 1
    with pytest.raises(RuntimeError):
        merge.owner_merge_flags(row(), required, True)
    rules[-2]["parameters"]["required_approving_review_count"] = 1
    with pytest.raises(RuntimeError, match="Review policy"):
        merge.owner_merge_flags(row(), required, True)


def test_update_wait_pin(monkeypatch):
    updated = dict(row("updated"), mergeStateStatus="CLEAN")
    monkeypatch.setattr(
        merge,
        "view",
        Mock(side_effect=[row(), updated, dict(updated, state="MERGED")]),
    )
    api = Mock(
        side_effect=[
            {"commit": {"sha": "base"}},
            {"behind_by": 1},
            {},
            {"parents": [{"sha": "head"}, {"sha": "base"}]},
            {"commit": {"sha": "base"}},
            {"behind_by": 0},
            {"commit": {"sha": "base"}},
        ]
    )
    monkeypatch.setattr(merge, "api", api)
    gh = Mock()
    monkeypatch.setattr(merge, "gh", gh)
    merge.wait_for_merge(19, "head", {"lint"}, merge.time.monotonic() + 60)
    assert api.call_args_list[2].args[-1] == "expected_head_sha=head"
    assert gh.call_args.args[-2:] == ("--match-head-commit", "updated")


def test_changed_head(monkeypatch):
    monkeypatch.setattr(merge, "view", lambda _: row("different"))
    with pytest.raises(RuntimeError, match="changed"):
        merge.wait_for_merge(19, "head", {"lint"}, merge.time.monotonic() + 60)
