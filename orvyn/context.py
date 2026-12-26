"""Persistent worker sessions and a single hub-wide context refresh barrier."""

import fcntl
import json
import subprocess
import time
import uuid
from contextlib import contextmanager

from . import git
from .operations import save, setting
from .store import Problem, config, event, home, require, write


def held(db):
    return bool(
        db.execute(
            "SELECT 1 FROM sessions WHERE archived IS NULL AND flagged=1"
        ).fetchone()
    )


def session(db, worker):
    return db.execute(
        "SELECT * FROM sessions WHERE worker=? AND archived IS NULL", (worker,)
    ).fetchone()


def create(db, worker, parent=None):
    sid = uuid.uuid4().hex
    db.execute(
        "INSERT INTO sessions(id,worker,parent) VALUES(?,?,?)", (sid, worker, parent)
    )
    event(db, "session.created", worker=worker, session=sid, parent=parent)
    return sid


def assigned(db, worker, run):
    require(not held(db), "Context refresh pending.")
    s = session(db, worker)
    sid = s["id"] if s else create(db, worker)
    db.execute(
        "INSERT INTO session_runs(run,session,state) VALUES(?,?,'assigned')", (run, sid)
    )
    db.execute(
        "UPDATE sessions SET used=NULL,window=NULL,signal=NULL,observed=NULL WHERE id=?",
        (sid,),
    )


def track(db, task):
    t = db.execute("SELECT * FROM plans WHERE id=?", (task,)).fetchone()
    if not t["run"] or t["state"] == "offered":
        return
    db.execute(
        """UPDATE session_runs SET state=?,updated=CURRENT_TIMESTAMP WHERE run=?""",
        (t["state"], t["run"]),
    )


def checkpoint(db, run, sha, next_step):
    db.execute(
        "UPDATE session_runs SET checkpoint=?,next_step=?,updated=CURRENT_TIMESTAMP WHERE run=?",
        (sha, next_step, run),
    )


def policy(db, worker):
    return db.execute(
        "SELECT threshold,worker FROM context_policy WHERE worker IN ('*',?) ORDER BY worker DESC LIMIT 1",
        (worker,),
    ).fetchone()


def threshold(db, worker):
    return policy(db, worker)[0]


def flag(db, s, reason):
    if s["flagged"]:
        return
    if not held(db):
        db.execute("""INSERT INTO batch SELECT run FROM plans
                   WHERE state IN ('launching','running','reporting')""")
        db.execute(
            "INSERT OR IGNORE INTO batch SELECT run FROM goal_actions WHERE state IN ('dispatch','testing','publication','unknown')"
        )
    # An idle manual refresh also needs the worker's last verified handoff.
    db.execute(
        """INSERT OR IGNORE INTO batch
                SELECT run FROM session_runs WHERE session=? ORDER BY rowid DESC LIMIT 1""",
        (s["id"],),
    )
    db.execute("UPDATE sessions SET flagged=1 WHERE id=?", (s["id"],))
    event(db, "context.flagged", worker=s["worker"], session=s["id"], reason=reason)


def sample(db, run, sid, used, window, signal, observed=None):
    s = db.execute(
        """SELECT s.* FROM sessions s JOIN session_runs r ON r.session=s.id
                    JOIN plans t ON t.run=r.run WHERE r.run=? AND s.archived IS NULL
                    AND t.state='running' AND s.id=?""",
        (run, sid),
    ).fetchone()
    require(s, "Stale session or attempt.")
    require(
        type(used) is int and type(window) is int and 0 <= used <= window <= 2**53,
        "Expected current occupancy and a positive effective context window.",
    )
    require(window > 0, "Missing context window.")
    if observed is None:
        observed = int(time.time())
    db.execute(
        "UPDATE sessions SET used=?,window=?,observed=?,signal=? WHERE id=?",
        (
            used,
            window,
            observed,
            signal,
            sid,
        ),
    )
    db.execute(
        "INSERT INTO samples(stamp,slot,kind,value) VALUES(?,?,?,?)",
        (observed, s["worker"], "Context", 100 * used / window),
    )
    limit = threshold(db, s["worker"])
    record_reading(
        db,
        s,
        run,
        used,
        window,
        signal,
        observed,
        limit,
    )
    if used * 100 >= window * limit:
        flag(db, s, signal)
        return True
    return False


def offset(db, worker):
    return setting(db, "warning_" + worker, setting(db, "warning_*", 10))


def record_reading(db, s, run, used, window, signal, now, limit):
    worker = s["worker"]
    key = "trend_" + worker
    previous = setting(db, key, {})
    model = db.execute(
        """SELECT coalesce(j.actual_model,a.model) FROM attempts a
                         LEFT JOIN jobs j USING(run) WHERE run=?""",
        (run,),
    ).fetchone()[0]
    identity = [s["id"], run, model, window, signal]
    points = previous.get("points", []) if previous.get("identity") == identity else []
    if points and (now <= points[-1][0] or used < points[-1][1]):
        points = []
    points = [point for point in points[-29:] if now - point[0] <= 300]
    points.append([now, used])
    save(db, key, {"identity": identity, "points": points})
    if used * 100 >= window * max(1, limit - offset(db, worker)):
        handoff = setting(db, "prepare_" + worker, {})
        if handoff.get("run") != run:
            save(db, "prepare_" + worker, {"run": run, "status": "pending"})
            event(db, "context.warning", worker=worker, session=s["id"], run=run)


def prepare(db):
    """Recheck the latest published handoff away from the provider and scheduler."""
    cfg = config(db)
    if cfg["recovery"]:
        return
    rows = db.execute("""SELECT p.*,a.branch AS assigned_branch,r.checkpoint AS saved
        FROM plans p JOIN attempts a USING(run) JOIN session_runs r USING(run)
        WHERE p.state='running'""").fetchall()
    for row in rows:
        key = "prepare_" + row["worker"]
        item = setting(db, key, {})
        if item.get("run") != row["run"] or (
            item.get("status") != "pending" and item.get("sha") == row["saved"]
        ):
            continue
        status = "needs checkpoint"
        if row["saved"]:
            try:
                require(
                    row["branch"] == row["assigned_branch"]
                    and git.verify(cfg, row) == row["saved"],
                    "Moved",
                )
                git.ancestor(cfg, row["base"], row["saved"])
                git.scope(cfg, row, row["base"], row["saved"])
                status = "verified"
            except (Problem, OSError, subprocess.SubprocessError):
                status = "needs verification"
        with write(db, lease=cfg["lease"]):
            if (
                db.execute(
                    "SELECT 1 FROM plans WHERE run=? AND version=?",
                    (row["run"], row["version"]),
                ).fetchone()
                and setting(db, key) == item
            ):
                save(
                    db,
                    key,
                    {
                        "run": row["run"],
                        "status": status,
                        "sha": row["saved"],
                        "task": row["id"],
                        "checked": int(time.time()),
                    },
                )
                event(
                    db,
                    "context.prepared",
                    task_id=row["id"],
                    worker=row["worker"],
                    run=row["run"],
                    state=status,
                )


def monitor(db, s, limit):
    worker = s["worker"]
    active = db.execute(
        """SELECT p.run,coalesce(j.actual_model,a.model) AS model,j.compact
        FROM plans p JOIN attempts a USING(run) JOIN session_runs r USING(run)
        LEFT JOIN jobs j USING(run) WHERE r.session=? AND p.state='running'""",
        (s["id"],),
    ).fetchone()
    info = {
        "warning": max(1, limit - offset(db, worker)),
        "estimate_seconds": None,
        "handoff": None,
    }
    if not active:
        return info
    item = setting(db, "prepare_" + worker, {})
    if item.get("run") == active["run"]:
        info["handoff"] = item["status"]
    trend = setting(db, "trend_" + worker, {})
    now = int(time.time())
    points = [point for point in trend.get("points", []) if 0 <= now - point[0] <= 300]
    if (
        len(points) >= 3
        and not active["compact"]
        and not s["flagged"]
        and trend.get("identity")
        == [s["id"], active["run"], active["model"], s["window"], s["signal"]]
    ):
        elapsed = points[-1][0] - points[0][0]
        gain = points[-1][1] - points[0][1]
        if elapsed and gain > 0 and s["used"] * 100 < limit * s["window"]:
            info["estimate_seconds"] = max(
                1, round((limit * s["window"] / 100 - s["used"]) * elapsed / gain)
            )
    return info


def snapshot(db):
    rows = []
    for s in db.execute(
        "SELECT * FROM sessions WHERE archived IS NULL ORDER BY worker"
    ):
        limit, origin = policy(db, s["worker"])
        pct = round(100 * s["used"] / s["window"], 2) if s["window"] else None
        rows.append(
            {
                "worker": s["worker"],
                "session": s["id"],
                "threshold": limit,
                **monitor(db, s, limit),
                "threshold_source": "hub" if origin == "*" else "worker",
                "percent": pct,
                "used": s["used"],
                "window": s["window"],
                "flagged": bool(s["flagged"]),
                "signal": s["signal"],
                "observed": s["observed"],
                "stale": bool(s["observed"] and time.time() - s["observed"] > 300),
                "parent": s["parent"],
            }
        )
    return {
        "hold": held(db),
        "threshold": threshold(db, "*"),
        "sessions": rows,
        "batch": [
            dict(r)
            for r in db.execute("""SELECT a.task,a.worker,p.state,r.checkpoint
                  FROM batch b JOIN attempts a USING(run) JOIN session_runs r USING(run)
                  JOIN plans p ON p.id=a.task""")
        ],
    }


def lines(info):
    if info["hold"]:
        yield f"CONTEXT HOLD · batch {len(info['batch'])}"
    for s in info["sessions"]:
        value = "unknown" if s["percent"] is None else str(s["percent"]) + "%"
        mark = " refresh" if s["flagged"] else ""
        if s["handoff"]:
            mark += " handoff " + s["handoff"]
        if s["estimate_seconds"] is not None:
            mark += f" est. {s['estimate_seconds']}s"
        if s["parent"] and not s["flagged"]:
            mark += " refreshed"
        if s["stale"]:
            mark += " stale"
        yield f"{s['worker']} {s['session'][:8]} {value}/{s['threshold']}%{mark}"


@contextmanager
def manager_lock():
    with (home() / "manager.lock").open("a+") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise Problem("Waiting for M01 to finish.") from None
        yield


@contextmanager
def manager(db, *, review=False):
    # Held across native planning/review, never across an SQLite transaction
    # waiting on a subprocess. The OS releases the lock after a crash.
    with manager_lock():
        with write(db):
            from .operations import gate

            gate(db, "M01", reserved=True)
            if config(db)["mode"] == "relay":
                require(
                    not db.execute(
                        "SELECT 1 FROM plans WHERE state IN ('running','launching','reporting','offered')"
                    ).fetchone(),
                    "Relay worker active.",
                )
            require(review or not held(db), "Context refresh pending.")
            if not session(db, "M01"):
                create(db, "M01")
        yield


def refresh_blocked(db):
    return db.execute("""SELECT 1 FROM batch JOIN goal_actions USING(run)
        WHERE state IN ('dispatch','testing','publication','unknown')
        UNION ALL SELECT 1 FROM stops WHERE scope='all'
        OR scope IN (SELECT worker FROM sessions WHERE flagged=1 AND archived IS NULL)
        OR scope IN (SELECT worker FROM batch JOIN attempts USING(run))""").fetchone()


def advance(db):
    """Verify outside the writer, then atomically replace only the flagged sessions."""
    if not held(db) or config(db)["recovery"] or refresh_blocked(db):
        return
    with manager_lock():
        cfg = config(db)
        rows = db.execute("""SELECT p.*,a.branch AS assigned_branch,a.start_sha,
              r.checkpoint AS saved,b.run AS captured FROM batch b
              JOIN attempts a USING(run) JOIN session_runs r USING(run) JOIN plans p ON p.id=a.task""").fetchall()
        if any(
            t["state"] in ("running", "launching", "reporting") or t["uncertain"]
            for t in rows
        ):
            return
        for t in rows:
            if t["state"] == "closed":
                continue
            # An idle participant may have already handed this task to a new attempt.
            require(
                t["saved"]
                and (
                    t["captured"] != t["run"]
                    or (
                        t["checkpoint"] == t["saved"]
                        and t["branch"] == t["assigned_branch"]
                    )
                ),
                f"T{t['id']} needs a verified handoff or owner closure.",
            )
            if t["captured"] == t["run"]:
                require(
                    not db.execute(
                        "SELECT 1 FROM controls WHERE run=? AND incomplete=1",
                        (t["run"],),
                    ).fetchone(),
                    f"T{t['id']} needs a finished result or explicit handoff resolution.",
                )
            sha = t["saved"]
            if t["state"] == "done":
                git.ancestor(cfg, sha, git.head(cfg, cfg["target"]))
            else:
                require(
                    git.head(cfg, t["assigned_branch"]) == sha,
                    f"T{t['id']} checkpoint moved.",
                )
            git.ancestor(cfg, t["start_sha"], sha)
            git.scope(cfg, t, t["base"], sha)
        with write(db, lease=cfg["lease"]):
            if refresh_blocked(db):
                return
            require(
                {r[0] for r in db.execute("SELECT run FROM batch")}
                == {t["captured"] for t in rows},
                "Context batch changed. Retry sync.",
            )
            for t in rows:
                require(
                    db.execute(
                        "SELECT version FROM plans WHERE id=?", (t["id"],)
                    ).fetchone()[0]
                    == t["version"],
                    "Task changed. Retry context sync.",
                )
            for s in db.execute(
                "SELECT * FROM sessions WHERE flagged=1 AND archived IS NULL"
            ).fetchall():
                db.execute(
                    "UPDATE sessions SET archived=CURRENT_TIMESTAMP WHERE id=?",
                    (s["id"],),
                )
                create(db, s["worker"], s["id"])
            db.execute("DELETE FROM batch")
            event(db, "context.resumed")


def maybe_advance(db):
    if held(db):
        try:
            advance(db)
        except (Problem, OSError, subprocess.SubprocessError) as exc:
            # The triggering mutation is already durable. Never suggest retrying it.
            return str(exc)
    return None


def command(db, args):
    if args.action == "history":
        return json.dumps(
            [
                dict(r)
                for r in db.execute(
                    """SELECT s.*,r.run,r.checkpoint,r.next_step,r.state,
              a.task,a.number,a.worker,a.branch,a.start_sha,a.model,a.source,a.cloud,j.thread,j.turn,j.actual_model,
              p.revision,p.goal,p.acceptance,p.paths,o.note AS summary,j.provider,j.state AS provider_state,
              j.compact,r.updated,c.id AS last_check,c.passed,c.source AS check_source,c.target AS checked_target
              FROM sessions s LEFT JOIN session_runs r ON s.id=r.session LEFT JOIN attempts a ON a.run=r.run
              LEFT JOIN jobs j ON j.run=r.run LEFT JOIN plans p ON p.id=a.task
              LEFT JOIN offers o ON o.run=r.run
              LEFT JOIN checks c ON c.id=(SELECT max(id) FROM checks WHERE run=r.run AND sha=r.checkpoint)
              WHERE (:worker IS NULL OR s.worker=:worker) AND (:task IS NULL OR a.task=:task)
                AND (:session IS NULL OR s.id=:session)
                AND (:commit IS NULL OR instr(r.checkpoint,:commit)=1)
                AND (:date IS NULL OR date(coalesce(r.updated,s.created))=:date)
                AND (:search IS NULL OR instr(lower(coalesce(p.goal,'')||' '||coalesce(o.note,'')||' '||coalesce(r.next_step,'')),lower(:search))>0)
                ORDER BY s.rowid,r.rowid""",
                    vars(args),
                )
            ],
            indent=2,
        )
    if args.action == "sync":
        prepare(db)
        advance(db)
    elif args.action != "status":
        with write(db):
            if args.action == "set":
                require(
                    1 <= args.threshold <= 100, "Use a threshold between 1 and 100."
                )
                db.execute(
                    "INSERT OR REPLACE INTO context_policy VALUES(?,?)",
                    (args.worker or "*", args.threshold),
                )
                if args.warning_offset is not None:
                    require(
                        0 <= args.warning_offset < args.threshold,
                        "Use a nonnegative warning offset below the threshold.",
                    )
                    save(db, "warning_" + (args.worker or "*"), args.warning_offset)
                for active in db.execute(
                    """SELECT s.* FROM sessions s JOIN session_runs r ON s.id=r.session
                        JOIN plans p ON p.run=r.run WHERE p.state='running' AND s.archived IS NULL
                        AND s.observed BETWEEN ? AND ? AND (? IS NULL OR s.worker=?)""",
                    (time.time() - 300, time.time(), args.worker, args.worker),
                ).fetchall():
                    if active["used"] * 100 >= active["window"] * threshold(
                        db, active["worker"]
                    ):
                        flag(db, active, "policy changed")
                event(
                    db,
                    "context.threshold",
                    worker=args.worker,
                    threshold=args.threshold,
                )
            else:
                s = session(db, args.worker)
                require(s and s["id"] == args.session, "Stale or unknown session.")
                if args.action == "refresh":
                    flag(db, s, "manual")
                else:
                    sample(db, args.run, s["id"], args.used, args.window, "operator")
        maybe_advance(db)
    return json.dumps(snapshot(db), indent=2)
