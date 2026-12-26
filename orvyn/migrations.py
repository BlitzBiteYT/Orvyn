"""Schemas 3–14. Keep existing 'plans' rows as tasks and their foreign keys intact."""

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
        if version < 5:
            for stmt in SCHEMA5.split(";"):
                db.execute(stmt)
            db.execute("PRAGMA user_version=5")
        if version < 6:
            db.execute("""CREATE TABLE IF NOT EXISTS plugins(
                name TEXT PRIMARY KEY, digest TEXT NOT NULL, manifest TEXT NOT NULL,
                enabled INTEGER NOT NULL, failure TEXT)""")
            db.execute("""CREATE TABLE IF NOT EXISTS local_models(
                run TEXT PRIMARY KEY REFERENCES attempts(run), digest TEXT NOT NULL)""")
            db.execute("PRAGMA user_version=6")
        if version < 7:
            for statement in SCHEMA7.split(";"):
                db.execute(statement)
            db.execute("PRAGMA user_version=7")
        if version < 8:
            for statement in SCHEMA8.split(";"):
                db.execute(statement)
            db.execute("PRAGMA user_version=8")
        if version < 9:
            for statement in SCHEMA9.split(";"):
                db.execute(statement)
            db.execute("PRAGMA user_version=9")
        if version < 10:
            for statement in SCHEMA10.split(";"):
                db.execute(statement)
            db.execute("PRAGMA user_version=10")
        if version < 11:
            for statement in SCHEMA11.split(";"):
                db.execute(statement)
            db.execute("PRAGMA user_version=11")
        if version < 12:
            for statement in SCHEMA12.split(";"):
                db.execute(statement)
            db.execute("PRAGMA user_version=12")
        if version < 13:
            for statement in SCHEMA13.split(";"):
                db.execute(statement)
            db.execute("PRAGMA user_version=13")
        if version < 14:
            for statement in SCHEMA14.split(";"):
                db.execute(statement)
            db.execute("PRAGMA user_version=14")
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

SCHEMA5 = """
CREATE TABLE IF NOT EXISTS settings(name TEXT PRIMARY KEY,value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS stops(scope TEXT PRIMARY KEY, created INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS permissions(worker TEXT PRIMARY KEY,level TEXT NOT NULL,task INTEGER REFERENCES plans(id),expires INTEGER,priority INTEGER);
CREATE TABLE IF NOT EXISTS devices(name TEXT PRIMARY KEY,binding TEXT UNIQUE,fingerprint TEXT UNIQUE,expires INTEGER);
CREATE TABLE IF NOT EXISTS budgets(scope TEXT PRIMARY KEY,workers INTEGER,seconds INTEGER,usage INTEGER,cents INTEGER);
CREATE TABLE IF NOT EXISTS spending(scope TEXT PRIMARY KEY,cents INTEGER,observed INTEGER);
CREATE TABLE IF NOT EXISTS schedules(
 id INTEGER PRIMARY KEY, kind TEXT, task INTEGER REFERENCES plans(id), worker TEXT,
 model TEXT, via TEXT, workspace TEXT, start TEXT, end TEXT, zone TEXT,
 repeat TEXT, policy TEXT, enabled INTEGER DEFAULT 1, checked INTEGER
);
CREATE TABLE IF NOT EXISTS occurrences(
 schedule INTEGER REFERENCES schedules(id),start INTEGER,end INTEGER,status TEXT,
 PRIMARY KEY(schedule,start)
);
CREATE TABLE IF NOT EXISTS controls(
 run TEXT PRIMARY KEY REFERENCES attempts(run), deadline INTEGER, policy TEXT, pause TEXT,
 incomplete INTEGER DEFAULT 0
);
CREATE TABLE IF NOT EXISTS repairs(task INTEGER PRIMARY KEY REFERENCES plans(id), failures INTEGER);
CREATE TABLE IF NOT EXISTS audit(seq INTEGER PRIMARY KEY REFERENCES events(seq),actor TEXT,detail TEXT);
CREATE TABLE IF NOT EXISTS routes(channel TEXT,topic TEXT,enabled INTEGER,PRIMARY KEY(channel,topic));
CREATE TABLE IF NOT EXISTS notices(
 id INTEGER PRIMARY KEY,channel TEXT,topic TEXT,ref TEXT,created INTEGER,count INTEGER,state TEXT
);
CREATE INDEX IF NOT EXISTS pending_notices ON notices(channel,state,id);
CREATE TABLE IF NOT EXISTS triggers(kind TEXT,reason TEXT,PRIMARY KEY(kind,reason));
CREATE TABLE IF NOT EXISTS destinations(name TEXT PRIMARY KEY,kind TEXT,path TEXT);
CREATE TABLE IF NOT EXISTS deliveries(snapshot TEXT,destination TEXT,state TEXT,PRIMARY KEY(snapshot,destination));
CREATE TABLE IF NOT EXISTS reports(id INTEGER PRIMARY KEY,created INTEGER,body TEXT);
CREATE TABLE IF NOT EXISTS worker_evidence(run TEXT PRIMARY KEY REFERENCES attempts(run),body TEXT);
CREATE INDEX IF NOT EXISTS enabled_task_window ON schedules(task,enabled);
CREATE TABLE IF NOT EXISTS notes(plan INTEGER PRIMARY KEY,feedback TEXT);
CREATE INDEX IF NOT EXISTS event_actions ON events(action,seq);
INSERT OR IGNORE INTO controls(run) SELECT run FROM attempts;
INSERT OR IGNORE INTO audit SELECT seq,'legacy','{}' FROM events;
"""


SCHEMA7 = """
CREATE TABLE IF NOT EXISTS samples(
 id INTEGER PRIMARY KEY, stamp INTEGER NOT NULL, slot TEXT NOT NULL,
 kind TEXT NOT NULL, value REAL NOT NULL);
CREATE INDEX IF NOT EXISTS samples_time ON samples(stamp);
CREATE TABLE IF NOT EXISTS intervals(
 id INTEGER PRIMARY KEY, task INTEGER NOT NULL, worker TEXT, state TEXT NOT NULL,
 attempt INTEGER, started INTEGER NOT NULL, ended INTEGER);
CREATE UNIQUE INDEX IF NOT EXISTS current_interval ON intervals(task) WHERE ended IS NULL;
CREATE TABLE IF NOT EXISTS recordings(
 id TEXT PRIMARY KEY, slot TEXT NOT NULL, started INTEGER NOT NULL);
"""

SCHEMA8 = """
CREATE TABLE IF NOT EXISTS conversations(
 id INTEGER PRIMARY KEY, title TEXT NOT NULL, archived INTEGER DEFAULT 0, profile TEXT);
CREATE TABLE IF NOT EXISTS messages(
 id INTEGER PRIMARY KEY, chat INTEGER REFERENCES conversations, role TEXT, body TEXT,
 metadata TEXT, stamp INTEGER DEFAULT (strftime('%s','now')));
CREATE TABLE IF NOT EXISTS uploads(
 id TEXT PRIMARY KEY, name TEXT, size INTEGER, digest TEXT, stamp INTEGER DEFAULT (strftime('%s','now')));
CREATE TABLE IF NOT EXISTS proposals(
 id INTEGER PRIMARY KEY, chat INTEGER REFERENCES conversations, parent INTEGER REFERENCES proposals,
 body TEXT NOT NULL, snapshot TEXT NOT NULL, digest TEXT NOT NULL, state TEXT NOT NULL,
 revision INTEGER REFERENCES revisions, stamp INTEGER DEFAULT (strftime('%s','now')));
CREATE TABLE IF NOT EXISTS assignments(
 task INTEGER PRIMARY KEY REFERENCES plans, proposal INTEGER REFERENCES proposals,
 slot TEXT NOT NULL, profile TEXT NOT NULL, files TEXT NOT NULL);
"""

SCHEMA9 = """
CREATE TABLE IF NOT EXISTS collaboration(project TEXT PRIMARY KEY);
INSERT INTO collaboration SELECT lower(hex(randomblob(16))) WHERE NOT EXISTS(SELECT 1 FROM collaboration);
CREATE TABLE IF NOT EXISTS inbox_keys(run TEXT PRIMARY KEY REFERENCES attempts,digest TEXT UNIQUE);
CREATE TABLE IF NOT EXISTS specialists(slot TEXT PRIMARY KEY, version INTEGER NOT NULL, body TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS advice(proposal INTEGER PRIMARY KEY REFERENCES proposals, body TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS questions(
 id INTEGER PRIMARY KEY, task INTEGER REFERENCES plans, related INTEGER REFERENCES plans,
 sender TEXT, recipient TEXT, binding TEXT, blocking INTEGER, state TEXT, version INTEGER DEFAULT 1,
 answer INTEGER, created INTEGER DEFAULT (strftime('%s','now')));
CREATE INDEX IF NOT EXISTS waiting ON questions(task,blocking,state);
CREATE TABLE IF NOT EXISTS posts(
 id INTEGER PRIMARY KEY, question INTEGER REFERENCES questions, actor TEXT, run TEXT,
 request TEXT, digest TEXT, action TEXT, body TEXT, stamp INTEGER DEFAULT (strftime('%s','now')), UNIQUE(actor,request));
CREATE INDEX IF NOT EXISTS thread ON posts(question,id);
CREATE TABLE IF NOT EXISTS board(
 id INTEGER, version INTEGER, category TEXT, body TEXT, source INTEGER REFERENCES posts,
 state TEXT, author TEXT, stamp INTEGER DEFAULT (strftime('%s','now')), PRIMARY KEY(id,version));
CREATE TABLE IF NOT EXISTS lessons(
 id TEXT PRIMARY KEY, version INTEGER, entry INTEGER, revision INTEGER, kind TEXT,
 body TEXT, pinned INTEGER, expires INTEGER, FOREIGN KEY(entry,revision) REFERENCES board);
CREATE TABLE IF NOT EXISTS resolutions(
 id INTEGER PRIMARY KEY, task INTEGER REFERENCES plans, version INTEGER, inputs TEXT,
 preview TEXT, digest TEXT UNIQUE, state TEXT, findings TEXT, candidate TEXT,
 UNIQUE(task,version));
"""

SCHEMA10 = """
CREATE TABLE IF NOT EXISTS timeline(
 id INTEGER PRIMARY KEY, session TEXT NOT NULL, position INTEGER NOT NULL,
 stamp INTEGER NOT NULL, cues TEXT NOT NULL, scene BLOB NOT NULL,
 fingerprint TEXT NOT NULL, success TEXT, size INTEGER NOT NULL,
 UNIQUE(session,position));
CREATE INDEX IF NOT EXISTS timeline_success ON timeline(success) WHERE success IS NOT NULL;
CREATE TABLE IF NOT EXISTS timeline_meta(
 id INTEGER PRIMARY KEY CHECK(id=1), project TEXT NOT NULL, bytes INTEGER DEFAULT 0);
INSERT OR IGNORE INTO timeline_meta(id,project) VALUES(1,lower(hex(randomblob(16))));
"""

SCHEMA11 = """
CREATE TABLE IF NOT EXISTS dev_blobs(hash TEXT PRIMARY KEY, body BLOB NOT NULL);
CREATE TABLE IF NOT EXISTS dev_revisions(id INTEGER PRIMARY KEY, parent INTEGER, source TEXT NOT NULL,
 tree TEXT NOT NULL, digest TEXT NOT NULL, kind TEXT NOT NULL, created TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS dev_profiles(id INTEGER PRIMARY KEY, kind TEXT NOT NULL, argv TEXT NOT NULL, digest TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS dev_runs(id INTEGER PRIMARY KEY, revision INTEGER NOT NULL, profile INTEGER,
 kind TEXT NOT NULL, state TEXT NOT NULL, created TEXT DEFAULT CURRENT_TIMESTAMP,
 elapsed REAL, code INTEGER, output TEXT, environment TEXT);
CREATE TABLE IF NOT EXISTS dev_publications(revision INTEGER PRIMARY KEY, branch TEXT UNIQUE, sha TEXT, state TEXT);
"""

# One project per hub, one immutable document per goal revision. A single
# occurrence and grant per revision keeps the cost ledger across pauses.
SCHEMA12 = """
CREATE TABLE IF NOT EXISTS goals (
 id INTEGER PRIMARY KEY, digest TEXT UNIQUE NOT NULL, body TEXT NOT NULL,
 state TEXT NOT NULL, actor TEXT, approved INTEGER, lease TEXT,
 started INTEGER, deadline INTEGER, generation INTEGER NOT NULL DEFAULT 0,
 reason TEXT, observed INTEGER
);
CREATE TABLE IF NOT EXISTS goal_actions (
 run TEXT PRIMARY KEY REFERENCES attempts(run), goal INTEGER NOT NULL REFERENCES goals(id),
 task INTEGER NOT NULL REFERENCES plans(id), worker TEXT NOT NULL, cycle INTEGER NOT NULL,
 generation INTEGER NOT NULL, state TEXT NOT NULL, reserved INTEGER NOT NULL,
 actual INTEGER, receipt TEXT UNIQUE, created INTEGER NOT NULL, finished INTEGER,
 tree TEXT, sha TEXT, reason TEXT, evidence INTEGER REFERENCES checks(id),
 UNIQUE(goal,task,cycle)
);
CREATE INDEX IF NOT EXISTS goal_queue ON goal_actions(goal,state);
CREATE TABLE IF NOT EXISTS goal_checks (
 run TEXT REFERENCES goal_actions(run), gate TEXT, profile TEXT, tree TEXT,
 started INTEGER, finished INTEGER, status TEXT, code INTEGER, signature TEXT,
 PRIMARY KEY(run,gate)
);
CREATE TABLE IF NOT EXISTS goal_reports (
 id INTEGER PRIMARY KEY, goal INTEGER REFERENCES goals(id), created INTEGER, body TEXT
);
"""

SCHEMA13 = """
CREATE TABLE IF NOT EXISTS meter_operations(
 run TEXT PRIMARY KEY,worker TEXT,account TEXT,model TEXT,source TEXT,started INTEGER,
 reserved INTEGER,actual INTEGER,receipt TEXT UNIQUE,settled INTEGER,revision TEXT,
 finished INTEGER,outcome TEXT,family TEXT,corrects TEXT REFERENCES meter_operations,reason TEXT);
CREATE INDEX IF NOT EXISTS meter_corrects ON meter_operations(corrects) WHERE corrects IS NOT NULL;
CREATE INDEX IF NOT EXISTS meter_time ON meter_operations(started);
CREATE INDEX IF NOT EXISTS meter_open ON meter_operations(actual,settled);
CREATE TABLE IF NOT EXISTS usage_events(
 run TEXT REFERENCES meter_operations,seq INTEGER,stamp INTEGER,kind TEXT,origin TEXT,
 input INTEGER,cached INTEGER,output INTEGER,rate TEXT,amount INTEGER,tokens INTEGER,
 PRIMARY KEY(run,seq));
CREATE INDEX IF NOT EXISTS usage_time ON usage_events(stamp);
CREATE TABLE IF NOT EXISTS usage_rollups(
 run TEXT REFERENCES meter_operations,stamp INTEGER,origin TEXT,currency TEXT,
 tokens INTEGER,amount TEXT,measurements INTEGER,uncached INTEGER,cached INTEGER,output INTEGER,PRIMARY KEY(run,stamp,currency));
CREATE INDEX IF NOT EXISTS rollup_time ON usage_rollups(stamp);
CREATE TABLE IF NOT EXISTS rate_versions(
 digest TEXT PRIMARY KEY,model TEXT,source TEXT,start INTEGER,end INTEGER,currency TEXT,body TEXT);
CREATE TABLE IF NOT EXISTS meter_reviews(
 digest TEXT PRIMARY KEY,kind TEXT,body TEXT,parent TEXT,approved INTEGER,actor TEXT);
CREATE TABLE IF NOT EXISTS budget_alerts(
 revision TEXT,start INTEGER,threshold INTEGER,created INTEGER,
 PRIMARY KEY(revision,start,threshold));
INSERT OR IGNORE INTO meter_operations(run,worker,account,model,source,started,reserved,actual,receipt,settled,finished)
 SELECT a.run,a.worker,'unknown',coalesce(a.model,'unknown'),a.source,
 coalesce(g.created,cast(strftime('%s',a.created) AS INTEGER)),g.reserved,g.actual,g.receipt,
 CASE WHEN g.actual IS NOT NULL THEN coalesce(g.finished,g.created) END,g.finished
 FROM attempts a LEFT JOIN goal_actions g USING(run);
"""

SCHEMA14 = """
CREATE TABLE IF NOT EXISTS cx_team(id INTEGER PRIMARY KEY CHECK(id=1),identity TEXT UNIQUE,name TEXT,generation INTEGER,revision INTEGER);
INSERT OR IGNORE INTO cx_team VALUES(1,lower(hex(randomblob(16))),'Default',1,0);
CREATE TABLE IF NOT EXISTS cx_accounts(alias TEXT PRIMARY KEY,provider TEXT,resource TEXT,identity TEXT,credential BLOB,version TEXT,verified INTEGER);
CREATE TABLE IF NOT EXISTS cx_grants(alias TEXT REFERENCES cx_accounts ON DELETE CASCADE,worker TEXT,tool TEXT,level TEXT,PRIMARY KEY(alias,worker,tool));
CREATE TABLE IF NOT EXISTS cx_packages(digest TEXT PRIMARY KEY,kind TEXT,name TEXT,version TEXT,body TEXT,created INTEGER,UNIQUE(kind,name,version));
CREATE TABLE IF NOT EXISTS cx_assign(worker TEXT,digest TEXT REFERENCES cx_packages,PRIMARY KEY(worker,digest));
CREATE TABLE IF NOT EXISTS cx_ops(id TEXT PRIMARY KEY,alias TEXT,worker TEXT,tool TEXT,state TEXT,created INTEGER,reference TEXT);
CREATE TABLE IF NOT EXISTS cx_drafts(id TEXT PRIMARY KEY,alias TEXT,revision TEXT,body TEXT,updated INTEGER);
CREATE TABLE IF NOT EXISTS cx_rules(name TEXT PRIMARY KEY,body TEXT,enabled INTEGER,used INTEGER);
CREATE TABLE IF NOT EXISTS cx_seen(id TEXT PRIMARY KEY,created INTEGER);
CREATE TABLE IF NOT EXISTS cx_log(id INTEGER PRIMARY KEY,created INTEGER,actor TEXT,action TEXT,subject TEXT);
"""
