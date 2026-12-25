"""Commit-time, bounded Living Hub observations. Only typed public facts go on wire."""

import hashlib
import json
import time
import uuid
import zlib

from . import policy
from .store import require

SLOTS = ("M01", "W01", "W02", "W03", "W04", "R01")
STATES = {
    "approved",
    "offered",
    "launching",
    "running",
    "reporting",
    "paused",
    "changes",
    "submitted",
    "reviewed",
    "authorized",
    "done",
    "closed",
}
ACTIONS = {
    "hub.started",
    "hub.stopped",
    "plan.approved",
    "approved",
    "assigned",
    "checkpoint",
    "paused",
    "submitted",
    "reviewed",
    "merge.approved",
    "launched",
    "target.invalidated",
    "target.refreshed",
    "assign.approved",
    "handoff.approved",
    "offer.cancelled",
    "pause.requested",
    "completed",
    "tested",
    "retesting",
    "build.recorded",
    "ci.recorded",
    "worker.result",
    "worker.returned",
    "worker.pause",
    "session.created",
    "context.flagged",
    "context.resumed",
    "recovery.approved",
    "stop.requested",
    "stop.cleared",
    "resolution.reviewed",
    "resolution.applied",
    "resolution.staged",
    "resolution.rejected",
    "assistance.ask",
    "assistance.reply",
    "assistance.resolve",
    "assistance.escalate",
    "assistance.reopen",
    "assistance.cancel",
}
LIMIT = 10000
BUDGET = 16 * 1024 * 1024


def slot(value):
    return value if value in SLOTS else None


def cues(db, events):
    result = []
    for row in events:
        action = row["action"]
        if action not in ACTIONS:
            continue
        cue = {"kind": action, "task": row["plan"]}
        if action.startswith("assistance."):
            q = db.execute(
                """SELECT q.task,q.sender,q.recipient,p.actor FROM posts p
                JOIN questions q ON q.id=p.question WHERE p.id=?""",
                (json.loads(row["details"]).get("post"),),
            ).fetchone()
            if not q:
                continue
            target = (
                "M01"
                if action == "assistance.escalate"
                else q["sender"]
                if action == "assistance.reply"
                else q["recipient"]
            )
            cue.update(task=q["task"], sender=slot(q["actor"]), recipient=slot(target))
            if q["actor"] == "owner":
                cue["via_owner"] = True
        elif action in (
            "assigned",
            "session.created",
            "context.flagged",
            "resolution.reviewed",
        ):
            cue["worker"] = slot(json.loads(row["details"]).get("worker"))
        if action == "assigned":
            old = db.execute(
                "SELECT worker FROM attempts WHERE task=? ORDER BY number DESC LIMIT 1 OFFSET 1",
                (row["plan"],),
            ).fetchone()
            cue["from"] = slot(old[0]) if old else None
        if action == "reviewed":
            details = json.loads(row["details"])
            cue["reviewer"] = (
                "M01" if details.get("author", "").startswith("M01 / ") else "Operator"
            )
            cue["result"] = (
                "passed" if details.get("verdict") == "PASS" else "changes requested"
            )
        if action == "resolution.reviewed":
            cue["result"] = (
                "passed"
                if json.loads(row["details"]).get("state") == "reviewed"
                else "blocked"
            )
        result.append(cue)
    return result


def scene(db, cfg):
    stops = [
        r[0]
        for r in db.execute("SELECT scope FROM stops ORDER BY scope")
        if r[0] in (*SLOTS, "all")
    ]
    flags = [
        r[0]
        for r in db.execute(
            "SELECT worker FROM sessions WHERE archived IS NULL AND flagged=1 ORDER BY worker"
        )
        if slot(r[0])
    ]
    # Use the captured Context Mode participants. New assignments cannot be
    # inferred from the slots that happen to be active at playback time.
    batch = (
        [
            {
                "worker": row["worker"],
                "task": row["task"],
                "state": row["state"] if row["state"] in STATES else "unknown",
            }
            for row in db.execute("""SELECT a.worker,a.task,p.state FROM batch b
            JOIN attempts a USING(run) JOIN plans p ON p.id=a.task ORDER BY a.task""")
            if slot(row["worker"])
        ]
        if flags
        else []
    )
    tasks = []
    scope = []
    green = not (cfg["recovery"] or stops)
    parallel = cfg["mode"] == "parallel"
    offline = policy.local(cfg)
    # Limit pathological projects and never claim complete evidence on truncation.
    rows = db.execute(
        """SELECT p.id,p.worker,o.worker offered_to,a.slot,p.state,p.attempt,p.run,p.checkpoint,p.target_sha,
        p.candidate,p.stale,p.uncertain,p.decision,p.required_checks,c.passed tests,b.passed build,i.passed ci,i.source ci_source,ctl.pause IS NOT NULL pausing,
        EXISTS(SELECT 1 FROM questions q WHERE q.task=p.id AND q.blocking=1
        AND q.state IN ('waiting','answered','escalated')) blocked
        FROM plans p LEFT JOIN assignments a ON a.task=p.id
        LEFT JOIN offers o ON o.plan=p.id AND o.state='pending'
        LEFT JOIN controls ctl ON ctl.run=p.run
        LEFT JOIN checks c ON c.id=p.result AND c.plan=p.id AND c.run=p.run
        AND c.sha=p.checkpoint AND c.target=p.target_sha AND (NOT :local OR c.source='local')
        LEFT JOIN integrations b ON b.id=p.build AND b.task=p.id AND b.run=p.run
        AND b.head=p.checkpoint AND b.target=p.target_sha AND b.candidate=p.candidate
        AND b.kind='build' AND (NOT :local OR b.source='local')
        LEFT JOIN integrations i ON i.id=p.ci AND i.task=p.id AND i.run=p.run
        AND i.head=p.checkpoint AND i.target=p.target_sha AND i.candidate=p.candidate
        AND i.kind='ci' AND (NOT :local OR i.source='local')
        WHERE p.revision=(SELECT max(id) FROM revisions) AND p.state NOT IN ('draft','rejected','closed') ORDER BY p.id DESC LIMIT 501""",
        {"local": offline},
    ).fetchall()
    for t in reversed(rows[:500]):
        state = t["state"] if t["state"] in STATES else "unknown"
        task = {
            "id": t["id"],
            "worker": slot(t["worker"]),
            "planned_slot": slot(t["slot"]),
            "offered_to": slot(t["offered_to"]),
            "pausing": bool(t["pausing"])
            and state in ("launching", "running", "reporting"),
            "decision": bool(t["decision"]),
            "simulated": t["ci_source"] == "simulation",
            "state": state,
            "attempt": t["attempt"],
            "blocked": bool(t["blocked"]),
            "uncertain": bool(t["uncertain"]),
            "stale": bool(t["stale"]),
        }
        for key in ("tests", "build", "ci") if parallel else ("tests",):
            task[key] = None if t[key] is None else bool(t[key])
        tasks.append(task)
        scope.append(
            [
                t[k]
                for k in (
                    "id",
                    "attempt",
                    "checkpoint",
                    "target_sha",
                    "candidate",
                    "required_checks",
                )
            ]
        )
        if state == "done":
            continue
        green &= bool(
            state in ("running", "paused", "submitted", "reviewed", "authorized")
            and not (t["stale"] or t["uncertain"] or t["blocked"] or t["decision"])
            and not task["pausing"]
            and task["tests"]
            and (not parallel or (task["build"] and task["ci"]))
        )
    passed = bool(
        any(t["state"] != "done" for t in tasks) and green and len(rows) <= 500
    )
    key = hashlib.sha256(json.dumps(scope).encode()).hexdigest() if passed else None
    return {
        "tasks": tasks,
        "mode": "parallel" if parallel else "relay",
        "stops": stops,
        "flags": flags,
        "batch": batch,
        "recovery": bool(cfg["recovery"]),
        "passed": passed,
        "partial": len(rows) > 500,
    }, key


def capture(db, cursor):
    events = db.execute(
        "SELECT action,plan,details FROM events WHERE seq>? ORDER BY seq", (cursor,)
    ).fetchall()
    cfg = db.execute("SELECT mode,remote,recovery,lease FROM hub").fetchone()
    closing = any(e["action"] == "hub.stopped" for e in events)
    if not cfg or not (cfg["lease"] or closing):
        return
    prev = db.execute(
        "SELECT id,session,position,fingerprint FROM timeline ORDER BY id DESC LIMIT 1"
    ).fetchone()
    new = not prev or any(e["action"] == "hub.started" for e in events)
    snapshot, key = scene(db, cfg)
    snapshot["simulation"] = cfg["lease"] == "simulation" or any(
        t["simulated"] for t in snapshot["tasks"]
    )
    snapshot["online"] = not closing
    raw = json.dumps(snapshot, separators=(",", ":")).encode()
    fingerprint = hashlib.sha256(raw).hexdigest()
    actions = cues(db, events)
    if not new and not actions and fingerprint == prev["fingerprint"]:
        return
    # Keep the last successful scope independently of the rolling history.
    # Repeated checks after retention trimming must not replay a celebration.
    from .operations import save, setting

    if key and setting(db, "timeline_success") != key:
        seen = db.execute("SELECT 1 FROM timeline WHERE success=?", (key,)).fetchone()
        save(db, "timeline_success", key)
        if not closing and not new and not seen:
            actions.append({"kind": "checks.passed"})
    if not actions:
        actions = [{"kind": "state.changed"}]
    if len(actions) > 64:
        actions = actions[:63] + [{"kind": "gap"}]
    packed = zlib.compress(raw, 1)
    labels = json.dumps(actions, separators=(",", ":"))
    size = len(packed) + len(labels) + 256
    session = uuid.uuid4().hex if new else prev["session"]
    pos = 0 if new else prev["position"] + 1
    last = db.execute(
        """INSERT INTO timeline(session,position,stamp,cues,scene,fingerprint,success,size)
        VALUES(?,?,?,?,?,?,?,?)""",
        (
            session,
            pos,
            time.time_ns() // 1000000,
            labels,
            packed,
            fingerprint,
            key,
            size,
        ),
    ).lastrowid
    used = db.execute("SELECT bytes FROM timeline_meta").fetchone()[0] + size
    while (
        used > BUDGET
        or db.execute("SELECT 1 FROM timeline WHERE id=?", (last - LIMIT,)).fetchone()
    ):
        old = db.execute("SELECT id,size FROM timeline ORDER BY id LIMIT 1").fetchone()
        if not old or old["id"] == last:
            break
        used -= old["size"]
        db.execute("DELETE FROM timeline WHERE id=?", (old["id"],))
    db.execute("UPDATE timeline_meta SET bytes=?", (used,))


def latest(db, grant, prefix=""):
    project = db.execute("SELECT project FROM timeline_meta").fetchone()[0]
    if not grant:
        return {"project": project}
    row = db.execute(
        "SELECT session,position,success IS NOT NULL AS passed FROM timeline ORDER BY id DESC LIMIT 1"
    ).fetchone()
    result = {"project": project, "shared": True}
    if row:
        result.update(
            session=prefix + row["session"],
            position=row["position"],
            passed=bool(row["passed"]),
        )
    return result


def decode(row):
    """Refuse damaged observations and unknown labels at the sharing boundary."""
    try:
        stream = zlib.decompressobj()
        raw = stream.decompress(row["scene"], 512 * 1024)
        require(
            stream.eof
            and not stream.unused_data
            and hashlib.sha256(raw).hexdigest() == row["fingerprint"],
            "Invalid checkpoint",
        )
        actions = json.loads(row["cues"])
        require(isinstance(actions, list) and 1 <= len(actions) <= 64, "Invalid labels")
        for cue in actions:
            require(
                isinstance(cue, dict)
                and cue.get("kind")
                in (*ACTIONS, "gap", "checks.passed", "state.changed"),
                "Unknown event",
            )
            for key, value in cue.items():
                if key == "kind":
                    continue
                if key == "task":
                    require(value is None or type(value) is int, "Invalid task")
                elif key in ("sender", "recipient", "worker", "from"):
                    require(value is None or slot(value), "Invalid slot")
                elif key == "via_owner":
                    require(value is True, "Invalid source")
                elif key == "reviewer":
                    require(value in ("M01", "Operator"), "Invalid reviewer")
                else:
                    require(
                        key == "result"
                        and value in ("passed", "blocked", "changes requested"),
                        "Invalid label",
                    )
        return raw, actions
    except (zlib.error, TypeError, RecursionError) as exc:
        raise ValueError("Unavailable checkpoint") from exc


def read(db, route, q, prefix=""):
    # Every entry is a self-contained checkpoint, including the first retained one.
    db.execute("BEGIN")
    if route == "/timeline/sessions":
        offset = int(q.get("offset", 0))
        require(0 <= offset < LIMIT, "Invalid offset")
        return [
            {**dict(r), "session": prefix + r["session"]}
            for r in db.execute(
                """SELECT session,min(position) first,max(position) last,
          min(stamp) started FROM timeline GROUP BY session ORDER BY max(id) DESC LIMIT 30 OFFSET ?""",
                (offset,),
            )
        ]
    require(q["session"].startswith(prefix), "Invalid viewer")
    session = q["session"][len(prefix) :]
    low, high = db.execute(
        "SELECT min(position),max(position) FROM timeline WHERE session=?", (session,)
    ).fetchone()
    require(low is not None, "Unavailable session")
    if route == "/timeline/snapshot":
        start = end = int(q.get("at", high))
    else:
        start = int(q.get("after", low - 1)) + 1
        end = int(q.get("until", high))
    require(low <= start <= end <= high, "Unavailable interval")
    items = []
    size = 0
    for r in db.execute(
        """SELECT position,stamp,cues,scene,fingerprint FROM timeline WHERE session=? AND
            position BETWEEN ? AND ? ORDER BY position LIMIT 200""",
        (session, start, end),
    ):
        require(r["position"] == start + len(items), "Gap in session")
        raw, actions = decode(r)
        size += len(raw) + len(r["cues"]) + 100
        if items and size > 512 * 1024:
            break
        items.append(
            {
                "position": r["position"],
                "stamp": r["stamp"],
                "cues": actions,
                "scene": json.loads(raw),
            }
        )
    require(items, "No observations")
    return {
        "version": 1,
        "session": prefix + session,
        "first": low,
        "last": end,
        "items": items,
    }
