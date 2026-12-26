"""Private owner controls. Each approval covers exactly one civil window."""

import difflib
import json
import os
import re
import sqlite3
import time
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from . import (
    access,
    devrunner,
    git,
    goal_quality,
    knowledge,
    policy,
    profiles,
    scheduler,
    workflow,
)
from . import operations as ops
from .develop import digest, encode
from .store import Problem, config, event, require, tasks, unique_fields, write

ACTIVE = ("armed", "running")
OPEN = ("dispatch", "testing", "publication", "unknown")
ACTIONS = ("approve", "arm", "resume", "pause", "disarm")


def enabled(feature):
    require(
        feature not in os.getenv("ORVYN_GOAL_DISABLE", "").split(","),
        f"Goal {feature} disabled.",
    )


def now():
    return int(time.time())


def latest(db):
    return db.execute("SELECT * FROM goals ORDER BY id DESC LIMIT 1").fetchone()


def fingerprint(obj):
    return digest(encode(obj).encode())


def stamp(s, zone):
    try:
        dt = datetime.fromisoformat(s)
        tz = ZoneInfo(zone)
        ts = int(dt.replace(tzinfo=tz).timestamp())
        require(
            not dt.tzinfo
            and 2000 <= dt.year <= 9900
            and datetime.fromtimestamp(ts, tz).replace(tzinfo=None) == dt,
            "Use existing local times in whole seconds.",
        )
        return ts
    except (KeyError, TypeError, ValueError, OverflowError, OSError) as exc:
        raise Problem("Use ISO local timestamps and an IANA zone.") from exc


def template(db):
    start = now() + 300

    def iso(ts):
        return datetime.fromtimestamp(ts, timezone.utc).replace(tzinfo=None).isoformat()

    milestones = []
    for t in tasks(db):
        if t["state"] not in scheduler.READY:
            continue
        bound = profiles.bound(db, t["id"])
        worker = bound["slot"] if bound else t["worker"] or "W01"
        milestones.append(
            {
                "task": t["id"],
                "outcome": t["acceptance"] or t["goal"],
                "depends": [],
                "worker": worker,
                "model": profiles.profile(db, worker)["model"],
            }
        )
    return {
        "objective": next((t["goal"] for t in tasks(db)), ""),
        "workspace": "",
        "start": iso(start),
        "end": iso(start + 3600),
        "zone": "UTC",
        "seconds": 3600,
        "concurrency": 1,
        "calls": max(1, len(milestones)),
        "repairs": 0,
        "cents": 0,
        "reserve": 0,
        "timeout": 90,
        "test_slots": 1,
        "policy": "pause",
        "finish_seconds": 0,
        "milestones": milestones,
        "gates": [{"name": "regression", "argv": ["python3", "-m", "unittest"]}],
    }


def plain(value):
    return (
        isinstance(value, str)
        and value.strip()
        and value.isprintable()
        and len(value) <= 2048
    )


def validate(p):
    require(
        isinstance(p, dict)
        and set(p)
        == {
            "objective",
            "workspace",
            "start",
            "end",
            "zone",
            "seconds",
            "concurrency",
            "calls",
            "repairs",
            "cents",
            "reserve",
            "timeout",
            "test_slots",
            "policy",
            "finish_seconds",
            "milestones",
            "gates",
        },
        "Use the exact goal template fields.",
    )
    require(
        plain(p["objective"]) and plain(p["workspace"]),
        "Specify objective and managed workspace.",
    )
    for key, lo, hi in (
        ("seconds", 1, 86400),
        ("concurrency", 1, 4),
        ("calls", 0, 400),
        ("repairs", 0, 3),
        ("cents", 0, 10**9),
        ("reserve", 0, 10**9),
        ("timeout", 1, 120),
        ("test_slots", 1, 4),
        ("finish_seconds", 0, 86400),
    ):
        require(type(p[key]) is int and lo <= p[key] <= hi, f"Use {lo}–{hi} for {key}.")
    require(
        (p["cents"] == p["reserve"] == 0) or 0 < p["reserve"] <= p["cents"],
        "Specify both spending limit and per-turn estimate or zero for both.",
    )
    start, end = (stamp(p[k], p["zone"]) for k in ("start", "end"))
    require(start < end and end > now(), "Window closed or invalid.")
    require(
        (p["policy"] == "pause" and p["finish_seconds"] == 0)
        or (
            p["policy"] == "finish"
            and 0 < p["finish_seconds"] < min(p["seconds"], end - start)
        ),
        "For finish, reserve a positive final interval within the window. For pause, set finish_seconds to zero.",
    )
    graph = {}
    require(
        isinstance(p["milestones"], list) and 1 <= len(p["milestones"]) <= 100,
        "Specify 1–100 milestones.",
    )
    for m in p["milestones"]:
        require(
            isinstance(m, dict)
            and set(m) - {"successor_of", "handoff"}
            == {"task", "outcome", "depends", "worker", "model"}
            and type(m.get("successor_of", 0)) is int
            and type(m.get("handoff", False)) is bool
            and plain(m["outcome"])
            and plain(m["model"])
            and m["worker"] in profiles.SLOTS[1:5],
            "Specify outcome, model and managed W01–W04 worker.",
        )
        deps = m["depends"]
        require(
            type(m["task"]) is int
            and m["task"] not in graph
            and isinstance(deps, list)
            and all(type(n) is int for n in deps)
            and len(set(deps)) == len(deps),
            "Use unique integer task IDs.",
        )
        graph[m["task"]] = set(deps)
    while graph:
        ready = {k for k, v in graph.items() if not v}
        require(ready, "Missing or cyclic milestone dependency.")
        graph = {k: v - ready for k, v in graph.items() if k not in ready}
    if any(m.get("handoff") for m in p["milestones"]):
        require(
            all(m.get("handoff") for m in p["milestones"])
            and not any(p[k] for k in ("calls", "reserve", "cents", "repairs")),
            "Use a separate verification-only window with zero calls, cents, reserve and repairs.",
        )
    else:
        require(p["calls"] > 0, "Allow at least one managed call.")
    names = set()
    require(
        isinstance(p["gates"], list) and 1 <= len(p["gates"]) <= 12,
        "Specify 1–12 gates.",
    )
    for gate in p["gates"]:
        require(
            isinstance(gate, dict)
            and set(gate) == {"name", "argv"}
            and plain(gate["name"])
            and re.fullmatch(r"[a-zA-Z0-9_.+-]{1,64}", gate["name"])
            and gate["name"] not in names,
            "Name each gate uniquely.",
        )
        names.add(gate["name"])
        argv = gate["argv"]
        require(
            isinstance(argv, list)
            and 1 <= len(argv) <= 64
            and all(plain(x) for x in argv)
            and re.fullmatch(r"[a-zA-Z0-9_+-][a-zA-Z0-9_.+-]*", argv[0]),
            "Use an executable name and plain arguments.",
        )
    return start, end


def snapshot(db, p):
    cfg = config(db)
    require(
        (not policy.local(cfg) and not policy.isolated)
        or all(m.get("handoff") for m in p["milestones"]),
        "Offline projects cannot start managed turns.",
    )
    require(
        p["concurrency"] <= (cfg["slots"] if cfg["mode"] == "parallel" else 1),
        "Concurrency exceeds project mode.",
    )
    items = {}
    graph = {m["task"]: set(m["depends"]) for m in p["milestones"]}
    for m in p["milestones"]:
        n, w = m["task"], m["worker"]
        t = workflow.current(db, n)
        for dep in json.loads(t["deps"]):
            if dep in graph:
                graph[n].add(dep)
            else:
                require(
                    workflow.current(db, dep)["state"] == "done",
                    "Include unfinished task dependencies.",
                )
        require(
            not t["stale"] and not t["decision"] and not t["uncertain"],
            "Resolve task holds first.",
        )
        require(
            (m.get("handoff") or not profiles.member(db, w))
            and not db.execute(
                "SELECT 1 FROM schedules WHERE enabled=1 AND task=?", (n,)
            ).fetchone(),
            "Remove conflicting schedule or paired worker.",
        )
        if m.get("handoff"):
            recorded = goal_quality.evidence(db, t)
            require(
                t["source"] in ("manual", "tmux", "ssh", "cloud", "ollama")
                and (
                    t["state"] == "paused" or recorded and recorded["state"] == "passed"
                )
                and t["worker"] == w
                and t["model"] == m["model"]
                and t["checkpoint"]
                and (
                    not t["result"]
                    or recorded
                    and str(recorded["evidence"]) == str(t["result"])
                )
                and db.execute(
                    "SELECT 1 FROM attempts WHERE run=? AND branch=? AND start_sha<>?",
                    (t["run"], t["branch"], t["checkpoint"]),
                ).fetchone(),
                "Select a stopped, untested handoff with its assigned worker, model and verified branch.",
            )
            if t["source"] == "ssh":
                require(
                    workflow.returned(db, t["run"]), "Wait for a signed worker result."
                )
            if t["source"] == "cloud":
                require(
                    db.execute(
                        "SELECT 1 FROM jobs WHERE run=? AND state='verified' AND cancel=0",
                        (t["run"],),
                    ).fetchone(),
                    "Retrieve and verify the Cloud result first.",
                )
        worker = profiles.snapshot(db, w)
        require(worker["enabled"], "Disabled worker.")
        ops.development(db, w, n)
        info = {
            k: t[k]
            for k in (
                "revision",
                "base",
                "target_sha",
                "goal",
                "paths",
                "deps",
                "required_checks",
                "acceptance",
                "priority",
                "name",
            )
        }
        info.update(
            worker=worker,
            instructions=workflow.plan_text(db, t),
            shared=digest(workflow.shared_files(db, t).encode()),
            context=fingerprint(knowledge.task_context(db, n)),
            decisions=[
                r[0]
                for r in db.execute(
                    "SELECT proposal FROM decisions WHERE task=? AND state='approved' ORDER BY id",
                    (n,),
                )
            ],
        )
        items[str(n)] = info
    while graph:
        ready = {k for k, v in graph.items() if not v}
        require(ready, "Milestones conflict with task dependencies.")
        graph = {k: v - ready for k, v in graph.items() if k not in ready}
    revisions = [ops.setting(db, "meter_" + scope) for scope in ("hub", "project")]
    return {
        **({"spending_revisions": revisions} if any(revisions) else {}),
        "budgets": [
            dict(b) for b in db.execute("SELECT * FROM budgets ORDER BY scope")
        ],
        "project": {k: cfg[k] for k in ("repo", "remote", "target", "mode", "slots")},
        "tasks": items,
        "runner": goal_quality.environment(p),
    }


def interrupt(db, g, state, reason):
    db.execute(
        "UPDATE goals SET state=?,reason=?,generation=generation+1 WHERE id=?",
        (state, reason, g["id"]),
    )
    for t in db.execute(
        """SELECT p.* FROM plans p JOIN goal_actions a USING(run)
            WHERE a.goal=? AND p.state IN ('running','launching')""",
        (g["id"],),
    ).fetchall():
        ops.restrict(db, t, "goal")
    event(db, "goal." + state, number=g["id"])
    try:
        archive(db, g["id"])
    except sqlite3.OperationalError as exc:
        if "meter_operations" not in str(exc):
            raise
        # Do not roll back a stop because the optional report could not be built.
        event(db, "goal.report_unavailable", number=g["id"])


def archive(db, number):
    summary = report(db, number)
    # The immutable review document already lives in goals.
    for key in ("review", "diff"):
        summary.pop(key, None)
    db.execute(
        "INSERT INTO goal_reports(goal,created,body) VALUES(?,?,?)",
        (number, now(), encode(summary)),
    )


def draft(db, p, authorize=lambda: None):
    enabled("planning")
    require(len(encode(p)) <= 262144, "Goal exceeds 256 KiB.")
    start, end = validate(p)
    with write(db):
        authorize()
        old = latest(db)
        for m in p["milestones"]:
            t = workflow.current(db, m["task"])
            require(
                t["state"] in scheduler.READY
                or (
                    old
                    and db.execute(
                        "SELECT 1 FROM goal_actions WHERE goal=? AND run=?",
                        (old["id"], t["run"]),
                    ).fetchone()
                ),
                "Use approved tasks.",
            )
        origins = {}
        for m in p["milestones"]:
            t = workflow.current(db, m["task"])
            prior = m.get("successor_of")
            if not prior:
                match = db.execute(
                    """SELECT p.id FROM plans p JOIN repairs r ON r.task=p.id
                    WHERE p.id<? AND p.state='closed' AND p.goal=? AND p.paths=? AND p.acceptance IS ?
                    ORDER BY p.id DESC LIMIT 1""",
                    (t["id"], t["goal"], t["paths"], t["acceptance"]),
                ).fetchone()
                prior = match and match[0]
            if prior:
                require(
                    prior < t["id"]
                    and db.execute(
                        "SELECT 1 FROM plans WHERE id=? AND state='closed'", (prior,)
                    ).fetchone(),
                    "Successor must reference a previous closed task.",
                )
                origins[str(t["id"])] = prior
        body = {
            "lineage": origins,
            "plan": p,
            "start": start,
            "end": end,
            "snapshot": snapshot(db, p),
            "initial": {
                str(m["task"]): {
                    k: workflow.current(db, m["task"])[k]
                    for k in ("run", "checkpoint", "attempt", "next_step", "review")
                }
                for m in p["milestones"]
            },
            "parent": old["digest"] if old else None,
            "permissions": [
                "verify stopped handoff",
                "isolated gates",
                "propose documentation",
            ]
            if p["milestones"][0].get("handoff")
            else [
                "managed turn",
                "retrieve",
                "isolated gates",
                "diagnose",
                "propose documentation",
            ]
            + (["repair"] if p["repairs"] else []),
            "stop": "Reserve final seconds to finish existing work. Request interruption at the hard deadline. Publish, review and merge manually."
            if p["policy"] == "finish"
            else "Request interruption at the deadline. Publish, review and merge manually.",
        }
        if old and old["state"] in (*ACTIVE, "approved", "paused"):
            interrupt(db, old, "superseded", "Review changed plan")
        n = db.execute(
            "INSERT INTO goals(digest,body,state) VALUES(?,?,'draft')",
            (fingerprint(body), encode(body)),
        ).lastrowid
        event(db, "goal.draft", number=n)
    return report(db)


def check(db, g):
    body = json.loads(g["body"])
    p = body["plan"]
    enabled("dispatch")
    enabled("tests")
    if p["repairs"]:
        enabled("repairs")
    if p["concurrency"] > 1:
        enabled("parallel")
    current = snapshot(db, p)
    approved = body["snapshot"]
    caps = {b["scope"]: b for b in current.pop("budgets")}
    for prior in approved.get("budgets", []):
        live = caps.get(prior["scope"], {})
        require(
            all(
                live.get(k) and live[k] <= v
                for k, v in prior.items()
                if k != "scope" and v is not None
            ),
            "Approved budget relaxed. Review a fresh plan.",
        )
    require(
        fingerprint(body) == g["digest"]
        and current == {k: v for k, v in approved.items() if k != "budgets"},
        "Plan inputs changed. Draft and approve again.",
    )
    require(not config(db)["recovery"], "Recovery hold.")
    for m in p["milestones"]:
        ops.check_stop(db, m["worker"])
    for key, prior in body["initial"].items():
        current = db.execute(
            "SELECT * FROM goal_actions WHERE goal=? AND task=? ORDER BY cycle DESC LIMIT 1",
            (g["id"], int(key)),
        ).fetchone()
        t = workflow.current(db, int(key))
        if current:
            require(current["run"] == t["run"], "Assignment changed. Reapprove.")
            if current["state"] in ("passed", "retry"):
                require(
                    t["checkpoint"] == current["sha"]
                    and str(t["result"]) == str(current["evidence"]),
                    "Evidence changed. Reapprove.",
                )
        else:
            require(
                all(t[k] == v for k, v in prior.items()),
                "Task inputs changed. Reapprove.",
            )
    return body


def require_source(db, t):
    a = goal_quality.evidence(db, t)
    if a:
        current = latest(db)
        if current["id"] != a["goal"] and current["state"] in (
            *ACTIVE,
            "draft",
            "approved",
            "paused",
        ):
            require(
                str(t["id"]) not in json.loads(current["body"])["snapshot"]["tasks"],
                "A newer goal controls this task. Verify it under the new plan or disarm that plan.",
            )
        goal_quality.require_current(db, t, a)
        require(
            a["state"] == "passed"
            and a["sha"] == t["checkpoint"]
            and db.execute(
                "SELECT 1 FROM checks WHERE id=? AND plan=? AND run=? AND target=? AND sha=? AND passed=1 AND source='overnight'",
                (a["evidence"], t["id"], t["run"], t["target_sha"], t["checkpoint"]),
            ).fetchone(),
            "Missing passing goal gates for this exact attempt, checkpoint and target. Replan changed work.",
        )


def transition(db, op, key, authorize=lambda: None):
    g = latest(db)
    require(
        g and g["digest"] == key and op in ACTIONS, "Review the current goal digest."
    )
    safe = op in ("pause", "disarm")
    if not safe:
        from .develop import enabled as dev_enabled

        require(dev_enabled("run") and dev_enabled("inspect"), "Runner disabled.")
        cfg = config(db)
        head = git.head(cfg, cfg["target"])
        require(devrunner.capabilities()["run"], "Isolated runner unavailable.")
    with write(db, recover=safe):
        authorize()
        current = latest(db)
        require(
            current["digest"] == g["digest"]
            and (safe or current["generation"] == g["generation"]),
            "Goal changed. Review again.",
        )
        g = current
        if safe:
            require(
                g["state"] in (*ACTIVE, "paused")
                or (op == "disarm" and g["state"] in ("draft", "approved")),
                "No active approval.",
            )
            interrupt(db, g, "paused" if op == "pause" else "disarmed", "Owner " + op)
        else:
            body = check(db, g)
            require(now() < (g["deadline"] or body["end"]), "Deadline passed.")
            require(
                not db.execute(
                    "SELECT 1 FROM goal_actions WHERE state IN ('dispatch','testing','unknown') OR (state='publication' AND goal<>?)",
                    (g["id"],),
                ).fetchone(),
                "Inspect unresolved attempts first.",
            )
            for m in body["plan"]["milestones"]:
                t = workflow.current(db, m["task"])
                require(t["target_sha"] == head, "Target changed. Replan.")
                if op != "resume":
                    require(t["state"] in scheduler.READY, "Use ready tasks.")
                    if m.get("handoff"):
                        require(
                            not goal_quality.evidence(db, t),
                            "Attempt already reserved.",
                        )
                    else:
                        profiles.guard(db, t, m["worker"], "managed", m["model"])
            if op == "approve":
                require(g["state"] == "draft", "Approve a fresh draft.")
                for task, prior in body.get("lineage", {}).items():
                    db.execute(
                        """INSERT INTO repairs(task,failures) SELECT ?,failures FROM repairs WHERE task=?
                        ON CONFLICT(task) DO UPDATE SET failures=max(failures,excluded.failures)""",
                        (int(task), prior),
                    )
                    ops.save(db, "goal_predecessor_" + task, prior)
                db.execute(
                    "UPDATE goals SET state='approved',actor=?,approved=? WHERE id=?",
                    (access.actor.get(), now(), g["id"]),
                )
            else:
                require(
                    g["approved"]
                    and g["state"] == ("paused" if op == "resume" else "approved"),
                    "Explicit approval required before arming. Resume only paused goals.",
                )
                if op == "resume":
                    db.execute(
                        "UPDATE goal_actions SET generation=? WHERE goal=? AND state='publication'",
                        (g["generation"], g["id"]),
                    )
                db.execute(
                    "UPDATE goals SET state='armed',lease=?,reason=NULL,observed=? WHERE id=?",
                    (config(db)["lease"], now(), g["id"]),
                )
            event(db, "goal." + op, number=g["id"])
    return report(db)


def ledger(db, g):
    if json.loads(g["body"])["plan"]["milestones"][0].get("handoff"):
        return 0, 0
    return db.execute(
        """SELECT count(*),coalesce(sum(coalesce(a.actual,a.reserved) +
           coalesce((SELECT sum(c.actual) FROM meter_operations c WHERE c.corrects=a.run),0)),0)
           FROM goal_actions a WHERE a.goal=?""",
        (g["id"],),
    ).fetchone()


def report(db, number=None):
    g = (
        latest(db)
        if number is None
        else db.execute("SELECT * FROM goals WHERE id=?", (number,)).fetchone()
    )
    if not g:
        require(number is None, "Unknown goal revision.")
        return {"state": "empty", "template": template(db)}
    body = json.loads(g["body"])
    p = body["plan"]
    calls, cents = ledger(db, g)
    actions = [
        dict(
            a,
            changes=ops.setting(db, "goal_diff_" + a["run"], {}),
            retry_at=ops.setting(db, "goal_retry_" + a["run"]),
            diagnosis=ops.setting(db, "goal_diagnosis_" + a["run"]),
        )
        for a in db.execute(
            """SELECT a.*,coalesce((SELECT sum(actual) FROM meter_operations WHERE corrects=a.run),0) AS correction_cents,j.state provider,j.turn,x.branch,x.start_sha,g.digest FROM goal_actions a JOIN attempts x USING(run) JOIN goals g ON g.id=a.goal LEFT JOIN jobs j USING(run)
        WHERE a.goal=? ORDER BY a.rowid""",
            (g["id"],),
        )
    ]
    gates = [
        dict(r)
        for r in db.execute(
            "SELECT c.* FROM goal_checks c JOIN goal_actions a USING(run) WHERE goal=? ORDER BY c.rowid",
            (g["id"],),
        )
    ]
    before = db.execute(
        "SELECT body FROM goals WHERE digest=?", (body["parent"],)
    ).fetchone()

    def lines(doc):
        return json.dumps(doc, indent=2, sort_keys=True).splitlines()

    notes = ["## Proposed development update", ""]
    progress = []
    quality = []
    for action in actions:
        if action["finished"] or action["state"] == "publication":
            task = db.execute(
                "SELECT * FROM plans WHERE id=?", (action["task"],)
            ).fetchone()
            quality.append(
                {
                    "task": task["id"],
                    "run": action["run"],
                    "candidate": task["candidate"]
                    if task["run"] == action["run"]
                    else None,
                    "checks": goal_quality.matrix(db, task, action, body),
                }
            )
    for m in p["milestones"]:
        t = db.execute("SELECT * FROM plans WHERE id=?", (m["task"],)).fetchone()
        a = next((a for a in reversed(actions) if a["task"] == m["task"]), None)
        status = a["state"] if a else "waiting"
        if status == "passed" and (
            t["run"] != a["run"]
            or t["checkpoint"] != a["sha"]
            or t["stale"]
            or t["target_sha"]
            != body["snapshot"]["tasks"][str(m["task"])]["target_sha"]
        ):
            status = "historical"
        if status == "passed":
            notes.append(goal_quality.proposal(db, t, a))
        progress.append(
            {
                "task": m["task"],
                "state": status,
                "workflow": t["state"],
                "worker": m["worker"],
                "outcome": m["outcome"],
                "depends": m["depends"],
                "decision": "Recheck changed revision"
                if status == "historical"
                else (a["reason"] or status)
                if a
                else "Check dependencies and launch limits",
            }
        )

    from . import metering

    balances = metering.status(db)
    return {
        "spending_policies": balances,
        "id": g["id"],
        "digest": g["digest"],
        "state": g["state"],
        "reason": g["reason"],
        "approved": g["approved"],
        "actor": g["actor"],
        "started": g["started"],
        "deadline": g["deadline"] or body["end"],
        "seconds_left": max(0, (g["deadline"] or body["end"]) - now())
        if g["state"] in (*ACTIVE, "paused", "approved", "draft")
        else 0,
        "launch_cutoff": (g["deadline"] or body["end"]) - p["finish_seconds"],
        "calls_left": p["calls"] - calls,
        "committed_cents": cents,
        "unsettled_cents": sum(a["reserved"] for a in actions if a["actual"] is None),
        "actual_cents": cents
        - sum(a["reserved"] for a in actions if a["actual"] is None)
        if any(a["actual"] is not None for a in actions)
        else None,
        "unknown_charges": sum(a["actual"] is None for a in actions),
        "provider_calls_reserved": calls,
        "repairs_started": sum(a["cycle"] > 0 for a in actions),
        "failed_gates": [
            {"gate": c["gate"], "tree": c["tree"], "run": c["run"], "exit": c["code"]}
            for c in gates
            if c["status"] == "failed"
        ],
        "context_hold": bool(db.execute("SELECT 1 FROM batch").fetchone()),
        "recovery": bool(config(db)["recovery"]),
        "stops": [r[0] for r in db.execute("SELECT scope FROM stops")],
        "remaining_cents": p["cents"] - cents if p["cents"] else None,
        "progress": progress,
        "quality": quality,
        "history": [
            dict(row)
            for row in db.execute(
                "SELECT id,created FROM goal_reports WHERE goal=? ORDER BY id DESC LIMIT 50",
                (g["id"],),
            )
        ],
        "warnings": (
            [
                "Usage or spending evidence expires after five minutes. Refresh it before every launch or shorten this window."
            ]
            if db.execute(
                "SELECT 1 FROM budgets WHERE usage IS NOT NULL OR cents IS NOT NULL"
            ).fetchone()
            else []
        )
        + (
            ["Provider call limit below milestone count"]
            if p["calls"] and p["calls"] < len(progress)
            else []
        )
        + (
            ["Estimated spending cannot cover all initial turns"]
            if p["reserve"] * len(progress) > p["cents"]
            else []
        )
        + (
            ["Empty paths grant project-wide scope"]
            if any(
                not json.loads(task["paths"])
                for task in body["snapshot"]["tasks"].values()
            )
            else []
        ),
        "capabilities": {
            "managed": "One turn per attempt, exact branch publication and provider sync required",
            "other_connectors": "Verification only on a stopped, published handoff",
            "spending": "Owner estimates with receipt settlement",
            "runner": "Linux Bubblewrap, private copy in /work, network disabled",
        },
        "actions": actions,
        "gates": gates,
        "documentation": "\n".join(notes),
        "review": body,
        "diff": list(
            difflib.unified_diff(lines(json.loads(before[0])), lines(body), lineterm="")
        )
        if before
        else [],
    }


def options(add):
    p = add("goal", "Review and control bounded overnight development")
    sub = p.add_subparsers(dest="action", required=True)
    for op in ACTIONS:
        sub.add_parser(op).add_argument("digest")
    sub.add_parser("draft").add_argument("file", type=Path)
    for op in ("review", "status", "template", "simulate"):
        sub.add_parser(op)
    report_parser = sub.add_parser("report")
    report_parser.add_argument("--id", type=int)
    report_parser.add_argument("--snapshot", type=int)
    document = sub.add_parser("document")
    document.add_argument("run")
    document.add_argument("--candidate", required=True)
    review = document.add_mutually_exclusive_group(required=True)
    review.add_argument("--reviewed", action="store_true")
    review.add_argument("--no-update", metavar="REASON")
    report_parser.add_argument(
        "--docs", action="store_true", help="Print the proposed Markdown update only"
    )
    r = sub.add_parser("resolve")
    r.add_argument("run")
    r.add_argument("--reason", required=True)
    s = sub.add_parser("settle")
    s.add_argument("run")
    s.add_argument("cents", type=int)
    s.add_argument("receipt")


def command(db, a):
    if a.action == "template":
        result = template(db)
    elif a.action == "simulate":
        g = latest(db)
        require(g, "Save a draft first.")
        body = json.loads(g["body"])
        check(db, g)
        p = body["plan"]
        # Dependency waves at the approved start, assuming every gate passes.
        pending = list(p["milestones"])
        done = set()
        waves = []
        limit = p["calls"] or len(pending)
        while pending and len(done) < limit:
            wave = []
            workers = set()
            for m in pending:
                if (
                    len(wave) >= p["concurrency"]
                    or len(done) + len(wave) >= limit
                    or (len(done) + len(wave) + 1) * p["reserve"] > p["cents"]
                ):
                    break
                t = body["snapshot"]["tasks"][str(m["task"])]
                if (
                    not set(m["depends"]) <= done
                    or m["worker"] in workers
                    or json.loads(t["deps"])
                ):
                    continue
                if any(
                    scheduler.overlaps(
                        json.loads(t["paths"]),
                        json.loads(body["snapshot"]["tasks"][str(n)]["paths"]),
                    )
                    for n in done.union(wave)
                ):
                    continue
                wave.append(m["task"])
                workers.add(m["worker"])
            if not wave:
                break
            waves.append(wave)
            done.update(wave)
            pending = [m for m in pending if m["task"] not in done]
        result = {
            "simulation": "Best case after manual publication of each wave. No external actions.",
            "waves": waves,
            "needs_owner_or_capacity": [m["task"] for m in pending],
            "reserved_cents": len(done) * p["reserve"],
        }
    elif a.action == "draft":
        require(a.file.stat().st_size <= 262144, "Goal exceeds 256 KiB.")
        result = draft(
            db, json.loads(a.file.read_text(), object_pairs_hook=unique_fields)
        )
    elif a.action in ACTIONS:
        result = transition(db, a.action, a.digest)
    elif a.action == "document":
        result = goal_quality.decide(
            db, a.run, a.candidate, "reviewed" if a.reviewed else a.no_update
        )
    elif a.action == "report" and a.snapshot is not None:
        row = db.execute(
            "SELECT * FROM goal_reports WHERE id=?", (a.snapshot,)
        ).fetchone()
        require(row and a.id in (None, row["goal"]), "Unknown report snapshot.")
        result = json.loads(row["body"])
    elif a.action == "resolve":
        require(
            db.execute("SELECT 1 FROM goal_actions WHERE run=?", (a.run,)).fetchone(),
            "Unknown goal attempt.",
        )
        with workflow.launch_guard(a.run), write(db):
            row = db.execute(
                """SELECT a.*,p.state task_state,p.uncertain,j.state provider,g.state goal_state
                FROM goal_actions a JOIN goals g ON g.id=a.goal JOIN plans p ON p.id=a.task
                LEFT JOIN jobs j ON a.run=j.run WHERE a.run=?""",
                (a.run,),
            ).fetchone()
            require(
                row
                and row["state"] in ("unknown", "publication")
                and row["goal_state"] not in ACTIVE
                and row["task_state"] not in scheduler.BUSY
                and not row["uncertain"]
                and row["provider"]
                in (None, "verified", "stopped", "failed", "interrupted")
                and plain(a.reason),
                "Pause, reconcile the provider and confirm the task stopped first.",
            )
            db.execute(
                "UPDATE goal_actions SET state='blocked',finished=?,reason=? WHERE run=?",
                (now(), "Owner resolved incomplete work · " + a.reason, a.run),
            )
            event(db, "goal.resolved", run=a.run, task_id=row["task"])
        result = report(db, row["goal"])
    elif a.action == "settle":
        with write(db, recover=True):
            require(
                0 <= a.cents <= 10**9
                and plain(a.receipt)
                and db.execute(
                    "UPDATE goal_actions SET actual=?,receipt=? WHERE run=? AND actual IS NULL AND state NOT IN ('dispatch','testing','unknown')",
                    (a.cents, digest(a.receipt.strip().encode()), a.run),
                ).rowcount,
                "Use an unsettled returned attempt and nonnegative cents.",
            )
            from . import metering

            metering.settle(db, a.run, a.cents, digest(a.receipt.strip().encode()))
            event(db, "goal.settled", run=a.run)
        result = report(db)
    else:
        result = report(db, getattr(a, "id", None))
        if a.action == "report" and "id" in result:
            with write(db, recover=True):
                archive(db, result["id"])
    if getattr(a, "docs", False):
        require("documentation" in result, "No goal report.")
        return result["documentation"]
    return json.dumps(result, indent=2)
