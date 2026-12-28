"""Owner-only, single-host coordination. Never take team paths from a client."""

import fcntl
import json
import os
import sqlite3
from contextlib import closing, contextmanager
from contextvars import ContextVar
from pathlib import Path

from ..store import Problem, require, unique_fields

_locked = ContextVar("team_lock", default=False)


@contextmanager
def serial():
    # Lock the private directory so atomic file replacement preserves the lock.
    require(not _locked.get(), "Nested team transactions are unsupported.")
    folder = Path(os.environ["ORVYN_TEAM_INDEX"]).parent
    try:
        fd = os.open(folder, os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX)
        except OSError:
            os.close(fd)
            raise
    except OSError:
        # Inspection, emergency stop and local recovery must still work.
        yield
        return
    token = _locked.set(True)
    try:
        yield
    finally:
        _locked.reset(token)
        os.close(fd)


def private(path):
    require(
        path.is_absolute()
        and path.resolve() == path
        and path.stat().st_uid == os.getuid()
        and not path.stat().st_mode & 0o077,
        "Use private, owner-only team paths.",
    )


def index(db):
    raw = os.environ.get("ORVYN_TEAM_INDEX")
    if raw is None:
        return None
    try:
        path = Path(raw)
        private(path.parent)
        private(path)
        require(path.is_file() and path.stat().st_size <= 65536, "Invalid team index.")
        value = json.loads(path.read_bytes(), object_pairs_hook=unique_fields)
        identity = db.execute("SELECT identity FROM cx_team").fetchone()[0]
        current = db.execute("PRAGMA database_list").fetchone()[2]
        require(
            type(value) is dict
            and set(value) == {"teams", "paused", "limit_cents"}
            and type(value["teams"]) is dict
            and 1 <= len(value["teams"]) <= 32
            and type(value["paused"]) is bool
            and (
                value["limit_cents"] is None
                or type(value["limit_cents"]) is int
                and value["limit_cents"] >= 0
            )
            and identity in value["teams"]
            and Path(value["teams"][identity]) / "state.sqlite3" == Path(current),
            "Review registered team and hub policy.",
        )
        return value
    except (OSError, ValueError, TypeError, RuntimeError) as exc:
        raise Problem("Review private team index.") from exc


def running(db):
    if os.environ.get("ORVYN_TEAM_INDEX") is not None:
        require(not index(db)["paused"], "All teams paused.")


def usage(db, *, claim=None, publication=None):
    cfg = index(db)
    if cfg is None:
        return
    if claim is not None or publication:
        require(
            _locked.get() and db.in_transaction and not cfg["paused"],
            "Hub coordination required.",
        )
    total = 0
    unknown = 0
    names = {}
    current = db.execute("SELECT identity FROM cx_team").fetchone()[0]

    def inspect(conn, ident):
        nonlocal total, unknown
        key, name = conn.execute("SELECT identity,name FROM cx_team").fetchone()
        require(ident == key, "Team identity changed.")
        names[key] = name
        spent, missing = (
            conn.execute("""SELECT coalesce(sum(coalesce(actual,reserved,0)),0),
        count(CASE WHEN actual IS NULL AND coalesce(reserved,0)=0 THEN 1 END) FROM meter_operations""").fetchone()
        )
        total += spent
        unknown += missing
        if publication and ident != current:
            require(
                not conn.execute(
                    "SELECT 1 FROM cx_ops WHERE tool='github.pull.create' AND (state IN ('sending','unknown') OR (id=? AND state='accepted'))",
                    (publication,),
                ).fetchone(),
                "Check publication activity in other teams.",
            )

    try:
        for ident, folder in cfg["teams"].items():
            path = Path(folder) / "state.sqlite3"
            private(path.parent)
            private(path)
            if ident == current:
                inspect(db, ident)
            else:
                with closing(
                    sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=1)
                ) as other:
                    inspect(other, ident)
    except (OSError, sqlite3.Error, TypeError, ValueError, RuntimeError) as exc:
        raise Problem("A registered team is unavailable.") from exc
    limit = cfg["limit_cents"]
    if claim is not None and limit is not None:
        require(
            not unknown and claim > 0 and total + claim <= limit,
            "Aggregate allowance exhausted or unpriced. Review team receipts.",
        )
    return {
        "teams": names,
        "paused": cfg["paused"],
        "limit_cents": limit,
        "committed_cents": total,
        "unpriced": unknown,
    }
