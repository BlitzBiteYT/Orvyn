"""Project-local task transitions and dashboard projections."""

import time

from .store import require


def observe(db):
    from .scheduler import board

    now = int(time.time())
    prior = {
        r["task"]: r for r in db.execute("SELECT * FROM intervals WHERE ended IS NULL")
    }
    for t in board(db):
        task = t["id"]
        state = (t["worker"], t["group"], t["attempt"])
        old = prior.pop(task, None)
        if old:
            if state == (old["worker"], old["state"], old["attempt"]):
                continue
            db.execute("UPDATE intervals SET ended=? WHERE id=?", (now, old["id"]))
        db.execute(
            "INSERT INTO intervals(task,worker,state,attempt,started) VALUES(?,?,?,?,?)",
            (task, *state, now),
        )
    db.executemany(
        "UPDATE intervals SET ended=? WHERE id=?",
        [(now, r["id"]) for r in prior.values()],
    )


def history(db, days):
    require(days in (0, 1, 7, 30), "Invalid range")
    now = int(time.time())
    start = now - days * 86400 if days else 0
    stats = {}

    def row(w):
        return stats.setdefault(
            w or "Unassigned",
            {
                "done": 0,
                "active": 0,
                "blocked": 0,
                "retries": 0,
                "passed": 0,
                "tests": 0,
                "refreshes": 0,
            },
        )

    durations = {}
    for r in db.execute(
        "SELECT * FROM intervals WHERE ended IS NULL OR ended>=?", (start,)
    ):
        w = r["worker"]
        stat = row(w)
        if r["state"] in ("active", "blocked"):
            seconds = max(0, (r["ended"] or now) - max(r["started"], start))
            stat[r["state"]] += seconds
            if r["state"] == "active":
                k = w, r["task"]
                durations[k] = durations.get(k, 0) + seconds
        if r["state"] == "completed" and r["started"] >= start:
            stat["done"] += 1
    for w, stat in stats.items():
        values = [v for (worker, _), v in durations.items() if worker == w]
        stat["average"] = round(sum(values) / len(values)) if values else None
    for r in db.execute(
        "SELECT worker,count(*) n FROM attempts WHERE number>1 AND created>=datetime(?,'unixepoch') GROUP BY worker",
        (start,),
    ):
        row(r["worker"])["retries"] = r["n"]
    for r in db.execute(
        "SELECT worker,count(*) n FROM sessions WHERE parent IS NOT NULL AND created>=datetime(?,'unixepoch') GROUP BY worker",
        (start,),
    ):
        row(r["worker"])["refreshes"] = r["n"]
    for r in db.execute(
        """SELECT json_extract(e.details,'$.passed') passed,
        (SELECT worker FROM attempts WHERE task=e.plan AND created<=datetime(e.created)
         ORDER BY number DESC LIMIT 1) worker FROM events e
        WHERE action='tested' AND e.created>=strftime('%Y-%m-%dT%H:%M:%fZ',?,'unixepoch')""",
        (start,),
    ):
        if r["passed"] is not None:
            stat = row(r["worker"])
            stat["tests"] += 1
            stat["passed"] += int(bool(r["passed"]))
    first = db.execute("SELECT min(started) FROM intervals").fetchone()[0]
    span = now - max(first or now, start)
    for w, stat in stats.items():
        stat["utilization"] = (
            round(stat["active"] * 100 / span, 1)
            if span and w != "Unassigned"
            else None
        )
    samples = [
        dict(r)
        for r in db.execute(
            "SELECT stamp,slot,kind,value FROM samples WHERE stamp>=? ORDER BY stamp DESC,id DESC LIMIT 2000",
            (start,),
        )
    ]
    return {"stats": stats, "samples": samples, "first": first}
