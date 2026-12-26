"""Advisory only. No provider calls, writes, dispatch or context actions."""

import itertools
import math
import random
from collections import defaultdict
from statistics import mean, median

from . import context, metering, operations


def percentile(series, f):
    return sorted(series)[max(0, math.ceil(len(series) * f) - 1)]


def interval(passed, n):
    p = passed / n
    k = 1.96**2
    center = (p + k / (2 * n)) / (1 + k / n)
    margin = 1.96 * math.sqrt(p * (1 - p) / n + k / (4 * n * n)) / (1 + k / n)
    return [round(max(0, center - margin), 4), round(min(1, center + margin), 4)]


def spread(values):
    return [percentile(values, 0.1), median(values), percentile(values, 0.9)]


def context_ranges(db):
    estimates = []
    for s in db.execute("SELECT * FROM sessions WHERE archived IS NULL"):
        limit = min(90, context.threshold(db, s["worker"]))
        if not context.monitor(db, s, limit)["estimate_seconds"]:
            continue
        trend = operations.setting(db, "trend_" + s["worker"], {})
        run = trend["identity"][1]
        job = db.execute("SELECT * FROM jobs WHERE run=?", (run,)).fetchone()
        if job and (
            job["state"] != "running"
            or job["cancel"]
            or not job["observed"]
            or not 0 <= metering.now() - job["observed"] < 300
        ):
            continue
        if db.execute(
            """SELECT 1 FROM attempts a LEFT JOIN members m ON m.slot=a.worker
          WHERE a.run=? AND a.source='ssh' AND (m.last_seen IS NULL OR ?-m.last_seen NOT BETWEEN 0 AND 299)""",
            (run, metering.now()),
        ).fetchone():
            continue
        points = [p for p in trend["points"] if 0 <= metering.now() - p[0] < 300]
        if (
            len(points) < 6
            or points[-1][0] - points[0][0] < 120
            or not 0 <= metering.now() - points[-1][0] < 300
        ):
            continue
        rates = [
            (v - u) / (b - a) for (a, u), (b, v) in itertools.pairwise(points) if b > a
        ]
        if not rates or min(rates) <= 0 or max(rates) > 4 * min(rates):
            continue
        remaining = limit * s["window"] / 100 - s["used"]
        estimates.append(
            {
                "worker": s["worker"],
                "threshold": limit,
                "seconds": spread([math.ceil(remaining / r) for r in rates]),
                "samples": len(points),
            }
        )
    return estimates


def timing(values):
    if len(values) < 20:
        return None
    # Chronological held-out calibration. Never fit an observation to itself.
    errors = []
    hits = 0
    for i in range(max(20, len(values) - 100), len(values)):
        low, mid, high = spread(values[max(0, i - 100) : i])
        errors.append(abs(mid - values[i]))
        hits += low <= values[i] <= high
    if len(errors) >= 50 and hits / len(errors) < 0.7:
        return None
    return {
        "seconds": spread(values[-100:]),
        "experimental": len(errors) < 50,
        "held_out": len(errors),
        "coverage": round(hits / len(errors), 3) if errors else None,
        "median_absolute_error": median(errors) if errors else None,
    }


def recommendation(a, b):
    # Samples are whole tasks including failed attempts.
    if min(len(a), len(b)) < 20:
        return False
    if any(
        sum(cost is not None for cost, _ in rows) < 0.9 * len(rows) for rows in (a, b)
    ):
        return False
    rng = random.Random(12)

    def sample(rows):
        batch = rng.choices(rows, k=len(rows))
        successes = sum(ok for _, ok in batch)
        return (
            mean(cost for cost, _ in batch) * len(rows) / successes
            if successes
            else None,
            successes / len(rows),
        )

    a, b = ([row for row in rows if row[0] is not None] for rows in (a, b))
    if min(len(a), len(b)) < 20:
        return False
    savings = []
    quality = []
    for _ in range(500):
        x, p = sample(a)
        y, q = sample(b)
        if x is None or not y:
            return False
        savings.append(1 - x / y)
        quality.append(p - q)
    return percentile(savings, 0.025) > 0.10 and percentile(quality, 0.025) >= -0.05


def cohorts(db, rows):
    groups = defaultdict(list)
    tasks = defaultdict(list)
    for row in reversed(rows):
        if row["task"] and row["family"]:
            tasks[row["task"]].append(row)
    excluded = 0
    for task, attempts in tasks.items():
        attempts.sort(key=lambda row: row["number"])
        last = attempts[-1]
        if (
            any(
                not r["finished"]
                or r["outcome"] not in ("passed", "failed")
                or r["finished"] < r["started"]
                for r in attempts
            )
            or db.execute(
                "SELECT 1 FROM plans WHERE id=? AND (state IN ('running','launching','reporting','paused') OR uncertain)",
                (task,),
            ).fetchone()
            or db.execute(
                "SELECT 1 FROM goal_actions WHERE run=? AND state IN ('dispatch','testing','retry','unknown','publication')",
                (last["run"],),
            ).fetchone()
            or len(attempts)
            != db.execute(
                "SELECT count(*) FROM attempts WHERE task=?", (task,)
            ).fetchone()[0]
            or len({(r["source"], r["model"]) for r in attempts}) != 1
        ):
            excluded += 1
            continue
        groups[last["family"], last["source"], last["model"]].append(attempts)
    return groups, excluded


def report(db, rows):
    groups, excluded = cohorts(db, rows)
    corrections = dict(
        db.execute(
            "SELECT corrects,sum(actual) FROM meter_operations WHERE corrects IS NOT NULL GROUP BY corrects"
        )
    )
    models = []
    comparisons = {}
    for (family, source, model), chains in groups.items():
        n = len(chains)
        chains.sort(key=lambda chain: chain[-1]["finished"])
        samples = [
            (
                sum(r["actual"] + corrections.get(r["run"], 0) for r in chain)
                if all(r["receipt"] for r in chain)
                else None,
                chain[-1]["outcome"] == "passed",
            )
            for chain in chains
        ]
        passed = sum(ok for _, ok in samples)
        times = [
            sum(max(0, r["finished"] - r["started"]) for r in chain)
            for chain in chains
            if all(r["finished"] for r in chain)
        ]
        comparisons[family, source, model] = samples
        models.append(
            {
                "family": family,
                "model": model,
                "source": source,
                "tasks": n,
                "success": passed / n,
                "wilson95": interval(passed, n),
                "first_pass": sum(c[0]["outcome"] == "passed" for c in chains) / n,
                "repair_rate": sum(len(c) > 1 for c in chains) / n,
                "latency_seconds": spread(times) if times else None,
                "forecast": timing(times),
                "attested_cents_per_success": sum(cost for cost, _ in samples) / passed
                if passed and all(cost is not None for cost, _ in samples)
                else None,
                "priced": sum(cost is not None for cost, _ in samples),
            }
        )
    suggestions = []
    for (family, source, model), sample in comparisons.items():
        for (other, connector, alternative), baseline in comparisons.items():
            if (
                family == other
                and source == connector
                and model != alternative
                and metering.enabled("recommendations")
                and recommendation(sample, baseline)
            ):
                suggestions.append(
                    f"{family} · review {model} versus {alternative}. Resampled lower bounds show over 10% cost savings and at most five percentage points of success loss on priced tasks."
                )
    return {
        "models": models,
        "completion": completion(db),
        "excluded": excluded,
        "recommendations": suggestions,
        "context": context_ranges(db),
        "forecast_note": "Ranges show p10, median and p90. Match preassigned cohorts. Time to a verified result includes waiting. No automatic changes.",
    }


def completion(db, groups=None):
    """Sample the next independently verifiable wave. Publication gates later work."""
    import json

    from . import goals, scheduler
    from .store import config

    goal = goals.latest(db)
    if not goal or goal["state"] not in goals.ACTIVE:
        return {"reason": "No active goal"}
    if (
        config(db)["recovery"]
        or context.held(db)
        or db.execute("SELECT 1 FROM stops").fetchone()
    ):
        return {"reason": "Resolve holds before forecasting"}
    body = json.loads(goal["body"])
    p = body["plan"]
    passed = set()
    pending = []
    for milestone in p["milestones"]:
        a = db.execute(
            "SELECT * FROM goal_actions WHERE goal=? AND task=? ORDER BY rowid DESC LIMIT 1",
            (goal["id"], milestone["task"]),
        ).fetchone()
        if a and a["state"] == "passed":
            passed.add(milestone["task"])
        elif a and a["state"] not in ("dispatch", "testing"):
            return {"reason": "Waiting for publication, repair or reconciliation"}
        else:
            pending.append((milestone, a))
    now = metering.now()
    deadline = goal["deadline"] or body["end"]
    if not pending or now >= deadline:
        return {"reason": "No remaining scheduled work"}
    if any(m.get("handoff") for m, _ in pending):
        return {"reason": "Waiting for handoff verification"}
    calls, cents = goals.ledger(db, goal)
    slots = p["calls"] - calls
    if p.get("reserve"):
        slots = min(slots, (p["cents"] - cents) // p["reserve"])
    if now >= deadline - p.get("finish_seconds", 0):
        slots = 0
    from .store import Problem

    policies = metering.status(db)
    if any("error" in x or x["mode"] == "hard" for x in policies):
        return {"reason": "Managed spending cannot be authorized"}
    reserve = max(
        [p.get("reserve", 0)] + [x["reserve"] for x in policies if x["mode"] != "off"]
    )
    for x in policies:
        if x["mode"] == "estimate":
            slots = min(slots, x["available"] // reserve)
    if groups is None:
        history = db.execute("""SELECT o.*,a.task,a.number FROM meter_operations o JOIN attempts a USING(run)
          WHERE o.family IS NOT NULL AND o.finished IS NOT NULL ORDER BY o.finished""").fetchall()
        groups, _ = cohorts(db, history)
    new_tasks = 0
    wave = []
    samples = []
    selected = []
    workers = set()
    for milestone, action in sorted(pending, key=lambda item: item[1] is None):
        task = milestone["task"]
        if not action and slots <= 0:
            if wave:
                break
            return {"reason": "No remaining dispatch allowance"}
        info = body["snapshot"]["tasks"][str(task)]
        paths = json.loads(info["paths"])
        if not action and (
            not set(milestone["depends"]) <= passed
            or json.loads(info["deps"])
            or milestone["worker"] in workers
            or any(scheduler.overlaps(paths, other) for other in selected)
        ):
            continue
        if next(
            operations.limits(db, milestone["worker"], reserved=bool(action)), None
        ):
            return {"reason": "Resolve worker or budget limits first"}
        if (
            action
            and db.execute(
                "SELECT 1 FROM jobs WHERE run=? AND (state='unknown' OR cancel)",
                (action["run"],),
            ).fetchone()
        ):
            return {"reason": "Resolve the provider interruption first"}
        if not action:
            try:
                metering.legacy(
                    db, reserve * (1 + new_tasks), goal_reserve=p.get("reserve", 0)
                )
            except Problem:
                return {"reason": "Check the project spending reading and allowance"}
            new_tasks += 1
        family = operations.setting(db, "cohort_" + str(task))
        history = sorted(
            groups.get((family, "managed", milestone["model"]), []),
            key=lambda c: c[-1]["finished"],
        )
        if not action:
            slots -= 1
        elapsed = max(0, now - action["created"]) if action else 0
        durations = [
            sum(r["finished"] - r["started"] for r in chain)
            for chain in history
            if all(r["finished"] for r in chain) and len(chain) <= 1 + p["repairs"]
        ]
        remaining = [v - elapsed for v in durations if v > elapsed]
        if len(remaining) < 20 or not timing(durations):
            return {
                "reason": f"T{task} needs 20 comparable remaining durations and calibrated history"
            }
        samples.append(remaining)
        selected.append(paths)
        workers.add(milestone["worker"])
        wave.append(task)
        if len(wave) >= min(p["concurrency"], p["test_slots"], p["calls"] or 1):
            break
    if not wave:
        return {"reason": "Waiting for upstream integration"}
    rng = random.Random(12)
    seconds = [
        max(rng.choice(population) for population in samples)
        + max(0, body["start"] - now)
        for _ in range(500)
    ]
    return {
        "tasks": wave,
        "seconds": spread(seconds),
        "samples": [len(sample) for sample in samples],
        "deadline_risk": sum(now + s >= deadline for s in seconds) / 500,
        "assumption": "Next wave only, subject to authorization and timely publication. Includes historical waits.",
    }
