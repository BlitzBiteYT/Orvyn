"""One private SQLite database and process lease per owner hub."""

import fcntl
import json
import os
import shutil
import sqlite3
import sys
import threading
import time
import uuid
from contextlib import contextmanager
from pathlib import Path


def unique_fields(items):
    """Reject ambiguous JSON in permission and release manifests."""
    fields = dict(items)
    if len(fields) != len(items):
        raise ValueError("Duplicate JSON field.")
    return fields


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
    require(
        not path.is_symlink()
        and (
            not path.exists()
            or (
                path.is_file()
                and path.stat().st_uid == os.getuid()
                and path.stat().st_nlink == 1
            )
        ),
        "Use a private, unlinked regular state database.",
    )
    db = sqlite3.connect(path, timeout=5, isolation_level=None)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys=ON")
    if create:
        db.executescript(SCHEMA)
    version = db.execute("PRAGMA user_version").fetchone()[0]
    require(version <= 14, "This database requires a newer Orvyn.")
    if version < 14:
        from .migrations import migrate

        migrate(db, SHARED_SCHEMA)
    row = db.execute("SELECT remote FROM hub").fetchone()
    if row and row[0].startswith("local:"):
        from .policy import activate

        activate()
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
    from .reporting import log

    # Never copy invitations or raw free-form operator input into history.
    private = {
        "ticket",
        "command",
        "prompt",
        "fingerprint",
        "cloud",
        "reason",
        "report",
        "next_step",
        "summary",
        "proposal",
        "changed_paths",
    }
    history = {k: v for k, v in details.items() if k not in private}
    if action in ("worker.result", "worker.returned"):
        history.pop("evidence", None)
        db.execute(
            "INSERT OR REPLACE INTO worker_evidence VALUES(?,?)",
            (details["run"], details["evidence"]),
        )
    seq = db.execute(
        "INSERT INTO events(plan,action,details,run) VALUES(?,?,?,?)",
        (task_id, action, json.dumps(history), details.get("run")),
    ).lastrowid
    log(db, seq, action, task_id, details)
    if (
        action in ("submitted", "tested", "completed")
        and db.execute("SELECT 1 FROM cx_rules WHERE enabled=1").fetchone()
        and not config(db)["recovery"]
        and not db.execute("SELECT 1 FROM stops").fetchone()
    ):
        from .connect.service import trigger

        trigger(db, action, str(seq))


def hold_recovery(db):
    db.execute(
        "UPDATE plans SET uncertain=1,version=version+1 WHERE state IN ('running','launching','reporting')"
    )
    # A pre-crash observation cannot establish current provider liveness.
    db.execute(
        "UPDATE jobs SET observed=NULL WHERE run IN (SELECT run FROM plans WHERE uncertain=1)"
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
    if "ORVYN_TEAM_INDEX" in os.environ:
        from .connect.teams import serial

        with serial(), _transaction(db, admin, recover, lease):
            yield
    else:
        with _transaction(db, admin, recover, lease):
            yield


@contextmanager
def _transaction(db, admin, recover, lease):
    db.execute("BEGIN IMMEDIATE")
    try:
        from .access import validate_device, verify_workspace

        validate_device(db)
        verify_workspace(db)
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
        cursor = db.execute("SELECT coalesce(max(seq),0) FROM events").fetchone()[0]
        before = db.total_changes
        yield
        if not admin and db.total_changes != before:
            from .metrics import observe

            observe(db)
        if db.total_changes != before:
            from .timeline import capture

            capture(db, cursor)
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
            db.execute(
                "UPDATE dev_runs SET state='interrupted' WHERE state IN ('running','revoked')"
            )
            db.execute("UPDATE cx_ops SET state='unknown' WHERE state='sending'")
            db.execute("UPDATE notices SET state='unknown' WHERE state='sending'")
            from .knowledge import reconcile

            reconcile(db)
            from .overnight import restart

            restart(db)
            db.execute(
                "UPDATE cx_ops SET state='cancelled',reference=NULL WHERE state='queued'"
            )
            db.execute("DELETE FROM inbox_keys")
            db.execute("UPDATE hub SET lease=?", (lease,))
            event(db, "hub.started", recovery=hold)
        stops = [r[0] for r in db.execute("SELECT scope FROM stops")]
        print(
            f"Orvyn  /  {cfg['mode'].title()}   ·   "
            + ("RECOVERY HOLD" if hold else ("Dispatch held" if stops else "Ready"))
            + (" · OFFLINE" if cfg["remote"].startswith("local:") else "")
            + (" · STOP " + ", ".join(stops) if stops else ""),
            flush=True,
        )
        print("Use another terminal for commands. Ctrl+C to stop.", flush=True)
        from .channel import serve as inbox
        from .windows import service

        # Unix sockets have short path limits. Owner relay remains available.
        try:
            channel = inbox()
        except (OSError, Problem):
            channel = None
        stop = threading.Event()
        for kind in (
            "delivery",
            "limits",
            "schedule",
            "backup",
            "plugins",
            "context",
            "connect",
        ):
            threading.Thread(target=service, args=(stop, kind), daemon=True).start()
        try:
            if sys.stdout.isatty():
                monitor(db)
            else:
                while True:
                    time.sleep(60)
        except KeyboardInterrupt:
            stop.set()
            if channel:
                channel.shutdown()
                channel.server_close()
            with write(db, admin=True):
                db.execute("UPDATE hub SET lease=NULL")
                event(db, "hub.stopped")


def monitor(db):
    """Live owner console. Render state transitions without printing credentials or prompts."""
    import select
    import termios
    import tty

    previous = None
    offset = 0
    original = termios.tcgetattr(sys.stdin) if sys.stdin.isatty() else None
    if original:
        tty.setcbreak(sys.stdin.fileno())
    print("\033[?1049h\033[?25l", end="")
    try:
        while True:
            from .tui import hub

            size = shutil.get_terminal_size()
            width = max(1, min(110, size.columns - 1))
            height = max(1, size.lines)
            version = (
                db.execute("PRAGMA data_version").fetchone()[0],
                width,
                height,
                int(time.time() // 10),
            )
            if previous != version:
                previous = version
                screen, offset = hub(db, width, height, offset)
                print("\033[H" + screen + "\033[J", end="", flush=True)
            if not original:
                time.sleep(0.75)
            elif select.select([sys.stdin], [], [], 0.75)[0]:
                from .operations import emergency

                key = os.read(sys.stdin.fileno(), 1)
                scopes = {
                    b"!": "all",
                    b"r": "R01",
                    b"m": "M01",
                    **{str(i).encode(): f"W0{i}" for i in range(1, 5)},
                }
                if key in (b"j", b"k"):
                    offset += 1 if key == b"j" else -1
                    previous = None
                if key in scopes:
                    emergency(db, scopes[key])
                    previous = None
    finally:
        if original:
            termios.tcsetattr(sys.stdin, termios.TCSADRAIN, original)
        print("\033[?25h\033[?1049l", end="", flush=True)
