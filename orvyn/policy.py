"""Offline projects have no transition to connected mode or automatic synchronization."""

import os
import subprocess
import sys
from pathlib import Path

from .store import require

# A hub, forced command or CLI process serves one project only. Include all
# scheduler threads. The persistent source of truth is the project identity.
isolated = False
filtered = False


def local(cfg):
    return cfg["remote"].startswith("local:")


def runner(argv):
    if getattr(sys, "frozen", False):
        return [sys.executable, "--isolated-child", *argv]
    return [
        sys.executable,
        "-I",
        "-S",
        str(Path(__file__).with_name("sandbox.py")),
        *argv,
    ]


def supported():
    try:
        return (
            subprocess.run(
                runner([]), check=False, capture_output=True, timeout=15
            ).returncode
            == 0
        )
    except (OSError, subprocess.SubprocessError):
        return False


def environment():
    keep = (
        "PATH",
        "LANG",
        "LC_ALL",
        "PREFIX",
        "TMPDIR",
        "LD_LIBRARY_PATH",
        "ANDROID_ROOT",
        "ANDROID_DATA",
    )
    # A frozen helper shares its parent’s extracted runtime. Dropping this
    # metadata would unpack the whole executable again for every Git command.
    if getattr(sys, "frozen", False) and not filtered:
        keep += tuple(key for key in os.environ if key.startswith("_PYI_"))
    return {k: os.environ[k] for k in keep if k in os.environ} | {
        "HOME": "/nonexistent",
        "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_ALLOW_PROTOCOL": "",
        "GIT_NO_LAZY_FETCH": "1",
        "GIT_NO_REPLACE_OBJECTS": "1",
        "GIT_TERMINAL_PROMPT": "0",
        "GIT_PAGER": "cat",
        "PYTHONDONTWRITEBYTECODE": "1",
    }


def activate():
    global isolated
    isolated = True


def guard(a):
    if not isolated:
        return
    name = a.command
    # New commands must explicitly opt into the offline surface.
    allowed = name in {
        "goal",
        "insights",
        "connect",
        "skill",
        "team",
        "automation",
        "mcp",
        "rates",
        "stop",
        "clear-stop",
        "resolve",
        "permission",
        "lock",
        "budget",
        "schedule",
        "backup",
        "audit",
        "inbox",
        "health",
        "theme",
        "context",
        "mode",
        "priority",
        "major",
        "refresh",
        "candidate",
        "local",
        "plugin",
        "simulate",
        "hub",
        "status",
        "report",
        "documents",
        "plan",
        "reject",
        "close",
        "approve",
        "brief",
        "watch",
        "workspace",
        "collab",
        "chat",
        "approvals",
        "models",
        "presets",
        "recordings",
        "inspect",
        "checkpoint",
        "pause",
        "recover",
        "submit",
        "review",
        "complete",
        "doctor",
    }
    if name == "start":
        allowed = a.manual or a.ollama
    elif name == "schedule" and a.action == "add":
        allowed = a.via in (None, "manual")
    elif name in ("check", "build"):
        allowed = not a.file
    elif name == "ci":
        allowed = bool(a.local and not a.simulated)
    elif name == "backup" and a.action == "add":
        allowed = a.kind == "local"
    elif name == "notify":
        allowed = a.channel in ("terminal", "dashboard") or a.enable == "off"
    elif name in ("restore", "verify-backup"):
        allowed = not a.source.startswith("rclone:")
    elif name == "init":
        allowed = a.offline
    require(allowed, "Unavailable in offline mode.")
