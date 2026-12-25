"""Task conversations are data. Only the authenticated transport sets the actor."""

import hashlib
import json
import secrets

from . import knowledge, profiles, scheduler, workflow
from .store import event, require

OPEN = ("waiting", "answered", "escalated")


def blocked(db, task):
    row = db.execute(
        "SELECT id FROM questions WHERE task=? AND blocking=1 AND state IN ('waiting','answered','escalated') LIMIT 1",
        (task,),
    ).fetchone()
    return f"Waiting for assistance #{row[0]}" if row else ""


def visible(db, q, t):
    if t is None:
        return True
    if t["id"] == q["task"]:
        return True
    if q["recipient"] != t["worker"] or (q["related"] and q["related"] != t["id"]):
        return False
    return profiles.snapshot(db, t["worker"])["identity"] == q["binding"]


def read(db, d, t=None):
    rows = db.execute(
        """SELECT p.id,p.actor,p.action,p.body,p.stamp,q.id question,q.task,q.recipient,q.related,q.state,q.version,q.blocking,q.answer,q.binding,q.sender,q.created,CASE WHEN q.state IN ('waiting','escalated') AND q.created<cast(strftime('%s','now') as integer)-86400 THEN 1 ELSE 0 END overdue
        FROM posts p JOIN questions q ON q.id=p.question WHERE p.id>? AND (? IS NULL OR q.task=?) ORDER BY p.id""",
        (d.get("after", 0), d.get("task"), d.get("task")),
    )
    out = []
    for r in rows:
        if visible(db, r, t):
            from .operations import setting

            item = dict(r)
            item["acknowledged"] = bool(
                setting(
                    db,
                    "post_seen_"
                    + str(item["id"])
                    + "_"
                    + (t["worker"] if t else item["recipient"]),
                )
            )
            del item["binding"]
            out.append(item)
            if len(out) == 10:
                break
    return out


def cycle(db, start, target):
    edges = {
        r["id"]: json.loads(r["deps"])
        for r in db.execute(
            "SELECT id,deps FROM plans WHERE state NOT IN ('closed','done','rejected')"
        )
    }
    for a, b in db.execute(
        "SELECT task,related FROM questions WHERE blocking AND state IN ('waiting','answered','escalated') AND related IS NOT NULL"
    ):
        edges.setdefault(a, []).append(b)
    seen = set()
    todo = [target]
    while todo:
        n = todo.pop()
        if n == start:
            return True
        if n not in seen:
            seen.add(n)
            todo.extend(edges.get(n, []))
    return False


def handle(db, d, t=None):
    actor = t["worker"] if t is not None else "owner"
    run = t["run"] if t is not None else None
    action = d["op"]
    if action == "ack":
        from .operations import save

        require(
            t is not None and type(d["post"]) is int, "Worker acknowledgment required."
        )
        q = db.execute(
            "SELECT q.* FROM posts p JOIN questions q ON q.id=p.question WHERE p.id=?",
            (d["post"],),
        ).fetchone()
        require(q and visible(db, q, t), "Unavailable message.")
        save(db, "post_seen_" + str(d["post"]) + "_" + actor, True)
        return d["post"]
    if action == "whiteboard":
        return [
            dict(r)
            for r in db.execute(
                """SELECT id,version,category,body,author FROM board b WHERE state='confirmed'
             AND version=(SELECT max(version) FROM board WHERE id=b.id) AND id>? ORDER BY id LIMIT 10""",
                (d.get("after", 0),),
            )
        ]
    if action == "thread":
        return read(db, d, t)
    if action == "board":
        if t is not None:
            checkpoint = d.get("checkpoint")
            if checkpoint:
                require(
                    checkpoint == {"task": t["id"], "sha": t["checkpoint"]}
                    and t["checkpoint"],
                    "Unauthorized checkpoint.",
                )
            src = db.execute(
                "SELECT q.* FROM posts p JOIN questions q ON p.question=q.id WHERE p.id=?",
                (d.get("source"),),
            ).fetchone()
            require(
                (checkpoint and d.get("source") is None) or src and visible(db, src, t),
                "Unauthorized source.",
            )
        return knowledge.board(db, d, actor)
    require(
        action in ("ask", "reply", "resolve", "reopen", "cancel", "escalate"),
        "Unknown thread action.",
    )
    key = d.get("request", secrets.token_hex(16))
    require(
        isinstance(key, str) and 0 < len(key) <= 80 and key.isprintable(),
        "Invalid request key.",
    )
    digest = hashlib.sha256(json.dumps([run, d], sort_keys=True).encode()).hexdigest()
    prior = db.execute(
        "SELECT question,digest FROM posts WHERE actor=? AND request=?", (actor, key)
    ).fetchone()
    if prior:
        require(digest == prior["digest"], "Request ID already used.")
        return prior["question"]
    body = knowledge.content(d)
    if action == "ask":
        task = workflow.current(db, d["task"], *scheduler.READY, *scheduler.BUSY)
        require(t is None or t["id"] == task["id"], "Wrong task.")
        recipient = d["recipient"]
        require(recipient in profiles.SLOTS and recipient != actor, "Invalid helper.")
        related = d.get("related")
        blocking = d.get("blocking", False)
        require(type(blocking) is bool, "Invalid blocking flag.")
        if related is not None:
            require(type(related) is int and related > 0, "Invalid related task.")
        elif blocking and recipient != "M01":
            # Include implicit worker waits in cycle detection. A Relay recipient
            # without a turn remains addressable for future delivery.
            candidates = [
                r["id"]
                for r in db.execute(
                    """SELECT p.id FROM plans p LEFT JOIN assignments a ON p.id=a.task
                WHERE coalesce(a.slot,p.worker)=? AND p.state IN ('approved','paused','changes','running','offered','launching','reporting')""",
                    (recipient,),
                )
            ]
            require(len(candidates) <= 1, "Choose the helper's related task.")
            related = next(iter(candidates), None)
        if related:
            other = workflow.current(db, related, *scheduler.READY, *scheduler.BUSY)
            bound = profiles.bound(db, related)
            require(
                (bound["slot"] if bound else other["worker"]) == recipient,
                "Helper does not own that task.",
            )
            require(
                not blocking or not cycle(db, task["id"], related),
                "Circular wait. Escalate to M01.",
            )
        identity = profiles.snapshot(db, recipient)["identity"]
        n = db.execute(
            """INSERT INTO questions(task,related,sender,recipient,binding,blocking,state)
          VALUES(?,?,?,?,?,?,'waiting')""",
            (task["id"], related, actor, recipient, identity, blocking),
        ).lastrowid
    else:
        n = d["id"]
        q = db.execute("SELECT * FROM questions WHERE id=?", (n,)).fetchone()
        require(
            q
            and visible(db, q, t)
            and q["version"] == d["version"]
            and q["state"] in OPEN,
            "Unavailable or stale question.",
        )
        require(
            t is None
            or (
                actor == q["recipient"]
                if action == "reply"
                else actor == q["sender"] and t["id"] == q["task"]
            ),
            "Unauthorized response.",
        )
        if action in ("resolve", "reopen"):
            require(q["state"] == "answered", "Awaiting reply.")
        state = {
            "reply": "answered",
            "resolve": "resolved",
            "reopen": "waiting",
            "cancel": "cancelled",
            "escalate": "escalated",
        }[action]
        db.execute(
            "UPDATE questions SET state=?,version=version+1 WHERE id=?", (state, n)
        )
    post = db.execute(
        "INSERT INTO posts(question,actor,run,request,digest,action,body) VALUES(?,?,?,?,?,?,?)",
        (n, actor, run, key, digest, action, body),
    ).lastrowid
    if action == "reply":
        db.execute("UPDATE questions SET answer=? WHERE id=?", (post, n))
    if action == "escalate":
        chat = db.execute(
            "INSERT INTO conversations(title) VALUES(?)", (f"Scope request #{n}",)
        ).lastrowid
        db.execute(
            "INSERT INTO messages(chat,role,body,metadata) VALUES(?, 'Hub',?,'{}')",
            (chat, f"Untrusted scope request #{n}. Owner review required.\n" + body),
        )
    event(db, "assistance." + action, number=n, post=post)
    return n
