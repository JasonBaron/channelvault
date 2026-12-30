"""Read public ChannelVault build evidence without deployment credentials."""

import os
import re
from datetime import datetime, timezone

import requests
from appsettings.src.config import AppConfig
from common.src.ta_redis import RedisArchivist

REPO = "JasonBaron/channelvault"
PUBLISH = ".github/workflows/channelvault-ghcr.yml"
WORKFLOWS = {
    PUBLISH,
    ".github/workflows/unit_tests.yml",
    ".github/workflows/pre_commit.yml",
    ".github/workflows/channelvault-security.yml",
}
REQUIRED_JOBS = {
    "publish",
    "Upgrade, restore, interrupt and roll back (manual)",
    "Upgrade, restore, interrupt and roll back (scheduled)",
}


def _get(path, **params):
    response = requests.get(
        f"https://api.github.com/repos/{REPO}/{path}",
        params=params,
        timeout=5,
        allow_redirects=False,
        headers={"Accept": "application/vnd.github+json"},
    )
    if response.status_code != 200:
        raise ValueError("GitHub unavailable")
    return response.json()


def _runs(channel, sha):
    """Only the latest push runs for this branch tip are relevant."""
    runs = {}
    data = _get("actions/runs", branch=channel, event="push", head_sha=sha)
    for run in data["workflow_runs"]:
        path = run["path"]
        if (
            path in WORKFLOWS
            and run["event"] == "push"
            and run["head_branch"] == channel
            and run["head_sha"] == sha
            and run["id"] > runs.get(path, {}).get("id", 0)
        ):
            runs[path] = run
    return runs


def _candidate(channel, installed):
    sha = _get(f"commits/{channel}")["sha"]
    if not re.fullmatch("[0-9a-f]{40}", sha):
        raise ValueError("Invalid commit")
    runs = _runs(channel, sha)
    if any(
        run["status"] == "completed" and run["conclusion"] != "success"
        for run in runs.values()
    ):
        return {"state": "failed"}
    if runs.keys() != WORKFLOWS or any(
        run["status"] != "completed" for run in runs.values()
    ):
        return {"state": "pending"}
    publish = runs[PUBLISH]
    run_id = int(publish["id"])
    attempt = int(publish["run_attempt"])
    jobs = _get(f"actions/runs/{run_id}/attempts/{attempt}/jobs")["jobs"]
    passed = {job["name"] for job in jobs if job["conclusion"] == "success"}
    if not REQUIRED_JOBS.issubset(passed):
        return {"state": "unverified"}
    version = f"cv-{int(publish['run_number'])}.{attempt}-{sha[:12]}"
    return {
        "state": "current" if installed == version else "ready",
        "version": version,
        "run": run_id,
    }


def update_status(refresh=False):
    """An override selects what to check. It never changes the image."""
    build = os.getenv("CHANNELVAULT_BUILD", "local")
    default = os.getenv("CHANNELVAULT_CHANNEL", "main")
    if default not in ("develop", "main"):
        default = "main"
    config = AppConfig().config["application"]
    choice = config.get("update_channel", "auto")
    channel = default if choice == "auto" else choice
    result = {"installed": build, "channel": channel, "default": default}
    if channel not in ("main", "develop"):
        return {**result, "state": "off"}
    key = f"channelvault:updates:{channel}:{build}"
    cache = RedisArchivist()
    if not refresh:
        return {
            **result,
            **(cache.get_message_dict(key) or {"state": "unknown"}),
        }
    try:
        status = _candidate(channel, build)
    except (requests.RequestException, ValueError, KeyError, TypeError):
        status = {"state": "unavailable"}
    status["checked"] = datetime.now(timezone.utc).isoformat()
    cache.set_message(key, status, expire=36 * 3600)
    return {**result, **status}
