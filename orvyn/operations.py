"""Transactional execution policy for owners, paired workers and the scheduler."""

import json
import subprocess
import time

from .store import Problem, config, event, require, tasks, write

ACTIVE = ("launching", "running", "reporting")


def setting(db, name, default=None):
    row = db.execute("SELECT value FROM settings WHERE name=?", (name,)).fetchone()
    return json.loads(row[0]) if row else default


def save(db, name, value):
    db.execute("INSERT OR REPLACE INTO settings VALUES(?,?)", (name, json.dumps(value)))


def stopped(db, worker=None):
    return db.execute(
        "SELECT scope FROM stops WHERE scope IN ('all',?) ORDER BY scope DESC LIMIT 1",
        (worker,),
    ).fetchone()


def check_stop(db, worker=None):
    from .connect.teams import running

    running(db)
    hold = stopped(db, worker)
    require(not hold, f"Emergency stop · {hold[0]}" if hold else "")


def permission(db, worker):
    return db.execute("SELECT * FROM permissions WHERE worker=?", (worker,)).fetchone()


def development(db, worker, task=None):
    p = permission(db, worker)
    require(
        not p or (p["level"] == "development" and p["task"] in (None, task)),
        "Development permission required for this task.",
    )


def limits(db, worker=None, reserved=False):
    now = int(time.time())
    busy = db.execute(
        "SELECT count(*) FROM plans WHERE state IN ('running','offered','launching','reporting')"
    ).fetchone()[0]
    for b in db.execute("SELECT * FROM budgets ORDER BY scope"):
        prefix = b["scope"] + " budget · "
        if b["workers"] and busy + (not reserved) > b["workers"]:
            yield prefix + "worker capacity"
        if b["usage"] and worker:
            m = db.execute("SELECT * FROM members WHERE slot=?", (worker,)).fetchone()
            readings = json.loads(m["reading"] or "[]") if m else []
            if (
                not readings
                or m["error"]
                or not m["observed"]
                or not 0 <= now - m["observed"] < 300
                or any(r["reset"] is not None and r["reset"] <= now for r in readings)
            ):
                yield prefix + "request fresh usage for " + worker
            elif max(r["used"] for r in readings) >= b["usage"]:
                yield prefix + "usage threshold"
        if b["cents"] is not None:
            meter = db.execute(
                "SELECT * FROM spending WHERE scope=?", (b["scope"],)
            ).fetchone()
            if not meter or not 0 <= now - meter["observed"] < 300:
                yield prefix + "request fresh API spending"
            elif meter["cents"] >= b["cents"]:
                yield prefix + "API spending cap"


def gate(db, worker, task=None, *, reserved=False, run=None):
    from .windows import allowed

    check_stop(db, worker)
    require(not config(db)["recovery"], "Recovery hold.")
    development(db, worker, task)
    if task:
        require(allowed(db, task), "Outside schedule window.")
        require(
            not exhausted(db, task), "Repair limit reached. Owner decision required."
        )
    if run:
        ctrl = db.execute("SELECT * FROM controls WHERE run=?", (run,)).fetchone()
        duration = db.execute(
            """SELECT 1 FROM attempts a JOIN budgets b
            ON b.seconds IS NOT NULL WHERE a.run=? AND strftime('%s',a.created)+b.seconds<=?""",
            (run, time.time()),
        ).fetchone()
        require(not duration, "Duration budget reached.")
        require(
            not ctrl
            or not (
                ctrl["pause"] or ctrl["deadline"] and ctrl["deadline"] <= time.time()
            ),
            "Attempt on hold.",
        )
    reason = next(limits(db, worker, reserved), None)
    if reason:
        raise Problem(reason)


def exhausted(db, task):
    return db.execute(
        "SELECT 1 FROM repairs WHERE task=? AND failures>=4", (task,)
    ).fetchone()


def failed(db, t):
    db.execute(
        """INSERT INTO repairs VALUES(?,1) ON CONFLICT(task)
                 DO UPDATE SET failures=min(4,failures+1)""",
        (t["id"],),
    )
    if exhausted(db, t["id"]):
        event(db, "repairs.exhausted", task_id=t["id"])


def restrict(db, t, reason):
    db.execute(
        "UPDATE controls SET pause=?,incomplete=1 WHERE run=?", (reason, t["run"])
    )
    db.execute("UPDATE plans SET version=version+1 WHERE id=?", (t["id"],))
    if reason != "checkpoint":
        db.execute(
            """UPDATE jobs SET cancel=1,sequence=sequence+1 WHERE run=?
                   AND state NOT IN ('failed','stopped','interrupted','verified')""",
            (t["run"],),
        )
    event(db, "pause.requested", task_id=t["id"], worker=t["worker"], state=reason)


def interrupt(t):
    from . import providers

    if t["source"] == "tmux" and providers.pane_alive(t["pane"], t["run"]):
        try:
            providers.tmux("send-keys", "-t", t["pane"], "C-c")
        except (OSError, subprocess.SubprocessError):
            pass  # never infer stopped from a local interrupt


def emergency(db, scope, clear=False):
    from .relay import cancel

    active = []
    with write(db, admin=True):
        config(db)
        active = [
            t
            for t in tasks(db)
            if t["state"] in ACTIVE and scope in ("all", t["worker"])
        ]
        if clear:
            require(not active, "Confirm affected runs stopped or finished first.")
            require(
                db.execute("DELETE FROM stops WHERE scope=?", (scope,)).rowcount,
                "No such stop.",
            )
            event(db, "stop.cleared", worker=scope)
        else:
            db.execute(
                "INSERT OR IGNORE INTO stops VALUES(?,?)", (scope, int(time.time()))
            )
            db.execute("UPDATE cx_team SET revision=revision+1")
            db.execute(
                "UPDATE cx_ops SET state='cancelled',reference=NULL WHERE state='queued'"
            )
            # Revocation survives a fast clear between supervisor heartbeats.
            db.execute(
                """UPDATE dev_runs SET state='revoked' WHERE state='running'
                       AND (?='all' OR revision IN (SELECT id FROM dev_revisions
                       WHERE CASE WHEN json_valid(source) THEN json_extract(source,'$.worker')=? ELSE 1 END))""",
                (scope, scope),
            )
            from . import goals

            g = goals.latest(db)
            if (
                g
                and g["state"] in goals.ACTIVE
                and (
                    scope == "all"
                    or any(
                        m["worker"] == scope
                        for m in json.loads(g["body"])["plan"]["milestones"]
                    )
                )
            ):
                goals.interrupt(db, g, "paused", "Emergency stop")
            event(db, "stop.requested", worker=scope)
            for o in db.execute(
                "SELECT * FROM offers WHERE state='pending'"
            ).fetchall():
                if scope in ("all", o["worker"]):
                    cancel(db, o["plan"])
            for t in active:
                restrict(db, t, "emergency")
    if not clear:
        for t in active:
            interrupt(t)
    return json.dumps(status(db), indent=2)


def status(db):
    from .accounts import SLOTS
    from .context import held

    stops = [r[0] for r in db.execute("SELECT scope FROM stops ORDER BY scope")]
    controls = []
    rows = db.execute("""SELECT p.id,p.worker,p.state,p.uncertain,c.pause,c.incomplete,
        p.source,j.state job,j.observed,j.cancel,m.last_seen,
        EXISTS(SELECT 1 FROM worker_evidence w WHERE w.run=p.run) returned FROM plans p JOIN controls c USING(run)
        LEFT JOIN jobs j USING(run) LEFT JOIN members m ON m.slot=p.worker
        WHERE p.state NOT IN ('closed','done') AND (c.pause IS NOT NULL OR p.uncertain OR c.incomplete
        OR ((SELECT recovery FROM hub) AND p.state IN ('running','reporting')))""")
    for r in rows:
        label = "confirmed stopped"
        if r["state"] in ACTIVE:
            label = (
                "cancellation pending"
                if r["cancel"] or r["pause"] == "emergency"
                else "awaiting checkpoint or confirmation"
            )
            if (
                r["uncertain"]
                or (r["source"] == "ssh" and time.time() - (r["last_seen"] or 0) > 30)
                or r["job"] == "unknown"
            ):
                label = "unreachable / uncertain"
        if not r["uncertain"] and not r["pause"]:
            label = {
                "running": "confirmed running",
                "reporting": "finished · awaiting result",
            }.get(r["state"], label)
        if r["uncertain"]:
            if r["returned"] or (
                r["observed"] and r["job"] in ("completed", "retrieved", "verified")
            ):
                label = "finished · awaiting reconciliation"
            elif r["observed"] and r["job"] in ("failed", "interrupted", "stopped"):
                label = "confirmed stopped · awaiting reconciliation"
            elif r["observed"] and not r["cancel"]:
                if r["job"] == "running":
                    label = "confirmed running · awaiting reconciliation"
                elif r["job"] == "pending":
                    label = "provider pending · awaiting reconciliation"
        controls.append(
            {
                "task": r["id"],
                "worker": r["worker"],
                "reason": r["pause"] or ("incomplete" if r["incomplete"] else None),
                "status": label,
                "provider": r["job"],
            }
        )
    return {
        "stops": stops,
        "recovery": bool(config(db)["recovery"]),
        "context": held(db),
        "controls": controls,
        "limits": list(limits(db)),
        "duration_limit": [
            dict(r)
            for r in db.execute(
                "SELECT scope,seconds FROM budgets WHERE seconds=(SELECT min(seconds) FROM budgets)"
            )
        ],
        "waiting": {slot: list(limits(db, slot, True)) for slot in (*SLOTS, "M01")},
        "scheduled_waits": [
            dict(r)
            for r in db.execute(
                """SELECT s.task,s.worker,o.status FROM schedules s JOIN occurrences o ON o.schedule=s.id
            WHERE s.enabled AND s.kind='work' AND o.status LIKE 'waiting%'
              AND o.start<=? AND o.end>? ORDER BY s.id""",
                (int(time.time()), int(time.time())),
            )
        ],
    }


def enforce(db, now):
    """Persist deadlines even if Android slept through a window boundary."""
    if not db.execute("""SELECT 1 FROM controls c JOIN plans p USING(run)
        WHERE p.state IN ('running','launching') AND (c.deadline IS NOT NULL OR
        EXISTS(SELECT 1 FROM budgets WHERE seconds IS NOT NULL)) LIMIT 1""").fetchone():
        return
    expired = []
    with write(db, recover=True):
        duration = db.execute("SELECT min(seconds) FROM budgets").fetchone()[0]
        for t in db.execute("""SELECT p.*,c.pause,c.deadline,c.policy,CAST(strftime('%s',a.created) AS INTEGER) started
            FROM plans p JOIN controls c USING(run) JOIN attempts a USING(run)
            WHERE p.state IN ('running','launching')""").fetchall():
            if t["pause"] in ("emergency", "duration"):
                continue
            if duration and now >= t["started"] + duration:
                restrict(db, t, "duration")
                expired.append(t)
            elif (
                not t["pause"]
                and t["deadline"]
                and now >= t["deadline"]
                and t["policy"] == "pause"
            ):
                restrict(db, t, "checkpoint")
    for t in expired:
        interrupt(t)
