"""Owner proposals have no scheduler identity until approval."""

import hashlib
import json
from types import SimpleNamespace

from . import (
    attachments,
    context,
    git,
    knowledge,
    policy,
    profiles,
    providers,
    relay,
    scheduler,
    specialists,
    workflow,
)
from . import operations as ops
from .store import config, event, latest, require, tasks, write


def encode(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), allow_nan=False)


def get(db, n):
    r = db.execute("SELECT * FROM proposals WHERE id=?", (n,)).fetchone()
    require(r, "Unknown plan.")
    return dict(r, body=json.loads(r["body"]), snapshot=json.loads(r["snapshot"]))


def validate(db, body):
    require(
        set(body) == {"objective", "tasks", "risks", "rollback"}
        and len(encode(body)) < 60000
        and all(
            isinstance(body[k], str) and body[k].strip()
            for k in ("objective", "risks", "rollback")
        ),
        "Include objective, tasks, risks and rollback.",
    )
    items = body["tasks"]
    require(
        isinstance(items, list)
        and (len(items) == 1 or config(db)["mode"] == "parallel"),
        "Use one task in Relay Mode.",
    )
    manifest = scheduler.parse(
        [
            {
                k: v
                for k, v in item.items()
                if k not in ("worker", "files", "required", "preferred", "memory")
            }
            for item in items
        ]
    )
    for m, item in zip(manifest, items):
        item.update(m)
        slot = item["worker"]
        p = profiles.profile(db, slot)
        require(slot != "M01" and p["enabled"], "Select an enabled worker.")
        if slot == "R01":
            reserve = profiles.member(db, slot)
            require(
                p["provider"] == "ssh"
                and reserve
                and reserve["joined"]
                and reserve["enabled"],
                "Pair and activate R01 before assigning the reserve.",
            )
        profiles.validate(db, slot, p)
        capabilities = (specialists.get(db, slot) or {}).get("capabilities", [])
        require(
            set(specialists.tags(item.get("required", []))) <= set(capabilities),
            "Worker lacks required capabilities.",
        )
        specialists.tags(item.get("preferred", []))
        knowledge.selected(db, item)
        keys = item.setdefault("files", [])
        require(
            isinstance(keys, list) and len(keys) <= 6 and len(set(keys)) == len(keys),
            "Select up to six files.",
        )
        for key in keys:
            info = attachments.info(db, key)
            require(
                info["digest"] and info["offset"] == info["size"], "Upload unavailable."
            )


def manager_settings(db, chat):
    return db.execute(
        "SELECT profile FROM conversations WHERE id=?", (chat,)
    ).fetchone()[0]


def snapshot(db, body, base, chat):
    cfg = config(db)
    last = latest(db)
    return {
        "project": cfg["remote"],
        "base": base,
        "target": cfg["target"],
        "mode": cfg["mode"],
        "slots": cfg["slots"],
        "previous": last["id"] if last else 0,
        "manager": profiles.snapshot(db, "M01"),
        "conversation": manager_settings(db, chat),
        "workers": {
            t["worker"]: profiles.snapshot(db, t["worker"]) for t in body["tasks"]
        },
        "files": {
            k: attachments.info(db, k) for t in body["tasks"] for k in t["files"]
        },
        "budgets": [
            dict(r) for r in db.execute("SELECT * FROM budgets ORDER BY scope")
        ],
    }


def revision_marker(db, chat):
    row = db.execute(
        "SELECT id,state FROM proposals WHERE chat=? ORDER BY id DESC LIMIT 1", (chat,)
    ).fetchone()
    return tuple(row) if row else (None, None)


def propose(db, chat, body, parent=None, *, expected=None):
    cfg = config(db)
    base = git.head(cfg, cfg["target"])
    with write(db, lease=cfg["lease"]):
        return save_proposal(db, chat, body, base, parent, expected)


def save_proposal(db, chat, body, base, parent=None, expected=None):
    """Insert a draft inside the existing authorized write transaction."""
    require(db.in_transaction, "Draft requires a writer.")
    require(
        db.execute(
            "SELECT 1 FROM conversations WHERE id=? AND NOT archived", (chat,)
        ).fetchone(),
        "Select an active conversation.",
    )
    if expected is not None:
        require(
            expected == revision_marker(db, chat),
            "The conversation has a newer decision. Review it before replanning.",
        )
    validate(db, body)
    if parent:
        old = get(db, parent)
        require(old["chat"] == chat and old["state"] != "approved", "Invalid parent.")
    db.execute(
        "UPDATE proposals SET state='superseded' WHERE chat=? AND state='pending'",
        (chat,),
    )
    snap = snapshot(db, body, base, chat)
    digest = hashlib.sha256(encode([body, snap]).encode()).hexdigest()
    n = db.execute(
        "INSERT INTO proposals(chat,parent,body,snapshot,digest,state) VALUES(?,?,?,?,?,'pending')",
        (chat, parent, encode(body), encode(snap), digest),
    ).lastrowid
    advice = {i["name"]: specialists.recommend(db, i) for i in body["tasks"]}
    db.execute("INSERT INTO advice VALUES(?,?)", (n, encode(advice)))
    event(db, "proposal.created", number=n, digest=digest)
    return n


def reject(db, n, reason, revise):
    with write(db):
        r = get(db, n)
        require(
            r["state"] == "pending" and reason.strip(),
            "Provide feedback on a pending plan.",
        )
        db.execute(
            "UPDATE proposals SET state=? WHERE id=?",
            ("changes" if revise else "rejected", n),
        )
        db.execute(
            "INSERT INTO messages(chat,role,body,metadata) VALUES(?,'You',?,'{}')",
            (r["chat"], "Feedback on plan #" + str(n) + "\n" + reason),
        )
        event(db, "proposal.changes" if revise else "proposal.rejected", number=n)


def review(db, n, digest, base):
    r = get(db, n)
    require(r["state"] == "pending" and r["digest"] == digest, "Stale approval.")
    body = r["body"]
    require(
        hashlib.sha256(encode([body, r["snapshot"]]).encode()).hexdigest() == digest,
        "Invalid plan integrity.",
    )
    validate(db, body)
    require(
        snapshot(db, body, base, r["chat"]) == r["snapshot"],
        "Project, files or profiles changed. Save a new revision.",
    )
    require(
        all(t["state"] in scheduler.FINISHED for t in tasks(db)),
        "Finish or close existing work.",
    )
    require(not context.held(db), "Context refresh pending.")
    ops.check_stop(db, "M01")
    for i, t in enumerate(body["tasks"]):
        ops.check_stop(db, t["worker"])
        ops.development(db, t["worker"], r["snapshot"]["previous"] + 1 + i)
    return r


def approve(db, n, digest, *, authorized=None):
    cfg = config(db)
    r = get(db, n)
    with write(db, lease=cfg["lease"]):
        review(db, n, digest, r["snapshot"]["base"])
    for key in r["snapshot"]["files"]:
        attachments.excerpts(db, [key])
    base = git.head(cfg, cfg["target"])
    with write(db, lease=cfg["lease"]):
        if authorized:
            authorized()
        r = review(db, n, digest, base)
        body = r["body"]
        revision = r["snapshot"]["previous"] + 1
        draft = (
            body["objective"]
            + "\nRisks · "
            + body["risks"]
            + "\nRollback · "
            + body["rollback"]
        )
        db.execute(
            "INSERT INTO revisions VALUES(?,?,?,?,'approved',?)",
            (revision, body["objective"], base, cfg["mode"], draft),
        )
        ids = {item["name"]: revision + i for i, item in enumerate(body["tasks"])}
        for item in body["tasks"]:
            task = ids[item["name"]]
            slot = item["worker"]
            db.execute(
                """INSERT INTO plans(id,revision,name,goal,draft,author,base,target_sha,state,priority,paths,deps,acceptance,branch,required_checks)
                VALUES(?,?,?,?,'','Owner workspace',?,?,'approved',?,?,?,?,?,?)""",
                (
                    task,
                    revision,
                    item["name"],
                    item["goal"],
                    base,
                    base,
                    item["priority"],
                    encode(item["paths"]),
                    encode([ids[x] for x in item["depends"]]),
                    item["acceptance"],
                    f"orvyn/t{task}-" + providers.run_id()[-6:],
                    encode(item.get("checks", [])),
                ),
            )
            db.execute(
                "INSERT INTO assignments VALUES(?,?,?,?,?)",
                (
                    task,
                    n,
                    slot,
                    encode(r["snapshot"]["workers"][slot]),
                    encode(item["files"]),
                ),
            )
            event(
                db,
                "plan.approved",
                task_id=task,
                revision=revision,
                worker=slot,
                digest=digest,
            )
        db.execute(
            "UPDATE proposals SET state='approved',revision=? WHERE id=?", (revision, n)
        )
        return revision


def launch(db, task):
    row = profiles.bound(db, task)
    require(row, "No approved assignment.")
    p = json.loads(row["profile"])
    kind = p["provider"]
    require(not policy.local(config(db)) or kind == "ollama", "Offline project.")
    chosen = profiles.effective(db, p)
    if not chosen:
        with write(db):
            event(db, "model.unavailable", task_id=task, worker=row["slot"])
        require(False, "No eligible approved model. Refresh models or replan.")
    args = SimpleNamespace(
        command="assign",
        worker=row["slot"],
        task=task,
        model=chosen,
        codex=kind == "codex",
        managed=kind == "managed",
        cloud=None,
        ollama=kind == "ollama",
    )
    if kind == "ssh":
        args.slot = args.worker
        relay.offer(db, args)
    else:
        workflow.start(db, args)
    return workflow.current(db, task)["state"]
