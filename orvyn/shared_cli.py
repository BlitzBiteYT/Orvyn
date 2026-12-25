"""Shared Relay commands for owners and worker devices."""

import json
from pathlib import Path

from . import accounts, automation, relay, remote
from .store import config, online, require


def task_number(value):
    return int(value.removeprefix("T"))


def options(add):
    p = add("account", "Local Codex sign-in on this device, outside the viewer")
    p.add_argument("action", choices=["login", "device", "whoami", "logout", "usage"])
    p = add("accounts", "List members, enroll devices or manage reserve access")
    sub = p.add_subparsers(dest="action")
    sub.add_parser("list")
    sub.add_parser("local").add_argument("--workspace", required=True)
    pair = sub.add_parser("pair", help="Print the restricted authorized_keys line")
    pair.add_argument("slot", choices=accounts.SLOTS)
    pair.add_argument("--key", type=Path, required=True)
    pair.add_argument("--workspace", required=True)
    sub.add_parser("revoke").add_argument("slot", choices=(*accounts.SLOTS, "M01"))
    for action in ("activate", "standby"):
        q = sub.add_parser(action)
        q.set_defaults(slot="R01")
        q.add_argument("--reason", required=True)
    p = add("usage", "Request Codex window usage now")
    who = p.add_mutually_exclusive_group(required=True)
    who.add_argument("slot", nargs="?", choices=(*accounts.SLOTS, "M01"))
    who.add_argument("--all", action="store_true")
    p.add_argument("--timeout", type=int, default=15)
    p.add_argument("--json", action="store_true")
    for name in ("assign", "handoff", "cancel"):
        p = add(
            name,
            {
                "assign": "Offer approved work to a paired device",
                "handoff": "Offer a verified pause to a different worker",
                "cancel": "Withdraw a pending offer",
            }[name],
        )
        p.add_argument("task", type=lambda x: "next" if x == "next" else task_number(x))
        if name != "cancel":
            p.add_argument("slot", choices=accounts.SLOTS)
            p.add_argument("--model", required=True)
    add("doctor", "Read-only hub, tool and member diagnostics")
    p = add("remote", "Worker operations through a dedicated SSH key")
    p.add_argument("host", help="Trusted SSH alias in ~/.ssh/config")
    sub = p.add_subparsers(dest="action", required=True)
    automation.worker_options(sub)
    share = sub.add_parser(
        "share", help="Consent to share one dedicated Codex CLI session"
    )
    share.add_argument("--workspace", required=True)
    share.add_argument("--run", required=True)
    share.add_argument("--pane")
    share.add_argument("--socket", default="orvyn")
    for name in ("pair", "listen", "claim"):
        q = sub.add_parser(name)
        q.add_argument("--workspace", required=True)
        if name == "claim":
            q.add_argument("ticket")
    sub.add_parser("collaborate").add_argument("run")
    sub.add_parser("inbox")
    sub.add_parser("inspect")
    sub.add_parser("elevated")
    for name in ("checkpoint", "attach", "pause", "result"):
        q = sub.add_parser(name)
        q.add_argument("run")
        if name == "attach":
            q.add_argument(
                "--cloud", required=True, help="Operator-reported Cloud task reference"
            )
        if name in ("pause", "result"):
            q.add_argument("--stopped", required=True, action="store_true")
        if name == "pause":
            q.add_argument("--reason", required=True)
        if name in ("checkpoint", "result"):
            q.add_argument("sha")
        if name == "checkpoint":
            q.add_argument("--next", dest="next_step", required=True)
            q.add_argument("--summary", required=True)
        if name == "result":
            q.add_argument("--evidence", type=Path, required=True)


def local(args):
    if args.command == "remote":
        return remote.work(args)
    if args.action in ("whoami", "usage"):
        return json.dumps(accounts.inspect(usage=args.action == "usage"), indent=2)
    return accounts.login(args.action)


def owner(db, args):
    if args.command == "accounts":
        args.action = args.action or "list"
        if hasattr(args, "workspace"):
            require(
                args.workspace.strip() and args.workspace.isprintable(),
                "Specify a workspace name.",
            )
        return relay.manage(db, args)
    if args.command == "usage":
        rows = accounts.request_usage(db, args.slot, args.timeout)
        return json.dumps(rows, indent=2) if args.json else accounts.describe(rows)
    if args.command == "doctor":
        from .diagnostics import inspect

        info = {
            **inspect(),
            "online": online(db),
            "recovery": bool(config(db)["recovery"]),
            "accounts": accounts.roster(db),
            "cloud": "Use provider probe for explicit capability checks. No automatic sign-in or usage lookup.",
        }
        return json.dumps(info, indent=2)
    return relay.offer(db, args)
