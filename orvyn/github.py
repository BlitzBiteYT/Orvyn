"""Explicit read-only GitHub observations via the owner's authenticated gh CLI."""

import json
import re
import subprocess

from . import git, policy
from .store import Problem, require


def read(endpoint):
    require(not policy.isolated, "GitHub is disabled offline.")
    result = subprocess.run(
        ["gh", "api", "--hostname", "github.com", endpoint],
        check=False,
        capture_output=True,
        timeout=45,
    )
    require(
        result.returncode == 0,
        "GitHub unavailable. Check gh authentication and repository permissions.",
    )
    return json.loads(result.stdout)


def snapshot(cfg, t, number):
    remote = git.git(cfg["repo"], "remote", "get-url", "origin")
    match = re.fullmatch(
        r"(?:https://github\.com/|git@github\.com:|ssh://git@github\.com/)([\w.-]+/[\w.-]+?)(?:\.git)?/?",
        remote,
    )
    require(match and number > 0, "Use a github.com origin and positive PR number.")
    repo = match[1]
    try:
        pr = read(f"repos/{repo}/pulls/{number}")
        require(
            pr["number"] == number and pr["state"] == "open", "Expected an open PR."
        )
        for key, branch, sha in (
            ("head", t["branch"], t["checkpoint"]),
            ("base", cfg["target"], t["target_sha"]),
        ):
            ref = pr[key]
            require(
                ref["ref"] == branch
                and ref["sha"] == sha
                and ref["repo"]["full_name"].lower() == repo.lower(),
                "PR repository, branch or SHA changed.",
            )
        checks = []
        for sha in sorted({t["checkpoint"], t["candidate"]}):
            data = read(
                f"repos/{repo}/commits/{sha}/check-runs?filter=latest&per_page=100"
            )
            require(
                data["total_count"] == len(data["check_runs"]),
                "Incomplete GitHub checks. Import a full report.",
            )
            for run in data["check_runs"]:
                require(
                    run["head_sha"] == sha, "GitHub returned checks for another commit."
                )
                status = "pending"
                if run["status"] == "completed":
                    status = "pass" if run["conclusion"] == "success" else "fail"
                checks.append(
                    {
                        "name": run["name"],
                        "sha": sha,
                        "status": status,
                        "url": run["html_url"],
                        "id": run["id"],
                        "completed_at": run["completed_at"],
                    }
                )
        return {
            "pr": number,
            "source": t["checkpoint"],
            "target": t["target_sha"],
            "candidate": t["candidate"],
            "checks": sorted(checks, key=lambda r: r["id"]),
        }
    except (KeyError, TypeError, ValueError, AttributeError) as exc:
        raise Problem("Incomplete GitHub response. Inspect the PR and checks.") from exc
