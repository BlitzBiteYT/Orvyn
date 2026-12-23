"""Remote Git evidence. Never checkout, reset, merge or push an owner's branch."""

import json
import os
import subprocess
import tempfile
from contextlib import contextmanager
from pathlib import Path

from . import policy
from .scheduler import contains
from .store import Problem, home, require


def git(repo, *args, raw=False, local_only=False):
    env = dict(os.environ, GIT_TERMINAL_PROMPT="0", GIT_PAGER="cat")
    for key in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR"):
        env.pop(key, None)
    argv = ["git", "-C", str(repo), *args]
    if policy.isolated or local_only:
        env = policy.environment()
        argv = [
            "git",
            "-c",
            "core.hooksPath=/dev/null",
            "-c",
            "core.fsmonitor=false",
            "-c",
            "submodule.recurse=false",
            "-c",
            "protocol.allow=never",
            "-c",
            "commit.gpgSign=false",
            "-C",
            str(repo),
            *args,
        ]
        if policy.isolated and not policy.filtered:
            argv = policy.runner(argv)
    p = subprocess.run(
        argv,
        capture_output=True,
        check=False,
        env=env,
        timeout=90,
    )
    if p.returncode:
        raise Problem(
            f"Git {args[0]} failed. Check the checkout, history, branch and origin access."
        )
    if raw:
        return p.stdout
    return p.stdout.decode(errors="replace").strip()


def root():
    return Path(git(".", "rev-parse", "--show-toplevel")).resolve()


def remote_id(repo):
    if policy.isolated:
        return "local:" + git(
            repo, "rev-parse", "--verify", "refs/orvyn/project^{commit}"
        )
    # Bind projects to an origin without persisting URLs containing credentials.
    import hashlib

    return hashlib.sha256(git(repo, "remote", "get-url", "origin").encode()).hexdigest()


def head(cfg, branch):
    repo = cfg["repo"]
    require(
        remote_id(repo) == cfg["remote"],
        "Origin changed. Check the registered repository.",
    )
    ref = f"refs/heads/{branch}"
    if policy.local(cfg):
        return git(repo, "rev-parse", "--verify", ref + "^{commit}")
    # Compare the exact fetched ref with a second remote observation.
    # A locally cached object alone does not prove that origin still points to it.
    local = f"refs/orvyn/verified/{branch}"
    git(
        repo,
        "fetch",
        "--quiet",
        "--no-tags",
        "--no-write-fetch-head",
        "origin",
        f"+{ref}:{local}",
    )
    data = git(repo, "ls-remote", "--refs", "origin", ref).splitlines()
    require(
        len(data) == 1 and data[0].split()[1] == ref,
        f"Push branch {branch} to origin first.",
    )
    sha = data[0].split()[0]
    require(
        git(repo, "rev-parse", "--verify", local + "^{commit}") == sha,
        "Remote moved during verification. Retry.",
    )
    return sha


def ancestor(cfg, base, sha):
    try:
        git(cfg["repo"], "merge-base", "--is-ancestor", base, sha)
    except Problem:
        raise Problem(
            "History diverged or incomplete. Inspect both commits before continuing."
        ) from None


def verify(cfg, task):
    require(not task["stale"], "Target moved. Refresh the task.")
    sha = head(cfg, task["branch"])
    require(
        sha == task["checkpoint"],
        "Stale checkpoint. Record the new pushed head and repeat checks and review.",
    )
    require(
        head(cfg, cfg["target"]) == task["target_sha"],
        "Target moved. Refresh or replan against the current base.",
    )
    return sha


def clean_at(repo, sha):
    require(
        git(repo, "rev-parse", "HEAD") == sha
        and not git(repo, "status", "--porcelain"),
        "Check out the verified commit with a clean worktree first.",
    )


def delta(cfg, task):
    return git(
        cfg["repo"],
        "diff",
        "--no-ext-diff",
        "--no-textconv",
        task["base"],
        task["checkpoint"],
        "--",
    )


def scope(cfg, t, base, sha):
    roots = json.loads(t["paths"])
    if not roots:
        return
    # Include both sides of renames and preserve whitespace/newlines in names.
    names = git(
        cfg["repo"],
        "diff",
        "--name-only",
        "-z",
        "--no-renames",
        "--ignore-submodules=none",
        "--no-ext-diff",
        base,
        sha,
        "--",
        raw=True,
    )
    for name in names.split(b"\0"):
        if name:
            require(
                any(contains(root, name.decode("utf8")) for root in roots),
                "Changes outside the declared paths. Inspect the diff and revise or replan.",
            )


def checkpoint(cfg, t, branch, expected):
    sha = head(cfg, branch)
    require(sha == expected, "Checkpoint does not match assigned origin branch.")
    ancestor(cfg, t["checkpoint"] or t["base"], sha)
    require(
        t["verdict"] != "CHANGES" or sha != t["checkpoint"], "Push a revised commit."
    )
    scope(cfg, t, t["base"], sha)
    if policy.local(cfg):
        pin(cfg["repo"], sha)
    return sha


def pin(repo, sha):
    git(repo, "update-ref", f"refs/orvyn/checkpoints/{sha}", sha)


@contextmanager
def isolated(cfg, sha):
    with tempfile.TemporaryDirectory(prefix="check-", dir=home()) as folder:
        repo = str(Path(folder) / "checkout")
        git(cfg["repo"], "worktree", "add", "--detach", repo, sha)
        try:
            clean_at(repo, sha)
            yield repo
            clean_at(repo, sha)
        finally:
            git(cfg["repo"], "worktree", "remove", "--force", repo)


def candidate(cfg, t):
    repo = cfg["repo"]
    target, source = t["target_sha"], verify(cfg, t)
    scope(cfg, t, t["base"], source)
    common = git(repo, "merge-base", target, source)
    require(common != source, "Source already in target.")
    if common == target:
        sha = source
    else:
        tree = git(repo, "merge-tree", "--write-tree", target, source)
        sha = git(
            repo,
            "-c",
            "user.name=Orvyn",
            "-c",
            "user.email=pilot@example.invalid",
            "commit-tree",
            tree,
            "-p",
            target,
            "-p",
            source,
            "-m",
            f"Orvyn T{t['id']} candidate",
        )
    scope(cfg, t, target, sha)
    git(repo, "update-ref", f"refs/orvyn/candidates/{sha}", sha)
    return sha


def integrated(cfg, t):
    target = head(cfg, cfg["target"])
    if policy.local(cfg):
        expected = t["candidate"] if cfg["mode"] == "parallel" else t["approval"]
        require(
            target == expected and head(cfg, t["branch"]) == t["approval"],
            "Local target or source differs from the exact approved commit.",
        )
    ancestor(cfg, t["approval"], target)
    if cfg["mode"] == "parallel":
        require(head(cfg, t["branch"]) == t["approval"], "Source has moved.")
        if target != t["candidate"]:
            # GitHub's ordinary merge can differ in author, time and message.
            parents = git(cfg["repo"], "show", "-s", "--format=%P", target).split()
            require(
                parents == [t["target_sha"], t["approval"]]
                and git(cfg["repo"], "rev-parse", target + "^{tree}")
                == git(cfg["repo"], "rev-parse", t["candidate"] + "^{tree}"),
                "Merge does not match the tested tree and approved parents.",
            )
    return target


def audit_paths(db, cfg, task, sha):
    """Bound the private path listing. Skip sensitive or unrenderable names."""
    from .operations import setting

    if setting(db, "audit") != "detailed":
        return None
    raw = git(
        cfg["repo"],
        "diff",
        "--name-only",
        "-z",
        "--no-renames",
        task["base"],
        sha,
        raw=True,
    )
    result = []
    for value in raw.split(b"\0")[:100]:
        path = value.decode(errors="replace")
        if path:
            hidden = any(
                part in path.lower()
                for part in (
                    ".env",
                    "secret",
                    "credential",
                    "token",
                    "password",
                    "id_rsa",
                    "id_ed25519",
                    ".pem",
                    ".key",
                )
            )
            result.append(
                "[redacted]" if hidden or not path.isprintable() else path[:200]
            )
    return result
