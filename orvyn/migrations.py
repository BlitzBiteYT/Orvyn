"""Schemas 3 and 4. Keep existing 'plans' rows as tasks and their foreign keys intact."""

import json

SCHEMA3 = """
CREATE TABLE IF NOT EXISTS revisions (
 id INTEGER PRIMARY KEY, goal TEXT NOT NULL, base TEXT NOT NULL, mode TEXT NOT NULL,
 state TEXT NOT NULL, draft TEXT
);
CREATE TABLE IF NOT EXISTS attempts (
 run TEXT PRIMARY KEY, task INTEGER NOT NULL REFERENCES plans(id), number INTEGER NOT NULL,
 worker TEXT, model TEXT, source TEXT, branch TEXT, start_sha TEXT,
 workspace TEXT, cloud TEXT, created TEXT DEFAULT CURRENT_TIMESTAMP,
 UNIQUE(task,number)
);
CREATE TABLE IF NOT EXISTS decisions (
 id INTEGER PRIMARY KEY, task INTEGER REFERENCES plans(id), run TEXT, proposal TEXT,
 state TEXT DEFAULT 'pending', created TEXT DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS integrations (
 id INTEGER PRIMARY KEY, task INTEGER REFERENCES plans(id), run TEXT REFERENCES attempts(run),
 head TEXT NOT NULL, target TEXT NOT NULL, candidate TEXT NOT NULL,
 kind TEXT NOT NULL, source TEXT NOT NULL, passed INTEGER,
 evidence TEXT, created TEXT DEFAULT CURRENT_TIMESTAMP
);
CREATE UNIQUE INDEX IF NOT EXISTS reserved_worker ON offers(worker) WHERE state='pending';
CREATE INDEX IF NOT EXISTS revision_tasks ON plans(revision);
"""

COLUMNS = {
    "hub": ["mode TEXT DEFAULT 'relay'", "slots INTEGER DEFAULT 2"],
    "plans": [
        "required_checks TEXT DEFAULT '[]'",
        "revision INTEGER REFERENCES revisions(id)",
        "name TEXT",
        "priority INTEGER DEFAULT 0",
        "paths TEXT DEFAULT '[]'",
        "deps TEXT DEFAULT '[]'",
        "acceptance TEXT",
        "target_sha TEXT",
        "version INTEGER DEFAULT 0",
        "uncertain INTEGER DEFAULT 0",
        "candidate TEXT",
        "build INTEGER",
        "ci INTEGER",
        "decision INTEGER",
        "stale INTEGER DEFAULT 0",
    ],
    "checks": ["run TEXT", "target TEXT"],
    "events": ["run TEXT"],
}


def migrate(db, shared):
    # Execute individual statements to avoid executescript's implicit commit.
    db.execute("BEGIN IMMEDIATE")
    try:
        version = db.execute("PRAGMA user_version").fetchone()[0]
        if version < 3:
            if version < 2:
                for stmt in shared.split(";"):
                    db.execute(stmt)
            for table, columns in COLUMNS.items():
                existing = {r[1] for r in db.execute(f"PRAGMA table_info({table})")}
                for column in columns:
                    if column.split()[0] not in existing:
                        db.execute(f"ALTER TABLE {table} ADD COLUMN {column}")
            for stmt in SCHEMA3.split(";"):
                db.execute(stmt)
            db.execute("""INSERT OR IGNORE INTO revisions(id,goal,base,mode,state)
                SELECT id,goal,base,'relay',CASE WHEN state IN ('draft','rejected')
                  THEN state ELSE 'approved' END FROM plans WHERE revision IS NULL""")
            db.execute(
                "UPDATE plans SET revision=id,target_sha=base WHERE revision IS NULL"
            )
            for row in db.execute(
                "SELECT * FROM events WHERE action='assigned' ORDER BY seq"
            ):
                d = json.loads(row["details"])
                db.execute(
                    """INSERT OR IGNORE INTO attempts
                    (run,task,number,worker,model,source,branch,start_sha,created,cloud)
                    VALUES(?,?,?,?,?,?,?,?,?,?)""",
                    (
                        d["run"],
                        row["plan"],
                        d["attempt"],
                        d["worker"],
                        d["model"],
                        d.get("source", "ssh"),
                        d["branch"],
                        d["base"],
                        row["created"],
                        d["run"] if d.get("source") == "cloud" else None,
                    ),
                )
                db.execute(
                    "UPDATE events SET run=? WHERE seq=?", (d["run"], row["seq"])
                )
            db.execute("""INSERT OR IGNORE INTO attempts
                (run,task,number,worker,model,source,branch,start_sha)
                SELECT run,id,attempt,worker,model,source,branch,base FROM plans WHERE run IS NOT NULL""")
            db.execute("""UPDATE attempts SET cloud=(SELECT cloud FROM offers WHERE offers.run=attempts.run)
                          WHERE source='ssh'""")
            db.execute("PRAGMA user_version=3")
        if version < 4:
            for stmt in SCHEMA4.split(";"):
                db.execute(stmt)
            db.execute("""INSERT OR IGNORE INTO sessions(id,worker)
                SELECT lower(hex(randomblob(16))),worker FROM attempts
                WHERE worker IS NOT NULL GROUP BY worker""")
            db.execute("""INSERT OR IGNORE INTO session_runs(run,session,checkpoint,next_step,state)
                SELECT a.run,s.id,p.checkpoint,p.next_step,coalesce(p.state,'historical')
                FROM attempts a JOIN sessions s ON s.worker=a.worker AND s.archived IS NULL
                LEFT JOIN plans p ON p.run=a.run""")
            db.execute("PRAGMA user_version=4")
        db.commit()
    except BaseException:
        db.rollback()
        raise


SCHEMA4 = """
CREATE TABLE IF NOT EXISTS context_policy (
    worker TEXT PRIMARY KEY, threshold INTEGER NOT NULL CHECK(threshold BETWEEN 1 AND 100)
);
INSERT OR IGNORE INTO context_policy VALUES('*',90);
CREATE TABLE IF NOT EXISTS sessions (
    id TEXT PRIMARY KEY, worker TEXT NOT NULL, parent TEXT UNIQUE REFERENCES sessions(id),
    created TEXT DEFAULT CURRENT_TIMESTAMP, archived TEXT, flagged INTEGER DEFAULT 0,
    used INTEGER, window INTEGER, observed INTEGER, signal TEXT
);
CREATE UNIQUE INDEX IF NOT EXISTS current_session ON sessions(worker) WHERE archived IS NULL;
CREATE TABLE IF NOT EXISTS session_runs (
    run TEXT PRIMARY KEY REFERENCES attempts(run), session TEXT NOT NULL REFERENCES sessions(id),
    checkpoint TEXT, next_step TEXT, state TEXT, updated TEXT DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS batch (
    run TEXT PRIMARY KEY REFERENCES session_runs(run)
);
CREATE TABLE IF NOT EXISTS jobs (
    run TEXT PRIMARY KEY REFERENCES attempts(run), provider TEXT NOT NULL,
    workspace TEXT NOT NULL, environment TEXT, version TEXT NOT NULL,
    state TEXT NOT NULL, observed INTEGER, sequence INTEGER DEFAULT 0,
    thread TEXT, turn TEXT, actual_model TEXT, cancel INTEGER DEFAULT 0,
    tree TEXT, compact TEXT, UNIQUE(thread,turn)
);
"""
