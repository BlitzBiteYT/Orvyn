"""Owner CLI. No network command listener or daemon credentials."""

import argparse
import json
import os
import shlex
import sqlite3
import subprocess
import sys
from contextlib import closing
from pathlib import Path

from . import __version__, shared_cli
from . import workflow as wf
from .store import Problem, connect, serve


def parser():
    root = argparse.ArgumentParser(
        prog="orvyn", description="Shared Relay • one project, one active worker"
    )
    root.add_argument("--version", action="version", version=__version__)
    commands = root.add_subparsers(dest="command", required=True)

    def add(name, summary):
        return commands.add_parser(name, help=summary, description=summary)

    add("init", "Register this checkout").add_argument("--target", default="main")
    add("hub", "Run the foreground hub until Ctrl+C")
    for name, summary in [
        ("status", "Inspect the hub and recovery state"),
        ("report", "Export private pilot evidence as JSON"),
    ]:
        p = add(name, summary)
        if name == "status":
            p.add_argument("--json", action="store_true")
    p = add("plan", "Draft with Codex M01 or import a plan")
    p.add_argument("goal")

    def author(p):
        source = p.add_mutually_exclusive_group()
        source.add_argument(
            "--file",
            type=Path,
            help="Import operator-authored text instead of using Codex",
        )
        source.add_argument("--model", help="Override Codex model")

    author(p)
    for name, summary in [
        ("reject", "Reject the current draft"),
        ("close", "Close an inactive task without a merge"),
    ]:
        p = add(name, summary)
        p.add_argument("revision", type=int)
        p.add_argument("--reason", required=True)
    ap = add("approve", "Approve a specific plan or merge").add_subparsers(
        dest="kind", required=True
    )
    ap.add_parser("plan").add_argument("revision", type=int)
    p = ap.add_parser("merge")
    p.add_argument("sha")
    p.add_argument("--target", required=True)
    add("brief", "Show the approved worker brief")
    p = add("start", "Assign an approved task or resume a stopped attempt")
    p.add_argument("--worker", choices=["W01", "W02", "W03", "W04"], default="W01")
    p.add_argument("--model", required=True)
    group = p.add_mutually_exclusive_group(required=True)
    group.add_argument(
        "--codex",
        action="store_true",
        help="Launch an authenticated local Codex TUI in tmux",
    )
    group.add_argument(
        "--cloud",
        metavar="RUN_ID",
        help="Register an existing operator-launched Cloud run",
    )
    group.add_argument(
        "--manual", action="store_true", help="Register an operator-managed local run"
    )
    p = add("watch", "Mirror selected panes read-only on localhost")
    p.add_argument(
        "panes", nargs="*", help="W01=%%0 etc. Defaults to current local Codex pane."
    )
    p.add_argument(
        "--status-only",
        action="store_true",
        help="Show task metadata without terminal access",
    )
    p.add_argument("--port", type=int, default=8765)
    p.add_argument("--socket", default="orvyn")
    p = add("checkpoint", "Verify an already-pushed task commit")
    p.add_argument("sha")
    p.add_argument("--next", dest="next_step", required=True)
    p = add(
        "check", "Run trusted tests locally after -- or import evidence for a commit"
    )
    p.add_argument("--file", type=Path)
    p.add_argument("--sha")
    p.add_argument("--outcome", choices=["pass", "fail"])
    p.add_argument("argv", nargs=argparse.REMAINDER)
    p = add("pause", "Confirm the attempt has stopped")
    p.add_argument("--reason", required=True)
    p.add_argument("--stopped", action="store_true", required=True)
    p = add("recover", "Approve recovery after checking the provider")
    p.add_argument("--approve", action="store_true", required=True)
    p.add_argument("--run")
    p.add_argument("--outcome", choices=["running", "stopped"])
    add("submit", "End the run and request review").add_argument(
        "--stopped", action="store_true", required=True
    )
    p = add("review", "Review the checkpoint with M01 or import a review")
    author(p)
    p.add_argument("--sha")
    add("complete", "Verify the approved commit was merged on origin")
    add("demo", "Exercise the pilot with a temporary Git origin and scripted operator")
    shared_cli.options(add)
    return root


def describe(data):
    state = "ONLINE" if data["online"] else "OFFLINE"
    lines = [
        f"ORVYN  ·  RELAY  /  {state}",
        f"{data['repo']}  →  origin/{data['target']}",
    ]
    if data["recovery"]:
        lines.append(
            "RECOVERY HOLD  ·  Verify remote activity before orvyn recover --approve"
        )
    t = data["task"]
    if not t:
        return "\n".join(lines + ["No tasks yet. Try orvyn plan."])
    lines.append(f"P{t['id']} · T{t['id']}  /  {t['state'].upper()}  /  {t['goal']}")
    for key in (
        "author",
        "base",
        "branch",
        "worker",
        "model",
        "source",
        "attempt",
        "run",
        "pane",
        "checkpoint",
        "next_step",
        "result",
        "review",
        "approval",
    ):
        if t[key]:
            lines.append(f"{key:>12}  {t[key]}")
    if data.get("relay"):
        lines.append("Shared relay  " + json.dumps(data["relay"]))
    if t["state"] == "draft":
        lines.append(t["draft"])
    if t["source"] == "cloud":
        lines.append(
            "Operator-reported Cloud reference. Check the provider for live status."
        )
    if t["pane"]:
        lines.append(
            "Local pane detected"
            if data.get("pane_alive")
            else "Local pane absent or unknown"
        )
    return "\n".join(lines)


def report(db):
    db.execute("BEGIN")
    try:
        data = wf.status(db)
        for key, order in (
            ("plans", "id"),
            ("events", "seq"),
            ("checks", "id"),
            ("late_reports", "created"),
        ):
            data[key] = [
                dict(row) for row in db.execute(f"SELECT * FROM {key} ORDER BY {order}")
            ]
        return json.dumps(data, indent=2)
    finally:
        db.rollback()


def execute(a):
    name = a.command
    if name in ("account", "remote"):
        return shared_cli.local(a)
    if name == "demo":
        from .demo import run

        return run()
    with closing(connect(create=name == "init")) as db:
        if name in ("accounts", "usage", "doctor", "assign", "handoff", "cancel"):
            return shared_cli.owner(db, a)
        if name == "init":
            return wf.initialize(db, a.target)
        if name == "hub":
            return serve(db)
        if name == "status":
            data = wf.status(db)
            return json.dumps(data, indent=2) if a.json else describe(data)
        if name == "report":
            return report(db)
        if name == "plan":
            return wf.new_plan(db, a)
        if name == "approve" and a.kind == "merge":
            return wf.approve_merge(db, a)
        if name in ("reject", "approve"):
            return wf.decide(db, a)
        if name == "brief":
            return wf.brief(db)
        if name == "start":
            return wf.start(db, a)
        if name == "watch":
            from .viewer import serve_view

            return serve_view(db, a)
        if name == "checkpoint":
            return wf.checkpoint(db, a)
        if name == "check":
            return wf.record_check(db, a)
        if name == "pause":
            return wf.pause(db, a)
        if name == "recover":
            return wf.recover(db, a)
        if name == "submit":
            return wf.submit(db)
        if name == "review":
            return wf.review(db, a)
        if name == "complete":
            return wf.complete(db)
        if name == "close":
            return wf.close_task(db, a)


def display(value):
    # Render untrusted plan text, test output and review notes as plain text.
    return "".join(c for c in str(value) if c.isprintable() or c in "\n\t")


def command(argv):
    try:
        result = execute(parser().parse_args(argv))
        if result is not None:
            print(display(result))
        return 0
    except (
        Problem,
        OSError,
        sqlite3.Error,
        subprocess.SubprocessError,
        UnicodeError,
    ) as exc:
        print("Orvyn: " + display(exc), file=sys.stderr)
        return 1


def main():
    os.umask(0o077)
    try:
        if len(sys.argv) > 1:
            return command(sys.argv[1:])
        if not sys.stdin.isatty():
            parser().print_help()
            return 0
        shortcuts = {
            "1": "status",
            "2": "brief",
            "3": "hub",
            "4": "watch",
            "5": "demo",
            "6": "accounts",
            "7": "account login",
            "8": "usage --all",
            "9": "doctor",
            "?": "--help",
        }
        while True:
            print(
                "\n◈ ORVYN   /   Shared Relay\n1 Status     2 Brief     3 Hub\n4 Monitor    5 Demo      6 Accounts\n7 Sign in    8 Usage     9 Doctor\n? Commands\nType a subcommand or q to exit."
            )
            choice = input("orvyn › ").strip()
            if choice in ("q", "quit", "exit"):
                return 0
            if not choice:
                continue
            try:
                command(shlex.split(shortcuts.get(choice, choice)))
            except (ValueError, SystemExit) as exc:
                if isinstance(exc, ValueError):
                    print(display(exc))
    except (KeyboardInterrupt, EOFError):
        return 130
