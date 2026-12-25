"""Owner-only Phase 8 services shared by the workspace and CLI."""

import json
import sys

from . import (
    channel,
    knowledge,
    operations,
    planning,
    profiles,
    resolutions,
    specialists,
    threads,
    workflow,
)
from .store import Problem, config, event, require, unique_fields, write


def overview(db):
    return {
        "blocking": [
            dict(r)
            for r in db.execute("""SELECT id,task,recipient,state,created FROM questions WHERE blocking=1
           AND state IN ('waiting','answered','escalated') ORDER BY id LIMIT 100""")
        ],
        "application_enabled": operations.setting(db, "resolution_application", False),
        "resolutions_disabled": operations.setting(db, "resolution_disabled", False),
        "presets": specialists.PRESETS,
        "specialists": {s: specialists.get(db, s) for s in profiles.SLOTS[1:]},
        "tasks": [
            dict(r)
            for r in db.execute(
                "SELECT id,name,worker,state,checkpoint FROM plans ORDER BY id DESC LIMIT 100"
            )
        ],
        "board": [
            knowledge.entry(db, r)
            for r in db.execute(
                """SELECT b.* FROM board b WHERE version=(SELECT max(version) FROM board WHERE id=b.id) ORDER BY stamp DESC,id DESC LIMIT 100"""
            )
        ],
        "resolutions": [
            dict(r)
            for r in db.execute(
                "SELECT id,task,version,state,digest FROM resolutions ORDER BY id DESC LIMIT 50"
            )
        ],
    }


def service(db, d):
    op = d["op"]
    if op in ("enable-application", "disable-application"):
        with write(db):
            enabled = op == "enable-application"
            operations.save(db, "resolution_application", enabled)
            event(
                db,
                "resolution.application.enabled"
                if enabled
                else "resolution.application.disabled",
            )
        return op
    if op in ("enable-resolutions", "disable-resolutions"):
        with write(db):
            disabled = op == "disable-resolutions"
            operations.save(db, "resolution_disabled", disabled)
            event(db, "resolution.disabled" if disabled else "resolution.enabled")
        return op
    if op == "overview":
        return overview(db)
    if op == "specialist":
        return specialists.save(db, d)
    if op == "preview-context":
        proposal = planning.get(db, d["id"])
        require(
            proposal["state"] == "pending" and proposal["digest"] == d["digest"],
            "Review the current draft.",
        )
        return [
            {
                "task": item["name"],
                "worker": item["worker"],
                "provider": proposal["snapshot"]["workers"][item["worker"]]["provider"],
                "instructions": proposal["snapshot"]["workers"][item["worker"]].get(
                    "specialist"
                ),
                "scope": item["paths"],
                "goal": item["goal"],
                "memory": knowledge.selected(db, item),
            }
            for item in proposal["body"]["tasks"]
        ]
    if op == "recommend":
        proposal = planning.get(db, d["id"])
        return {
            i["name"]: specialists.recommend(db, i) for i in proposal["body"]["tasks"]
        }
    if op == "history":
        return [
            knowledge.entry(db, r)
            for r in db.execute(
                "SELECT * FROM board WHERE id=? ORDER BY version DESC", (d["id"],)
            )
        ]
    if op == "lesson":
        lesson = knowledge.lesson(db, d["id"], knowledge.deleted(db))
        require(lesson["version"] == d["version"], "Memory version changed.")
        return lesson
    if op == "memory":
        return knowledge.search(db, d)
    if op == "remember":
        return knowledge.remember(db, d)
    if op == "forget":
        return knowledge.forget(db, d)
    if op == "revoke-memory":
        knowledge.revoke(db, d)
        return "Task memory access revoked."
    if op == "revoke-inbox":
        with write(db, recover=True):
            t = workflow.current(db, d["task"])
            db.execute("DELETE FROM inbox_keys WHERE run=?", (t["run"],))
            event(db, "inbox.revoked", task_id=t["id"])
        return "Inbox access revoked."
    if op == "issue":
        return channel.issue(db, d["task"])
    if op == "inspect":
        t = workflow.current(db, d["task"])
        return {
            "siblings": resolutions.overlap(db, t),
            "target": resolutions.inspect(config(db), t),
        }
    if op == "overlap":
        return resolutions.overlap(db, workflow.current(db, d["task"]))
    if op == "propose":
        return resolutions.propose(db, d)
    if op == "resolution":
        return resolutions.get(db, d["id"])
    if op in ("review-resolution", "reject-resolution"):
        return resolutions.perform(db, d)
    if op == "thread":
        return threads.read(db, d)
    with write(db):
        return threads.handle(db, d)


def command(db, a):
    data = json.load(sys.stdin, object_pairs_hook=unique_fields) if a.json else {}
    require(isinstance(data, dict), "Expected JSON object.")
    data["op"] = a.action
    if a.task:
        data["task"] = a.task
    if a.number:
        data["id"] = a.number
    if a.action == "apply-resolution":
        r = resolutions.get(db, data["id"])
        phrase = f"apply {r['id']} {r['digest'][:16]}"
        require(
            sys.stdin.isatty() and sys.stdout.isatty(),
            "Confirm in an interactive owner terminal.",
        )
        print(json.dumps(r, indent=2))
        if input("Accept findings and type " + phrase + " > ") != phrase:
            raise Problem("Cancelled.")
        data["digest"] = r["digest"]
        from .access import local

        return resolutions.perform(db, data, authorized=lambda: local(db, a))
    return json.dumps(service(db, data), indent=2)
