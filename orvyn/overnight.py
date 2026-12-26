"""One hub-owned occurrence. Durable action identity precedes every external turn."""

import json
import os
import selectors
import subprocess
import tempfile
import threading
import time
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace

from . import (
    access,
    context,
    develop,
    devrunner,
    git,
    goal_quality,
    goals,
    native,
    profiles,
    scheduler,
    workflow,
)
from . import operations as ops
from .store import Problem, config, connect, event, home, online, require, write

# A fresh lease explicitly resumes against the original wall-clock deadline.
# Within a lease a slow or rolled-back wall clock cannot lengthen an occurrence.
_monotonic_limit = {}


def expired(g):
    key = (g["lease"], g["id"])
    end = _monotonic_limit.get(key)
    return end is not None and time.monotonic() >= end


def action(db, run):
    return db.execute("SELECT * FROM goal_actions WHERE run=?", (run,)).fetchone()


def last(db, g, n):
    return db.execute(
        "SELECT * FROM goal_actions WHERE goal=? AND task=? ORDER BY cycle DESC LIMIT 1",
        (g["id"], n),
    ).fetchone()


def milestone(p, n):
    return next((m for m in p["milestones"] if m["task"] == n), None)


def live(db, g):
    require(
        g
        and g["approved"]
        and g["state"] == "running"
        and g["lease"] == config(db)["lease"]
        and online(db)
        and not expired(g)
        and g["observed"] <= goals.now() < g["deadline"],
        "Window closed or authority revoked.",
    )
    require(develop.enabled("run") and develop.enabled("inspect"), "Runner disabled.")
    body = goals.check(db, g)
    require(body["start"] <= goals.now() < body["end"], "Outside approved window.")
    calls, cents = goals.ledger(db, g)
    p = body["plan"]
    require(
        calls <= p["calls"] and (not p["cents"] or cents <= p["cents"]),
        "Goal budget exceeded.",
    )
    return p


def history(db, task):
    ids = [task]
    while prior := ops.setting(db, "goal_predecessor_" + str(ids[-1])):
        require(type(prior) is int and 0 < prior < ids[-1], "Invalid repair history.")
        ids.append(prior)
    key = ",".join("?" for _ in ids)
    return db.execute(
        f"SELECT * FROM goal_actions WHERE task IN ({key}) ORDER BY rowid DESC", ids
    ).fetchall()


def funding(db, p, extra):
    for b in db.execute("SELECT * FROM budgets WHERE cents IS NOT NULL"):
        meter = db.execute(
            "SELECT * FROM spending WHERE scope=?", (b["scope"],)
        ).fetchone()
        require(
            meter and 0 <= goals.now() - meter["observed"] < 300, "Refresh spending."
        )
        outstanding = db.execute(
            "SELECT coalesce(sum(coalesce(actual,reserved)),0) FROM goal_actions WHERE actual IS NULL OR created>=?",
            (meter["observed"],),
        ).fetchone()[0]
        require(
            p["reserve"] and meter["cents"] + outstanding + extra <= b["cents"],
            "Project spending cap needs a per-turn reservation and remaining balance.",
        )


def eligible(db, g, p, m, previous=None):
    require(
        goals.now() < g["deadline"] - p["finish_seconds"],
        "Finishing existing work only.",
    )
    n = m["task"]
    require(
        all((a := last(db, g, k)) and a["state"] == "passed" for k in m["depends"]),
        "Waiting on milestones.",
    )
    a = last(db, g, n)
    t = previous or workflow.current(db, n)
    if a:
        require(
            goals.now() >= ops.setting(db, "goal_retry_" + a["run"], 0),
            "Waiting for repair backoff.",
        )
        require(
            a["state"] == "retry"
            and a["cycle"] < p["repairs"]
            and t["run"] == a["run"]
            and t["checkpoint"] == a["sha"]
            and str(t["result"]) == str(a["evidence"]),
            "No approved repair.",
        )
    require(
        not db.execute(
            "SELECT 1 FROM goal_actions WHERE (worker=? OR task=?) AND state IN ('dispatch','testing','publication','unknown')",
            (m["worker"], n),
        ).fetchone(),
        "Outstanding handoff.",
    )
    busy = db.execute(
        "SELECT count(*) FROM goal_actions WHERE goal=? AND state IN ('dispatch','testing')",
        (g["id"],),
    ).fetchone()[0]
    require(busy < p["concurrency"], "Goal capacity reached.")
    if m.get("handoff"):
        require(not a and not action(db, t["run"]), "Handoff already claimed.")
        return 0
    calls, cents = goals.ledger(db, g)
    require(
        calls < p["calls"] and cents + p["reserve"] <= p["cents"],
        "Goal budget exhausted.",
    )
    funding(db, p, p["reserve"])
    prior = history(db, n)
    failed = db.execute("SELECT failures FROM repairs WHERE task=?", (n,)).fetchone()
    if failed:
        cycle = max(failed[0], 1 + sum(item["cycle"] > 0 for item in prior))
        require(cycle <= p["repairs"], "Repair starts exhausted. Review task history.")
        if prior:
            require(
                goals.now() >= ops.setting(db, "goal_retry_" + prior[0]["run"], 0),
                "Waiting for repair backoff.",
            )
        return cycle
    return 0


def guard_start(db, args, t, worker, kind, run=None):
    g = goals.latest(db)
    key = getattr(args, "goal_key", None)
    m = g and milestone(json.loads(g["body"])["plan"], t["id"])
    if not key:
        require(
            not (m and g["state"] in (*goals.ACTIVE, "approved", "paused", "draft")),
            "Goal-controlled task. Disarm before manual dispatch.",
        )
        require(
            not db.execute(
                "SELECT 1 FROM goal_actions WHERE (worker=? OR task=?) AND state IN ('dispatch','testing','publication','unknown')",
                (worker, t["id"]),
            ).fetchone(),
            "Unresolved overnight attempt.",
        )
        return
    require(
        m
        and key == (g["digest"], g["generation"])
        and kind == "managed"
        and worker == m["worker"]
        and args.model == m["model"],
        "Changed assignment.",
    )
    if run:
        # choose() just checked authorization in this assignment transaction.
        p = json.loads(g["body"])["plan"]
    else:
        p = live(db, g)
    cycle = eligible(db, g, p, m, t)
    if run:
        db.execute(
            """INSERT INTO goal_actions(run,goal,task,worker,cycle,generation,state,reserved,created)
            VALUES(?,?,?,?,?,?,'dispatch',?,?)""",
            (
                run,
                g["id"],
                t["id"],
                worker,
                cycle,
                g["generation"],
                p["reserve"],
                goals.now(),
            ),
        )
        db.execute(
            "UPDATE controls SET deadline=?,policy='pause' WHERE run=?",
            (g["deadline"], run),
        )
        from . import metering

        db.execute(
            "UPDATE meter_operations SET reserved=max(reserved,?) WHERE run=?",
            (p["reserve"], run),
        )
        metering.check(db, run)
        metering.alerts(db)
        event(db, "goal.reserved", task_id=t["id"], run=run, worker=worker)


def authorized(db, run, state):
    a = action(db, run)
    g = goals.latest(db)
    require(
        a
        and g
        and a["state"] == state
        and (a["goal"], a["generation"]) == (g["id"], g["generation"]),
        "Expired action.",
    )
    p = live(db, g)
    t = workflow.current(db, a["task"])
    require(
        t["run"] == run
        and t["worker"] == a["worker"]
        and t["model"] == milestone(p, a["task"])["model"],
        "Attempt changed.",
    )
    ops.gate(db, a["worker"], a["task"], reserved=True, run=run)
    return p


def provider_guard(db, args):
    a = action(db, args.run)
    if not a:
        return ""
    p = authorized(db, args.run, "dispatch")
    funding(db, p, 0)
    require(
        goals.now() < goals.latest(db)["deadline"] - p["finish_seconds"]
        and access.actor.get() == "hub"
        and args.workspace == p["workspace"]
        and not context.held(db),
        "Only the authorized hub may launch this managed turn.",
    )
    m = milestone(p, a["task"])
    bound = profiles.bound(db, a["task"])
    if bound:
        profile = json.loads(bound["profile"])
        profiles.check_budget(db, a["worker"], profile)
        require(
            profiles.supported(profiles.catalog(db).get(m["model"]), profile),
            "Managed model unavailable.",
        )
    note = (
        "\nApproved outcome: "
        + m["outcome"]
        + "\nRequired gates: "
        + json.dumps(p["gates"])
    )
    if a["cycle"]:
        prior = next(
            (
                x
                for x in history(db, a["task"])
                if x["evidence"] and x["state"] in ("blocked", "retry")
            ),
            None,
        )
        note += "\nRepair within the original scope. Reproduce the prior failure and use an alternative correction."
        if prior:
            note += "\n" + json.dumps(
                ops.setting(db, "goal_diagnosis_" + prior["run"], {})
            )
    return note


def isolated(db, run, tree, blobs, argv, timeout):
    """No shell, inherited owner credentials, network, writable project or raw logs."""
    with tempfile.TemporaryDirectory(dir=home()) as folder:
        src = Path(folder) / "source"
        src.mkdir()
        for path, (mode, key) in tree.items():
            file = src / path
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_bytes(blobs[key])
            file.chmod(int(mode[-3:], 8))
        cmd = devrunner.command(
            folder, {"kind": "test", "argv": devrunner.INNER + argv}
        )
        end = time.monotonic() + timeout
        with write(db):
            authorized(db, run, "testing")
            require(
                develop.enabled("run") and develop.enabled("inspect"),
                "Runner disabled.",
            )
            proc = subprocess.Popen(
                cmd,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                env={"PATH": "/usr/bin:/bin"},
                start_new_session=True,
            )
        output = b""
        with proc, selectors.DefaultSelector() as sel:
            try:
                sel.register(proc.stdout, selectors.EVENT_READ)
                while True:
                    require(time.monotonic() < end, "Gate timed out.")
                    authorized(db, run, "testing")
                    for _, _mask in sel.select(0.2):
                        data = os.read(proc.stdout.fileno(), 65536)
                        if not data:
                            return proc.wait(timeout=1), output
                        output = (output + data)[-8192:]
                    time.sleep(0.01)
            finally:
                if proc.poll() is None:
                    proc.kill()


def result(db, a):
    if not ops.setting(db, "goal_handoff_" + a["run"], False):
        return native.job(db, a["run"])
    cfg = config(db)
    t = workflow.current(db, a["task"], "paused")
    require(t["run"] == a["run"] and t["checkpoint"] == a["sha"], "Handoff changed.")
    workflow.ensure_stopped(t)
    sha = git.verify(cfg, t)
    start = db.execute(
        "SELECT start_sha FROM attempts WHERE run=?", (a["run"],)
    ).fetchone()[0]
    git.ancestor(cfg, start, sha)
    return {
        "state": "verified",
        "turn": a["run"],
        "tree": git.git(cfg["repo"], "rev-parse", sha + "^{tree}"),
        "start": start,
        "cancel": False,
    }


def verify(db, run):
    a = action(db, run)
    j = result(db, a)
    cfg = config(db)
    t = workflow.current(db, a["task"])
    require(
        j["state"] in ("retrieved", "verified")
        and j["tree"]
        and j["turn"]
        and not j["cancel"],
        "Provider result unclear.",
    )
    git.scope(cfg, t, t["base"], j["tree"])
    require(git.head(cfg, cfg["target"]) == t["target_sha"], "Target moved.")
    require(devrunner.capabilities()["run"], "Isolation unavailable.")
    changes = goal_quality.changed(cfg, t, j["tree"], j["start"])
    # Keep the dispatch obligation visible until a test slot is reserved.
    while True:
        with write(db):
            p = authorized(db, run, "dispatch")
            if (
                db.execute(
                    "SELECT count(*) FROM goal_actions WHERE state='testing'"
                ).fetchone()[0]
                < p["test_slots"]
            ):
                db.execute(
                    "UPDATE goal_actions SET state='testing',tree=? WHERE run=?",
                    (j["tree"], run),
                )
                ops.save(db, "goal_diff_" + run, changes)
                event(db, "goal.testing", task_id=t["id"], run=run)
                break
        time.sleep(0.25)
    tree, blobs = develop.snapshot(cfg["repo"], j["tree"])
    gates = p["gates"]
    if a["cycle"]:
        prior = next(
            (
                x
                for x in history(db, a["task"])
                if x["evidence"] and x["state"] in ("blocked", "retry")
            ),
            None,
        )
        failed = (
            prior
            and db.execute(
                "SELECT gate FROM goal_checks WHERE run=? AND status='failed'",
                (prior["run"],),
            ).fetchone()
        )
        if failed:
            gates = sorted(gates, key=lambda gate: gate["name"] != failed[0])
    for gate in gates:
        with write(db):
            authorized(db, run, "testing")
            db.execute(
                "INSERT INTO goal_checks(run,gate,profile,tree,started,status) VALUES(?,?,?,?,?,'running')",
                (run, gate["name"], goals.fingerprint(gate), j["tree"], goals.now()),
            )
        code, output = isolated(db, run, tree, blobs, gate["argv"], p["timeout"])
        infra = (
            code < 0
            or (
                code != 0
                and any(
                    marker in output
                    for marker in (
                        b"ModuleNotFoundError:",
                        b"command not found",
                        b"No space left on device",
                        b"Permission denied",
                    )
                )
            )
            or code in (126, 127)
            or b"bwrap:" in output
            or b"prlimit:" in output
        )
        with write(db):
            authorized(db, run, "testing")
            db.execute(
                "UPDATE goal_checks SET status=?,code=?,finished=?,signature=? WHERE run=? AND gate=?",
                (
                    "infrastructure" if infra else "failed" if code else "passed",
                    code,
                    goals.now(),
                    develop.digest(output),
                    run,
                    gate["name"],
                ),
            )
        require(not infra, "Isolation or executable failed.")
        if code:
            break
    with write(db):
        authorized(db, run, "testing")
        db.execute(
            "UPDATE goal_actions SET state='publication',reason='Publish exact assigned branch and sync' WHERE run=?",
            (run,),
        )
        event(db, "goal.checked", task_id=t["id"], run=run)
    reconcile(db, run)


def reconcile(db, run):
    a = action(db, run)
    j = result(db, a)
    if a["state"] != "publication" or j["state"] != "verified":
        return
    cfg = config(db)
    t = workflow.current(db, a["task"])
    require(
        t["run"] == run and t["state"] == "paused" and j["tree"] == a["tree"],
        "Stale result.",
    )
    sha = git.verify(cfg, t)
    require(
        git.git(cfg["repo"], "rev-parse", sha + "^{tree}") == a["tree"],
        "Published result changed.",
    )
    with workflow.commit(db, cfg, t):
        p = authorized(db, run, "publication")
        failed = db.execute(
            "SELECT * FROM goal_checks WHERE run=? AND status='failed'", (run,)
        ).fetchone()
        passed = db.execute(
            "SELECT count(*) FROM goal_checks WHERE run=? AND status='passed'", (run,)
        ).fetchone()[0]
        require(failed or passed == len(p["gates"]), "Incomplete verification.")
        reason = "Submit for review and candidate checks"
        state = "passed"
        if failed:
            reason = f"Gate {failed['gate']} exited {failed['code']}"
            repeated = db.execute(
                """SELECT 1 FROM goal_checks c JOIN goal_actions a USING(run)
                WHERE a.task=? AND c.gate=? AND (c.tree=? OR (c.signature=? AND c.code=? AND c.profile=?)) AND c.run<>? AND c.status='failed'""",
                (
                    a["task"],
                    failed["gate"],
                    a["tree"],
                    failed["signature"],
                    failed["code"],
                    failed["profile"],
                    run,
                ),
            ).fetchone()
            due = goals.now() + min(60, 2 ** (a["cycle"] + 1))
            ops.save(
                db,
                "goal_diagnosis_" + run,
                {
                    "failed": failed["gate"],
                    "exit": failed["code"],
                    "tree": a["tree"],
                    "correction": "Reproduce the failing gate, isolate the smallest change within the approved paths and rerun all regression gates.",
                },
            )
            if repeated or a["cycle"] >= p["repairs"]:
                reason += " · repeated failure" if repeated else " · repairs exhausted"
                state = "blocked"
            elif due >= goals.latest(db)["deadline"] - p["finish_seconds"]:
                state, reason = "blocked", reason + " · no time for repair backoff"
            else:
                ops.save(db, "goal_retry_" + run, due)
                state = "retry"
        evidence = db.execute(
            "INSERT INTO checks(plan,sha,command,output,passed,source,run,target) VALUES(?,?,?,?,?,?,?,?)",
            (
                t["id"],
                sha,
                goals.fingerprint(p["gates"]),
                reason,
                int(not failed),
                "overnight",
                run,
                t["target_sha"],
            ),
        ).lastrowid
        workflow.change(
            db,
            t,
            "tested",
            result=evidence,
            details={
                "passed": not failed,
                "sha": sha,
                "source": "overnight",
                "evidence": evidence,
            },
        )
        if failed and ops.exhausted(db, t["id"]):
            state, reason = "blocked", reason + " · project repairs exhausted"
        db.execute(
            "UPDATE goal_actions SET state=?,reason=?,evidence=?,sha=?,finished=? WHERE run=?",
            (state, reason, evidence, sha, goals.now(), run),
        )
        if ops.setting(db, "goal_handoff_" + run, False):
            db.execute("UPDATE controls SET incomplete=0 WHERE run=?", (run,))
        event(db, "goal." + state, task_id=t["id"], run=run)
    context.maybe_advance(db)


def hold(db, run, reason):
    with write(db, recover=True):
        a = action(db, run)
        if not a or a["state"] not in goals.OPEN:
            return
        db.execute(
            "UPDATE goal_actions SET state='unknown',reason=? WHERE run=?",
            (reason, run),
        )
        db.execute(
            "UPDATE goal_checks SET status='interrupted',finished=? WHERE run=? AND status='running'",
            (goals.now(), run),
        )
        g = goals.latest(db)
        if g["id"] == a["goal"] and g["state"] in goals.ACTIVE:
            goals.interrupt(db, g, "paused", reason)


def claim_handoff(db, g, m):
    with write(db, lease=g["lease"]):
        fresh = goals.latest(db)
        require(
            fresh["id"] == g["id"]
            and fresh["generation"] == g["generation"]
            and not context.held(db),
            "Handoff on hold.",
        )
        p = live(db, fresh)
        eligible(db, fresh, p, m)
        t = workflow.current(db, m["task"], "paused")
        ops.gate(db, m["worker"], t["id"], reserved=True, run=t["run"])
        db.execute(
            """INSERT INTO goal_actions(run,goal,task,worker,cycle,generation,state,reserved,actual,created,sha)
            VALUES(?,?,?,?,0,?,'dispatch',0,0,?,?)""",
            (
                t["run"],
                g["id"],
                t["id"],
                m["worker"],
                g["generation"],
                goals.now(),
                t["checkpoint"],
            ),
        )
        ops.save(db, "goal_handoff_" + t["run"], True)
        event(db, "goal.handoff", task_id=t["id"], run=t["run"])
        return t["run"]


def turn(run, workspace):
    access.actor.set("hub")
    with closing(connect()) as db:
        try:
            if ops.setting(db, "goal_handoff_" + run, False):
                verify(db, run)
                return
            try:
                native.run(
                    db,
                    SimpleNamespace(run=run, workspace=workspace, context_events=True),
                )
            except Problem:
                if native.job(db, run)["state"] != "retrieved":
                    raise
            verify(db, run)
        except Exception as exc:  # noqa: BLE001 - retain the reservation on every controller fault
            category = type(exc).__name__
            if isinstance(exc, Problem):
                for keyword, reason in (
                    ("scope", "Scope changed"),
                    ("outside the declared paths", "Scope changed"),
                    ("timed out", "Gate timed out"),
                    ("Isolation", "Runner unavailable"),
                    ("Target moved", "Target moved"),
                    ("Expired action", "Revoked attempt"),
                ):
                    if keyword in str(exc):
                        category = reason
                        break
            hold(db, run, "Inspect provider, scope and isolated checks · " + category)


def restart(db):
    g = goals.latest(db)
    db.execute(
        "UPDATE goal_actions SET state='unknown',reason='Inspect interrupted attempt' WHERE state IN ('dispatch','testing')"
    )
    db.execute(
        "UPDATE goal_checks SET status='interrupted',finished=? WHERE status='running'",
        (goals.now(),),
    )
    if g and g["state"] in goals.ACTIVE:
        goals.interrupt(
            db, g, "paused", "Hub restarted. Inspect and resume explicitly."
        )


def enforce(db):
    """Deadline and cancellation remain responsive during a slow Git fetch."""
    g = goals.latest(db)
    if not g or g["state"] != "running" or config(db)["recovery"]:
        return
    if not expired(g) and g["observed"] <= goals.now() < g["deadline"]:
        return
    with write(db, lease=g["lease"]):
        current = goals.latest(db)
        if current["id"] == g["id"] and current["state"] == "running":
            end_window(db, current, goals.now())


def end_window(db, g, now):
    if now < g["observed"]:
        goals.interrupt(db, g, "paused", "Clock moved backwards")
    else:
        goals.interrupt(db, g, "expired", "Deadline reached")


def tick(db):
    g = goals.latest(db)
    if not g or g["state"] not in goals.ACTIVE or config(db)["recovery"]:
        return
    with write(db, lease=g["lease"]):
        now = goals.now()
        g = goals.latest(db)
        if g["state"] not in goals.ACTIVE:
            return
        body = json.loads(g["body"])
        if now < g["observed"] or now >= (g["deadline"] or body["end"]) or expired(g):
            end_window(db, g, now)
            return
        if now < body["start"]:
            return
        if g["state"] == "armed":
            deadline = g["deadline"] or min(body["end"], now + body["plan"]["seconds"])
            key = (g["lease"], g["id"])
            limit = time.monotonic() + deadline - now
            limit = min(limit, _monotonic_limit.get(key, limit))
            _monotonic_limit.clear()
            _monotonic_limit[key] = limit
            db.execute(
                "UPDATE goals SET state='running',started=coalesce(started,?),deadline=coalesce(deadline,?) WHERE id=?",
                (now, min(body["end"], now + body["plan"]["seconds"]), g["id"]),
            )
            event(db, "goal.running", number=g["id"])
        db.execute("UPDATE goals SET observed=? WHERE id=?", (now, g["id"]))
        g = goals.latest(db)
        try:
            p = live(db, g)
        except Problem as exc:
            goals.interrupt(db, g, "paused", str(exc))
            return
    for row in db.execute(
        "SELECT run FROM goal_actions WHERE goal=? AND state='publication'", (g["id"],)
    ).fetchall():
        try:
            reconcile(db, row[0])
        except Problem:
            if action(db, row[0])["state"] == "publication":
                hold(db, row[0], "Inspect changed publication")
            return
    queue = {t["id"]: t for t in scheduler.board(db)}
    if any(m["task"] not in queue for m in p["milestones"]):
        return
    waiting = []
    for m in sorted(
        p["milestones"], key=lambda m: (-queue[m["task"]]["priority"], m["task"])
    ):
        n = m["task"]
        a = last(db, g, n)
        if a and a["state"] != "retry":
            continue
        try:
            require(not queue[n]["reason"], queue[n]["reason"])
            eligible(db, g, p, m)
            run = (
                claim_handoff(db, g, m)
                if m.get("handoff")
                else workflow.start(
                    db,
                    SimpleNamespace(
                        command="assign",
                        task=n,
                        worker=m["worker"],
                        model=m["model"],
                        managed=True,
                        codex=False,
                        cloud=None,
                        goal_key=(g["digest"], g["generation"]),
                    ),
                )
            )
            threading.Thread(
                target=turn, args=(run, p["workspace"]), daemon=True
            ).start()
        except (Problem, OSError, subprocess.SubprocessError) as exc:
            current = last(db, g, n)
            if current and current["state"] == "dispatch":
                hold(db, current["run"], "Inspect launch before resuming")
                return
            message = (
                str(exc) if isinstance(exc, Problem) else "Inspect Git and workspace"
            )
            waiting.append(f"T{n} · {message}")
    with write(db, lease=g["lease"]):
        if goals.latest(db)["id"] != g["id"] or goals.latest(db)["state"] != "running":
            return
        states = [
            a["state"] if (a := last(db, g, m["task"])) else None
            for m in p["milestones"]
        ]
        if all(s in ("passed", "blocked") for s in states):
            state = "blocked" if "blocked" in states else "complete"
            db.execute(
                "UPDATE goals SET state=?,reason=NULL WHERE id=?", (state, g["id"])
            )
            event(db, "goal." + state, number=g["id"])
            goals.archive(db, g["id"])
        else:
            reason = " · ".join(waiting)[:512] or None
            if reason != g["reason"]:
                db.execute("UPDATE goals SET reason=? WHERE id=?", (reason, g["id"]))
