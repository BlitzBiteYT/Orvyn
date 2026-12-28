"""Local task inbox. Trust only an owner-issued capability for a live attempt."""

import hashlib
import json
import secrets
import socket
import socketserver
import sqlite3
import threading
from contextlib import closing

from . import knowledge, operations, threads, workflow
from .store import Problem, connect, event, home, require, unique_fields, write


def issue(db, task):
    require(
        (home() / "inbox.sock").is_socket(), "Task inbox unavailable. Relay as owner."
    )
    token = secrets.token_hex(32)
    with write(db):
        t = workflow.current(db, task, "running")
        require(t["source"] != "ssh", "Use the paired device.")
        operations.check_stop(db, t["worker"])
        path = home() / ("inbox-" + secrets.token_hex(12))
        with path.open("x") as f:
            f.write(token)
        path.chmod(0o600)
        db.execute(
            "INSERT OR REPLACE INTO inbox_keys VALUES(?,?)",
            (t["run"], hashlib.sha256(token.encode()).hexdigest()),
        )
        event(db, "inbox.issued", task_id=task)
    return str(path)


def worker(db, t, d):
    require(t["state"] == "running" and not t["uncertain"], "Inactive worker.")
    operations.gate(db, t["worker"], t["id"], reserved=True, run=t["run"])
    from .profiles import bound, snapshot

    a = bound(db, t["id"])
    if a:
        live = snapshot(db, t["worker"])
        require(
            a["slot"] == t["worker"]
            and live["enabled"]
            and live["identity"] == json.loads(a["profile"])["identity"],
            "Assignment revoked.",
        )
    if d["op"] == "connect":
        from .connect.service import worker_snapshot

        return worker_snapshot(db, t, d)
    if d["op"] == "context":
        return knowledge.task_context(db, t["id"])
    return threads.handle(db, d, t)


def serve():
    class Handler(socketserver.StreamRequestHandler):
        def handle(self):
            self.connection.settimeout(3)
            try:
                request = json.loads(
                    self.rfile.readline(32769), object_pairs_hook=unique_fields
                )
                digest = hashlib.sha256(request["token"].encode()).hexdigest()
                with closing(connect()) as db, write(db):
                    t = db.execute(
                        "SELECT plans.* FROM plans JOIN inbox_keys USING(run) WHERE digest=?",
                        (digest,),
                    ).fetchone()
                    require(t and t["source"] != "ssh", "Expired inbox.")
                    result = {"ok": worker(db, t, request["data"])}
            except (
                Problem,
                KeyError,
                TypeError,
                ValueError,
                AttributeError,
                OSError,
                sqlite3.Error,
                OverflowError,
                RecursionError,
            ):
                result = {"error": "Invalid request, stale version or expired access."}
            self.wfile.write(json.dumps(result).encode() + b"\n")

    path = home() / "inbox.sock"
    require(
        not path.exists() or path.is_socket(), "Unexpected file at inbox socket path."
    )
    path.unlink(missing_ok=True)
    server = socketserver.UnixStreamServer(str(path), Handler)
    path.chmod(0o600)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def send(path, data):
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
        s.settimeout(8)
        s.connect(str(path.parent / "inbox.sock"))
        s.sendall(
            json.dumps({"token": path.read_text(), "data": data}).encode() + b"\n"
        )
        reply = json.loads(s.makefile("rb").readline())
        require("ok" in reply, reply.get("error", "Inbox error."))
        return reply["ok"]
