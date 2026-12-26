"""Local, owner-only cost and usage projections."""

import json
from pathlib import Path

from . import metering as m
from .store import require, unique_fields, write


def options(add):
    sub = add(
        "insights", "Inspect private calendar usage and cost history"
    ).add_subparsers(dest="action", required=True)
    for name in ("summary", "workers", "costs", "compare", "forecast", "reconcile"):
        p = sub.add_parser(name)
        for key in ("worker", "model", "account", "run", "source", "family", "project"):
            p.add_argument("--" + key)
        p.add_argument("--goal", type=int)
        p.add_argument(
            "--period", choices=("all", "day", "week", "month"), default="month"
        )
        p.add_argument("--at", type=int)
        p.add_argument("--zone", default="UTC")
        p.add_argument("--json", action="store_true")
        p.add_argument("--list", action="store_true")
        p.add_argument("--offset", type=int, default=0)
        p.add_argument("--event-offset", type=int, default=0)
    p = sub.add_parser("import")
    p.add_argument("file", type=Path)
    p = sub.add_parser("settle")
    p.add_argument("run")
    p.add_argument("cents", type=int)
    p.add_argument("receipt")
    p = sub.add_parser("adjust")
    p.add_argument("run")
    p.add_argument("cents", type=int)
    p.add_argument("receipt")
    p.add_argument("--reason", required=True)
    p = sub.add_parser("classify")
    p.add_argument("task", type=int)
    p.add_argument("family")
    sub = add("rates", "Review dated model prices").add_subparsers(
        dest="action", required=True
    )
    sub.add_parser("list")
    reviews(sub)


def reviews(sub):
    sub.add_parser("preview").add_argument("file", type=Path)
    sub.add_parser("approve").add_argument("digest")


def read(path):
    require(
        path.is_file() and path.stat().st_size <= 1048576,
        "Use a JSON file up to 1 MiB.",
    )
    return json.loads(path.read_text(), object_pairs_hook=unique_fields)


def command(db, a):
    if a.action == "list":
        data = rates(db)
    elif a.action in ("preview", "approve"):
        proposal = read(a.file) if a.action == "preview" else None
        with write(db):
            data = (
                m.preview(db, a.command, proposal)
                if a.action == "preview"
                else m.approve(db, a.command, a.digest)
            )
    elif a.action == "import":
        rows = read(a.file)
        require(
            isinstance(rows, list) and 0 < len(rows) <= 5000,
            "Use a JSON list of up to 5000 measurements.",
        )
        count = 0
        with write(db):
            for r in rows:
                require(
                    isinstance(r, dict)
                    and set(r) == {"run", "seq", "stamp", "kind", "counts", "origin"}
                    and isinstance(r["run"], str)
                    and r["origin"] in ("owner", "estimate"),
                    "Use owner or estimate measurements.",
                )
                require(
                    not db.execute(
                        "SELECT 1 FROM jobs WHERE run=? AND state IN ('running','starting','launching')",
                        (r["run"],),
                    ).fetchone(),
                    "Wait for the provider to return.",
                )
                count += m.record(db, **r)
        data = {"accepted": count, "duplicates": len(rows) - count}
    elif a.action == "classify":
        from .operations import save

        with write(db):
            require(
                m.label(a.family)
                and db.execute(
                    "SELECT 1 FROM plans WHERE id=? AND run IS NULL AND attempt=0",
                    (a.task,),
                ).fetchone(),
                "Choose an unstarted task and simple cohort label.",
            )
            save(db, "cohort_" + str(a.task), a.family)
        data = {"task": a.task, "family": a.family}
    elif a.action == "adjust":
        with write(db, recover=True):
            data = {"adjustment": m.adjust(db, a.run, a.cents, a.receipt, a.reason)}
    elif a.action == "settle":
        with write(db, recover=True):
            require(
                a.receipt.strip()
                and not db.execute(
                    "SELECT 1 FROM goal_actions WHERE run=? AND (receipt IS NOT NULL OR actual IS NULL)",
                    (a.run,),
                ).fetchone(),
                "Use goal settle for goal turns.",
            )
            require(
                not db.execute(
                    "SELECT 1 FROM plans WHERE run=? AND (state IN ('launching','running','reporting') OR uncertain)",
                    (a.run,),
                ).fetchone(),
                "Reconcile the task first.",
            )
            m.settle(db, a.run, a.cents, m.hash_text(a.receipt))
        data = {"attested_cents": a.cents}
    else:
        data = summary(db, vars(a))
    return json.dumps(data, indent=2)


def rates(db):
    return [
        dict(json.loads(r["body"]), digest=r["digest"])
        for r in db.execute("SELECT * FROM rate_versions ORDER BY start DESC")
    ]


def period_rows(db, f, start, end):
    clauses = []
    values = []
    for key in ("worker", "account", "model", "source", "run", "family"):
        if f.get(key):
            require(isinstance(f[key], str), "Invalid filter.")
            clauses.append("o." + key + "=?")
            values.append(f[key])
    if f.get("goal") is not None:
        require(type(f["goal"]) is int, "Invalid goal.")
        clauses.append("o.run IN (SELECT run FROM goal_actions WHERE goal=?)")
        values.append(f["goal"])
    if f.get("action") == "reconcile":
        clauses.append("o.actual IS NULL")
    where = " AND ".join(clauses) or "1"
    return db.execute(
        f"""SELECT o.*,a.task,a.number FROM meter_operations o LEFT JOIN attempts a USING(run)
    WHERE {where} AND (o.started>=? AND o.started<? OR o.settled>=? AND o.settled<?
    OR o.run IN (SELECT run FROM usage_rollups WHERE stamp>=? AND stamp<?))
    ORDER BY o.started DESC,o.run""",
        [*values, start, end, start, end, start, end],
    )


def quotas(db):
    from .accounts import snapshot

    result = []
    for row in db.execute("SELECT * FROM members ORDER BY slot"):
        s = snapshot(row)
        fresh = bool(
            s["enabled"]
            and s["windows"]
            and not s["stale"]
            and s["observed"] <= m.now()
            and all(w["reset"] is None or w["reset"] > m.now() for w in s["windows"])
            and (
                s["slot"] == "M01"
                or s["last_seen"]
                and 0 <= m.now() - s["last_seen"] < 300
            )
        )
        result.append(
            {
                "worker": s["slot"],
                "workspace": s["workspace"],
                "observed": s["observed"],
                "windows": s["windows"] if fresh else None,
                "status": "Observed" if fresh else "Unavailable · refresh to verify",
            }
        )
    return result


def empty():
    return {
        "operations": 0,
        "missing": 0,
        "unpriced": 0,
        "tokens": None,
        "by_origin": {},
        "categories": {},
        "estimates": {},
        "attested_cents": None,
        "unsettled": 0,
        "reserved_cents": 0,
    }


def accumulate(group, row, events, start, end):
    group["operations"] += 1
    if row["actual"] is None:
        group["reserved_cents"] += row["reserved"] or 0
        group["unsettled"] += 1
    elif start <= row["settled"] < end and row["receipt"]:
        group["attested_cents"] = (group["attested_cents"] or 0) + row["actual"]
    if not events and not row["corrects"]:
        group["missing"] += 1
    if any(e["amount"] is None for e in events):
        group["unpriced"] += 1
    for e in events:
        tokens = e["tokens"]
        for key in ("uncached", "cached", "output"):
            group["categories"][key] = group["categories"].get(key, 0) + e[key]
        group["tokens"] = (group["tokens"] or 0) + tokens
        origins = group["by_origin"]
        origins[e["origin"]] = origins.get(e["origin"], 0) + tokens
        if e["amount"] is not None:
            estimates = group["estimates"]
            estimates[e["currency"]] = estimates.get(e["currency"], 0) + int(
                e["amount"]
            )


def summary(db, f):
    # A single consistent read snapshot. Never poll a connector from a projection.
    require(m.enabled("presentation"), "Usage reporting disabled on this host.")
    if db.in_transaction:
        return project(db, f)
    db.execute("BEGIN")
    try:
        return project(db, f)
    finally:
        db.rollback()


def project(db, f):
    from datetime import datetime
    from decimal import Decimal

    from . import forecasts
    from .store import config

    name = Path(config(db)["repo"]).name
    require(f.get("project") in (None, "", name), "Select the active project.")
    period = "all" if f.get("action") == "reconcile" else f.get("period", "month")
    tz = f.get("zone", "UTC")
    at = f.get("at")
    if f.get("date"):
        at = int(
            datetime.strptime(f["date"], "%Y-%m-%d")
            .replace(tzinfo=m.zone(tz), hour=12)
            .timestamp()
        )
    start, end = m.bounds(period, tz, m.now() if at is None else at)
    offset = f.get("offset", 0)
    require(type(offset) is int and offset >= 0, "Invalid offset.")
    event_offset = f.get("event_offset", 0)
    require(
        type(event_offset) is int and 0 <= event_offset <= 2**31,
        "Invalid event offset.",
    )
    z = m.zone(tz)
    workers = {}
    history = {}
    total = empty()
    detail = []
    observations = []
    local_dates = {}
    for row in period_rows(db, f, start, end):
        events = db.execute(
            "SELECT * FROM usage_rollups WHERE run=? AND stamp>=? AND stamp<?",
            (row["run"], start, end),
        ).fetchall()
        for e in events:
            moment = datetime.fromtimestamp(e["stamp"], z)
            if period == "day":
                date = moment.strftime("%H %z")
            else:
                day = moment.date()
                if day not in local_dates:
                    local_dates[day] = day.isoformat()[: 7 if period == "all" else 10]
                date = local_dates[day]
            history[date] = history.get(date, 0) + e["tokens"]
        accumulate(
            workers.setdefault(row["worker"] or "unassigned", empty()),
            row,
            events,
            start,
            end,
        )
        accumulate(total, row, events, start, end)
        observations.append(row)
        if offset < len(observations) <= offset + 50:
            item = {
                k: row[k]
                for k in (
                    "run",
                    "worker",
                    "source",
                    "account",
                    "model",
                    "family",
                    "started",
                    "task",
                    "outcome",
                    "actual",
                    "reserved",
                    "settled",
                    "corrects",
                    "reason",
                )
            }
            details = []
            for r in db.execute(
                """SELECT e.*,v.currency FROM usage_events e LEFT JOIN rate_versions v ON v.digest=e.rate
                WHERE run=? AND stamp>=? AND stamp<? ORDER BY seq LIMIT 50 OFFSET ?""",
                (row["run"], start, end, event_offset),
            ):
                details.append(
                    dict(
                        r,
                        units=m.units(db, r),
                        amount=str(r["amount"]) if r["amount"] is not None else None,
                    )
                )
            item.update(
                events=details, event_count=sum(e["measurements"] for e in events)
            )

            detail.append(item)
    for g in [total, *workers.values()]:
        g["estimates"] = {
            k: format(Decimal(v) / 10**12, "f") for k, v in g["estimates"].items()
        }
    return dict(
        project=name,
        zone=tz,
        period=period,
        start=start,
        end=end,
        total=total,
        workers=workers,
        history=dict(sorted(history.items())),
        operations=detail,
        offset=offset,
        rates=rates(db),
        budgets=[m.balance(db, p) for p in m.active(db)],
        alerts=[
            dict(r)
            for r in db.execute(
                "SELECT * FROM budget_alerts ORDER BY created DESC LIMIT 20"
            )
        ],
        quota=quotas(db),
        **forecasts.report(db, observations),
    )
