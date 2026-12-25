"""Read-only assignment screens or explicitly selected general panes."""

import hmac
import json
import re
import secrets
import sqlite3
import subprocess
import sys
import time
from contextlib import closing
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qsl, urlsplit

from . import live, timeline
from .accounts import roster
from .dashboard import Dashboard
from .store import Problem, config, connect, online, require
from .workflow import status


def serve_view(db, args):
    require(0 <= args.port <= 65535, "Invalid port.")
    terminal = bool(args.terminal or args.panes)
    automatic = not terminal and not args.status_only
    require(
        not (args.status_only and terminal)
        and (automatic or not (args.codex or args.workers or args.attach)),
        "Choose Codex, status-only or general terminal mode.",
    )
    require(not terminal or args.panes, "Specify panes such as W01=%0.")
    require(re.fullmatch(r"[A-Za-z0-9_-]+", args.socket), "Invalid socket name")
    wanted = set(args.workers or live.SLOTS)
    fixed = {}
    pins = {}
    errors = (Problem, OSError, ValueError, subprocess.SubprocessError)
    for spec in args.panes or args.attach:
        require(re.fullmatch(r"[A-Za-z0-9_-]{1,24}=%[0-9]+", spec), "Expected SLOT=%ID")
        slot, pane = spec.split("=")
        require(
            slot not in fixed and len(fixed) < 6 and (terminal or slot in wanted),
            "Invalid or duplicate slot",
        )
        ident = live.identity(args.socket, pane, codex=automatic)[0]
        fixed[slot] = (pane, ident)

    def sources(data):
        if terminal:
            return {k: ("Terminal", None, p) for k, p in fixed.items()}
        if not automatic:
            return {}
        result = {}
        if "M01" in fixed:
            result["M01"] = ("Local", "manager", fixed["M01"])
        for t in data["tasks"]:
            slot = t["worker"]
            if slot not in wanted or t["state"] != "running" or t["uncertain"]:
                continue
            if t["source"] == "tmux" and t["pane"]:
                result[slot] = ("Local", t["run"], t["pane"])
            elif (
                t["source"] == "ssh"
                and not data["offline"]
                and not t.get("cloud")
                and not t.get("provider_job")
            ):
                result[slot] = ("Remote", t["run"], None)
            elif (
                t["source"] == "manual"
                and slot in fixed
                and manual.get(slot) == t["run"]
            ):
                result[slot] = ("Local", t["run"], fixed[slot])
        return result

    initial = status(db)
    manual = {
        t["worker"]: t["run"]
        for t in initial["tasks"]
        if t["state"] == "running" and t["source"] == "manual"
    }
    require(
        terminal or fixed.keys() <= manual.keys() | {"M01"},
        "Attach only a manager or an active manual assignment.",
    )
    selected = sources(initial)

    def snapshot(reader, name, source):
        origin, run, pane = source
        frame = {"name": name, "source": pane[0] if terminal else origin}
        try:
            if origin == "Remote":
                data = live.receive(reader, run)
            elif isinstance(pane, tuple):
                data = live.capture(args.socket, *pane, codex=automatic)
            else:
                old = pins.get((name, run))
                if old is None:
                    old = pins.setdefault(
                        (name, run), live.identity("orvyn", pane, run)[0]
                    )
                data = live.capture("orvyn", pane, old, run)
            if run and name != "M01":
                require(
                    reader.execute(
                        "SELECT 1 FROM plans WHERE run=? AND worker=? AND state='running' AND uncertain=0",
                        (run, name),
                    ).fetchone(),
                    "Assignment ended",
                )
            if "screen" in data:
                frame["revision"] = hmac.digest(
                    token.encode(), json.dumps([name, run, data]).encode(), "sha256"
                ).hex()[:24]
            return {**frame, **data}
        except errors:
            return frame

    def frames(reader, data):
        active = sources(data)
        for key in list(pins):
            if key[0] not in active or active[key[0]][1] != key[1]:
                pins.pop(key, None)
        return [snapshot(reader, k, v) for k, v in sorted(active.items())]

    dashboard = Dashboard(db, args)
    require(set(args.record) <= selected.keys(), "Select a dedicated pane to record.")
    require(
        all(selected[k][0] != "Remote" for k in args.record),
        "Remote shares are live only.",
    )
    from .recording import Capture

    captures = {}

    class Server(ThreadingHTTPServer):
        last = 0

        def service_actions(self):
            if not captures or time.monotonic() - self.last < 0.8:
                return
            self.last = time.monotonic()
            for slot, cap in list(captures.items()):
                try:
                    require(
                        sources(status(db)).get(slot) == selected[slot],
                        "Assignment changed",
                    )
                    data = snapshot(db, slot, selected[slot])
                    if data.get("paused"):
                        dashboard.warnings[slot] = "Recording paused · sensitive screen"
                        cap.last = None
                        continue
                    require(data.get("geo"), "Disconnected")
                    cap.append(data)
                    dashboard.warnings.pop(slot, None)
                except (Problem, OSError, ValueError, sqlite3.Error):
                    captures.pop(slot, None)
                    dashboard.warnings[slot] = (
                        "Recording stopped · check pane and free space"
                    )
                    print(slot, dashboard.warnings[slot], file=sys.stderr, flush=True)

    root = Path(__file__).resolve().parent / "web"
    files = {
        "/": ("index.html", "text/html"),
        "/xterm.css": ("xterm.css", "text/css"),
        "/style.css": ("style.css", "text/css"),
        "/xterm.js": ("xterm.js", "text/javascript"),
        "/pages.js": ("pages.js", "text/javascript"),
        "/avatars.js": ("avatars.js", "text/javascript"),
        "/timeline.js": ("timeline.js", "text/javascript"),
        "/living.js": ("living.js", "text/javascript"),
        "/living.css": ("living.css", "text/css"),
        "/view.js": ("view.js", "text/javascript"),
    }
    token = secrets.token_urlsafe(32)

    class Viewer(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            if self.path in files:
                path, kind = files[self.path]
                body = (root / path).read_bytes()
            elif self.path.split("?")[0] in (
                "/frames",
                "/timeline/sessions",
                "/timeline/events",
                "/timeline/snapshot",
                "/history",
                "/activity",
                "/operations",
                "/health",
                "/commits",
                "/tree",
                "/blob",
                "/changes",
                "/diff",
                "/playback",
            ):
                if not hmac.compare_digest(
                    self.headers.get("Authorization", "").encode(),
                    ("Bearer " + token).encode(),
                ):
                    self.send_error(403)
                    return
                kind = "application/json"
                with closing(connect()) as reader:
                    reader.execute("PRAGMA query_only=ON")
                    if self.path != "/frames":
                        try:
                            url = urlsplit(self.path)
                            data = dashboard.read(
                                reader,
                                url.path,
                                dict(parse_qsl(url.query, max_num_fields=6)),
                            )
                            body = json.dumps(data).encode()
                        except (
                            Problem,
                            ValueError,
                            KeyError,
                            OSError,
                            sqlite3.Error,
                            ImportError,
                            subprocess.SubprocessError,
                        ):
                            self.send_error(403)
                            return
                        self.reply(kind, body)
                        return
                    reader.execute("BEGIN")
                    if self.headers.get("X-Orvyn-Replay") == "1":
                        # Leave screen capture and task payloads out of the player.
                        health = {
                            "online": online(reader),
                            "recovery": bool(config(reader)["recovery"]),
                            "stopped": bool(
                                reader.execute("SELECT 1 FROM stops").fetchone()
                            ),
                        }
                        reader.rollback()
                        self.reply(kind, json.dumps({"replayHealth": health}).encode())
                        return
                    data = status(reader)
                    for row in data["tasks"]:
                        if row["state"] == "offered":
                            row["offered_to"] = row["worker"]
                            row["last_owner"] = reader.execute(
                                "SELECT worker FROM plans WHERE id=?", (row["id"],)
                            ).fetchone()[0]
                        if dashboard.timeline:
                            from .threads import blocked

                            row["blocked"] = bool(blocked(reader, row["id"]))
                        approved = reader.execute(
                            "SELECT profile,slot FROM assignments WHERE task=?",
                            (row["id"],),
                        ).fetchone()
                        if approved:
                            row["planned_slot"] = approved[1]
                            profile = json.loads(approved[0])
                            row["requested"] = " · ".join(
                                [
                                    profile["model"],
                                    profile["effort"],
                                    profile["speed"],
                                    "requested",
                                ]
                            )
                        row["cloud_status"] = bool(row.get("cloud"))
                        proof = (
                            reader.execute(
                                "SELECT passed FROM checks WHERE id=? AND plan=?",
                                (row["result"], row["id"]),
                            ).fetchone()
                            if row.get("result")
                            else None
                        )
                        row["tests"] = bool(proof[0]) if proof else None
                        row["approval_state"] = (
                            "Plan pending"
                            if row["state"] == "draft"
                            else "Decision pending"
                            if row.get("decision")
                            else "Merge pending"
                            if row["state"] == "reviewed"
                            else "Merge approved"
                            if row["state"] in ("authorized", "done")
                            else "Closed"
                            if row["state"] in ("rejected", "closed")
                            else "Plan approved"
                        )
                    members = roster(reader)
                    from .reporting import inbox, palette

                    theme = palette(reader, terminal=True)
                    notices = inbox(reader, "dashboard")
                    history = timeline.latest(
                        reader, dashboard.timeline, dashboard.timeline_prefix
                    )
                    reader.rollback()
                    visible = frames(reader, data)
                    seen = set(self.headers.get("X-Orvyn-Seen", "")[:160].split(","))
                    for frame in visible:
                        if frame.get("revision") in seen:
                            del frame["screen"]
                            frame["unchanged"] = True
                t = data["task"] or {}
                summary = {
                    k: t.get(k)
                    for k in (
                        "id",
                        "state",
                        "worker",
                        "source",
                        "checkpoint",
                        "model",
                        "attempt",
                        "group",
                        "provider_job",
                        "cloud_status",
                    )
                }
                # Never expose prompts, worktrees, evidence, tickets or provider references.
                queue = [
                    {
                        k: r.get(k)
                        for k in (
                            *summary,
                            "name",
                            "priority",
                            "deps",
                            "ci_status",
                            "build_status",
                            "reason",
                            "uncertain",
                            "candidate",
                            "tests",
                            "approval_state",
                            "planned_slot",
                            "last_owner",
                            "offered_to",
                            "blocked",
                            "stale",
                            "requested",
                        )
                    }
                    for r in data["tasks"]
                ]
                summary.update(
                    online=data["online"],
                    recovery=data["recovery"],
                    offline=data["offline"],
                )
                body = json.dumps(
                    {
                        "timeline": history,
                        "project": Path(data["repo"]).name,
                        "recording": list(captures),
                        "alerts": dashboard.warnings.copy(),
                        "task": summary,
                        "tasks": queue,
                        "mode": data["mode"],
                        "context": data["context"],
                        "members": members,
                        "theme": theme,
                        "inbox": notices,
                        "operations": data["operations"],
                        "frames": visible,
                        "view": "terminal"
                        if terminal
                        else "codex"
                        if automatic
                        else "status",
                        "slots": sorted(wanted),
                        "landing": args.codex,
                    }
                ).encode()
            else:
                self.send_error(404)
                return
            self.reply(kind, body)

        def reply(self, kind, body):
            self.send_response(200)
            self.send_header("Content-Type", kind + "; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header(
                "Content-Security-Policy",
                "default-src 'none'; script-src 'self'; connect-src 'self'; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'",
            )
            self.end_headers()
            try:
                self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError):
                return

    with Server(("127.0.0.1", args.port), Viewer) as server:
        for slot in dict.fromkeys(args.record):
            captures[slot] = Capture(db, slot)
            print("Recording", slot, captures[slot].rid, file=sys.stderr, flush=True)
        print("Read-only link. Keep private. Stop with Ctrl+C.", flush=True)
        print(f"http://127.0.0.1:{server.server_port}/#{token}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
