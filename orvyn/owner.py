"""Private local owner console. No viewer token or mobile credential is accepted."""

import base64
import json
import secrets
import sqlite3
import subprocess
import sys
import threading
import time
from collections import deque
from contextlib import closing
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace

from . import (
    access,
    attachments,
    context,
    manager,
    planning,
    policy,
    profiles,
    scheduler,
)
from . import operations as ops
from .store import Problem, config, connect, event, require, unique_fields, write


def state(db, n):
    from .documents import TEMPLATES

    cfg = config(db)
    chats = [
        dict(r) for r in db.execute("SELECT * FROM conversations ORDER BY id DESC")
    ]
    n = n or next((c["id"] for c in chats if not c["archived"]), None)
    team = {}
    for slot in profiles.SLOTS:
        p = profiles.snapshot(db, slot, display=True)
        m = profiles.member(db, slot)
        p.pop("identity")
        p.update(
            usage=json.loads(m["reading"] or "[]") if m else [],
            observed=m["observed"] if m else None,
            paired=bool(m and slot != "M01"),
        )
        team[slot] = p
    plans = []
    for row in db.execute(
        """SELECT id FROM proposals WHERE id IN
      (SELECT id FROM proposals ORDER BY id DESC LIMIT 100)
      OR revision=(SELECT max(id) FROM revisions)
      OR id=(SELECT max(id) FROM proposals WHERE chat=?)
      ORDER BY id DESC""",
        (n,),
    ):
        r = planning.get(db, row[0])
        r["snapshot"]["manager"].pop("identity", None)
        for worker in r["snapshot"]["workers"].values():
            worker.pop("identity")
        advice = db.execute(
            "SELECT body FROM advice WHERE proposal=?", (r["id"],)
        ).fetchone()
        r["advice"] = json.loads(advice[0]) if advice else {}
        plans.append(r)
    queue = []
    for t in scheduler.board(db):
        a = profiles.bound(db, t["id"])
        if a:
            queue.append(
                {
                    "id": t["id"],
                    "name": t["name"],
                    "slot": a["slot"],
                    "state": t["state"],
                    "reason": t["reason"],
                    "proposal": a["proposal"],
                    "model": t["model"],
                }
            )
    from .collaboration import overview

    return {
        "collaboration": overview(db),
        "project": Path(cfg["repo"]).name,
        "target": cfg["target"],
        "mode": cfg["mode"],
        "offline": policy.local(cfg),
        "holds": [r[0] for r in db.execute("SELECT scope FROM stops")],
        "recovery": bool(cfg["recovery"]),
        "held": context.held(db),
        "chat": n,
        "chats": chats,
        "templates": TEMPLATES,
        "messages": manager.history(db, n) if n else [],
        "team": team,
        "models": profiles.catalog(db),
        "presets": profiles.PRESETS,
        "custom": profiles.presets(db),
        "plans": plans,
        "queue": queue,
        "files": [
            attachments.describe(db, r[0], policy.local(cfg))
            for r in db.execute("SELECT id FROM uploads ORDER BY rowid DESC")
        ],
    }


class Session:
    def __init__(self, pin):
        self.control = secrets.token_hex(16)
        self.generation = None
        self.pin = pin
        self.token = secrets.token_urlsafe(32)
        self.csrf = secrets.token_urlsafe(32)
        self.lock = threading.Lock()
        self.expires = time.monotonic() + 600
        self.requests = deque()
        self.connected = False
        self.challenge = None
        self.lease = None
        self.cancel = threading.Event()
        self.busy = threading.Lock()
        self.attempts = 0
        self.jobs = {}
        self.dev_lock = threading.Lock()

    def auth(self, headers, action):
        with self.lock:
            now = time.monotonic()
            while self.requests and self.requests[0] < now - 60:
                self.requests.popleft()
            require(
                (action in ("stop", "logout") or len(self.requests) < 1200)
                and self.expires > now,
                "Session expired or rate limited.",
            )
            require(
                secrets.compare_digest(
                    headers.get("Authorization", ""), "Bearer " + self.token
                ),
                "Access denied.",
            )
            if action not in ("stop", "logout"):
                self.requests.append(now)
            if action == "login":
                require(not self.connected, "Link already used.")
                self.connected = True
                self.token = secrets.token_urlsafe(32)
                self.expires = now + 3600
                return {"token": self.token, "csrf": self.csrf, "pin": bool(self.pin)}
            require(
                self.connected
                and secrets.compare_digest(headers.get("X-CSRF", ""), self.csrf),
                "Access denied.",
            )
            if action == "logout":
                self.expires = 0
                self.cancel.set()

    def confirm(self, db, data):
        with self.lock:
            challenge, self.challenge = self.challenge, None
            require(
                challenge
                and self.expires > time.monotonic()
                and self.lease == config(db)["lease"]
                and challenge[:3] == (data["id"], data["digest"], data["nonce"])
                and 2 <= time.monotonic() - challenge[3] <= 90,
                "Hold for two seconds. Restart expired approvals.",
            )
            if self.pin and not secrets.compare_digest(
                self.pin.encode(), data.get("pin", "").encode()
            ):
                self.attempts += 1
                if self.attempts >= 5:
                    self.expires = 0
                with write(db):
                    event(db, "approval.denied")
                raise Problem("Incorrect approval PIN.")
            lease = self.lease

        def authorized():
            access.local(db, SimpleNamespace(command="workspace"))
            require(
                time.monotonic() < min(challenge[3] + 90, self.expires)
                and lease == config(db)["lease"],
                "Approval expired. Review again.",
            )

        if data["id"] in ("develop", "goal", "insights", "connect"):
            from . import develop

            payload = data["payload"]
            require(
                develop.digest(develop.encode(payload).encode()) == data["digest"],
                "Changed action.",
            )
            with self.dev_lock:
                authorized()
                if data["id"] == "connect":
                    from .connect.service import run

                    if payload["op"] in ("offer-control", "accept-control"):
                        from .connect.handoff import transfer

                        return transfer(db, self, payload, authorized)
                    if payload["op"] in ("install", "activate"):
                        require(payload.get("review"), "Preview the package first.")
                    return run(db, payload, authorized)
                if data["id"] == "insights":
                    from . import metering

                    with write(db, lease=lease):
                        authorized()
                        return metering.approve(db, payload["op"], payload["digest"])
                if data["id"] == "goal":
                    if payload["op"] == "document":
                        from .goal_quality import decide

                        return decide(
                            db,
                            payload["run"],
                            payload["candidate"],
                            "reviewed",
                            authorized,
                        )
                    from .goals import transition

                    return transition(db, payload["op"], payload["digest"], authorized)
                return develop.service(db, self, payload, authorized, True)
        if isinstance(data["id"], str) and data["id"].startswith("apply-"):
            from .resolutions import perform

            return perform(
                db,
                {
                    "op": "apply-resolution",
                    "id": int(data["id"][6:]),
                    "digest": data["digest"],
                },
                authorized,
            )
        return planning.approve(db, data["id"], data["digest"], authorized=authorized)


def api(db, s, a, d):
    n = d.get("id")
    if a == "develop":
        from . import develop

        lease = config(db)["lease"]

        def authorize():
            require(
                s.connected
                and time.monotonic() < s.expires
                and config(db)["lease"] == lease,
                "Session expired.",
            )
            access.local(db, SimpleNamespace(command="workspace"))

        authorize()
        if d.get("op") in ("poll", "input", "close"):
            return develop.service(db, s, d, authorize)
        with s.dev_lock:
            return develop.service(db, s, d, authorize)
    if a == "connect":
        from .connect import service as cx

        require(s.connected and s.expires > time.monotonic(), "Session expired.")
        access.local(db, SimpleNamespace(command="workspace"))
        if d["op"] == "overview":
            return dict(cx.overview(db), control=s.control)
        if d["op"] == "simulate":
            return cx.simulate(db, d["body"])
        if d["op"] == "draft":
            return cx.draft(db, d["id"])
        if d["op"] == "inspect-package":
            from .connect import library, packages

            raw = packages.version(db, d["digest"]) if "digest" in d else d["raw"]
            review = packages.stage(db, raw)
            return {"review": review, "pin": library.key(review)}
        if d["op"] == "package":
            item = db.execute(
                "SELECT body FROM cx_packages WHERE digest=?", (d["digest"],)
            ).fetchone()
            require(item, "Unknown package.")
            return json.loads(item[0])
        require(False, "Confirm the exact request first.")
    if a == "insights":
        from . import insights, metering

        require(s.connected and s.expires > time.monotonic(), "Session expired.")
        access.local(db, SimpleNamespace(command="workspace"))
        if d["op"] == "summary":
            return insights.summary(db, d)
        require(d["op"] == "preview", "Confirm the reviewed policy.")
        with write(db):
            return metering.preview(db, d["kind"], d["proposal"])
    if a == "goal":
        from . import goals

        if d["op"] == "status":
            return goals.report(db)
        if d["op"] == "template":
            return goals.template(db)
        if d["op"] == "draft":
            return goals.draft(db, d["plan"])
        require(d["op"] in ("pause", "disarm"), "Confirm this goal operation.")
        return goals.transition(db, d["op"], d["digest"])
    if a == "challenge" and n in ("develop", "goal", "insights", "connect"):
        from . import develop
        from .connect.service import ACTIONS

        require(
            d["payload"]["op"]
            in (
                develop.SENSITIVE
                if n == "develop"
                else (*ACTIONS, "offer-control", "accept-control")
                if n == "connect"
                else ("rates", "budget")
                if n == "insights"
                else ("arm", "approve", "resume", "document")
            ),
            "Invalid action.",
        )
        digest = develop.digest(develop.encode(d["payload"]).encode())
        with s.lock:
            nonce = secrets.token_urlsafe(24)
            s.lease = config(db)["lease"]
            s.challenge = (n, digest, nonce, time.monotonic())
        return {"nonce": nonce, "digest": digest}
    if a == "state":
        return state(db, n)
    if a == "conversation":
        return manager.change(
            db, n, d.get("title"), d.get("archived"), d.get("profile")
        )
    if a == "refresh":
        return profiles.discover(db)
    if a == "threshold":
        require(
            n in profiles.SLOTS
            and type(d["threshold"]) is int
            and 1 <= d["threshold"] <= 90,
            "Choose 1–90%.",
        )
        return context.command(
            db,
            SimpleNamespace(
                action="set", worker=n, threshold=d["threshold"], warning_offset=None
            ),
        )
    if a == "configure":
        return profiles.save(db, d["changes"])
    if a == "preset":
        return profiles.preset(db, d["name"], d["action"])
    if a == "begin":
        return attachments.begin(db, d["name"], d["size"], n)
    if a == "image":
        return base64.b64encode(attachments.image_path(db, n).read_bytes()).decode(
            "ascii"
        )
    if a == "preview":
        return attachments.preview(db, n)
    if a == "delete":
        return attachments.drop(db, n)
    if a == "draft":
        return planning.propose(db, d["chat"], d["body"], n)
    if a == "reject":
        return planning.reject(db, n, d["reason"], d["revise"])
    if a == "collab":
        from .collaboration import service

        return service(db, d)
    if a == "challenge" and isinstance(n, str) and n.startswith("apply-"):
        from .resolutions import get

        r = get(db, int(n[6:]))
        require(
            r["state"] in ("reviewed", "applying") and r["digest"] == d["digest"],
            "Stale resolution.",
        )
        with s.lock:
            nonce = secrets.token_urlsafe(24)
            s.lease = config(db)["lease"]
            s.challenge = (n, d["digest"], nonce, time.monotonic())
        return nonce
    if a == "challenge":
        r = planning.get(db, n)
        with write(db):
            planning.review(db, n, d["digest"], r["snapshot"]["base"])
            lease = config(db)["lease"]
            event(db, "approval.opened", number=n)
        with s.lock:
            nonce = secrets.token_urlsafe(24)
            s.lease = lease
            s.challenge = (n, d["digest"], nonce, time.monotonic())
        return nonce
    if a == "approve":
        return s.confirm(db, d)
    if a == "dispatch":
        return planning.launch(db, n)
    if a == "stop":
        if not d.get("slot") or d.get("slot") == "M01" or d.get("all"):
            s.cancel.set()
        if d.get("all") or d.get("slot"):
            scope = "all" if d.get("all") else d["slot"]
            require(scope == "all" or scope in profiles.SLOTS, "Unknown worker.")
            ops.emergency(db, scope)
        return
    if a != "logout":
        raise Problem("Unknown operation.")


def server(port=0, pin=None):
    session = Session(pin)
    with closing(connect()) as db:
        session.generation = db.execute("SELECT generation FROM cx_team").fetchone()[0]

    class Handler(BaseHTTPRequestHandler):
        def setup(self):
            super().setup()
            self.connection.settimeout(30)

        def log_message(self, *args):
            pass

        def trusted(self):
            return self.headers.get_all("Host") == [
                "127.0.0.1:" + str(self.server.server_port)
            ]

        def reply(self, kind="application/json", status=200):
            self.send_response(status)
            self.send_header("Content-Type", kind + "; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header(
                "Content-Security-Policy",
                "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' blob:; connect-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'none'",
            )
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()

        def do_GET(self):
            if not self.trusted() or self.path not in (
                "/",
                "/owner.js",
                "/connect.js",
                "/connect.css",
                "/owner.css",
                "/avatars.js",
                "/develop.js",
                "/develop.css",
                "/xterm.js",
                "/xterm.css",
            ):
                return self.reply(status=404)
            file = Path(__file__).with_name("web") / (
                "owner.html" if self.path == "/" else self.path[1:]
            )
            self.reply(
                {".html": "text/html", ".css": "text/css", ".js": "text/javascript"}[
                    file.suffix
                ]
            )
            self.wfile.write(file.read_bytes())

        def send_data(self, value):
            self.wfile.write((json.dumps(value) + "\n").encode())

        def do_POST(self):
            streaming = False
            try:
                require(
                    self.trusted()
                    and self.headers.get_all("Origin")
                    == ["http://" + self.headers["Host"]]
                    and self.path.startswith("/api/"),
                    "Invalid origin.",
                )
                a = self.path[5:]
                require(
                    len(self.headers.get_all("Content-Length", [])) == 1,
                    "Specify the request length.",
                )
                login = session.auth(self.headers, a)
                size = int(self.headers["Content-Length"])
                require(
                    0
                    <= size
                    <= (7 * attachments.CHUNK if a == "develop" else attachments.CHUNK)
                    and "Transfer-Encoding" not in self.headers,
                    "Request too large.",
                )
                raw = self.rfile.read(size)
                require(len(raw) == size, "Truncated request.")
                if a == "logout":
                    for job in list(session.jobs.values()):
                        job.stop()
                    self.reply()
                    self.send_data({"result": None})
                    return
                require(session.expires > time.monotonic(), "Session expired.")
                access.actor.set("owner/workspace")
                with closing(connect()) as db:
                    access.workspace_generation.set(session.generation)
                    access.verify_workspace(db)
                    if a == "stop":
                        requested = json.loads(raw, object_pairs_hook=unique_fields)
                        require(isinstance(requested, dict), "Invalid stop request.")
                        result = api(db, session, a, requested)
                        self.reply()
                        self.send_data({"result": result})
                        return
                    access.local(db, SimpleNamespace(command="workspace"))
                    if a == "login":
                        result = login
                    elif a in ("chunk", "prefix"):
                        handle = (
                            attachments.append
                            if a == "chunk"
                            else attachments.verify_prefix
                        )
                        result = handle(
                            db,
                            self.headers["X-File"],
                            int(self.headers["X-Offset"]),
                            raw,
                        )
                    else:
                        d = json.loads(raw, object_pairs_hook=unique_fields)
                        require(isinstance(d, dict), "Expected an object.")
                        if a == "ask":
                            require(session.busy.acquire(False), "Manager busy.")
                            try:
                                session.cancel.clear()
                                self.reply("application/x-ndjson")
                                streaming = True
                                result = manager.ask(
                                    db,
                                    d["id"],
                                    d["text"],
                                    d["mode"],
                                    d["files"],
                                    d.get("consent"),
                                    lambda part: self.send_data({"delta": part}),
                                    lambda: (
                                        session.cancel.is_set()
                                        or session.expires <= time.monotonic()
                                    ),
                                    depth=d.get("depth", "Standard"),
                                    evidence=d.get("evidence"),
                                )
                            finally:
                                session.busy.release()
                        else:
                            result = api(db, session, a, d)
                if not streaming:
                    self.reply()
                self.send_data({"result": result})
            except (BrokenPipeError, ConnectionResetError):
                pass
            except (
                OSError,
                Problem,
                ValueError,
                KeyError,
                IndexError,
                AttributeError,
                TypeError,
                RecursionError,
                sqlite3.Error,
                subprocess.SubprocessError,
            ) as exc:
                if not streaming:
                    self.reply(status=403)
                self.send_data(
                    {
                        "error": str(exc)
                        if isinstance(exc, Problem)
                        else "Invalid request or provider unavailable."
                    }
                )

    class OwnerServer(ThreadingHTTPServer):
        def server_close(self):
            session.expires = 0
            session.cancel.set()
            jobs = list(session.jobs.values())
            for job in jobs:
                job.stop("interrupted")
            deadline = time.monotonic() + 3
            for job in jobs:
                job.done.wait(max(0, deadline - time.monotonic()))
            super().server_close()

    http = OwnerServer(("127.0.0.1", port), Handler)
    http.link = f"http://127.0.0.1:{http.server_port}/#{session.token}"
    return http


def command(db, a):
    if a.command == "workspace":
        pin = access.private_prompt("Approval PIN: ") if a.pin else None
        require(not a.pin or 6 <= len(pin) <= 128, "Choose 6–128 characters.")
        with server(a.port, pin) as http:
            print(
                "Owner · open once within 10 minutes. Ctrl+C revokes access.\n"
                + http.link,
                flush=True,
            )
            try:
                http.serve_forever()
            except KeyboardInterrupt:
                return "Owner session closed."
    if a.command == "chat":
        n = a.resume or manager.change(db, None)
        keys = []
        for path in a.attach:
            require(path.is_file() and not path.is_symlink(), "Choose a regular file.")
            r = attachments.begin(db, path.name, path.stat().st_size)
            with path.open("rb") as f:
                while data := f.read(attachments.CHUNK):
                    r = attachments.append(db, r["id"], r["offset"], data)
            keys.append(r["id"])
        if keys and not policy.local(config(db)):
            require(
                sys.stdin.isatty()
                and input("Share file excerpts with Codex? Type SHARE: ") == "SHARE",
                "Cancelled.",
            )
        text = " ".join(a.message) or input("Message for Atlas: ")
        result = manager.ask(
            db, n, text, "Plan" if a.plan else "Chat", keys, True, depth=a.depth
        )
        return (
            f"Chat {n}\n"
            + result["text"]
            + "\n"
            + (
                f"Review with orvyn approvals review {result['proposal']}"
                if result.get("proposal")
                else result.get("notice", "")
            )
        )
    if a.command == "presets":
        if a.action == "list":
            return "\n".join([*profiles.PRESETS, *profiles.presets(db)])
        require(a.item, "Supply preset name.")
        return profiles.preset(db, a.item, a.action)
    if a.command == "models":
        if a.action == "refresh":
            return json.dumps(profiles.discover(db), indent=2)
        if a.action == "set":
            p = profiles.profile(db, a.item)
            p.update({k: v for k, v in vars(a).items() if k in p and v is not None})
            profiles.save(db, {a.item: p})
        return json.dumps(
            {
                s: profiles.profile(db, s)
                for s in ([a.item] if a.item else profiles.SLOTS)
            },
            indent=2,
        )
    if a.action == "list":
        return "\n".join(
            f"#{r[0]}  {r[1]}  {r[2]}"
            for r in db.execute(
                "SELECT id,state,digest FROM proposals ORDER BY id DESC"
            )
        )
    require(a.item, "Specify a number.")
    n = int(a.item)
    if a.action == "dispatch":
        return planning.launch(db, n)
    r = planning.get(db, n)
    if a.action == "review":
        return json.dumps(r, indent=2)
    require(
        sys.stdin.isatty() and sys.stdout.isatty(), "Use an interactive owner terminal."
    )
    if a.action == "reject":
        return planning.reject(db, n, input("Reason: "), False)
    from .collaboration import service

    print(json.dumps(r, indent=2))
    if any(t.get("memory") for t in r["body"]["tasks"]):
        print(
            json.dumps(
                service(db, {"op": "preview-context", "id": n, "digest": r["digest"]}),
                indent=2,
            )
        )
    phrase = f"APPROVE {n} {r['digest'][:8]}"
    require(input("Type " + phrase + " to queue: ") == phrase, "Cancelled.")
    return "Approved P" + str(planning.approve(db, n, r["digest"]))
