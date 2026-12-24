"""Orvyn terminal mirror. Only explicit local tmux panes are readable."""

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

from .accounts import roster
from .dashboard import Dashboard, sensitive
from .store import Problem, connect, require
from .workflow import status


def serve_view(db, args):
    require(
        not (args.status_only and args.panes),
        "Select either a status page or terminal panes.",
    )
    require(0 <= args.port <= 65535, "Invalid port.")
    automatic = not args.panes and not args.status_only
    if automatic:
        local = [
            t
            for t in status(db)["tasks"]
            if t["state"] == "running" and t["pane"] and t["source"] == "tmux"
        ]
        require(
            local and args.socket == "orvyn",
            "Supply W01=%0 or start a local Codex session.",
        )
        args.panes = [t["worker"] + "=" + t["pane"] for t in local]

    def invalid(reason):
        require(False, reason)

    if not re.fullmatch(r"[A-Za-z0-9_-]+", args.socket):
        invalid("Invalid socket name")

    def tmux(*cmd):
        return subprocess.check_output(
            ["tmux", "-L", args.socket, *cmd], timeout=2, stderr=subprocess.DEVNULL
        ).decode("utf-8", "replace")

    def info(pane):
        meta = tmux(
            "display-message",
            "-p",
            "-t",
            pane,
            "#{pid} #{start_time} #{pane_id} #{pane_pid} #{pane_width} #{pane_height} #{cursor_x} #{cursor_y} #{cursor_flag} #{pane_dead}",
        ).split()
        if len(meta) != 10 or meta[2] != pane or meta[-1] != "0":
            raise ValueError("Pane unavailable")
        return meta[:4], list(map(int, meta[4:9]))

    selected = {}
    for spec in args.panes:
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,24}=%[0-9]+", spec):
            invalid("Expected a label and pane ID such as W01=%0")
        name, pane = spec.split("=")
        if name in selected or len(selected) >= 6:
            invalid("Choose up to six unique names")
        try:
            selected[name] = (pane, info(pane)[0])
        except (OSError, ValueError, subprocess.SubprocessError):
            invalid(f"Cannot read {pane}. Check tmux -L {args.socket} list-panes -a")

    if automatic:
        from .providers import pane_alive

        for task in local:
            require(
                pane_alive(task["pane"], task["run"]), "Session no longer available."
            )

    def snapshot(name, pane, original):
        try:
            ident, geo = info(pane)
            if ident != original or geo[0] * geo[1] > 100000:
                raise ValueError()
            screen = tmux("capture-pane", "-p", "-e", "-t", pane)
            if info(pane)[0] != original:
                raise ValueError()
            # Only printable cells, line breaks and SGR color/style sequences.
            clean = "".join(
                re.findall(r"\x1b\[[0-9:;]*m|[^\x00-\x09\x0b-\x1f\x7f-\x9f]+", screen)
            )
            if sensitive(clean):
                return {"name": name, "source": pane, "paused": True}
            return {"name": name, "source": pane, "geo": geo, "screen": clean}
        except (OSError, ValueError, subprocess.SubprocessError):
            return {"name": name, "source": pane}

    dashboard = Dashboard(db, args)
    require(set(args.record) <= selected.keys(), "Select a dedicated pane to record.")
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
                    data = snapshot(slot, *selected[slot])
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
                    data = status(reader)
                    for row in data["tasks"]:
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
                        "frames": [snapshot(n, *v) for n, v in selected.items()],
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
