"""OpenAI's experimental Codex Cloud CLI. Never parse titles, prompts or stderr."""

import json
import os
import re
import subprocess
import tempfile
from pathlib import Path

from . import git
from .store import Problem, home, require


def invoke(*args, prompt=None, timeout=45):
    require(
        os.environ.get("CODEX_CLOUD_TASKS_MODE", "").lower() != "mock"
        and os.environ.get(
            "CODEX_CLOUD_TASKS_BASE_URL", "https://chatgpt.com/backend-api"
        )
        == "https://chatgpt.com/backend-api",
        "Use the official Codex Cloud service.",
    )
    # Avoid keeping arbitrarily large CLI output in memory on a phone.
    with tempfile.TemporaryFile() as stream:
        result = subprocess.run(
            ["codex", *args],
            input=prompt,
            stdout=stream,
            stderr=subprocess.DEVNULL,
            env=dict(os.environ, NO_COLOR="1"),
            check=False,
            timeout=timeout,
        )
        stream.seek(0)
        body = stream.read(8 * 1024 * 1024 + 1)
    require(
        len(body) <= 8 * 1024 * 1024,
        "Provider response too large. Inspect manually.",
    )
    return result.returncode, body


def output(*args, **opts):
    code, body = invoke(*args, **opts)
    require(
        code == 0,
        "Codex operation unavailable or ambiguous. Check the authorized profile.",
    )
    return body


def version():
    value = output("--version").decode().strip()
    require(
        re.fullmatch(r"codex-cli [0-9A-Za-z.+-]+", value), "Unsupported Codex version."
    )
    return value


def identifier(value):
    require(
        isinstance(value, str)
        and re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,191}", value),
        "Invalid provider identifier.",
    )
    return value


def probe(env):
    """Read-only checks. Listing an environment does not imply launch permission."""
    identifier(env)
    for command, tokens in (
        ("exec", ("--branch", "--env", "--attempts")),
        ("status", ("TASK_ID",)),
        ("diff", ("TASK_ID",)),
        ("list", ("--env", "--json")),
    ):
        help_text = output("cloud", command, "--help").decode()
        require(
            all(x in help_text for x in tokens),
            f"Installed Codex lacks cloud {command}.",
        )
    try:
        listing = json.loads(
            output("cloud", "list", "--env", env, "--limit", "1", "--json")
        )
    except ValueError:
        raise Problem("Unrecognized Cloud list response.") from None
    require(
        isinstance(listing, dict)
        and isinstance(listing.get("tasks"), list)
        and all(
            isinstance(t, dict) and t.get("environment_id") == env
            for t in listing["tasks"]
        ),
        "Unverified Cloud environment. Use the exact ID.",
    )


def launch(env, branch, brief):
    url = (
        output(
            "cloud",
            "exec",
            "--env",
            env,
            "--branch",
            branch,
            "--attempts",
            "1",
            "-",
            prompt=brief.encode(),
            timeout=120,
        )
        .decode()
        .strip()
    )
    prefix = "https://chatgpt.com/codex/tasks/"
    require(url.startswith(prefix), "Unrecognized launch response.")
    return identifier(url[len(prefix) :])


def status(ref):
    code, body = invoke("cloud", "status", identifier(ref))
    match = re.match(rb"\[(PENDING|READY|APPLIED|ERROR)\] ", body)
    require(
        match and code == (0 if match[1] == b"READY" else 1),
        "Cloud state unknown. Reconnect with sync or inspect the provider.",
    )
    return match[1].decode().lower()


def index_tree(repo, start, patch=None):
    """Build a tree without changing the real index, HEAD or any working files."""
    with tempfile.TemporaryDirectory() as tmp:
        env = dict(
            os.environ, GIT_INDEX_FILE=str(Path(tmp) / "index"), GIT_TERMINAL_PROMPT="0"
        )
        for key in ("GIT_DIR", "GIT_WORK_TREE", "GIT_COMMON_DIR"):
            env.pop(key, None)

        def run(*args, body=None):
            proc = subprocess.run(
                ["git", "-C", str(repo), *args],
                env=env,
                input=body,
                capture_output=True,
                timeout=90,
                check=False,
            )
            require(
                proc.returncode == 0,
                "Cannot verify the result tree against the assigned start commit.",
            )
            return proc.stdout

        run("read-tree", start)
        if patch is not None:
            require(
                patch.startswith(b"diff --git "),
                "No usable Cloud patch. Inspect manually.",
            )
            # --cached rejects path traversal. Never apply a provider patch to the checkout.
            run("apply", "--cached", "--whitespace=nowarn", "-", body=patch)
        else:
            run("add", "-A", "--", ".")
        tree = run("write-tree").decode().strip()
        require(
            tree != git.git(repo, "rev-parse", start + "^{tree}"),
            "No changed files. Inspect manually.",
        )
        return tree


def retrieve(job, repo):
    patch = output("cloud", "diff", identifier(job["cloud"]))
    tree = index_tree(repo, job["start"], patch)
    git.scope({"repo": repo}, job, job["start"], tree)
    folder = home()
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    require(
        folder.stat().st_uid == os.getuid() and not folder.stat().st_mode & 0o077,
        "Use private state storage.",
    )
    path = folder / (identifier(job["run"]) + "-" + tree + ".patch")
    if not path.exists():
        with path.open("xb") as stream:
            stream.write(patch)
    require(path.read_bytes() == patch, "Saved patch changed. Inspect manually.")
    return tree, str(path)
