"""Private per-project metering. All mutations share the caller's writer transaction."""

import hashlib
import json
import os
import re
import secrets
import time
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from . import access
from . import operations as ops
from .store import Problem, event, require, write


def enabled(feature):
    return feature not in os.environ.get("ORVYN_INSIGHTS_DISABLE", "").split(",")


def now():
    return int(time.time())


def hash_text(value):
    return hashlib.sha256(value.encode()).hexdigest()


def label(s):
    return isinstance(s, str) and re.fullmatch(r"[a-zA-Z0-9_./:+-]{1,100}", s)


def number(n):
    return type(n) is int and 0 <= n <= 10**9


def zone(name):
    try:
        return ZoneInfo(name)
    except (TypeError, ValueError, ZoneInfoNotFoundError):
        raise Problem("Choose an IANA time zone.") from None


def bounds(period, name, at):
    require(
        period in ("day", "week", "month", "all")
        and type(at) is int
        and 0 <= at < 4102444800,
        "Invalid period or timestamp.",
    )
    z = zone(name)
    if period == "all":
        return 0, 4102444800
    start = datetime.fromtimestamp(at, z).replace(
        hour=0, minute=0, second=0, microsecond=0, fold=0
    )
    if period == "week":
        start -= timedelta(days=start.weekday())
    if period == "month":
        start = start.replace(day=1)
    end = start + timedelta(days={"day": 1, "week": 7, "month": 32}[period])
    if period == "month":
        end = end.replace(day=1)
    return int(start.timestamp()), int(end.timestamp())


def active(db):
    return [
        dict(json.loads(r["body"]), revision=r["digest"])
        for r in db.execute(
            "SELECT * FROM meter_reviews WHERE kind='budget' AND approved IS NOT NULL ORDER BY rowid DESC"
        )
        if ops.setting(db, "meter_" + json.loads(r["body"])["scope"]) == r["digest"]
    ]


def validate(kind, p):
    require(isinstance(p, dict) and kind in ("rates", "budget"), "Invalid review.")
    if kind == "rates":
        require(
            set(p)
            == {
                "model",
                "source",
                "currency",
                "start",
                "end",
                "input",
                "cached",
                "output",
                "reference",
            }
            and all(label(p[k]) for k in ("source", "model", "reference"))
            and isinstance(p["currency"], str)
            and re.fullmatch("[A-Z]{3}", p["currency"])
            and type(p["start"]) is type(p["end"]) is int
            and 0 <= p["start"] < p["end"] <= 4102444800
            and all(number(p[k]) for k in ("input", "cached", "output")),
            "Use a dated rate with integer microcurrency per million tokens.",
        )
    else:
        require(
            set(p)
            == {
                "scope",
                "mode",
                "cents",
                "reserve",
                "zone",
                "period",
                "warnings",
                "currency",
            }
            and p["scope"] in ("hub", "project")
            and p["mode"] in ("warn", "estimate", "hard", "off")
            and number(p["cents"])
            and p["cents"] > 0
            and number(p["reserve"])
            and (p["mode"] != "estimate" or p["reserve"])
            and p["currency"] == "USD"
            and isinstance(p["warnings"], list)
            and len(p["warnings"]) <= 20
            and all(number(x) and 1 <= x <= 100 for x in p["warnings"]),
            "Check scope, mode, USD cents, reservation and warning percentages.",
        )
        bounds(p["period"], p["zone"], now())


def preview(db, kind, p):
    validate(kind, p)
    parent = ops.setting(db, "meter_" + p["scope"]) if kind == "budget" else None
    body = json.dumps(p, sort_keys=True)
    key = hash_text(json.dumps([kind, body, parent, secrets.token_hex(16)]))
    db.execute(
        "INSERT INTO meter_reviews VALUES(?,?,?,?,NULL,NULL)", (key, kind, body, parent)
    )
    previous = db.execute(
        "SELECT body FROM meter_reviews WHERE digest=?", (parent,)
    ).fetchone()
    return {
        "digest": key,
        "previous": json.loads(previous[0]) if previous else None,
        "proposal": p,
    }


def approve(db, kind, key):
    r = db.execute(
        "SELECT * FROM meter_reviews WHERE digest=? AND kind=? AND approved IS NULL",
        (key, kind),
    ).fetchone()
    require(r, "Review a fresh proposal.")
    p = json.loads(r["body"])
    validate(kind, p)
    if kind == "budget":
        name = "meter_" + p["scope"]
        require(ops.setting(db, name) == r["parent"], "Policy changed. Review again.")
        require(
            not db.execute(
                "SELECT 1 FROM goals WHERE state IN ('approved','running','armed','paused')"
            ).fetchone(),
            "Disarm the goal before changing spending policy.",
        )
        ops.save(db, name, key)
    else:
        require(
            not db.execute(
                "SELECT 1 FROM rate_versions WHERE model=? AND source=? AND start<? AND end>?",
                (p["model"], p["source"], p["end"], p["start"]),
            ).fetchone(),
            "Rate interval overlaps a prior version.",
        )
        db.execute(
            "INSERT INTO rate_versions VALUES(?,?,?,?,?,?,?)",
            (
                key,
                p["model"],
                p["source"],
                p["start"],
                p["end"],
                p["currency"],
                r["body"],
            ),
        )
    db.execute(
        "UPDATE meter_reviews SET approved=?,actor=? WHERE digest=?",
        (now(), access.actor.get(), key),
    )
    event(db, "meter.approved", kind=kind)
    alerts(db)
    return p


def balance(db, p):
    start, end = bounds(p["period"], p["zone"], now())
    spent, pending = db.execute(
        """SELECT coalesce(sum(CASE WHEN settled>=? AND settled<? THEN actual END),0),
        coalesce(sum(CASE WHEN actual IS NULL THEN reserved END),0) FROM meter_operations""",
        (start, end),
    ).fetchone()
    return dict(
        **p,
        start=start,
        end=end,
        spent=spent,
        pending=pending,
        available=p["cents"] - spent - pending,
    )


def alerts(db):
    for p in active(db):
        if p["mode"] == "off":
            continue
        b = balance(db, p)
        for n in set(p["warnings"] + [100]):
            if (b["spent"] + b["pending"]) * 100 >= p["cents"] * n and db.execute(
                "INSERT OR IGNORE INTO budget_alerts VALUES(?,?,?,?)",
                (p["revision"], b["start"], n, now()),
            ).rowcount:
                event(db, "meter.warning", scope=p["scope"], threshold=n)


def reserve(db, run, worker, model, source, *, maximum=None, family=None):
    require(db.in_transaction, "Reservation needs a writer.")
    require(
        not db.execute("SELECT 1 FROM meter_operations WHERE run=?", (run,)).fetchone(),
        "Operation already reserved.",
    )
    scopes = [p for p in active(db) if p["mode"] != "off"]
    # Maximum is supplied only by a trusted bounded adapter. External connectors
    # currently have no enforceable charge ceiling.
    if source == "ollama":
        maximum = 0
    amount = (
        maximum
        if maximum is not None
        else max((p["reserve"] for p in scopes), default=0)
    )
    require(number(amount), "Invalid maximum.")
    for p in scopes:
        require(
            p["mode"] != "hard" or maximum is not None,
            "Hard budget requires an enforceable provider maximum.",
        )
        require(
            p["mode"] == "warn" or amount <= balance(db, p)["available"],
            p["scope"] + " spending allowance exhausted.",
        )
    member = db.execute(
        "SELECT binding FROM members WHERE slot=?", (worker,)
    ).fetchone()
    account = (
        hash_text(member[0])[:16]
        if member and member[0] and source == "ssh"
        else "unknown"
    )
    db.execute(
        """INSERT INTO meter_operations(run,worker,account,model,source,started,reserved,actual,settled,revision,family)
        VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
        (
            run,
            worker,
            account,
            model or "unknown",
            source,
            now(),
            amount,
            0 if maximum == 0 else None,
            now() if maximum == 0 else None,
            json.dumps([p["revision"] for p in scopes]),
            family,
        ),
    )
    alerts(db)


def check(db, run):
    for p in active(db):
        if p["mode"] in ("hard", "estimate"):
            r = db.execute(
                "SELECT * FROM meter_operations WHERE run=?", (run,)
            ).fetchone()
            require(
                r
                and p["revision"] in json.loads(r["revision"] or "[]")
                and (r["actual"] is None or r["source"] == "ollama")
                and balance(db, p)["available"] >= 0,
                "Spending authorization changed or exhausted.",
            )


def manager(db, model, source="codex", worker="M01"):
    run = "manager-" + secrets.token_hex(12)
    ops.gate(db, worker, reserved=True)
    reserve(db, run, worker, model, source, family="management")
    return run


def settle(db, run, cents, receipt, *, correction=False):
    require(
        number(abs(cents) if correction else cents)
        and receipt
        and not db.execute(
            "SELECT 1 FROM meter_operations WHERE receipt=?", (receipt,)
        ).fetchone(),
        "Invalid amount or duplicate receipt.",
    )
    require(
        db.execute(
            "UPDATE meter_operations SET actual=?,receipt=?,settled=? WHERE run=? AND actual IS NULL",
            (cents, receipt, now(), run),
        ).rowcount,
        "Unknown or settled operation.",
    )
    alerts(db)
    event(db, "meter.settled")
    for p in active(db):
        if p["mode"] in ("hard", "estimate") and balance(db, p)["available"] < 0:
            for task in db.execute(
                "SELECT * FROM plans WHERE state IN ('running','launching')"
            ).fetchall():
                ops.restrict(db, task, "spending")
            break


def adjust(db, run, cents, reference, reason):
    row = db.execute(
        "SELECT * FROM meter_operations WHERE run=? AND receipt IS NOT NULL AND corrects IS NULL",
        (run,),
    ).fetchone()
    require(
        row and number(abs(cents)) and cents and label(reason) and reference.strip(),
        "Choose a settled original operation, signed cents and a reason code.",
    )
    prior = db.execute(
        "SELECT coalesce(sum(actual),0) FROM meter_operations WHERE corrects=?", (run,)
    ).fetchone()[0]
    require(row["actual"] + prior + cents >= 0, "Refund exceeds original charge.")
    key = "adjustment-" + secrets.token_hex(12)
    db.execute(
        """INSERT INTO meter_operations(run,worker,account,model,source,started,reserved,corrects,reason)
        VALUES(?,?,?,?,?,?,0,?,?)""",
        (
            key,
            row["worker"],
            row["account"],
            row["model"],
            row["source"],
            now(),
            run,
            reason,
        ),
    )
    settle(db, key, cents, hash_text(reference), correction=True)
    event(db, "meter.adjusted")
    return key


def record(db, run, seq, stamp, kind, counts, origin="provider"):
    """A single stream per operation. Recompute only the two affected differences."""
    require(
        type(seq) is int
        and 0 <= seq < 2**63
        and type(stamp) is int
        and 0 <= stamp <= now()
        and kind in ("delta", "cumulative", "final")
        and origin in ("provider", "owner", "estimate")
        and isinstance(counts, list)
        and len(counts) == 3
        and all(map(number, counts))
        and counts[1] <= counts[0],
        "Invalid usage. Expected input, included cached input and output.",
    )
    op = db.execute("SELECT * FROM meter_operations WHERE run=?", (run,)).fetchone()
    require(op, "Unknown operation.")
    prev = db.execute(
        "SELECT * FROM usage_events WHERE run=? AND seq=?", (run, seq)
    ).fetchone()
    if prev:
        require(
            [prev[k] for k in ("stamp", "kind", "origin", "input", "cached", "output")]
            == [stamp, kind, origin, *counts],
            "Contradictory duplicate measurement.",
        )
        return False
    first = db.execute(
        "SELECT * FROM usage_events WHERE run=? LIMIT 1", (run,)
    ).fetchone()
    require(
        not first or (first["kind"] == kind != "final" and first["origin"] == origin),
        "Incompatible usage stream.",
    )
    rate = db.execute(
        "SELECT digest FROM rate_versions WHERE model=? AND source=? AND start<=? AND end>?",
        (op["model"], op["source"], stamp, stamp),
    ).fetchone()
    db.execute(
        "INSERT INTO usage_events VALUES(?,?,?,?,?,?,?,?,?,NULL,NULL)",
        (run, seq, stamp, kind, origin, *counts, rate and rate[0]),
    )
    for r in db.execute(
        "SELECT * FROM usage_events WHERE run=? AND seq>=? ORDER BY seq LIMIT 2",
        (run, seq),
    ).fetchall():
        if r["seq"] != seq and kind != "cumulative":
            break
        quantities = units(db, r)
        amount = None
        currency = ""
        if r["rate"]:
            p = json.loads(
                db.execute(
                    "SELECT body FROM rate_versions WHERE digest=?", (r["rate"],)
                ).fetchone()[0]
            )
            amount = sum(
                p[k] * v for k, v in zip(("input", "cached", "output"), quantities)
            )
            currency = p["currency"]
        tokens = sum(quantities)
        db.execute(
            "UPDATE usage_events SET amount=?,tokens=? WHERE run=? AND seq=?",
            (amount, tokens, run, r["seq"]),
        )
        # Minute boundaries preserve civil periods in modern IANA zones.
        # Use Python integers for exact totals beyond SQLite's 64-bit range.
        minute = r["stamp"] // 60 * 60
        bucket = db.execute(
            "SELECT * FROM usage_rollups WHERE run=? AND stamp=? AND currency=?",
            (run, minute, currency),
        ).fetchone()
        # Inserting a late cumulative sample transfers its delta from the
        # successor's bucket into this one, possibly across two price intervals.
        if r["seq"] == seq:
            inserted = quantities
            direction = 1
        else:
            direction = -1
        categories = [
            (bucket[key] if bucket else 0) + direction * value
            for key, value in zip(("uncached", "cached", "output"), inserted)
        ]
        total = sum(categories)
        cost = (
            (int(bucket["amount"]) if bucket and currency else 0)
            + (amount or 0)
            - (r["amount"] or 0)
        )
        n = (bucket["measurements"] if bucket else 0) + int(r["seq"] == seq)
        db.execute(
            "INSERT OR REPLACE INTO usage_rollups VALUES(?,?,?,?,?,?,?,?,?,?)",
            (
                run,
                minute,
                origin,
                currency,
                total,
                str(cost) if currency else None,
                n,
                *categories,
            ),
        )
    return True


def units(db, r):
    before = None
    if r["kind"] == "cumulative":
        before = db.execute(
            "SELECT * FROM usage_events WHERE run=? AND seq<? ORDER BY seq DESC LIMIT 1",
            (r["run"], r["seq"]),
        ).fetchone()
    i, c, o = [
        r[k] - (before[k] if before else 0) for k in ("input", "cached", "output")
    ]
    require(
        min(i - c, c, o) >= 0 and (not before or before["stamp"] <= r["stamp"]),
        "Counter reset or reversed time. Reconcile the stream.",
    )
    return i - c, c, o


def capture(db, run, u):
    """Only a fresh thread with complete provider category counters qualifies."""
    if not enabled("capture") or not isinstance(u, dict):
        return
    counts = [u.get(k) for k in ("inputTokens", "cachedInputTokens", "outputTokens")]
    if not all(map(number, counts)) or counts[1] > counts[0]:
        return
    with write(db, recover=True):
        if db.execute("SELECT 1 FROM usage_events WHERE run=?", (run,)).fetchone():
            return
        record(db, run, 0, now(), "final", counts)
