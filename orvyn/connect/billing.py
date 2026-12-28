"""One Phase 12 reservation per external effect, kept until receipt review."""

from .. import metering
from ..store import Problem, require
from . import library, teams


def display(db):
    try:
        return estimate(db)
    except (Problem, ValueError, TypeError, KeyError):
        return {
            "policies": None,
            "hard_block": True,
            "maximum": "Spending data unavailable. Review local policies.",
        }


def estimate(db):
    registry = teams.index(db)
    revisions = [library.key(registry)] if registry else []
    budgets = [p for p in metering.active(db) if p["mode"] != "off"]
    return {
        "reserved_cents": max((p["reserve"] for p in budgets), default=None),
        "hard_block": any(p["mode"] == "hard" for p in budgets),
        "maximum": "Unknown. Reconcile the actual cost using provider evidence.",
        "policies": revisions + sorted(p["revision"] for p in budgets),
        "aggregate_limit_cents": registry["limit_cents"] if registry else None,
    }


def claim(db, ident, tool):
    metering.reserve(
        db,
        "connect-" + ident,
        "M01",
        tool.split(".")[0],
        "connect",
        family="integration",
    )


def check(db, ident):
    metering.check(db, "connect-" + ident)


def outcome(db, ident, state):
    db.execute(
        "UPDATE meter_operations SET finished=?,outcome=? WHERE run=?",
        (metering.now(), state, "connect-" + ident),
    )


def settle(db, ident, cents, reference):
    require(
        metering.number(cents)
        and db.execute(
            "SELECT 1 FROM cx_ops WHERE id=? AND state IN ('accepted','reviewed')",
            (ident,),
        ).fetchone(),
        "Resolve the external outcome before settlement.",
    )
    metering.settle(db, "connect-" + ident, cents, metering.hash_text(reference))
