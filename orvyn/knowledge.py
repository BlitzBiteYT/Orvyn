"""Private project knowledge. No automatic publication or provider retrieval."""

import json
import os
import re
import secrets
import time

from .operations import save, setting
from .store import Problem, event, home, require, write


def content(d):
    body = d.get("body")
    require(
        isinstance(body, str)
        and 0 < len(body.strip()) <= 4000
        and all(c.isprintable() or c in "\n\t" for c in body),
        "Expected up to 4000 characters.",
    )
    return body.strip()


def board(db, d, actor="owner"):
    n = d.get("id")
    row = db.execute(
        "SELECT * FROM board WHERE id=? ORDER BY version DESC LIMIT 1", (n,)
    ).fetchone()
    require(
        (not n or row) and d.get("version", 0) == (row["version"] if row else 0),
        "Refresh board entry.",
    )
    require(actor == "owner" or not row, "Only the owner edits entries.")
    n = n or db.execute("SELECT coalesce(max(id),0)+1 FROM board").fetchone()[0]
    source = d.get("source")
    require(
        source is None
        or type(source) is int
        and source > 0
        and db.execute("SELECT 1 FROM posts WHERE id=?", (source,)).fetchone(),
        "Unknown source.",
    )
    checkpoint = d.get("checkpoint")
    prior = setting(db, f"board_source_{n}_{row['version']}") if row else None
    if checkpoint is not None:
        require(
            isinstance(checkpoint, dict)
            and set(checkpoint) == {"task", "sha"}
            and type(checkpoint["task"]) is int
            and (
                checkpoint == prior
                or db.execute(
                    "SELECT 1 FROM plans WHERE id=? AND checkpoint=? AND checkpoint IS NOT NULL",
                    (checkpoint["task"], checkpoint["sha"]),
                ).fetchone()
            ),
            "Unknown or stale checkpoint.",
        )
    category = d["category"]
    state = d.get("state", "pending")
    require(
        category in ("Architecture", "Discovery", "Decision")
        and state in ("pending", "confirmed", "archived"),
        "Invalid board entry.",
    )
    body = content(d)
    if actor != "owner" or (
        row
        and row["state"] == "confirmed"
        and (row["body"], row["source"], row["category"], prior)
        != (body, source, category, checkpoint)
    ):
        state = "pending"
    version = d.get("version", 0) + 1
    db.execute(
        "INSERT INTO board(id,version,category,body,source,state,author) VALUES(?,?,?,?,?,?,?)",
        (n, version, category, body, source, state, actor),
    )
    if checkpoint:
        save(db, f"board_source_{n}_{version}", checkpoint)
    event(db, "board.saved", number=n, version=version)
    return n


def entry(db, row):
    return dict(
        row, checkpoint=setting(db, f"board_source_{row['id']}_{row['version']}")
    )


def ledger(db):
    project = db.execute("SELECT project FROM collaboration").fetchone()[0]
    require(re.fullmatch("[0-9a-f]{32}", project), "Invalid project binding.")
    path = home() / ("deletions-" + project)
    require(
        not path.is_symlink()
        and (not path.exists() or path.is_file() and path.stat().st_nlink == 1),
        "Invalid deletion ledger.",
    )
    return path


def deleted(db):
    path = ledger(db)
    if not path.exists():
        require(
            not db.execute("SELECT 1 FROM lessons").fetchone(),
            "Memory quarantined. Restore the current deletion ledger.",
        )
        return set()
    data = path.read_text()
    rows = data.splitlines()
    require(
        all(
            re.fullmatch(r"(?:[0-9a-f]{32}|grant-[0-9]+-[0-9a-f]{64})", line)
            for line in rows
        ),
        "Incomplete deletion ledger.",
    )
    require(not rows or data.endswith("\n"), "Incomplete deletion ledger.")
    return set(rows)


def reconcile(db):
    """Replay deletions before serving restored memory, even after a crash."""
    if not db.execute("SELECT 1 FROM lessons").fetchone():
        return
    try:
        removed = deleted(db)
    except (Problem, OSError, UnicodeError):
        # Quarantine at all read sites, but keep the rest of the hub usable.
        return
    db.executemany("DELETE FROM lessons WHERE id=?", ((n,) for n in removed))


def record_removal(db, marker):
    with ledger(db).open("a") as f:
        f.write(marker + "\n")
        f.flush()
        os.fsync(f.fileno())


def revoke(db, d):
    """Revoke a single assignment without changing immutable approval history."""
    from . import operations

    with write(db, recover=True):
        task = d["task"]
        require(
            type(task) is int
            and db.execute(
                "SELECT 1 FROM assignments WHERE task=?", (task,)
            ).fetchone(),
            "Unknown assignment.",
        )
        digest = db.execute(
            "SELECT p.digest FROM assignments a JOIN proposals p ON p.id=a.proposal WHERE a.task=?",
            (task,),
        ).fetchone()[0]
        marker = f"grant-{task}-{digest}"
        if marker not in deleted(db):
            record_removal(db, marker)
        operations.save(db, f"memory_revoked_{task}", True)
        event(db, "memory.revoked", task_id=task)


def remember(db, d):
    with write(db):
        removed = deleted(db)
        n = d.get("id")
        if n:
            old = lesson(db, n, removed, editing=True)
            require(old["version"] == d["version"], "Stale memory version.")
            entry, revision = old["entry"], old["revision"]
            version = old["version"] + 1
        else:
            n = secrets.token_hex(16)
            entry, revision = d["entry"], d["revision"]
            row = db.execute(
                "SELECT * FROM board WHERE id=? ORDER BY version DESC LIMIT 1", (entry,)
            ).fetchone()
            require(
                row and row["version"] == revision and row["state"] == "confirmed",
                "Confirm the latest board version first.",
            )
            version = 1
        kind = d["kind"]
        expires = d.get("expires")
        require(
            kind in ("Preference", "Lesson", "Decision")
            and (
                expires is None
                or type(expires) is int
                and time.time() < expires < 2**63
            ),
            "Invalid kind or expiry.",
        )
        ledger(db).touch(mode=0o600, exist_ok=True)
        db.execute(
            "INSERT OR REPLACE INTO lessons VALUES(?,?,?,?,?,?,?,?)",
            (
                n,
                version,
                entry,
                revision,
                kind,
                content(d),
                int(bool(d.get("pinned"))),
                expires,
            ),
        )
        event(db, "memory.saved", number=n, version=version)
        return n


def forget(db, d):
    with write(db):
        n = d["id"]
        row = lesson(db, n, deleted(db), editing=True)
        require(row["version"] == d["version"], "Stale memory version.")
        record_removal(db, n)
        db.execute("DELETE FROM lessons WHERE id=?", (n,))
        event(db, "memory.deleted", number=n)


def lesson(db, n, removed, editing=False):
    row = db.execute(
        """SELECT l.*, (l.revision != (SELECT max(version) FROM board WHERE id=l.entry)) AS stale
           FROM lessons l WHERE id=?""",
        (n,),
    ).fetchone()
    require(
        row
        and n not in removed
        and (
            editing
            or not row["stale"]
            and (not row["expires"] or row["expires"] > time.time())
        ),
        "Memory unavailable or source changed.",
    )
    return dict(row)


def search(db, d):
    removed = deleted(db)
    offset = d.get("offset", 0)
    require(type(offset) is int and offset >= 0, "Invalid memory offset.")
    out = []
    for row in db.execute(
        "SELECT id FROM lessons WHERE body LIKE ? AND (expires IS NULL OR expires>?) ORDER BY pinned DESC,rowid DESC",
        ("%" + d.get("query", "") + "%", time.time()),
    ):
        if row[0] not in removed:
            if offset:
                offset -= 1
                continue
            out.append(lesson(db, row[0], removed, editing=True))
            if len(out) >= 100:
                break
    return out


def selected(db, item):
    refs = item.get("memory", [])
    require(isinstance(refs, list) and len(refs) <= 6, "Select up to six lessons.")
    if not refs:
        return []
    removed = deleted(db)
    result = []
    for ref in refs:
        require(
            isinstance(ref, dict)
            and set(ref) == {"id", "version"}
            and isinstance(ref["id"], str)
            and type(ref["version"]) is int,
            "Choose a versioned memory entry.",
        )
        row = lesson(db, ref["id"], removed)
        require(row["version"] == ref["version"], "Memory changed. Review again.")
        result.append(row["body"])
    require(len({r["id"] for r in refs}) == len(refs), "Duplicate memory grant.")
    return result


def task_context(db, task):
    row = db.execute(
        """SELECT p.body,p.digest,a.profile,t.name FROM assignments a JOIN proposals p ON a.proposal=p.id
        JOIN plans t ON t.id=a.task WHERE a.task=?""",
        (task,),
    ).fetchone()
    if not row:
        return {}
    item = next(t for t in json.loads(row["body"])["tasks"] if t["name"] == row["name"])

    revoked = setting(db, f"memory_revoked_{task}") or (
        item.get("memory") and f"grant-{task}-{row['digest']}" in deleted(db)
    )

    return {
        "specialist": json.loads(row["profile"]).get("specialist"),
        "memory": [] if revoked else selected(db, item),
    }
