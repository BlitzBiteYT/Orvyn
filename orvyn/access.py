"""OS owner unlock and dedicated, expiring OpenSSH forced commands."""

import getpass
import hashlib
import hmac
import json
import os
import re
import secrets
import shlex
import subprocess
import sys
import time
from contextvars import ContextVar

from .operations import permission, save, setting
from .store import Problem, event, home, require, write

actor = ContextVar("actor", default="owner")
device = ContextVar("device", default=None)


def validate_device(db):
    if device.get() is not None:
        row = db.execute(
            "SELECT name FROM devices WHERE binding=? AND expires>?",
            (device.get(), time.time()),
        ).fetchone()
        require(row, "Unknown, expired or revoked mobile device.")
        actor.set("mobile/" + row[0])


def local(db, a):
    if a.command == "stop":
        return  # authenticated OS owner can always assert a stop
    policy = setting(db, "unlock")
    session = str(os.getppid())
    if a.command == "lock" and a.action == "unlock":
        require(policy, "No PIN configured.")
        attempt = getpass.getpass("Owner PIN or password: ")
        with write(db, admin=True):
            policy = setting(db, "unlock")
            now = int(time.time())
            require(policy and now >= policy["next"], "Locked. Wait before retrying.")
            digest = hashlib.pbkdf2_hmac(
                "sha256", attempt.encode(), bytes.fromhex(policy["salt"]), 600000
            ).hex()
            ok = hmac.compare_digest(policy["hash"], digest)
            if not ok:
                policy["failures"] += 1
                policy["next"] = now + min(300, 2 ** min(9, policy["failures"]))
            else:
                policy.update(
                    failures=0, next=0, session=session, until=now + policy["ttl"]
                )
            save(db, "unlock", policy)
            event(db, "unlock.success" if ok else "unlock.denied")
        require(ok, "Unlock denied.")
        return "Unlocked for this shell."
    if policy:
        require(
            policy.get("session") == session and policy["until"] > time.time(),
            "Run orvyn lock unlock in this shell.",
        )
    if a.command != "lock":
        return
    if a.action == "set":
        value = getpass.getpass("New PIN or password: ")
        require(
            6 <= len(value) <= 512
            and getpass.getpass("Confirm: ") == value
            and 30 <= a.ttl <= 86400,
            "Use matching 6–512 characters and a 30–86400 second lifetime.",
        )
        salt = secrets.token_bytes(16)
        policy = {
            "salt": salt.hex(),
            "hash": hashlib.pbkdf2_hmac("sha256", value.encode(), salt, 600000).hex(),
            "next": 0,
            "failures": 0,
            "ttl": a.ttl,
        }
    with write(db, admin=True):
        require(policy, "No PIN configured.")
        save(
            db,
            "unlock",
            None if a.action == "remove" else dict(policy, session=None, until=0),
        )
        event(db, "lock." + a.action)
    return "Unlock policy updated."


def manage(db, a):
    if a.action == "list":
        return json.dumps(
            [dict(r) for r in db.execute("SELECT name,expires FROM devices")]
        )
    require(re.fullmatch("[a-zA-Z0-9_-]{1,32}", a.name), "Use a short device alias.")
    if a.action == "revoke":
        with write(db, admin=True):
            require(
                db.execute("DELETE FROM devices WHERE name=?", (a.name,)).rowcount,
                "Unknown device.",
            )
            event(db, "device.revoked", device=a.name)
        return "Revoked. Remove the authorized_keys line."
    key = a.key.read_text().strip()
    require(
        re.fullmatch(
            r"(?:sk-ssh-ed25519@openssh.com|ssh-ed25519) [a-zA-Z0-9+/=]+( [^\r\n]*)?",
            key,
        ),
        "Use one dedicated Ed25519 public key.",
    )
    public = " ".join(key.split()[:2])
    proc = subprocess.run(
        ["ssh-keygen", "-lf", "-"],
        input=public + "\n",
        text=True,
        capture_output=True,
        check=False,
    )
    require(
        not proc.returncode and 60 <= a.ttl <= 2592000,
        "Invalid key or lifetime (60–2592000 seconds).",
    )
    fp = proc.stdout.split()[1]
    binding = secrets.token_hex(32)
    argv = shlex.join(
        [sys.executable, "-I", "-m", "orvyn.gateway", str(home()), binding, "control"]
    )
    require(
        argv.isprintable() and '"' not in argv and "\\" not in argv, "Unsupported path."
    )
    with write(db):
        require(
            not db.execute(
                "SELECT 1 FROM members WHERE fingerprint=?", (fp,)
            ).fetchone(),
            "Use a dedicated key.",
        )
        db.execute(
            "INSERT INTO devices VALUES(?,?,?,?)",
            (a.name, binding, fp, int(time.time()) + a.ttl),
        )
        event(db, "device.paired", device=a.name)
    return f'restrict,command="{argv}" {public} orvyn-control-{a.name}'


def control(db, binding, msg):
    from .cli import dispatch, parser

    token = device.set(binding)
    identity = actor.set("mobile")
    try:
        validate_device(db)
        require(
            isinstance(msg, dict) and msg.get("action") == "control", "Invalid request."
        )
        argv = msg.get("argv")
        require(
            isinstance(argv, list)
            and 1 <= len(argv) <= 24
            and all(type(x) == str and len(x) <= 512 and x.isprintable() for x in argv),
            "Invalid arguments.",
        )
        require(
            argv[0]
            in (
                "status",
                "stop",
                "clear-stop",
                "recover",
                "approve",
                "reject",
                "priority",
                "assign",
                "cancel",
                "brief",
                "schedule",
                "inbox",
            )
            and not any(x in ("-h", "--help") for x in argv),
            "Command unavailable on mobile.",
        )
        try:
            a = parser().parse_args(argv)
        except SystemExit:
            raise Problem("Invalid control command.") from None
        if a.command == "schedule":
            require(
                a.action in ("list", "disable"),
                "Use the local owner CLI to authorize automation.",
            )
        validate_device(db)
        result = dispatch(db, a)
        if a.command in ("recover", "clear-stop"):
            from .context import maybe_advance

            maybe_advance(db)
        return result
    finally:
        if db.in_transaction:
            db.rollback()
        device.reset(token)
        actor.reset(identity)


def grant(db, a):
    from .workflow import current

    share = None
    if a.file:
        from . import git, scheduler
        from .store import config

        require(a.task, "Specify a task for file access.")
        t = current(db, a.task)
        path = scheduler.path(a.file)
        roots = json.loads(t["paths"])
        require(
            not roots or any(scheduler.contains(root, path) for root in roots),
            "Outside task scope.",
        )
        require(
            not re.search(
                r"(^|/)\.|secret|credential|token|password|id_rsa|id_ed25519|[.](pem|key)$",
                path,
                re.IGNORECASE,
            ),
            "Sensitive path.",
        )
        sha = t["checkpoint"] or t["base"]
        repo = config(db)["repo"]
        entry = git.git(repo, "ls-tree", "-l", sha, "--", path).split()
        require(
            len(entry) >= 5
            and entry[0] in ("100644", "100755")
            and entry[1] == "blob"
            and int(entry[3]) <= 65536,
            "Share a regular file up to 64 KiB.",
        )
        share = {"sha": sha, "path": path, "blob": entry[2]}
    with write(db, recover=a.level == "read-only"):
        require(
            not db.execute(
                """SELECT 1 FROM plans WHERE worker=? AND state IN ('running','launching','reporting')
            UNION ALL SELECT 1 FROM offers WHERE worker=? AND state='pending'""",
                (a.worker, a.worker),
            ).fetchone(),
            "Stop or withdraw active work before changing permissions.",
        )
        expiry = None
        if a.task:
            t = current(db, a.task)
            require(t["state"] not in ("draft", "rejected"), "Approved tasks only.")
            require(
                not share or (t["checkpoint"] or t["base"]) == share["sha"],
                "Task changed.",
            )
        save(db, "file_" + a.worker, share)
        if a.level == "elevated":
            require(
                a.task
                and t["state"] == "approved"
                and a.priority is not None
                and abs(a.priority) <= 1000000
                and 1 <= a.ttl <= 3600,
                "Approve one task priority and a lifetime up to one hour.",
            )
            require(
                db.execute(
                    "SELECT 1 FROM members WHERE slot=? AND joined IS NOT NULL AND enabled=1",
                    (a.worker,),
                ).fetchone(),
                "Pair and enable the worker first.",
            )
            expiry = int(time.time()) + a.ttl
        db.execute(
            "INSERT OR REPLACE INTO permissions VALUES(?,?,?,?,?)",
            (a.worker, a.level, a.task, expiry, a.priority),
        )
        event(
            db,
            "permission.changed",
            worker=a.worker,
            task_id=a.task,
            level=a.level,
            expires=expiry,
            priority=a.priority,
        )
    return "Permission saved."


def limited(db, m, msg):
    from .workflow import change, current

    p = permission(db, m["slot"])
    require(p and p["task"] and m["enabled"], "No task grant.")
    t = current(db, p["task"])
    if msg["action"] == "inspect":
        from . import git
        from .store import config

        result = {
            k: t[k]
            for k in (
                "id",
                "goal",
                "paths",
                "acceptance",
                "checkpoint",
                "state",
                "result",
            )
        }
        share = setting(db, "file_" + m["slot"])
        if share:
            result["file"] = dict(
                share,
                text=git.git(
                    config(db)["repo"], "cat-file", "blob", share["blob"], raw=True
                ).decode("utf8"),
            )
        event(db, "permission.inspected", task_id=t["id"], worker=m["slot"])
        return result
    require(
        p["level"] == "elevated"
        and p["expires"] > time.time()
        and t["state"] == "approved",
        "Expired or unsupported grant.",
    )
    change(
        db,
        t,
        "permission.used",
        priority=p["priority"],
        details={"worker": m["slot"], "priority": p["priority"]},
    )
    db.execute(
        "UPDATE permissions SET level='read-only',priority=NULL,expires=NULL WHERE worker=?",
        (m["slot"],),
    )
    return {"updated": t["id"]}
