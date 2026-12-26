"""Command surface for owner operations."""

import argparse
import json
import os
import secrets
import time
from pathlib import Path

from . import access, accounts, backup, windows
from . import operations as ops
from . import reporting as reports
from .shared_cli import task_number
from .store import event, require, write

WORKERS = ("W01", "W02", "W03", "W04")
SCOPES = ("hub", "project")


def options(add):
    def sub(name, description):
        return add(name, description).add_subparsers(dest="action", required=True)

    for name in ("stop", "clear-stop"):
        p = add(
            name,
            "Persist an emergency stop"
            if name == "stop"
            else "Clear only the named reconciled stop",
        )
        p.add_argument("scope", choices=("all", *accounts.SLOTS, "M01"))
        if name == "clear-stop":
            p.add_argument("--approve", required=True, action="store_true")
    p = add("resolve", "Accept a stopped attempt as a finished context handoff")
    p.add_argument("run")
    p.add_argument("--sha", required=True)
    p = add("permission", "Set project worker permissions")
    p.add_argument("worker", choices=accounts.SLOTS)
    p.add_argument("level", choices=("read-only", "development", "elevated"))
    p.add_argument("--task", type=task_number)
    p.add_argument(
        "--file",
        help="Share one reviewed literal path at the current immutable task commit",
    )
    p.add_argument("--priority", type=int)
    p.add_argument("--ttl", type=int, default=300)
    p = add("lock", "Optional shell unlock in addition to OS authentication")
    p.add_argument("action", choices=("set", "unlock", "now", "remove"))
    p.add_argument("--ttl", type=int, default=900)
    s = sub("device", "Manage mobile owner keys")
    s.add_parser("list")
    s.add_parser("revoke").add_argument("name")
    p = s.add_parser("pair")
    p.add_argument("name")
    p.add_argument("--key", type=Path, required=True)
    p.add_argument("--ttl", type=int, default=86400)
    p = add("mobile", "Submit a limited owner command over authenticated SSH")
    p.add_argument("host")
    p.add_argument("argv", nargs=argparse.REMAINDER)
    s = sub("budget", "Set caps or attest current cumulative API spending in cents")
    s.add_parser("list")
    from . import insights

    insights.reviews(s)
    for action in ("set", "clear", "spent"):
        p = s.add_parser(action)
        p.add_argument("scope", choices=SCOPES)
        if action == "set":
            for key in ("workers", "seconds", "usage", "cents"):
                p.add_argument("--" + key, type=int)
        if action == "spent":
            p.add_argument("cents", type=int)
    s = sub("schedule", "Civil-time dispatch or maintenance windows")
    s.add_parser("list")
    s.add_parser("disable").add_argument("id", type=int)
    p = s.add_parser("add")
    p.add_argument("kind", choices=("work", "backup", "report"))
    for k in ("start", "end", "zone"):
        p.add_argument("--" + k, required=True)
    p.add_argument("--repeat", choices=("once", "daily", "weekly"), default="once")
    p.add_argument("--policy", choices=("finish", "pause"), default="finish")
    p.add_argument("--task", type=task_number)
    p.add_argument("--worker", choices=WORKERS)
    p.add_argument("--model")
    p.add_argument("--via", choices=("ssh", "manual", "managed", "codex"))
    p.add_argument("--workspace")
    p.add_argument(
        "--context-events", action="store_true", help="Validated managed turns only"
    )
    s = sub("backup", "Encrypted snapshot policy and delivery history")
    s.add_parser("keygen")
    s.add_parser("list")
    p = s.add_parser("run")
    p.add_argument(
        "--private",
        action="store_true",
        help="Include owner drafts in a local-only encrypted snapshot under ORVYN_HOME/updates",
    )
    p.add_argument("--reason", choices=("manual", "pre-update"), default="manual")
    s.add_parser("completion").add_argument("enable", choices=("on", "off"))
    s.add_parser("remove").add_argument("name")
    p = s.add_parser("add")
    p.add_argument("name")
    p.add_argument("kind", choices=("local", "drive", "sftp"))
    p.add_argument("path")
    for name in ("verify-backup", "restore"):
        p = add(
            name,
            "Authenticate snapshot and check integrity"
            + (" before restoring to an empty home" if name == "restore" else ""),
        )
        p.add_argument("source")
        if name == "restore":
            p.add_argument("--approve", required=True, action="store_true")
    p = add("audit", "Read sanitized event history or select future detail")
    p.add_argument("--level", choices=("summary", "standard", "detailed"))
    p.add_argument("--after", type=int, default=0)
    p = add("inbox", "View grouped notices and delivery status")
    p.add_argument("--channel", choices=reports.CHANNELS, default="terminal")
    p = add("notify", "Route a project event")
    p.add_argument("channel", choices=reports.CHANNELS)
    p.add_argument("topic", choices=reports.TOPICS)
    p.add_argument("enable", choices=("on", "off"))
    p = add("health", "Project report and scoring policy")
    p.add_argument("--days", type=int, default=30)
    p.add_argument("--history", action="store_true")
    p.add_argument("--policy", type=Path)
    p.add_argument("--quality", type=Path)
    s = sub("theme", "Data-only terminal and dashboard palette")
    for name in ("import", "export"):
        s.add_parser(name).add_argument("file", type=Path)
    for name in ("use", "edit", "preview"):
        p = s.add_parser(name)
        p.add_argument("--preset", choices=reports.PRESETS)
        for k in reports.PRESETS["night"]:
            p.add_argument("--" + k)


def budget(db, a):
    if a.action != "list":
        with write(db):
            if a.action == "set":
                fields = {
                    k: getattr(a, k) for k in ("workers", "seconds", "usage", "cents")
                }
                require(
                    any(v is not None for v in fields.values())
                    and all(
                        v is None or 1 <= v <= limit
                        for v, limit in zip(fields.values(), (4, 31536000, 100, 10**12))
                    ),
                    "Use positive caps, up to 4 workers and 100% usage.",
                )
                db.execute(
                    "INSERT OR REPLACE INTO budgets VALUES(?,?,?,?,?)",
                    (a.scope, *fields.values()),
                )
                event(db, "budget.set", scope=a.scope, **fields)
            elif a.action == "spent":
                require(0 <= a.cents <= 10**12, "Invalid API cents.")
                db.execute(
                    "INSERT OR REPLACE INTO spending VALUES(?,?,?)",
                    (a.scope, a.cents, int(time.time())),
                )
                event(db, "budget.spent", scope=a.scope, cents=a.cents)
            else:
                db.execute("DELETE FROM budgets WHERE scope=?", (a.scope,))
                event(db, "budget.cleared", scope=a.scope)
    return json.dumps(
        {
            "caps": [dict(r) for r in db.execute("SELECT * FROM budgets")],
            "spending": [dict(r) for r in db.execute("SELECT * FROM spending")],
            "waiting": {w: list(ops.limits(db, w)) for w in accounts.SLOTS},
        },
        indent=2,
    )


def health(db, a):
    from .workflow import text_file

    require(1 <= a.days <= 3650, "Choose 1–3650 days.")
    if a.policy or a.quality:
        with write(db):
            if a.policy:
                p = json.loads(text_file(a.policy))
                require(
                    type(p) == dict
                    and p.keys() == reports.DEFAULT.keys()
                    and type(p["weights"]) == dict
                    and p["weights"]
                    and all(
                        k in reports.SIGNALS and type(v) == int and 1 <= v <= 1000
                        for k, v in p["weights"].items()
                    )
                    and type(p["required"]) == list
                    and all(type(k) == str and k in p["weights"] for k in p["required"])
                    and type(p["threshold"]) == int
                    and 0 <= p["threshold"] <= 100,
                    "Invalid score policy.",
                )
                ops.save(db, "score", p)
            if a.quality:
                q = json.loads(text_file(a.quality))
                require(type(q) == dict, "Invalid quality metrics.")
                revision = db.execute(
                    "SELECT max(id) FROM revisions WHERE state='approved'"
                ).fetchone()[0]
                documents = q.pop("documents", None)
                if documents is not None:
                    from .scheduler import path

                    require(
                        revision
                        and type(documents) == dict
                        and 1 <= len(documents) <= 100
                        and "docs" not in q
                        and all(
                            path(k) == k
                            and len(k) <= 256
                            and (v is None or type(v) == int and 1 <= v <= revision)
                            for k, v in documents.items()
                        ),
                        "Supply required document paths and revision numbers or null.",
                    )
                    q["docs"] = round(
                        100
                        * sum(v == revision for v in documents.values())
                        / len(documents),
                        2,
                    )
                require(
                    type(q) == dict
                    and set(q)
                    <= {
                        "docs",
                        "defects",
                        "coverage",
                        "overdue",
                        "critical",
                        "major",
                        "minor",
                    }
                    and all(
                        (type(v) == int or (k == "docs" and documents is not None))
                        and 0
                        <= v
                        <= (100 if k in ("docs", "defects", "coverage") else 1000000)
                        for k, v in q.items()
                    ),
                    "Invalid quality metrics.",
                )
                if documents:
                    q["documents"] = documents
                ops.save(
                    db, "quality", dict(q, revision=revision, observed=int(time.time()))
                )
            event(db, "health.configured")
    if a.history:
        return json.dumps(
            [
                json.loads(r[0])
                for r in db.execute(
                    "SELECT body FROM reports ORDER BY id DESC LIMIT 20"
                )
            ],
            indent=2,
        )
    db.execute("BEGIN")
    return json.dumps(reports.health(db, a.days), indent=2)


def command(db, a):
    name = a.command
    if name in ("stop", "clear-stop"):
        return ops.emergency(db, a.scope, name == "clear-stop")
    if name == "resolve":
        from . import git, workflow
        from .store import config

        t = db.execute(
            "SELECT * FROM plans WHERE run=? AND state='paused'", (a.run,)
        ).fetchone()
        cfg = config(db)
        require(
            t and t["checkpoint"] == a.sha and git.verify(cfg, t) == a.sha,
            "Confirm the exact paused checkpoint.",
        )
        with workflow.commit(db, cfg, t):
            ops.check_stop(db, t["worker"])
            require(
                db.execute(
                    """UPDATE controls SET incomplete=0,pause=NULL WHERE run=? AND incomplete=1
              AND EXISTS(SELECT 1 FROM session_runs WHERE run=? AND checkpoint=?)""",
                    (a.run, a.run, a.sha),
                ).rowcount,
                "No pending verified handoff.",
            )
            event(db, "handoff.resolved", task_id=t["id"], sha=a.sha)
        return "Handoff resolved. Review and merge remain separate."
    if name == "audit":
        if a.level:
            with write(db):
                ops.save(db, "audit", a.level)
                event(db, "audit.changed", level=a.level)
        return json.dumps(
            [
                dict(r, detail=json.loads(r["detail"]))
                for r in db.execute(
                    """SELECT seq,created,actor,plan,action,detail
            FROM events JOIN audit USING(seq) WHERE seq>? ORDER BY seq LIMIT 1000""",
                    (a.after,),
                )
            ],
            indent=2,
        )
    if name == "notify":
        with write(db):
            db.execute(
                "INSERT OR REPLACE INTO routes VALUES(?,?,?)",
                (a.channel, a.topic, a.enable == "on"),
            )
            if a.enable == "off":
                db.execute(
                    "UPDATE notices SET state='disabled' WHERE channel=? AND topic=? AND state='pending'",
                    (a.channel, a.topic),
                )
            event(db, "notification.changed")
        return "Notification route updated."
    if name == "inbox":
        return json.dumps(reports.inbox(db, a.channel), indent=2)
    return {
        "health": health,
        "device": access.manage,
        "permission": access.grant,
        "schedule": windows.command,
        "theme": reports.theme,
        "budget": budget,
        "backup": backup.command,
    }[name](db, a)


def standalone(a):
    if a.command == "mobile":
        from .remote import connection

        with connection(a.host, mobile=True) as send:
            return send("control", argv=a.argv)
    if a.command == "backup":
        with backup.key_path().open("xb") as stream:
            stream.write(secrets.token_bytes(32))
            stream.flush()
            os.fsync(stream.fileno())
        return "Recovery key created. Keep an independent private copy."
    return backup.restore(a)
