"""Local Codex sign-in, workspace validation and on-demand usage snapshots."""

import json
import os
import select
import subprocess
import time
import uuid
from datetime import datetime, timezone

from . import __version__
from .store import Problem, event, require, write

SLOTS = ("W01", "W02", "W03", "W04", "R01")
BUSINESS = {
    "team",
    "business",
    "self_serve_business_prolite",
    "self_serve_business_usage_based",
}


def login(action):
    cmd = {
        "login": ["login"],
        "device": ["login", "--device-auth"],
        "logout": ["logout"],
    }[action]
    require(
        subprocess.run(["codex", *cmd], check=False).returncode == 0,
        "Codex authentication failed. Check the local CLI and workspace settings.",
    )


class AppServer:
    """Short-lived stdio session. Only return selected fields to the caller."""

    def __init__(self, timeout, cwd=None):
        self.deadline = time.monotonic() + timeout
        self.proc = subprocess.Popen(
            ["codex", "app-server"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            bufsize=0,
            cwd=cwd,
        )
        self.buf = b""

    def send(self, method, params, number=None):
        msg = {"method": method, "params": params}
        if number is not None:
            msg["id"] = number
        self.proc.stdin.write(json.dumps(msg).encode() + b"\n")

    def receive(self, timeout):
        if b"\n" not in self.buf:
            if not select.select([self.proc.stdout], [], [], timeout)[0]:
                return None
            part = os.read(self.proc.stdout.fileno(), 65536)
            require(part and len(self.buf) < 2_000_000, "Invalid Codex response.")
            self.buf += part
            if b"\n" not in self.buf:
                return None
        line, self.buf = self.buf.split(b"\n", 1)
        try:
            msg = json.loads(line)
        except ValueError:
            raise Problem("Invalid Codex message.") from None
        require(isinstance(msg, dict), "Invalid Codex message.")
        if "method" in msg and "id" in msg:
            # This client never authorizes provider-initiated requests (for
            # example, a dynamic tool call or an interactive approval).
            response = {
                "id": msg["id"],
                "error": {"code": -32601, "message": "Unsupported client request"},
            }
            self.proc.stdin.write(json.dumps(response).encode() + b"\n")
            return None
        return msg

    def rpc(self, number, method, params, notify=None):
        self.send(method, params, number)
        while True:
            remaining = self.deadline - time.monotonic()
            require(remaining > 0, "Codex request timed out.")
            msg = self.receive(remaining)
            if msg is None:
                continue
            if (
                type(msg.get("id")) is int
                and msg["id"] == number
                and "method" not in msg
            ):
                require(
                    isinstance(msg.get("result"), dict), f"Codex {method} unavailable."
                )
                return msg["result"]
            if notify and "method" in msg:
                notify(msg)

    def identify(self, workspace):
        self.rpc(
            1, "initialize", {"clientInfo": {"name": "orvyn", "version": __version__}}
        )
        self.send("initialized", {})
        acct = self.rpc(2, "account/read", {"refreshToken": False}).get("account")
        require(
            isinstance(acct, dict) and acct.get("type") == "chatgpt",
            "Sign in with ChatGPT first.",
        )
        selected, plan = acct.get("workspaceName"), acct.get("planType")
        if workspace is not None:
            require(
                workspace.strip()
                and isinstance(plan, str)
                and plan in BUSINESS
                and selected == workspace,
                "Business workspace mismatch or workspace name unavailable.",
            )
        from .metering import hash_text

        identity = acct.get("accountId")
        self.meter_alias = (
            hash_text(json.dumps([identity, selected]))[:16]
            if isinstance(identity, str) and identity
            else "unknown"
        )
        return {"workspace": selected, "plan": plan}

    def close(self):
        self.proc.stdin.close()
        try:
            self.proc.wait(timeout=0.4)
        except subprocess.TimeoutExpired:
            self.proc.kill()
            self.proc.wait()
        self.proc.stdout.close()


def windows(raw):
    """Use the multi-bucket response where present. Drop credentials and unknown metadata."""
    buckets = raw.get("rateLimitsByLimitId") or {"codex": raw.get("rateLimits")}
    result = []
    if isinstance(buckets, dict):
        for key, bucket in list(buckets.items())[:32]:
            if not isinstance(bucket, dict):
                continue
            for label in ("primary", "secondary"):
                win = bucket.get(label)
                if isinstance(win, dict):
                    result.append(
                        {
                            "bucket": key,
                            "window": label,
                            "used": win.get("usedPercent"),
                            "minutes": win.get("windowDurationMins"),
                            "reset": win.get("resetsAt"),
                        }
                    )
    return validate_windows(result)


def validate_windows(rows):
    require(isinstance(rows, list) and 0 < len(rows) <= 64, "No usable rate limits.")
    clean = []
    seen = set()
    for row in rows:
        require(isinstance(row, dict), "Invalid rate limit.")
        key = row.get("bucket")
        label = row.get("window")
        used = row.get("used")
        reset = row.get("reset")
        duration = row.get("minutes")
        require(
            isinstance(key, str)
            and key.isprintable()
            and 0 < len(key) <= 100
            and label in ("primary", "secondary")
            and type(used) is int
            and 0 <= used <= 100
            and (key, label) not in seen
            and (reset is None or (type(reset) is int and 0 <= reset < 253402300799))
            and (duration is None or (type(duration) is int and duration > 0)),
            "Invalid rate limit.",
        )
        seen.add((key, label))
        clean.append(
            {
                "bucket": key,
                "window": label,
                "used": used,
                "minutes": duration,
                "reset": reset,
            }
        )
    return clean


def inspect(workspace=None, usage=False, timeout=8):
    server = AppServer(timeout)
    try:
        result = server.identify(workspace)
        if usage:
            result["windows"] = windows(server.rpc(3, "account/rateLimits/read", {}))
        return result
    except (UnicodeError, ValueError, TypeError):
        raise Problem("Invalid Codex response.") from None
    finally:
        server.close()


def utc(seconds):
    return datetime.fromtimestamp(seconds, timezone.utc).isoformat(timespec="seconds")


def snapshot(member):
    now = int(time.time())
    observed = member["observed"]
    return {
        "slot": member["slot"],
        "workspace": member["workspace"],
        "role": member["role"],
        "enabled": bool(member["enabled"]),
        "paired": bool(member["joined"]),
        "last_seen": member["last_seen"],
        "observed": observed,
        "error": member["error"],
        "stale": bool(member["error"] or not observed or now - observed >= 300),
        "windows": json.loads(member["reading"] or "[]"),
    }


def roster(db):
    return [snapshot(m) for m in db.execute("SELECT * FROM members ORDER BY slot")]


def describe(rows):
    output = []
    for info in rows:
        state = "enabled" if info["enabled"] else "standby"
        if not info["paired"]:
            state = "awaiting pairing"
        output.append(f"{info['slot']}  {info['workspace']}  {info['role']} · {state}")
        if info["error"]:
            output.append("  " + info["error"])
        if info["observed"]:
            output.append(
                "  Observed "
                + utc(info["observed"])
                + (" · STALE" if info["stale"] else "")
            )
        for w in info["windows"]:
            reset = w["reset"]
            remaining = reset - int(time.time()) if reset is not None else None
            when = "unknown"
            if remaining is not None:
                when = utc(reset) + (
                    " · refresh to verify"
                    if remaining <= 0
                    else f" · {remaining // 60}m {remaining % 60}s left"
                )
            output.append(
                f"  {w['bucket']} {w['window']} · {w['used']}% used · {w['minutes'] or '?'} min · reset {when}"
            )
    return "\n".join(output) or "No accounts. See orvyn accounts --help."


def manager(db, workspace):
    inspect(workspace)
    with write(db):
        db.execute(
            "INSERT OR REPLACE INTO members(slot,workspace,role,joined,enabled) VALUES('M01',?,'manager',?,1)",
            (workspace, int(time.time())),
        )
        event(db, "manager.connected")
    return "M01 connected to the local Codex profile."


def verify_manager(db):
    profile = db.execute("SELECT workspace FROM members WHERE slot='M01'").fetchone()
    if profile:
        inspect(profile["workspace"])
    elif db.execute("SELECT 1 FROM members WHERE joined IS NOT NULL").fetchone():
        raise Problem(
            "Connect the local M01 Business profile or use an operator-authored file."
        )


def request_usage(db, slot, timeout):
    """Queue a single bounded query per connector. No idle quota polling."""
    require(1 <= timeout <= 60, "Timeout must be between 1 and 60 seconds.")
    deadline = time.monotonic() + timeout
    request = uuid.uuid4().hex
    with write(db):
        members = db.execute(
            "SELECT * FROM members WHERE joined IS NOT NULL AND (? IS NULL OR slot=?)",
            (slot, slot),
        ).fetchall()
        require(members, "No matching paired accounts.")
        for m in members:
            require(
                not m["request"] or m["deadline"] <= time.time(),
                "Usage request already pending.",
            )
            db.execute(
                "UPDATE members SET request=?,deadline=?,error='Waiting for device' WHERE slot=?",
                (request, time.time() + timeout, m["slot"]),
            )
        event(db, "usage.requested", slots=[m["slot"] for m in members])
    for m in members:
        if m["slot"] == "M01":
            try:
                rows = inspect(m["workspace"], usage=True, timeout=timeout)["windows"]
                error = None
            except (Problem, OSError):
                rows = None
                error = "Local account unavailable or workspace mismatch"
            save_reading(db, "M01", request, rows, error)
    while time.monotonic() < deadline:
        if not db.execute(
            "SELECT 1 FROM members WHERE request=?", (request,)
        ).fetchone():
            break
        time.sleep(0.15)
    db.execute(
        "UPDATE members SET request=NULL,error='Offline or timed out' WHERE request=?",
        (request,),
    )
    selected = {m["slot"] for m in members}
    return [row for row in roster(db) if row["slot"] in selected]


def save_reading(db, slot, request, rows, error):
    if rows:
        now = int(time.time())
        changed = db.execute(
            "UPDATE members SET request=NULL,reading=?,observed=?,error=NULL WHERE request=? AND slot=?",
            (json.dumps(validate_windows(rows)), now, request, slot),
        )
        if changed.rowcount:
            db.executemany(
                "INSERT INTO samples(stamp,slot,kind,value) VALUES(?,?,?,?)",
                [(now, slot, w["bucket"] + " " + w["window"], w["used"]) for w in rows],
            )
    else:
        db.execute(
            "UPDATE members SET request=NULL,error=? WHERE request=? AND slot=?",
            (error, request, slot),
        )
