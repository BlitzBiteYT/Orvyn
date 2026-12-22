"""One private SQLite database and process lease per owner hub."""

import fcntl
import json
import os
import shutil
import sqlite3
import sys
import time
import uuid
from contextlib import contextmanager
from pathlib import Path


class Problem(Exception):
    """Actionable failures for the operator."""


def require(condition, why):
    if not condition:
        raise Problem(why)


def home():
    return (
        Path(os.environ.get("ORVYN_HOME", Path.home() / ".local" / "state" / "orvyn"))
        .expanduser()
        .resolve()
    )


SCHEMA = """
CREATE TABLE IF NOT EXISTS hub (
 id INTEGER PRIMARY KEY CHECK(id=1), repo TEXT NOT NULL, target TEXT NOT NULL,
 remote TEXT NOT NULL, lease TEXT, recovery INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS plans (
 id INTEGER PRIMARY KEY, goal TEXT NOT NULL, draft TEXT NOT NULL,
 author TEXT NOT NULL, base TEXT NOT NULL, state TEXT NOT NULL,
 worker TEXT, model TEXT, branch TEXT UNIQUE, attempt INTEGER DEFAULT 0,
 source TEXT, run TEXT, pane TEXT, checkpoint TEXT, next_step TEXT,
 result TEXT, review TEXT, verdict TEXT, approval TEXT
);
CREATE TABLE IF NOT EXISTS events (
 seq INTEGER PRIMARY KEY, created TEXT DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
 plan INTEGER REFERENCES plans(id), action TEXT NOT NULL, details TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS checks (
 id INTEGER PRIMARY KEY, plan INTEGER REFERENCES plans(id), sha TEXT NOT NULL,
 command TEXT, output TEXT, passed INTEGER, source TEXT
);
"""


# Additive migration. Keep the Phase 1 tables and pending decisions intact.
SHARED_SCHEMA = """
CREATE TABLE IF NOT EXISTS members (
 slot TEXT PRIMARY KEY, binding TEXT UNIQUE, fingerprint TEXT UNIQUE,
 workspace TEXT NOT NULL, role TEXT NOT NULL, expires INTEGER,
 joined INTEGER, enabled INTEGER DEFAULT 0, last_seen INTEGER,
 request TEXT, deadline INTEGER, reading TEXT, observed INTEGER, error TEXT
);
CREATE TABLE IF NOT EXISTS offers (
 ticket TEXT PRIMARY KEY, plan INTEGER REFERENCES plans(id), binding TEXT,
 worker TEXT, model TEXT, start_sha TEXT, branch TEXT UNIQUE,
 state TEXT, run TEXT UNIQUE, cloud TEXT UNIQUE, note TEXT, previous TEXT, context TEXT
);
CREATE UNIQUE INDEX IF NOT EXISTS single_offer ON offers(plan) WHERE state='pending';
CREATE TABLE IF NOT EXISTS late_reports (
 run TEXT PRIMARY KEY, plan INTEGER REFERENCES plans(id), slot TEXT, sha TEXT,
 evidence TEXT, created TEXT DEFAULT CURRENT_TIMESTAMP
);
PRAGMA user_version=2;
"""


def connect(create=False):
    folder = home()
    if create:
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    path = folder / "state.sqlite3"
    require(
        create or path.is_file(),
        "No hub here. Run orvyn init in a Git checkout with an origin.",
    )
    require(
        folder.stat().st_uid == os.getuid() and not folder.stat().st_mode & 0o077,
        "Use a private owner-only ORVYN_HOME directory (mode 700).",
    )
    db = sqlite3.connect(path, timeout=5, isolation_level=None)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys=ON")
    if create:
        db.executescript(SCHEMA)
    version = db.execute("PRAGMA user_version").fetchone()[0]
    require(version <= 4, "This database requires a newer Orvyn.")
    if version < 4:
        from .migrations import migrate

        migrate(db, SHARED_SCHEMA)
    return db


def config(db):
    row = db.execute("SELECT * FROM hub").fetchone()
    require(row, "Initialize the hub with orvyn init.")
    return row


def latest(db):
    return db.execute("SELECT * FROM plans ORDER BY id DESC LIMIT 1").fetchone()


def tasks(db):
    return db.execute(
        "SELECT * FROM plans WHERE revision=(SELECT max(id) FROM revisions) ORDER BY priority DESC,id"
    ).fetchall()


def event(db, action, *, task_id=None, **details):
    db.execute(
        "INSERT INTO events(plan,action,details,run) VALUES(?,?,?,?)",
        (task_id, action, json.dumps(details), details.get("run")),
    )


def hold_recovery(db):
    db.execute(
        "UPDATE plans SET uncertain=1,version=version+1 WHERE state IN ('running','launching','reporting')"
    )
    db.execute("UPDATE hub SET recovery=1")


def lease_lock():
    lock = (home() / "hub.lock").open("a+")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        lock.close()
        return None
    return lock


def online(db):
    lease = config(db)["lease"]
    if not lease:
        return False
    available = lease_lock()
    if available is None:
        # A new process may already own the lock while reconciling an
        # interrupted lease. The on-disk generation must also match.
        return (home() / "hub.lock").read_text() == lease
    available.close()
    return False


@contextmanager
def write(db, *, admin=False, recover=False, lease=None):
    db.execute("BEGIN IMMEDIATE")
    try:
        if not admin:
            cfg = config(db)
            require(online(db), "Hub offline. Start orvyn hub in a separate terminal.")
            require(
                not cfg["recovery"] or recover,
                "Recovery hold. Inspect orvyn status and run orvyn recover.",
            )
            require(
                not lease or lease == cfg["lease"],
                "Hub restarted during operation. Inspect status.",
            )
        yield
        db.commit()
    except BaseException:
        db.rollback()
        raise


def serve(db):
    lock = lease_lock()
    require(lock is not None, "This hub is already running.")
    with lock:
        lease = uuid.uuid4().hex
        lock.truncate(0)
        lock.write(lease)
        lock.flush()
        with write(db, admin=True):
            cfg = config(db)
            hold = bool(
                cfg["lease"]
                or cfg["recovery"]
                or db.execute(
                    "SELECT 1 FROM plans WHERE state IN ('launching','running','reporting')"
                ).fetchone()
            )
            if hold:
                hold_recovery(db)
            db.execute("UPDATE hub SET lease=?", (lease,))
            event(db, "hub.started", recovery=hold)
        print(
            f"Orvyn  /  {cfg['mode'].title()}   ·   "
            + ("RECOVERY HOLD" if hold else "Ready"),
            flush=True,
        )
        print("Use another terminal for commands. Ctrl+C to stop.", flush=True)
        try:
            if sys.stdout.isatty():
                monitor(db)
            else:
                while True:
                    time.sleep(60)
        except KeyboardInterrupt:
            with write(db, admin=True):
                db.execute("UPDATE hub SET lease=NULL")
                event(db, "hub.stopped")


def monitor(db):
    """Live owner console. Render state transitions without printing credentials or prompts."""
    previous = None
    print("\033[?1049h\033[?25l", end="")
    try:
        while True:
            width = max(20, min(90, shutil.get_terminal_size().columns - 1))
            version = (db.execute("PRAGMA data_version").fetchone()[0], width)
            if previous != version:
                previous = version
                from .scheduler import board, line

                cfg = config(db)
                queue = board(db)
                rows = [
                    f"ORVYN   /   {cfg['mode'].upper()}   /   "
                    + ("RECOVERY HOLD" if cfg["recovery"] else "ONLINE"),
                    "─" * width,
                ]
                from . import context

                rows.extend(context.lines(context.snapshot(db)))
                for task in queue:
                    rows.append(line(task))
                    if task["checkpoint"] and cfg["mode"] == "relay":
                        rows.append("  Checkpoint " + task["checkpoint"][:12])
                    if task["reason"]:
                        rows.append("  " + task["reason"])
                if not queue:
                    rows.append("Ready for your first plan.")
                rows += ["", "ACTIVITY"]
                for log in db.execute("SELECT * FROM events ORDER BY seq DESC LIMIT 6"):
                    rows.append(log["created"][11:19] + "   " + log["action"])
                rows += [
                    "",
                    "Use another terminal for hub commands.",
                    "Ctrl+C stops the hub.",
                ]
                safe = [
                    "".join(c for c in line if c.isprintable())[:width] for line in rows
                ]
                print(
                    "\033[2J\033[H\033[1;36m"
                    + safe[0]
                    + "\033[0m\n"
                    + "\n".join(safe[1:]),
                    flush=True,
                )
            time.sleep(0.75)
    finally:
        print("\033[?25h\033[?1049l", end="", flush=True)
