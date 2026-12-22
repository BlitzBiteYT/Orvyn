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
from .store import Problem, config, event, home, latest, require, write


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


def cancel(db):
    t = workflow.current(db, "offered")
    offer = db.execute(
        "SELECT * FROM offers WHERE plan=? AND state='pending'", (t["id"],)
    ).fetchone()
    require(offer, "No pending offer.")
    db.execute("UPDATE offers SET state='cancelled' WHERE ticket=?", (offer["ticket"],))
    workflow.change(
        db,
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
        t = latest(db)
        if action == "revoke":
            if db.execute(
                "SELECT 1 FROM offers WHERE binding=? AND state='pending'",
                (m["binding"],),
            ).fetchone():
                cancel(db)
            if t and t["worker"] == args.slot and t["state"] == "running":
                db.execute("UPDATE hub SET recovery=1")
            db.execute("DELETE FROM members WHERE slot=?", (args.slot,))
            event(db, "revoked", worker=args.slot)
            return "Hub access revoked. Remove the old authorized_keys entry. Confirm any active task stopped before recovery."
        require(m["role"] == "reserve" and m["joined"], "Pair the reserve first.")
        enabled = action == "activate"
        if not enabled:
            require(
                not (t and t["worker"] == "R01" and t["state"] == "running"),
                "Stop and pause R01 first.",
            )
            if db.execute(
                "SELECT 1 FROM offers WHERE binding=? AND state='pending'",
                (m["binding"],),
            ).fetchone():
                cancel(db)
        db.execute("UPDATE members SET enabled=? WHERE slot='R01'", (enabled,))
        event(db, "reserve." + action, reason=args.reason)
        return "Reserve activated for one claim." if enabled else "Reserve on standby."


def verify_start(db, t):
    cfg = config(db)
    if t["checkpoint"]:
        return git.verify(cfg, t)
    require(git.head(cfg, cfg["target"]) == t["base"], "Target moved. Replan.")
    return t["base"]


def offer(db, args):
    with write(db):
        if args.command == "cancel":
            require(workflow.current(db, "offered")["id"] == args.task, "Wrong task.")
            cancel(db)
            return "Offer cancelled."
        t = workflow.current(db, "approved", "paused", "changes")
        require(t["id"] == args.task, "Wrong task.")
        m = member(db, args.slot)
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
        start = verify_start(db, t)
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
    return f"Offered T{args.task} to {args.slot} at {start}. Recipient must claim {ticket}."


def handoff_context(db, t):
    check = db.execute(
        "SELECT passed,source,command FROM checks WHERE plan=? AND sha=? ORDER BY id DESC LIMIT 1",
        (t["id"], t["checkpoint"]),
    ).fetchone()
    note = db.execute("SELECT note FROM offers WHERE run=?", (t["run"],)).fetchone()
    return {
        "goal": t["goal"],
        "plan": t["draft"],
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
        and t["state"] == "running"
        and t["worker"] == m["slot"],
        "Stale or unauthorized attempt.",
    )
    return offer


def claim(db, t, m, msg):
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
    require(verify_start(db, t) == row["start_sha"], "Checkpoint changed.")
    context = handoff_context(db, t)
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
        "assigned",
        state="running",
        worker=slot,
        model=row["model"],
        run=run,
        attempt=t["attempt"] + 1,
        source="ssh",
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
    return active_brief(db, latest(db), m)


def active_brief(db, t, m):
    row = shared_attempt(db, t, m, t["run"])
    return {
        "task": t["id"],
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
    }


def worker_action(db, m, msg, action):
    t = latest(db)
    if action == "inbox":
        if t and t["state"] == "running" and t["worker"] == m["slot"]:
            return active_brief(db, t, m)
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
        cloud = field(msg, "cloud")
        require(
            not row["cloud"]
            and not db.execute(
                "SELECT 1 FROM offers WHERE cloud=?", (cloud,)
            ).fetchone(),
            "Cloud reference already recorded.",
        )
        db.execute("UPDATE offers SET cloud=? WHERE run=?", (cloud, run))
        event(db, "cloud.reported", worker=m["slot"], run=run, cloud=cloud)
        return {"cloud": cloud}
    if action == "checkpoint":
        sha = field(msg, "sha")
        next_step = field(msg, "next_step", 4096)
        note = field(msg, "summary", 8192)
        cfg = config(db)
        require(
            git.head(cfg, row["branch"]) == sha,
            "Checkpoint does not match assigned origin branch.",
        )
        git.ancestor(cfg, t["checkpoint"] or t["base"], sha)
        require(
            t["verdict"] != "CHANGES" or sha != t["checkpoint"],
            "A revised commit is required.",
        )
        db.execute("UPDATE offers SET note=? WHERE run=?", (note, run))
        workflow.change(
            db,
            "checkpoint",
            checkpoint=sha,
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
            },
        )
        return {"verified": sha}
    require(
        action in ("pause", "result") and msg.get("stopped") is True,
        "Confirm the run has stopped.",
    )
    details = {"worker": m["slot"], "run": run, "sha": t["checkpoint"]}
    if action == "result":
        require(
            t["checkpoint"]
            and t["branch"] == row["branch"]
            and git.verify(config(db), t) == field(msg, "sha"),
            "Result must match this attempt's verified checkpoint.",
        )
        details["evidence"] = field(msg, "evidence", 65536)
    else:
        details["reason"] = field(msg, "reason")
    workflow.change(db, "worker." + action, state="paused", details=details)
    return {
        "state": "paused",
        "checkpoint": t["checkpoint"],
        "owner_review_required": True,
    }


def dispatch(db, binding, msg):
    """Never accept a slot, path, shell command or owner action from the wire."""
    require(isinstance(msg, dict), "Expected an object.")
    action = field(msg, "action")
    with write(db):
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
        require(
            action in ("inbox", "claim", "checkpoint", "attach", "pause", "result"),
            "Unsupported worker action.",
        )
        if action == "result":
            # Preserve at most one late report per original, authenticated run.
            # It must never become evidence for the current attempt.
            run = field(msg, "run")
            t = latest(db)
            if not t or t["run"] != run or t["state"] != "running":
                prior = db.execute(
                    "SELECT plan FROM offers WHERE binding=? AND run=?", (binding, run)
                ).fetchone()
                if prior:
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
                    raise Problem("Stale or unauthorized attempt.")
            else:
                return worker_action(db, m, msg, action)
        else:
            return worker_action(db, m, msg, action)
    raise Problem("Stale result quarantined. No active work changed.")
