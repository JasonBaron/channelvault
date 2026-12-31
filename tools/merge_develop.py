"""Preview or merge a reviewed sequence of owner PRs into develop using gh."""

import argparse
import json
import subprocess
import time

REPO = "JasonBaron/channelvault"
OWNER = REPO.split("/")[0]
BASE = "develop"
FIELDS = (
    "number,title,author,headRefOid,headRefName,baseRefName,isCrossRepository,"
    "isDraft,state,mergeStateStatus,mergeable,reviewDecision,statusCheckRollup"
)


def gh(*args):
    result = subprocess.run(
        ["gh", *args], capture_output=True, text=True, timeout=90
    )
    if result.returncode:
        raise RuntimeError(result.stderr.strip() or "GitHub CLI failed")
    return result.stdout.strip()


def api(path, *args):
    return json.loads(gh("api", f"repos/{REPO}/{path}", *args))


def view(number):
    row = json.loads(
        gh("pr", "view", str(number), "-R", REPO, "--json", FIELDS)
    )
    if (
        row["baseRefName"] != BASE
        or row["isCrossRepository"]
        or row["author"]["login"] != OWNER
        or row["headRefName"] in ("main", BASE)
        or row["isDraft"]
        or row["state"] not in ("OPEN", "MERGED")
    ):
        raise RuntimeError(f"#{number} is not a same-repo owner PR for {BASE}")
    return row


def checks(row, required):
    passed = set()
    waiting = set()
    for check in row["statusCheckRollup"]:
        name = check.get("name") or check.get("context")
        state = check.get("conclusion") or check.get("state") or "PENDING"
        if state in (
            "FAILURE",
            "CANCELLED",
            "TIMED_OUT",
            "ERROR",
            "ACTION_REQUIRED",
            "STALE",
            "STARTUP_FAILURE",
        ):
            raise RuntimeError(f"#{row['number']} stopped on {name} ({state})")
        if state == "SUCCESS":
            passed.add(name)
        elif state not in ("SKIPPED", "NEUTRAL"):
            waiting.add(name)
    return sorted(waiting | (required - passed))


def owner_merge_flags(row, required, enabled):
    """Allow the owner-only update exception after independently checking CI."""
    if row["mergeStateStatus"] != "BLOCKED":
        return []
    if not enabled:
        raise RuntimeError(
            "Blocked by policy. Review rules before using --owner-merge"
        )
    rules = api(f"rules/branches/{BASE}")
    known = {
        "deletion",
        "non_fast_forward",
        "pull_request",
        "update",
        "required_status_checks",
    }
    if {r["type"] for r in rules} != known or len(rules) != len(known):
        raise RuntimeError("Unexpected branch rules")
    by_type = {r["type"]: r for r in rules}
    policy = by_type["pull_request"]["parameters"]
    if (
        any(
            policy.get(k)
            for k in (
                "required_approving_review_count",
                "require_code_owner_review",
                "require_last_push_approval",
                "required_review_thread_resolution",
                "required_reviewers",
            )
        )
        or row["reviewDecision"]
    ):
        raise RuntimeError("Review policy requires manual verification")
    owner = api("rulesets/" + str(by_type["update"]["ruleset_id"]))
    actor = {
        "actor_id": 14809163,
        "actor_type": "User",
        "bypass_mode": "pull_request",
    }
    if (
        owner["bypass_actors"] != [actor]
        or owner["name"] != "Owner-only merges to main and develop"
    ):
        raise RuntimeError("Owner exception changed")
    policy = by_type["required_status_checks"]["parameters"]
    expected = {
        (item["context"], item["integration_id"])
        for item in policy["required_status_checks"]
    }
    expected.update(
        {("unit-tests", 15368), ("SonarCloud Code Analysis", 12526)}
    )
    results = api(f"commits/{row['headRefOid']}/check-runs?per_page=100")
    passed = {
        (run["name"], run["app"]["id"])
        for run in results["check_runs"]
        if run["conclusion"] == "success"
    }
    if not expected <= passed or required != {name for name, _ in expected}:
        raise RuntimeError(
            "Could not verify current checks and their providers"
        )
    print(
        f"#{row['number']} eligible for owner exception after checks",
        flush=True,
    )
    return ["--admin"]


def wait_for_merge(number, expected, required, deadline, owner_merge=False):
    update = None
    while time.monotonic() < deadline:
        row = view(number)
        if row["state"] == "MERGED":
            print(f"#{number} already merged")
            return
        head = row["headRefOid"]
        if update:
            if head == expected:
                time.sleep(10)
                continue
            parents = [p["sha"] for p in api(f"commits/{head}")["parents"]]
            if parents != [expected, update]:
                raise RuntimeError(
                    f"#{number} changed unexpectedly during update"
                )
            expected, update = head, None
        if head != expected:
            raise RuntimeError(f"#{number} changed since the initial review")
        if row["mergeable"] == "CONFLICTING" or row["reviewDecision"] in (
            "CHANGES_REQUESTED",
            "REVIEW_REQUIRED",
        ):
            raise RuntimeError(f"#{number} needs manual resolution or review")
        base = api(f"branches/{BASE}")["commit"]["sha"]
        if api(f"compare/{base}...{head}?per_page=1")["behind_by"]:
            print(f"#{number} updating from {BASE} at {base[:12]}", flush=True)
            api(
                f"pulls/{number}/update-branch",
                "-X",
                "PUT",
                "-f",
                f"expected_head_sha={head}",
            )
            update = base
            time.sleep(10)
            continue
        pending = checks(row, required)
        if not pending and row["mergeable"] == "MERGEABLE":
            flags = owner_merge_flags(row, required, owner_merge)
            if api(f"branches/{BASE}")["commit"]["sha"] != base:
                continue
            gh(
                "pr",
                "merge",
                str(number),
                "-R",
                REPO,
                "--merge",
                "--match-head-commit",
                head,
                *flags,
            )
            if view(number)["state"] != "MERGED":
                raise RuntimeError(
                    f"#{number} merge unconfirmed. Check GitHub before retrying"
                )
            print(f"#{number} merged at head {head[:12]}", flush=True)
            return
        print(
            f"#{number} waiting for {', '.join(pending) or 'mergeability'}",
            flush=True,
        )
        time.sleep(20)
    raise TimeoutError(
        f"#{number} timed out. Inspect the PR and rerun to resume"
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("numbers", type=int, nargs="+")
    parser.add_argument(
        "--apply",
        action="store_true",
        help="Update and merge in the supplied order",
    )
    parser.add_argument(
        "--owner-merge",
        action="store_true",
        help="Allow gh --admin for the owner-only update restriction after checks pass",
    )
    args = parser.parse_args()
    required = {
        item["context"]
        for rule in api(f"rules/branches/{BASE}")
        if rule["type"] == "required_status_checks"
        for item in rule["parameters"]["required_status_checks"]
    }
    if not required:
        raise RuntimeError("Could not verify required checks")
    required.update({"unit-tests", "SonarCloud Code Analysis"})
    plan = [view(n) for n in dict.fromkeys(args.numbers)]
    for row in plan:
        print(
            f"#{row['number']} {row['state']} {row['headRefOid'][:12]} {row['title']}",
            flush=True,
        )
        if (
            args.owner_merge
            and row["state"] == "OPEN"
            and row["mergeStateStatus"] == "BLOCKED"
            and not checks(row, required)
        ):
            owner_merge_flags(row, required, True)
    if not args.apply:
        print("Preview only. Add --apply to update, wait and merge.")
        return
    if gh("api", "user", "--jq", ".login") != OWNER:
        raise RuntimeError("Use the repository owner's GitHub CLI login")
    for row in plan:
        wait_for_merge(
            row["number"],
            row["headRefOid"],
            required,
            time.monotonic() + 3600,
            args.owner_merge,
        )


if __name__ == "__main__":
    try:
        main()
    except (RuntimeError, TimeoutError, subprocess.TimeoutExpired) as exc:
        raise SystemExit(str(exc)) from exc
