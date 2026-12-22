"""Persistent worker sessions and a single hub-wide context refresh barrier."""

import fcntl
import json
import subprocess
import time
import uuid
from contextlib import contextmanager

from . import git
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
    db.execute(
        "UPDATE sessions SET used=?,window=?,observed=?,signal=? WHERE id=?",
        (
            used,
            window,
            observed if observed is not None else int(time.time()),
            signal,
            sid,
        ),
    )
    if used * 100 >= window * threshold(db, s["worker"]):
        flag(db, s, signal)
        return True
    return False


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
                "threshold_source": "hub" if origin == "*" else "worker",
                "percent": pct,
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
def manager(db):
    # Held across native planning/review, never across an SQLite transaction
    # waiting on a subprocess. The OS releases the lock after a crash.
    with manager_lock():
        with write(db):
            from .operations import gate

            gate(db, "M01", reserved=True)
            require(not held(db), "Context refresh pending.")
            if not session(db, "M01"):
                create(db, "M01")
        yield


def refresh_blocked(db):
    return db.execute("""SELECT 1 FROM stops WHERE scope='all'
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
              WHERE (? IS NULL OR s.worker=?) ORDER BY s.rowid,r.rowid""",
                    (args.worker, args.worker),
                )
            ],
            indent=2,
        )
    if args.action == "sync":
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
