"""Hub-side membership and restricted, transactional Relay operations."""

import json
import re
import shlex
import subprocess
import sys
import time
import uuid
from pathlib import Path

from . import accounts, git, workflow
from . import operations as ops
from .store import Problem, config, event, hold_recovery, home, require, tasks, write


def field(msg, name, limit=256):
    value = msg.get(name)
    require(
        isinstance(value, str)
        and value.strip()
        and len(value) <= limit
        and all(c.isprintable() or (limit > 256 and c in "\n\t") for c in value),
        f"Invalid {name}.",
    )
    return value


def invite(db, slot, keyfile, workspace):
    key = Path(keyfile).read_text().strip()
    require(
        re.fullmatch(r"ssh-ed25519 [a-zA-Z0-9+/=]+( [^\r\n]*)?", key),
        "Supply one OpenSSH Ed25519 public key.",
    )
    public = " ".join(key.split()[:2])
    result = subprocess.run(
        ["ssh-keygen", "-lf", "-"],
        input=public + "\n",
        text=True,
        capture_output=True,
        check=False,
    )
    require(result.returncode == 0, "Invalid public key.")
    fingerprint = result.stdout.split()[1]
    binding = uuid.uuid4().hex
    role = "reserve" if slot == "R01" else "worker"
    # sshd runs this exact command, never a command chosen by the caller.
    cmd = shlex.join(
        [sys.executable, "-I", "-m", "orvyn.gateway", str(home()), binding]
    )
    require(
        cmd.isprintable() and '"' not in cmd and "\\" not in cmd,
        "Unsupported install path.",
    )
    with write(db):
        require(
            not db.execute(
                "SELECT 1 FROM devices WHERE fingerprint=?", (fingerprint,)
            ).fetchone(),
            "Use a dedicated key.",
        )
        require(
            not db.execute(
                "SELECT 1 FROM members WHERE slot=? OR fingerprint=?",
                (slot, fingerprint),
            ).fetchone(),
            "Slot or key already registered. Revoke the previous pairing first.",
        )
        db.execute(
            "INSERT INTO members(slot,binding,fingerprint,workspace,role,expires) VALUES(?,?,?,?,?,?)",
            (slot, binding, fingerprint, workspace, role, int(time.time()) + 600),
        )
        event(db, "invited", worker=slot, fingerprint=fingerprint)
    return f'restrict,command="{cmd}" {public} orvyn-{slot}'


def member(db, slot):
    row = db.execute("SELECT * FROM members WHERE slot=?", (slot,)).fetchone()
    require(row, "Account not registered.")
    return row


def cancel(db, task):
    t = workflow.current(db, task, "offered")
    offer = db.execute(
        "SELECT * FROM offers WHERE plan=? AND state='pending'", (t["id"],)
    ).fetchone()
    require(offer, "No pending offer.")
    db.execute("UPDATE offers SET state='cancelled' WHERE ticket=?", (offer["ticket"],))
    workflow.change(
        db,
        t,
        "offer.cancelled",
        state=offer["previous"],
        details={"ticket": offer["ticket"]},
    )


def manage(db, args):
    action = args.action
    if action == "list":
        return accounts.describe(accounts.roster(db))
    if action == "local":
        return accounts.manager(db, args.workspace)
    if action == "pair":
        return invite(db, args.slot, args.key, args.workspace)
    with write(db, recover=action == "revoke"):
        m = member(db, args.slot)
        pending = db.execute(
            "SELECT plan FROM offers WHERE binding=? AND state='pending'",
            (m["binding"],),
        ).fetchone()
        active = any(
            t["worker"] == args.slot
            and t["state"] in ("running", "launching", "reporting")
            for t in tasks(db)
        )
        if action == "revoke":
            if pending:
                cancel(db, pending["plan"])
            if active:
                hold_recovery(db)
            db.execute(
                "UPDATE schedules SET enabled=0 WHERE worker=? AND via='ssh'",
                (args.slot,),
            )
            ops.save(db, "file_" + args.slot, None)
            ops.save(db, "scope_" + args.slot, None)
            db.execute(
                "UPDATE permissions SET task=NULL,level='read-only',expires=NULL,priority=NULL WHERE worker=?",
                (args.slot,),
            )
            db.execute("DELETE FROM members WHERE slot=?", (args.slot,))
            event(db, "revoked", worker=args.slot)
            return "Hub access revoked. Remove the old authorized_keys entry. Confirm any active task stopped before recovery."
        require(m["role"] == "reserve" and m["joined"], "Pair the reserve first.")
        enabled = action == "activate"
        require(not active, "Stop and pause R01 first.")
        if not enabled and pending:
            cancel(db, pending["plan"])
        db.execute("UPDATE members SET enabled=? WHERE slot='R01'", (enabled,))
        event(db, "reserve." + action, reason=args.reason)
        return "Reserve activated for one claim." if enabled else "Reserve on standby."


def offer(db, args):
    with write(db):
        if args.command == "cancel":
            cancel(db, args.task)
            return "Offer cancelled."
        cfg = config(db)
        t = workflow.choose(db, args, args.slot, remote=True)
        recipient = member(db, args.slot)
    start = workflow.verify_start(cfg, t)
    with workflow.commit(db, cfg, t):
        require(
            workflow.choose(db, args, args.slot, remote=True)["id"] == t["id"],
            "Queue changed.",
        )
        m = member(db, args.slot)
        require(m["binding"] == recipient["binding"], "Recipient changed.")
        require(
            m["joined"] and m["enabled"] and m["role"] in ("worker", "reserve"),
            "Recipient unavailable or not authorized.",
        )
        if args.command == "handoff":
            require(
                t["state"] == "paused" and t["checkpoint"] and t["worker"] != args.slot,
                "Handoff requires a stopped, paused task with a verified checkpoint and a different worker.",
            )
        else:
            require(
                not t["worker"] or t["worker"] == args.slot,
                "Use handoff to change workers after a verified pause.",
            )
        ticket = uuid.uuid4().hex
        branch = f"orvyn/t{t['id']}-a{t['attempt'] + 1}-{ticket[:8]}"
        model = field(vars(args), "model")
        db.execute(
            """INSERT INTO offers(ticket,plan,binding,worker,model,start_sha,branch,state,previous)
                      VALUES(?,?,?,?,?,?,?,'pending',?)""",
            (
                ticket,
                t["id"],
                m["binding"],
                m["slot"],
                model,
                start,
                branch,
                t["state"],
            ),
        )
        workflow.change(
            db,
            t,
            args.command + ".approved",
            state="offered",
            details={
                "ticket": ticket,
                "recipient": args.slot,
                "previous": t["worker"],
                "start": start,
                "branch": branch,
                "model": model,
            },
        )
    return (
        f"Offered T{t['id']} to {args.slot} at {start}. Recipient must claim {ticket}."
    )


def handoff_context(db, t, references):
    check = db.execute(
        "SELECT passed,source,command FROM checks WHERE plan=? AND sha=? ORDER BY id DESC LIMIT 1",
        (t["id"], t["checkpoint"]),
    ).fetchone()
    note = db.execute("SELECT note FROM offers WHERE run=?", (t["run"],)).fetchone()
    return {
        "goal": t["goal"],
        "name": t["name"],
        "paths": json.loads(t["paths"]),
        "acceptance": t["acceptance"],
        "revision": t["revision"],
        "target_sha": t["target_sha"],
        "plan": workflow.plan_text(db, t) + "\n" + references,
        "base": t["base"],
        "checkpoint": t["checkpoint"],
        "previous_branch": t["branch"],
        "next": t["next_step"] or "Implement the approved plan and test it.",
        "summary": note["note"] if note else None,
        "review": t["review"],
        "last_check": {"passed": bool(check["passed"]), "source": check["source"]}
        if check
        else None,
    }


def shared_attempt(db, t, m, run):
    offer = db.execute(
        "SELECT * FROM offers WHERE run=? AND binding=?", (run, m["binding"])
    ).fetchone()
    require(
        offer
        and t
        and t["run"] == run
        and t["state"] in ("running", "reporting")
        and t["worker"] == m["slot"],
        "Stale or unauthorized attempt.",
    )
    return offer


def claim(db, t, m, msg):
    from .knowledge import task_context
    from .threads import blocked

    require(not blocked(db, t["id"]), "Task waiting for assistance.")
    task_context(db, t["id"])
    slot = m["slot"]
    require(m["enabled"], "Reserve is on standby.")
    row = db.execute(
        "SELECT * FROM offers WHERE binding=? AND ticket=? AND state='pending'",
        (m["binding"], field(msg, "ticket")),
    ).fetchone()
    require(
        row and t and row["plan"] == t["id"] and t["state"] == "offered",
        "Stale or unauthorized claim.",
    )
    ops.gate(db, slot, t["id"], reserved=True)
    if row["context"]:
        require(
            json.loads(row["context"])["expires"] > time.time(), "Offer window expired."
        )
    require(not t["stale"] and not t["decision"], "Task blocked.")
    from .profiles import guard

    guard(db, t, slot, "ssh", row["model"])
    context = handoff_context(db, t, msg["_references"])
    run = "relay-" + uuid.uuid4().hex
    db.execute(
        "UPDATE offers SET state='claimed',run=?,context=? WHERE ticket=?",
        (run, json.dumps(context), row["ticket"]),
    )
    if slot == "R01":
        db.execute("UPDATE members SET enabled=0 WHERE slot='R01'")
    # Keep the last verified branch until the worker publishes the first
    # checkpoint on the new attempt branch. This allows a no-progress pause.
    workflow.change(
        db,
        t,
        "assigned",
        state="running",
        worker=slot,
        model=row["model"],
        run=run,
        attempt=t["attempt"] + 1,
        source="ssh",
        candidate=None,
        ci=None,
        build=None,
        pane=None,
        result=None,
        approval=None,
        details={
            "worker": slot,
            "run": run,
            "attempt": t["attempt"] + 1,
            "ticket": row["ticket"],
            "branch": row["branch"],
            "base": row["start_sha"],
            "model": row["model"],
        },
    )
    return active_brief(db, workflow.current(db, t["id"]), m)


def active_brief(db, t, m):
    row = shared_attempt(db, t, m, t["run"])
    from .profiles import bound

    assignment = bound(db, t["id"])
    requested = {}
    if assignment:
        p = json.loads(assignment["profile"])
        requested = {
            "requested": {
                "model": p["model"],
                "effort": p["effort"],
                "speed": p["speed"],
                "verified": False,
            }
        }
    return {
        **requested,
        "task": t["id"],
        "state": t["state"],
        "worker": m["slot"],
        "attempt": t["attempt"],
        "run": row["run"],
        "model": row["model"],
        "branch": row["branch"],
        "start": row["start_sha"],
        "checkpoint": t["checkpoint"],
        "next": t["next_step"],
        "cloud": row["cloud"],
        "handoff": json.loads(row["context"]),
        "specialist": json.loads(assignment["profile"]).get("specialist")
        if assignment
        else None,
        "recovery_hold": bool(config(db)["recovery"]),
        "pause_requested": db.execute(
            "SELECT pause FROM controls WHERE run=?", (t["run"],)
        ).fetchone()[0],
    }


def worker_action(db, m, msg, action, t):
    if action == "inbox":
        t = next(
            (
                x
                for x in tasks(db)
                if x["state"] in ("running", "reporting")
                and x["worker"] == m["slot"]
                and x["source"] == "ssh"
            ),
            None,
        )
        if t:
            return active_brief(db, t, m)
        if config(db)["recovery"]:
            return {"status": "Recovery hold"}
        row = db.execute(
            "SELECT plan,ticket,start_sha,model FROM offers WHERE binding=? AND state='pending'",
            (m["binding"],),
        ).fetchone()
        return dict(row) if row else {"status": "No pending assignments"}
    if action == "claim":
        return claim(db, t, m, msg)
    run = field(msg, "run")
    row = shared_attempt(db, t, m, run)
    if action == "attach":
        require(
            not db.execute("SELECT 1 FROM jobs WHERE run=?", (run,)).fetchone(),
            "Reconcile the automated launch first.",
        )
        cloud = field(msg, "cloud")
        require(
            not row["cloud"]
            and not db.execute(
                "SELECT 1 FROM offers WHERE cloud=?", (cloud,)
            ).fetchone(),
            "Cloud reference already recorded.",
        )
        workflow.unique_cloud(db, cloud)
        db.execute("UPDATE attempts SET cloud=? WHERE run=?", (cloud, run))
        db.execute("UPDATE offers SET cloud=? WHERE run=?", (cloud, run))
        event(
            db,
            "cloud.reported",
            task_id=t["id"],
            worker=m["slot"],
            run=run,
            cloud=cloud,
        )
        return {"cloud": cloud}
    if action == "checkpoint":
        sha = field(msg, "sha")
        next_step = field(msg, "next_step", 4096)
        note = field(msg, "summary", 8192)
        db.execute("UPDATE offers SET note=? WHERE run=?", (note, run))
        workflow.change(
            db,
            t,
            "checkpoint",
            checkpoint=sha,
            candidate=None,
            ci=None,
            build=None,
            branch=row["branch"],
            next_step=next_step,
            result=None,
            review=None,
            verdict=None,
            approval=None,
            details={
                "worker": m["slot"],
                "run": run,
                "sha": sha,
                "next_step": next_step,
                "summary": note,
                "changed_paths": msg["_paths"],
            },
        )
        pause = db.execute("SELECT pause FROM controls WHERE run=?", (run,)).fetchone()[
            0
        ]
        return {"verified": sha, "pause_requested": pause}
    require(
        action in ("pause", "result") and msg.get("stopped") is True,
        "Confirm the run has stopped.",
    )
    details = {"worker": m["slot"], "run": run, "sha": t["checkpoint"]}
    if action == "result":
        require(
            t["checkpoint"]
            and t["branch"] == row["branch"]
            and t["checkpoint"] == field(msg, "sha"),
            "Result must match this attempt's verified checkpoint.",
        )
        details["evidence"] = field(msg, "evidence", 65536)
    else:
        details["reason"] = field(msg, "reason")
    if config(db)["recovery"]:
        require(action == "result", "Recovery hold.")
        workflow.change(
            db, t, "worker.returned", state="reporting", uncertain=1, details=details
        )
        return {"state": "reporting", "owner_review_required": True}
    workflow.change(db, t, "worker." + action, state="paused", details=details)
    return {
        "state": "paused",
        "checkpoint": t["checkpoint"],
        "owner_review_required": True,
    }


def dispatch(db, binding, msg):
    from .access import actor

    m = db.execute("SELECT slot FROM members WHERE binding=?", (binding,)).fetchone()
    token = actor.set(m[0] if m else "unknown")
    try:
        return _dispatch(db, binding, msg)
    finally:
        actor.reset(token)


def _dispatch(db, binding, msg):
    """Never accept a slot, path, shell command or owner action from the wire."""
    require(isinstance(msg, dict), "Expected an object.")
    action = field(msg, "action")
    if action.startswith("provider-"):
        from .automation import request

        return request(db, binding, msg)
    if action == "inspect":
        from .access import inspect

        return inspect(db, binding)
    collect = action in ("checkpoint", "result")
    with write(db, recover=collect or action == "inbox"):
        m = db.execute("SELECT * FROM members WHERE binding=?", (binding,)).fetchone()
        require(m and m["role"] in ("worker", "reserve"), "Unknown or revoked device.")
        now = int(time.time())
        if action == "pair":
            require(
                not m["joined"] and now < m["expires"],
                "Invitation expired or already used.",
            )
            require(field(msg, "workspace") == m["workspace"], "Workspace mismatch.")
            db.execute(
                "UPDATE members SET joined=?,enabled=?,last_seen=? WHERE binding=?",
                (now, m["role"] == "worker", now, binding),
            )
            event(db, "paired", worker=m["slot"])
            return {"paired": m["slot"]}
        require(m["joined"], "Pair this device first.")
        if action in ("claim", "poll", "reading"):
            require(field(msg, "workspace") == m["workspace"], "Workspace mismatch.")
        if action == "poll":
            if not m["last_seen"] or now - m["last_seen"] >= 10:
                db.execute(
                    "UPDATE members SET last_seen=? WHERE binding=?", (now, binding)
                )
            return {
                "request": m["request"]
                if m["request"] and m["deadline"] > time.time()
                else None
            }
        if action == "reading":
            request = field(msg, "request")
            if request != m["request"] or time.time() >= m["deadline"]:
                return {"received": False}
            rows = msg.get("windows")
            accounts.save_reading(
                db, m["slot"], request, rows, "Unavailable or workspace mismatch"
            )
            return {"received": True}
        if action == "elevated":
            from .access import elevated

            return elevated(db, m)
        require(
            action
            in (
                "collaborate",
                "inbox",
                "claim",
                "checkpoint",
                "attach",
                "pause",
                "result",
            ),
            "Unsupported worker action.",
        )
        if action == "inbox":
            return worker_action(db, m, msg, action, None)
        cfg = config(db)
        if action == "claim":
            offer = db.execute(
                "SELECT * FROM offers WHERE ticket=? AND binding=? AND state='pending'",
                (field(msg, "ticket"), binding),
            ).fetchone()
            require(offer and m["enabled"], "Stale or unauthorized claim.")
            t = workflow.current(db, offer["plan"], "offered")
        else:
            run = field(msg, "run")
            t = next(
                (
                    r
                    for r in tasks(db)
                    if r["run"] == run and r["state"] in ("running", "reporting")
                ),
                None,
            )
            if not t and action == "result":
                prior = db.execute(
                    "SELECT plan FROM offers WHERE binding=? AND run=?", (binding, run)
                ).fetchone()
                require(prior, "Stale or unauthorized attempt.")
                db.execute(
                    """INSERT OR IGNORE INTO late_reports(run,plan,slot,sha,evidence)
                           VALUES(?,?,?,?,?)""",
                    (
                        run,
                        prior["plan"],
                        m["slot"],
                        field(msg, "sha"),
                        field(msg, "evidence", 65536),
                    ),
                )
            else:
                offer = shared_attempt(db, t, m, run)
                if cfg["recovery"]:
                    require(
                        not workflow.returned(db, run),
                        "Recovery hold. Reconcile the run first.",
                    )
                if action == "collaborate":
                    from .channel import worker

                    require(m["enabled"] or m["role"] == "reserve", "Inactive member.")
                    return worker(db, t, msg["data"])
                if action in ("pause", "attach"):
                    return worker_action(db, m, msg, action, t)
    if not t:
        raise Problem("Stale result quarantined. No active work changed.")
    # Verify Git without holding SQLite's writer. A ticket, binding or attempt
    # may have been superseded, so authorize again before recording the result.
    if action == "claim":
        require(
            workflow.verify_start(cfg, t) == offer["start_sha"], "Checkpoint changed."
        )
        msg["_references"] = workflow.shared_files(db, t)
    elif action == "checkpoint":
        sha = git.checkpoint(cfg, t, offer["branch"], field(msg, "sha"))
        msg["_paths"] = git.audit_paths(db, cfg, t, sha)
    else:
        require(
            t["checkpoint"] and git.verify(cfg, t) == field(msg, "sha"), "Stale result."
        )
    with workflow.commit(db, cfg, t, recover=collect and cfg["recovery"]):
        active = member(db, m["slot"])
        require(active["binding"] == binding and active["joined"], "Revoked device.")
        return worker_action(db, active, msg, action, t)
