"""Civil-time windows. Only the process holding the hub lease drives dispatch."""

import json
import sqlite3
import subprocess
import threading
import time
from contextlib import closing
from datetime import datetime, timedelta
from types import SimpleNamespace
from zoneinfo import ZoneInfo

from . import operations as ops
from .store import Problem, config, connect, event, require, write


def spans(s, now, count=1):
    zone = ZoneInfo(s["zone"])
    first, last = map(datetime.fromisoformat, (s["start"], s["end"]))
    period = {"once": 0, "daily": 1, "weekly": 7}[s["repeat"]]
    local = datetime.fromtimestamp(now, zone)
    index = max(0, (local.date() - first.date()).days // period - 1) if period else 0
    for i in range(index, index + count + 5 if period else 1):
        delta = timedelta(days=i * period)
        a, b = first + delta, last + delta
        start, end = (int(d.replace(tzinfo=zone).timestamp()) for d in (a, b))
        # Skip nonexistent civil times. Ambiguous times use fold=0 only.
        if (
            end <= now
            or start >= end
            or any(
                datetime.fromtimestamp(ts, zone).replace(tzinfo=None) != d
                for ts, d in ((start, a), (end, b))
            )
        ):
            continue
        yield start, end
        count -= 1
        if not count:
            break


def active(db, task, now):
    s = db.execute(
        "SELECT * FROM schedules WHERE enabled=1 AND task=?", (task,)
    ).fetchone()
    if not s:
        return None
    span = next(spans(s, now), None)
    return (s, *span) if span and span[0] <= now else False


def allowed(db, task):
    return active(db, task, int(time.time())) is not False


def record(db, s, a, b, state):
    changed = db.execute(
        """INSERT INTO occurrences VALUES(?,?,?,?) ON CONFLICT(schedule,start)
        DO UPDATE SET status=excluded.status WHERE status LIKE 'waiting%' AND status<>excluded.status""",
        (s["id"], a, b, state),
    )
    if changed.rowcount and (state.startswith("waiting") or state == "missed"):
        event(
            db,
            "schedule.blocked",
            schedule=s["id"],
            task_id=s["task"],
            worker=s["worker"],
        )


def reserve(db, task, run=None):
    """Mark the occurrence in the same transaction as the offer/assignment."""
    window = active(db, task, int(time.time()))
    require(window is not False, "Schedule window closed.")
    end = policy = None
    if window:
        s, start, end = window
        policy = s["policy"]
        record(db, s, start, end, "reserved")
        if not run:
            db.execute(
                "UPDATE offers SET context=? WHERE plan=? AND state='pending'",
                (json.dumps({"expires": end}), task),
            )
    if run:
        db.execute(
            "INSERT INTO controls(run,deadline,policy) VALUES(?,?,?)",
            (run, end, policy),
        )


def validate_launch(db, args, t):
    if not hasattr(args, "occurrence"):
        return
    window = active(db, t["id"], int(time.time()))
    require(
        window
        and (window[0]["id"], window[1]) == args.occurrence
        and not config(db)["recovery"],
        "Schedule changed.",
    )
    require(
        not db.execute(
            "SELECT 1 FROM occurrences WHERE schedule=? AND start=? AND status NOT LIKE 'waiting%'",
            args.occurrence,
        ).fetchone(),
        "Occurrence consumed.",
    )


def command(db, a):
    from .workflow import current

    now = int(time.time())
    if a.action == "add":
        try:
            zone = ZoneInfo(a.zone)
            start, end = map(datetime.fromisoformat, (a.start, a.end))
            require(
                not start.tzinfo
                and not end.tzinfo
                and 2000 <= start.year <= end.year <= 9900
                and start < end
                and not start.microsecond
                and not end.microsecond,
                "Use ordered local ISO timestamps, whole seconds.",
            )
            require(
                a.repeat == "once"
                or end - start <= timedelta(days=1 if a.repeat == "daily" else 7),
                "Recurring window overlaps itself.",
            )
            require(
                a.repeat != "once" or end.replace(tzinfo=zone).timestamp() > now,
                "One-time window has ended.",
            )
            for d in (start, end):
                require(
                    datetime.fromtimestamp(
                        d.replace(tzinfo=zone).timestamp(), zone
                    ).replace(tzinfo=None)
                    == d,
                    "Nonexistent local time.",
                )
        except (KeyError, ValueError, OverflowError) as exc:
            raise Problem(
                "Use local ISO dates and an installed IANA time zone."
            ) from exc
        with write(db):
            if a.kind == "work":
                require(
                    a.task and a.worker and a.model and a.model.strip() and a.via,
                    "Specify task, worker, model and via.",
                )
                t = current(db, a.task, "approved", "paused", "changes")
                from .overnight import guard_start

                guard_start(db, a, t, a.worker, a.via)
                require(not t["decision"] and not t["stale"], "Resolve blockers first.")
                require(
                    not db.execute(
                        "SELECT 1 FROM schedules WHERE enabled=1 AND task=?", (a.task,)
                    ).fetchone(),
                    "Schedule conflict. Disable the existing task schedule first.",
                )
                if a.via == "managed":
                    require(
                        a.workspace and a.workspace.strip(),
                        "Provide the authorized Business workspace.",
                    )
                if a.via == "ssh":
                    require(
                        db.execute(
                            "SELECT 1 FROM members WHERE slot=? AND joined IS NOT NULL",
                            (a.worker,),
                        ).fetchone(),
                        "Pair the worker first.",
                    )
                    require(
                        t["worker"] in (None, a.worker),
                        "Use an explicit worker handoff first.",
                    )
                else:
                    require(
                        not db.execute(
                            "SELECT 1 FROM members WHERE slot=?", (a.worker,)
                        ).fetchone(),
                        "Use SSH for a paired worker.",
                    )
                ops.development(db, a.worker, a.task)
                require(
                    not a.context_events or a.via == "managed",
                    "Only managed turns have context events.",
                )
            else:
                require(
                    not any(
                        (
                            a.task,
                            a.worker,
                            a.via,
                            a.workspace,
                            a.model,
                            a.context_events,
                        )
                    ),
                    "Maintenance windows take no worker options.",
                )
            i = db.execute(
                """INSERT INTO schedules(kind,task,worker,model,via,workspace,start,end,zone,repeat,policy,checked)
             VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",
                (
                    a.kind,
                    a.task,
                    a.worker,
                    a.model,
                    a.via,
                    a.workspace,
                    a.start,
                    a.end,
                    a.zone,
                    a.repeat,
                    a.policy,
                    now,
                ),
            ).lastrowid
            if a.context_events:
                ops.save(db, f"context_events_{i}", True)
            event(db, "schedule.added", task_id=a.task, schedule=i, worker=a.worker)
    elif a.action == "disable":
        with write(db, recover=True):
            require(
                db.execute(
                    "UPDATE schedules SET enabled=0 WHERE id=? AND enabled=1", (a.id,)
                ).rowcount,
                "No such active schedule.",
            )
            from .relay import cancel

            offer = db.execute(
                """SELECT plan FROM offers JOIN schedules ON task=plan
                WHERE schedules.id=? AND offers.state='pending'""",
                (a.id,),
            ).fetchone()
            if offer:
                cancel(db, offer[0])
            event(db, "schedule.disabled", schedule=a.id)
    rows = []
    for s in db.execute("SELECT * FROM schedules ORDER BY id"):
        rows.append(
            dict(
                s,
                context_events=ops.setting(db, f"context_events_{s['id']}", False),
                upcoming=[
                    [
                        datetime.fromtimestamp(d, ZoneInfo(s["zone"])).isoformat()
                        for d in span
                    ]
                    for span in spans(s, now, 5)
                ]
                if s["enabled"]
                else [],
            )
        )
    return json.dumps(
        {
            "schedules": rows,
            "history": [
                dict(r)
                for r in db.execute(
                    "SELECT * FROM occurrences ORDER BY start DESC LIMIT 100"
                )
            ],
        },
        indent=2,
    )


def due(db, now):
    from . import relay, scheduler

    ready = []
    if not db.execute("SELECT 1 FROM schedules WHERE enabled=1 LIMIT 1").fetchone():
        return ready
    with write(db, recover=True):
        queue = {t["id"]: t for t in scheduler.board(db)}
        for s in db.execute("SELECT * FROM schedules WHERE enabled=1").fetchall():
            # A wake or a restart can cross several boundaries.
            since = min(now, s["checked"])
            boundary = False
            for a, b in spans(s, since, 1 + (now - since) // 86400 + 2):
                if a > now:
                    break
                old = db.execute(
                    "SELECT status FROM occurrences WHERE schedule=? AND start=?",
                    (s["id"], a),
                ).fetchone()
                t = queue.get(s["task"])
                if b <= now:
                    boundary = True
                    if t and t["state"] == "offered" and old and old[0] == "reserved":
                        offer = db.execute(
                            "SELECT context FROM offers WHERE plan=? AND state='pending'",
                            (t["id"],),
                        ).fetchone()
                        if offer and json.loads(offer[0] or "{}").get("expires") == b:
                            relay.cancel(db, t["id"])
                            # Recompute blockers before evaluating the next occurrence.
                            queue = {row["id"]: row for row in scheduler.board(db)}
                    record(db, s, a, b, "missed")
                    continue
                if old and not old[0].startswith("waiting"):
                    continue
                if s["kind"] != "work":
                    db.execute(
                        "INSERT OR IGNORE INTO triggers VALUES(?,?)",
                        (s["kind"], "schedule"),
                    )
                    record(db, s, a, b, "triggered")
                    continue
                if not t or t["state"] in scheduler.FINISHED:
                    db.execute("UPDATE schedules SET enabled=0 WHERE id=?", (s["id"],))
                    record(db, s, a, b, "finished")
                    continue
                try:
                    ops.check_stop(db, s["worker"])
                    require(not config(db)["recovery"], "Recovery hold.")
                    if t["state"] not in scheduler.READY:
                        record(db, s, a, b, "already active or in review")
                        continue
                    ops.gate(db, s["worker"], t["id"])
                    require(not t["reason"], t["reason"])
                    require(
                        not any(
                            other["worker"] == s["worker"]
                            and other["state"] in scheduler.BUSY
                            for other in queue.values()
                        ),
                        "Worker busy",
                    )
                except Problem as exc:
                    record(db, s, a, b, "waiting · " + str(exc))
                    continue
                ready.append((-t["priority"], s["id"], s, a, b))
            if boundary or now - since >= 30:
                db.execute("UPDATE schedules SET checked=? WHERE id=?", (now, s["id"]))
    return sorted(ready)


def tick(db):
    from . import relay, workflow

    now = int(time.time())
    for _, _, s, a, b in due(db, now):
        from . import policy

        if policy.isolated and s["via"] != "manual":
            continue
        args = SimpleNamespace(
            task=s["task"],
            worker=s["worker"],
            slot=s["worker"],
            model=s["model"],
            command="assign",
            managed=s["via"] == "managed",
            codex=s["via"] == "codex",
            cloud=None,
            occurrence=(s["id"], a),
        )
        try:
            if s["via"] == "ssh":
                relay.offer(db, args)
            else:
                run = workflow.start(db, args)
                if args.managed:
                    threading.Thread(
                        target=turn,
                        args=(
                            run,
                            s["workspace"],
                            ops.setting(db, f"context_events_{s['id']}", False),
                        ),
                        daemon=True,
                    ).start()
        except (Problem, OSError, subprocess.SubprocessError):
            with write(db, recover=True):
                record(db, s, a, b, "waiting · inspect eligibility or origin")


def turn(run, workspace, telemetry):
    from .access import actor

    actor.set("hub")
    from . import context, native

    with closing(connect()) as db:
        try:
            native.run(
                db,
                SimpleNamespace(run=run, workspace=workspace, context_events=telemetry),
            )
            context.maybe_advance(db)
        except (Problem, OSError, sqlite3.Error, subprocess.SubprocessError):
            with write(db, recover=True):
                event(db, "schedule.inspect", run=run)


def service(stop, kind):
    from . import reporting
    from .access import actor

    actor.set("hub")
    with closing(connect()) as db:
        last_seq = None
        while not stop.is_set():
            try:
                if kind == "context":
                    from .context import prepare
                    from .documents import generate

                    seq = db.execute(
                        "SELECT max(seq) FROM events WHERE plan IS NOT NULL OR action IN ('stop.requested','stop.cleared','context.flagged','context.resumed','recovery.approved','hub.started')"
                    ).fetchone()[0]
                    if seq != last_seq and db.execute("SELECT 1 FROM plans").fetchone():
                        last_seq = seq
                        generate(db)
                    prepare(db)
                elif kind == "connect":
                    from .connect.service import deliver

                    deliver(db)
                elif kind == "plugins":
                    try:
                        from .plugins import process

                        process(db)
                    except Exception:  # noqa: BLE001 - contain all extension failures
                        db.rollback()
                        print("Extension service needs attention.", flush=True)
                elif kind == "backup":
                    # Slow destination verification must not delay stop notifications.
                    from .backup import snapshot

                    if db.execute("""SELECT 1 FROM triggers WHERE kind='backup'
                        UNION ALL SELECT 1 FROM deliveries WHERE state='pending' LIMIT 1""").fetchone():
                        snapshot(db, automatic=True)
                elif kind == "delivery":
                    reporting.deliver(db)
                elif kind == "limits":
                    from . import overnight

                    overnight.enforce(db)
                    ops.enforce(db, int(time.time()))
                else:
                    tick(db)
                    from . import overnight

                    overnight.tick(db)
            except (
                Problem,
                OSError,
                sqlite3.Error,
                subprocess.SubprocessError,
                ValueError,
                KeyError,
            ) as exc:
                print("Operations need attention · " + type(exc).__name__, flush=True)
            stop.wait(2 if kind in ("delivery", "backup", "plugins") else 1)
