"""Read-only diagnostics: no provider traffic, sign-in, pulls or usage probes."""

import importlib.util
import platform
import shutil
import sqlite3
import subprocess
import sys

from . import __version__, policy


def inspect():
    tools = {
        name: bool(shutil.which(name))
        for name in (
            "git",
            "ssh",
            "ssh-keygen",
            "tmux",
            "codex",
            "ollama",
            "gh",
            "rclone",
            "termux-notification",
        )
    }
    from . import devrunner, providers

    terminal = (
        "not probed offline"
        if policy.isolated
        else providers.terminal_check() or "ready"
    )
    git_version = None
    if tools["git"]:
        try:
            argv = ["git", "--version"]
            p = subprocess.run(
                policy.runner(argv) if policy.isolated else argv,
                check=False,
                timeout=10,
                capture_output=True,
                text=True,
            )
            if not p.returncode:
                git_version = p.stdout.strip()[:100]
        except (OSError, subprocess.SubprocessError):
            pass
    return {
        "version": __version__,
        "python": sys.version.split()[0],
        "system": platform.system(),
        "machine": platform.machine(),
        "sqlite": sqlite3.sqlite_version,
        "git": git_version,
        "tools": tools,
        "tmux_terminal": terminal,
        "isolated_tools": devrunner.capabilities() if not policy.isolated else None,
        "offline_project": policy.isolated,
        "runner_filter": policy.supported(),
        "cryptography": bool(importlib.util.find_spec("cryptography")),
        "standalone": bool(getattr(sys, "frozen", False)),
        "provider_status": "untested; use explicit local models or provider probe",
    }
