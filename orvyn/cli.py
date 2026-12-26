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

from . import (
    __version__,
    access,
    automation,
    context,
    integration,
    local,
    ops_cli,
    policy,
    scheduler,
    shared_cli,
)
from . import workflow as wf
from .store import Problem, connect, home, require, serve, write


def parser():
    root = argparse.ArgumentParser(
        prog="orvyn", description="Owner-approved Relay and Parallel tasks"
    )
    root.add_argument("--version", action="version", version=__version__)
    commands = root.add_subparsers(dest="command", required=True)

    root.command_index = {}

    def add(name, summary):
        root.command_index[name] = summary
        return commands.add_parser(name, help=summary, description=summary)

    def target(p, attempt=True):
        p.add_argument(
            "--task", type=shared_cli.task_number, metavar="T1", help="Select a task"
        )
        if attempt:
            p.add_argument("--run", help="Exact attempt ID from status or inbox")
        return p

    from . import goals, insights
    from .connect import cli as cx

    cx.options(add)
    insights.options(add)
    goals.options(add)
    ops_cli.options(add)
    automation.options(add)
    p = add("mode", "Choose execution mode after draining the queue")
    p.add_argument("mode", choices=["relay", "parallel"])
    p.add_argument("--slots", type=int, choices=[2, 3, 4])
    p = add("priority", "Change a queued task's priority")
    p.add_argument("task", type=shared_cli.task_number)
    p.add_argument("value", type=int)
    p = target(add("major", "Hold inactive work for an owner decision"), False)
    p.add_argument("--reason", required=True)
    p = target(add("refresh", "Invalidate old evidence and adopt a new target"), False)
    p.add_argument("--target-sha", required=True)
    target(add("candidate", "Prepare the combined candidate without publishing"))
    p = target(add("ci", "Import a complete PR check snapshot"))
    ci = p.add_mutually_exclusive_group(required=True)
    ci.add_argument("--file", type=Path)
    ci.add_argument(
        "--local",
        type=Path,
        help="Offline JSON mapping of check names to approved argv arrays",
    )
    ci.add_argument("--pr", type=int, help="Read this PR and its checks with gh")
    p.add_argument(
        "--simulated", action="store_true", help="Only for a disposable local origin"
    )
    p = target(add("attach", "Record an operator-launched Cloud task"))
    p.add_argument("--cloud", required=True)
    local.options(add)
    p = add("init", "Register this checkout")
    p.add_argument("--target", default="main")
    p.add_argument(
        "--offline",
        action="store_true",
        help="Local Git, offline runners, no remote services",
    )
    p = add("simulate", "Run a disposable, network-disabled scenario")
    p.add_argument("--config", type=Path)
    p = add(
        "plugin", "Inspect, install, run or disable a versioned extension"
    ).add_subparsers(dest="action", required=True)
    p.add_parser("list")
    p.add_parser("inspect").add_argument("manifest", type=Path)
    install = p.add_parser("install")
    install.add_argument("manifest", type=Path)
    install.add_argument("--approve", required=True, metavar="SHA256")
    for op in ("run", "disable"):
        p.add_parser(op).add_argument("name")
    changes = add(
        "update", "Verify a signed release, apply or roll back"
    ).add_subparsers(dest="action", required=True)
    for op in ("check", "apply", "rollback"):
        p = changes.add_parser(op)
        if op != "rollback":
            p.add_argument("source")
            p.add_argument("--key", required=True, type=Path)
        if op == "apply":
            p.add_argument("--approve", required=True, metavar="MANIFEST_SHA256")
        elif op == "rollback":
            p.add_argument("--approve", required=True, action="store_true")
    add("hub", "Run the foreground hub until Ctrl+C")
    for name, summary in [
        ("status", "Inspect the hub and recovery state"),
        ("report", "Export private pilot evidence as JSON"),
    ]:
        p = add(name, summary)
        if name == "status":
            target(p, False)
            p.add_argument("--json", action="store_true")
    p = add("documents", "Refresh private project files and inspect conflicts")
    p.add_argument("--revision", type=int)
    p = add("plan", "Draft with M01 or import a plan")
    p.add_argument("goal")

    def author(p):
        source = p.add_mutually_exclusive_group()
        source.add_argument(
            "--file",
            type=Path,
            help="Import operator-authored text instead of using a model",
        )
        source.add_argument(
            "--model", help="Codex model or an installed Ollama name:tag offline"
        )

    author(p)
    from .documents import TEMPLATES

    templates = p.add_mutually_exclusive_group()
    templates.add_argument("--template", choices=TEMPLATES)
    templates.add_argument("--template-file", type=Path)
    p.add_argument(
        "--reference",
        action="append",
        type=Path,
        default=[],
        help="Include approved reference text or a binary file digest in this plan",
    )
    p.add_argument("--tasks", type=Path, help="Parallel task manifest")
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
    ap.add_parser("change").add_argument("decision", type=int)
    p = target(ap.add_parser("merge"))
    p.add_argument("--target-sha")
    p.add_argument("--candidate")
    p.add_argument("sha")
    p.add_argument("--target", required=True)
    target(add("brief", "Show the approved worker brief"), False)
    p = add("start", "Assign an approved task or resume a stopped attempt")
    pick = p.add_mutually_exclusive_group()
    pick.add_argument("--task", type=shared_cli.task_number)
    pick.add_argument(
        "--next",
        dest="task",
        action="store_const",
        const="next",
        help="Select highest priority ready task",
    )
    p.add_argument("--worker", choices=["W01", "W02", "W03", "W04"], default="W01")
    p.add_argument("--model", required=True)
    p.add_argument(
        "--no-daemon",
        action="store_true",
        help="Start an interactive Codex CLI without its shared server (requires CLI support)",
    )
    group = p.add_mutually_exclusive_group(required=True)
    group.add_argument(
        "--managed", action="store_true", help="Reserve an isolated App Server worktree"
    )
    group.add_argument(
        "--codex",
        action="store_true",
        help="Launch an authenticated local Codex TUI in tmux",
    )
    group.add_argument(
        "--cloud",
        metavar="RUN_ID",
        nargs="?",
        const="",
        help="Reserve a Cloud run in Parallel Mode or register an existing Relay run ID",
    )
    group.add_argument(
        "--ollama",
        action="store_true",
        help="Reserve an isolated local-model assignment",
    )
    group.add_argument(
        "--manual", action="store_true", help="Register an operator-managed local run"
    )
    p = add("watch", "Follow live Codex assignments read-only on localhost")
    from .live import SLOTS

    p.add_argument(
        "--codex", action="store_true", help="Follow interactive Codex sessions"
    )
    p.add_argument(
        "--terminal", action="store_true", help="Mirror explicit general tmux panes"
    )
    p.add_argument("--workers", nargs="+", choices=SLOTS)
    p.add_argument(
        "--attach",
        action="append",
        default=[],
        metavar="SLOT=%ID",
        help="Select a dedicated Codex pane for M01 or an active manual worker",
    )
    p.add_argument("panes", nargs="*", help="General mirror only, e.g. W01=%%0")
    p.add_argument(
        "--status-only",
        action="store_true",
        help="Show task metadata without terminal access",
    )
    p.add_argument("--port", type=int, default=8765)
    p.add_argument("--socket", default="orvyn")
    p.add_argument(
        "--files",
        action="append",
        default=[],
        metavar="COMMIT",
        help="Expose filtered source files from this trusted commit (repeat to compare)",
    )
    p.add_argument(
        "--record",
        action="append",
        default=[],
        metavar="SLOT",
        help="Consent to encrypted recording of this dedicated non-sensitive pane",
    )
    p.add_argument(
        "--playback",
        action="append",
        default=[],
        metavar="ID",
        help="Share a selected recording",
    )
    p.add_argument(
        "--share-timeline",
        action="store_true",
        help="Share sanitized session history including task and message routing",
    )
    p.add_argument(
        "--share-audit",
        action="store_true",
        help="Share event names, task IDs and timestamps",
    )
    p = add("inspect", "Local project history and Git summaries")
    p.add_argument("view", choices=["changes", "branches", "history"])
    p = add("recordings", "List recordings or permanently delete by ID")
    p.add_argument("--delete", metavar="ID")
    p = target(add("checkpoint", "Verify an already-pushed task commit"))
    p.add_argument("sha")
    p.add_argument("--next", dest="next_step", required=True)
    for name, description in [
        ("check", "Test the source checkpoint"),
        ("build", "Test the combined candidate"),
    ]:
        p = target(add(name, description))
        p.add_argument("--file", type=Path)
        p.add_argument("--sha", required=name == "build")
        p.add_argument("--outcome", choices=["pass", "fail"])
        p.add_argument("argv", nargs=argparse.REMAINDER)
    p = target(add("pause", "Confirm the attempt has stopped"))
    p.add_argument("--reason", required=True)
    p.add_argument("--stopped", action="store_true", required=True)
    p = add("recover", "Approve recovery after checking the provider")
    p.add_argument("--approve", action="store_true", required=True)
    p.add_argument("--run")
    p.add_argument("--outcome", choices=["running", "stopped", "finished"])
    target(add("submit", "End the run and request review")).add_argument(
        "--stopped", action="store_true", required=True
    )
    p = add("review", "Review the checkpoint with M01 or import a review")
    target(p)
    author(p)
    p.add_argument("--sha")
    target(add("complete", "Verify the approved commit was merged on origin"))
    add("demo", "Exercise the pilot with a temporary Git origin and scripted operator")
    shared_cli.options(add)
    p = add("workspace", "Serve private owner workspace on loopback")
    p.add_argument("--port", type=int, default=0)
    p.add_argument("--pin", action="store_true")
    for name in ("models", "presets", "approvals"):
        p = add(name, "Manage " + name + " in the owner workspace")
        p.add_argument(
            "action",
            nargs="?",
            default="list",
            choices={
                "models": ["list", "refresh", "set", "show"],
                "presets": ["list", "save", "apply", "delete"],
                "approvals": ["list", "review", "approve", "dispatch", "reject"],
            }[name],
        )
        p.add_argument("item", nargs="?")
        if name == "models":
            p.add_argument("--alternates", nargs="*")
            p.add_argument(
                "--locked", action=argparse.BooleanOptionalAction, default=None
            )
            p.add_argument("--budget", type=int)
            p.add_argument("--retry", type=int)
            for opt in ("model", "effort", "speed", "provider", "role"):
                p.add_argument("--" + opt)
    p = add("chat", "Discuss or plan with M01")
    p.add_argument(
        "--depth", choices=["Quick", "Standard", "Detailed"], default="Standard"
    )
    p.add_argument("--resume", type=int)
    p.add_argument("--attach", action="append", type=Path, default=[])
    p.add_argument("--plan", action="store_true")
    p.add_argument("message", nargs="*")
    p = add("collab", "Manage specialists, task threads, memory and conflicts")
    p.add_argument(
        "action",
        choices=[
            "overview",
            "disable-application",
            "enable-application",
            "disable-resolutions",
            "enable-resolutions",
            "specialist",
            "recommend",
            "thread",
            "ask",
            "reply",
            "resolve",
            "reopen",
            "cancel",
            "escalate",
            "board",
            "history",
            "memory",
            "remember",
            "forget",
            "issue",
            "revoke-inbox",
            "revoke-memory",
            "inspect",
            "overlap",
            "propose",
            "resolution",
            "review-resolution",
            "reject-resolution",
            "apply-resolution",
        ],
    )
    p.add_argument("number", type=int, nargs="?")
    p.add_argument("--task", type=shared_cli.task_number)
    p.add_argument(
        "--json", action="store_true", help="Read private fields as JSON from stdin"
    )
    add("task-inbox", "Send JSON to a private worker inbox").add_argument(
        "key", type=Path
    )
    return root


def describe(data):
    state = (
        ("HUB RUNNING" if data["offline"] else "ONLINE")
        if data["online"]
        else "OFFLINE"
    )
    lines = [
        f"ORVYN  ·  {data['mode'].upper()}  /  {state}",
        f"{data['repo']}  →  origin/{data['target']}",
    ]
    if data["offline"]:
        lines[1] = f"{data['repo']}  →  local/{data['target']} · OFFLINE"
    if data["recovery"]:
        lines.append(
            "RECOVERY HOLD  ·  Verify remote activity before orvyn recover --approve"
        )
    ops = data["operations"]
    if ops["stops"]:
        lines.append("EMERGENCY STOP · " + ", ".join(ops["stops"]))
    for c in ops["controls"]:
        lines.append(f"T{c['task']} {c['worker']} {c['reason'] or ''} · {c['status']}")
    lines.extend(ops["limits"])
    for item in ops["scheduled_waits"]:
        lines.append(f"T{item['task']} {item['worker']} · {item['status']}")
    for limit in ops["duration_limit"]:
        lines.append(f"{limit['scope']} duration cap · {limit['seconds']}s")
    lines.extend(context.lines(data["context"]))
    t = data["task"]
    if data["mode"] == "parallel":
        lines.append(
            f"{data['slots']} slots · {sum(x['state'] == 'done' for x in data['tasks'])}/{len(data['tasks'])} done"
        )
        for row in data["tasks"]:
            lines.append(scheduler.line(row))
            if row["reason"]:
                lines.append("  " + row["reason"])
            if row["run"] and row["state"] not in scheduler.FINISHED:
                lines.append("  " + row["run"])
        if data["tasks"] and not t:
            return "\n".join(lines)
    if not t:
        return "\n".join(lines + ["No tasks yet. Try orvyn plan."])
    lines.append(
        f"P{t['revision']} · T{t['id']}  /  {t['state'].upper()}  /  {t['goal']}"
    )
    for key in (
        "author",
        "base",
        "start",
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
        "workspace",
        "cloud",
        "target_sha",
        "candidate",
        "build_status",
        "ci_status",
        "decision",
        "proposal",
        "provider_job",
    ):
        if t.get(key):
            lines.append(f"{key:>12}  {t[key]}")
    if data.get("relay"):
        lines.append("Shared relay  " + json.dumps(data["relay"]))
    if t["state"] == "draft":
        lines.append(t["draft"])
    if t["source"] == "cloud" and t.get("cloud") and not t.get("provider_job"):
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
            ("sessions", "rowid"),
            ("session_runs", "rowid"),
            ("jobs", "rowid"),
            ("worker_evidence", "rowid"),
            ("plans", "id"),
            ("revisions", "id"),
            ("attempts", "created"),
            ("integrations", "id"),
            ("decisions", "id"),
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
    if name == "task-inbox":
        from .channel import send

        return json.dumps(send(a.key, json.load(sys.stdin)), indent=2)
    if name == "simulate":
        from .simulation import simulate

        return simulate(a.config)
    if name == "init" and a.offline:
        policy.activate()
        require(policy.supported(), "Offline mode requires working Linux libseccomp.")
    exists = (home() / "state.sqlite3").is_file()
    if not exists and name == "doctor":
        from .diagnostics import inspect

        return json.dumps(inspect(), indent=2)
    if exists and (
        name
        in ("account", "remote", "mobile", "verify-backup", "restore", "demo", "init")
        or name == "provider"
        and a.action == "probe"
    ):
        with closing(connect()):
            policy.guard(a)
    if name in ("account", "remote"):
        return shared_cli.local(a)
    if name == "provider" and a.action == "probe":
        return automation.probe(a)
    if name == "demo":
        from .demo import run

        return run()
    if (
        name in ("restore", "verify-backup", "mobile")
        or name == "backup"
        and a.action == "keygen"
    ):
        return ops_cli.standalone(a)
    with closing(connect(create=name == "init")) as db:
        policy.guard(a)
        message = access.local(db, a)
        if message:
            return message
        return dispatch(db, a)


def dispatch(db, a):
    if a.command == "goal":
        from .goals import command

        return command(db, a)
    policy.guard(a)
    name = a.command
    if name in ("connect", "skill", "team", "mcp", "automation"):
        from .connect.cli import command

        return command(db, a)
    if name in ("insights", "rates") or (
        name == "budget" and a.action in ("preview", "approve")
    ):
        from . import insights

        return insights.command(db, a)
    if name == "collab":
        from .collaboration import command

        return command(db, a)
    if name in ("workspace", "models", "presets", "approvals", "chat"):
        from .owner import command

        return command(db, a)
    if name == "local":
        return local.command(db, a)
    if name == "plugin":
        from .plugins import command as plugin

        return plugin(db, a)
    if name == "update":
        from .updates import command as update

        return update(db, a)
    if name == "provider":
        return automation.owner(db, a)
    if name == "context":
        return context.command(db, a)
    if name in ("accounts", "usage", "doctor", "assign", "handoff", "cancel"):
        return shared_cli.owner(db, a)
    if name == "mode":
        return scheduler.configure(db, a)
    if name == "priority":
        with write(db):
            t = wf.current(db, a.task, "approved")
            require(abs(a.value) <= 1000000, "Priority out of range.")
            wf.change(
                db,
                t,
                "priority.changed",
                priority=a.value,
                details={"priority": a.value},
            )
        return "Priority updated."
    if name == "major" or (name == "approve" and a.kind == "change"):
        return wf.major(db, a)
    if name == "refresh":
        return integration.refresh(db, a)
    if name == "candidate":
        return integration.prepare(db, a)
    if name in ("ci", "build"):
        return integration.record(db, a)
    if name == "attach":
        return wf.attach(db, a)
    if name == "init":
        return wf.initialize(db, a.target)
    if name == "hub":
        return serve(db)
    if name == "status":
        db.execute("BEGIN")
        data = wf.status(db, a.task)
        return json.dumps(data, indent=2) if a.json else describe(data)
    if name == "documents":
        from .documents import generate

        return json.dumps(generate(db, a.revision), indent=2)
    if name == "report":
        return report(db)
    if name == "plan":
        if not a.file:
            with context.manager(db):
                return wf.new_plan(db, a)
        return wf.new_plan(db, a)
    if name == "approve" and a.kind == "merge":
        return wf.approve_merge(db, a)
    if name in ("reject", "approve"):
        return wf.decide(db, a)
    if name == "brief":
        return wf.brief(db, wf.current(db, a.task))
    if name == "start":
        return wf.start(db, a)
    if name == "inspect":
        if a.view == "history":
            from .metrics import history

            return json.dumps(history(db, 7), indent=2)
        from .git import git
        from .store import config as read_config

        args = (
            ["branch", "--list", "--no-color"]
            if a.view == "branches"
            else ["diff", "--no-ext-diff", "--no-textconv", "--stat", "HEAD"]
        )
        return (
            display(git(read_config(db)["repo"], *args, local_only=True))
            or "No changes."
        )
    if name == "recordings":
        from .recording import delete, listing

        return delete(db, a.delete) if a.delete else json.dumps(listing(db), indent=2)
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
        return wf.submit(db, a)
    if name == "review":
        if not a.file:
            with context.manager(db, review=True):
                return wf.review(db, a)
        return wf.review(db, a)
    if name == "complete":
        return wf.complete(db, a)
    if name == "close":
        return wf.close_task(db, a)
    return ops_cli.command(db, a)


def display(value):
    # Render untrusted plan text, test output and review notes as plain text.
    return "".join(c for c in str(value) if c.isprintable() or c in "\n\t")


def command(argv):
    try:
        if argv in (["remote", "share", "--help"], ["remote", "share", "-h"]):
            argv = ["remote", "HOST", "share", "--help"]
        # Keep the original host-first syntax even for an alias named
        # "share". Only the sharing action accepts a named run argument.
        if argv[:2] == ["remote", "share"] and any(
            arg == "--run" or arg.startswith("--run=") for arg in argv[3:]
        ):
            argv = ["remote", argv[2], "share", *argv[3:]]
        args = parser().parse_args(argv)
        result = execute(args)
        if args.command in (
            "checkpoint",
            "clear-stop",
            "resolve",
            "pause",
            "submit",
            "recover",
            "close",
            "plan",
            "review",
            "complete",
        ) or (args.command == "provider" and args.action != "probe"):
            with closing(connect()) as db:
                warning = context.maybe_advance(db)
                if warning:
                    print("Context hold · " + display(warning), file=sys.stderr)
        if args.command in ("plan", "approve", "reject", "close", "complete"):
            from .documents import generate

            try:
                with closing(connect()) as db:
                    conflicts = generate(db)["conflicts"]
                if conflicts:
                    print(
                        "Preserved document edits. Inspect orvyn documents.",
                        file=sys.stderr,
                    )
            except (Problem, OSError, sqlite3.Error, ValueError, RecursionError):
                print(
                    "Decision saved. Inspect private files with orvyn documents.",
                    file=sys.stderr,
                )
        if result is not None:
            print(display(result))
        return 0
    except (
        Problem,
        OSError,
        sqlite3.Error,
        subprocess.SubprocessError,
        ValueError,
        RecursionError,
    ) as exc:
        print("Orvyn: " + display(exc), file=sys.stderr)
        return 1


def main():
    os.umask(0o077)
    from .reporting import take_credentials

    take_credentials()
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
            "!": "stop all",
            **{f"!{i}": f"stop W0{i}" for i in range(1, 5)},
            "s": "stop all",
            "?": "--help",
        }
        from . import menu

        section = None
        legacy = os.getenv("ORVYN_MENU") == "legacy"

        def pause_menu():
            if not legacy and sys.stdout.isatty() and os.getenv("TERM") != "dumb":
                action = input("Enter returns · ! Stop all › ").strip()
                if action in ("!", "!1", "!2", "!3", "!4"):
                    command(shlex.split(shortcuts[action]))

        while True:
            choice = menu.choice(shortcuts, section)
            if not legacy and not choice:
                section = None
                continue
            if not legacy and choice in tuple("123456789"):
                n = int(choice) - 1
                if not section:
                    section = list(menu.SECTIONS)[n]
                    continue
                if n >= len(menu.SECTIONS[section]):
                    continue
                choice = menu.action(menu.SECTIONS[section][n][1])
                if not choice:
                    pause_menu()
                    continue
                if choice.endswith("+"):
                    stem = choice[:-1]
                    try:
                        topic = (
                            stem.split() if stem == "remote share" else stem.split()[:1]
                        )
                        command([*topic, "--help"])
                    except SystemExit:
                        pass
                    more = input(
                        "Arguments · Enter cancels · . runs defaults\n orvyn "
                        + stem
                        + " › "
                    ).strip()
                    if not more:
                        continue
                    choice = (
                        more
                        if more in ("!", "!1", "!2", "!3", "!4")
                        else stem + (" " + more if more != "." else "")
                    )
                if choice == "hub" and "ONLINE" in menu.workspace():
                    choice = "status"
            if choice.startswith("?") and len(choice) > 1:
                query = choice[1:].strip().casefold()
                for name, summary in parser().command_index.items():
                    if query in (name + " " + summary).casefold():
                        print(name + " · " + summary)
                pause_menu()
                continue
            choice = choice.lower() if len(choice) == 1 else choice
            if choice == "w":
                choice = (
                    "stop " + input("Worker (W01–W04, R01, M01) › ").strip().upper()
                )
            if choice in ("q", "quit", "exit"):
                print(menu.leaving())
                return 0
            if not choice:
                continue
            try:
                command(shlex.split(shortcuts.get(choice, choice)))
            except (ValueError, SystemExit) as exc:
                if isinstance(exc, ValueError):
                    print(display(exc))
            pause_menu()
    except (KeyboardInterrupt, EOFError):
        return 130
