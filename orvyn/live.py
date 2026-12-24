"""Read-only Codex screen capture and per-SSH-connection volatile relay."""

import hashlib
import json
import os
import re
import select
import shutil
import socket
import subprocess
import sys
import time
from contextlib import contextmanager
from pathlib import Path

from . import policy
from .dashboard import sensitive
from .store import config, home, online, require

LIMIT = 380000
TTL = 4
SGR = re.compile(r"\x1b\[[0-9:;]{0,80}m|[^\x00-\x09\x0b-\x1f\x7f-\x9f]+")
SLOTS = ("W01", "W02", "W03", "W04", "R01", "M01")


def clean_frame(frame):
    require(isinstance(frame, dict), "Invalid screen")
    if frame == {"paused": True}:
        return {"paused": True}
    geo = frame.get("geo")
    text = frame.get("screen")
    require(
        isinstance(geo, list)
        and len(geo) == 5
        and all(type(n) is int for n in geo)
        and isinstance(text, str),
        "Invalid frame",
    )
    w, h, x, y, cursor = geo
    require(
        0 < w <= 1000
        and 0 < h <= 500
        and w * h <= 100000
        and 0 <= x < w
        and 0 <= y < h
        and cursor in (0, 1)
        and text.count("\n") <= h,
        "Invalid screen geometry",
    )
    text = "".join(SGR.findall(text))
    if sensitive(text) or len(json.dumps(text)) > LIMIT:
        return {"paused": True}
    return {"geo": geo, "screen": text}


def verify_process(pid):
    """Fail closed on hosts without readable process identity. Allow npm's Codex launcher."""
    binary = shutil.which("codex")
    require(binary, "Install Codex CLI")
    proc = Path("/proc") / pid
    exe = (proc / "exe").resolve(strict=True)
    args = (proc / "cmdline").read_bytes().split(b"\0")
    target = Path(binary).resolve(strict=True)
    # A script launcher has its path in argv[1]. Never search shell command strings.
    launcher = (
        len(args) > 1
        and args[1].startswith(b"/")
        and Path(os.fsdecode(args[1])).resolve() == target
        and (
            exe.name in ("node", "nodejs", "bash", "dash", "sh")
            or re.fullmatch(r"python3(?:\.\d+)?", exe.name)
        )
    )
    require(
        (exe == target or launcher)
        and not set(args[1:]).intersection(
            {
                b"login",
                b"logout",
                b"app-server",
                b"exec",
                b"review",
                b"cloud",
                b"e",
                b"mcp-server",
                b"app",
                b"mcp",
                b"debug",
            }
        ),
        "Dedicated interactive Codex process required",
    )
    return (exe, (proc / "stat").read_text().rsplit(")", 1)[1].split()[19])


def tmux(sock, *args):
    return subprocess.check_output(
        ["tmux", "-L", sock, *args], timeout=2, stderr=subprocess.DEVNULL
    ).decode(errors="replace")


def identity(sock, pane, session=None, codex=True):
    require(
        re.fullmatch(r"%[0-9]+", pane) and re.fullmatch("[A-Za-z0-9_-]+", sock),
        "Invalid pane or socket",
    )
    meta = (
        tmux(
            sock,
            "display-message",
            "-p",
            "-t",
            pane,
            "#{pid} #{start_time} #{pane_id} #{pane_pid} #{pane_width} #{pane_height} #{cursor_x} #{cursor_y} #{cursor_flag} #{pane_dead} #{session_name}",
        )
        .strip()
        .split(" ", 10)
    )
    require(
        len(meta) == 11
        and meta[2] == pane
        and meta[9] == "0"
        and (session is None or meta[10] == session),
        "Pane no longer belongs to this session",
    )
    ident = tuple(meta[:4]) + (meta[10],)
    if codex:
        ident += verify_process(meta[3])
    geo = list(map(int, meta[4:9]))
    # At the right margin tmux can report a pending line wrap.
    if geo[2] == geo[0]:
        geo[2] -= 1
    return ident, geo


def capture(sock, pane, ident, session=None, codex=True):
    current, geo = identity(sock, pane, session, codex)
    require(ident == current, "Pane replaced")
    text = tmux(sock, "capture-pane", "-p", "-e", "-t", pane)
    require(identity(sock, pane, session, codex)[0] == ident, "Pane replaced")
    return clean_frame({"screen": text, "geo": geo})


def paired(db, run, binding=None, workspace=None):
    require(
        not policy.isolated
        and not policy.local(config(db))
        and not config(db)["recovery"]
        and online(db),
        "Live relay unavailable",
    )
    row = db.execute(
        """SELECT m.binding,m.workspace,m.slot FROM members m
      JOIN offers o ON m.binding=o.binding AND o.worker=m.slot
      JOIN plans p ON p.id=o.plan AND p.run=o.run AND p.worker=m.slot
      WHERE m.joined IS NOT NULL AND m.role IN ('worker','reserve')
      AND o.state='claimed' AND o.cloud IS NULL AND o.run=? AND p.source='ssh'
      AND p.state='running' AND p.uncertain=0 AND NOT EXISTS(SELECT 1 FROM jobs j WHERE j.run=p.run)""",
        (run,),
    ).fetchone()
    require(
        row
        and (
            binding is None
            or (row["binding"] == binding and row["workspace"] == workspace)
        ),
        "Stale or unauthorized screen",
    )
    return row


@contextmanager
def address(run, binding):
    # Path through a private directory handle also supports long Termux homes.
    fd = os.open(home(), os.O_DIRECTORY | os.O_RDONLY)
    try:
        tag = hashlib.sha256((run + ":" + binding).encode()).hexdigest()[:32]
        yield f"/proc/self/fd/{fd}/live-{tag}.sock"
    finally:
        os.close(fd)


def receive(db, run):
    member = paired(db, run)
    with address(run, member["binding"]) as path, socket.socket(socket.AF_UNIX) as conn:
        conn.settimeout(0.25)
        conn.connect(path)
        with conn.makefile("rb") as src:
            frame = json.loads(src.readline(LIMIT + 512))
    paired(db, run, member["binding"], member["workspace"])
    return clean_frame(frame)


def serve(db, binding, msg):
    """The forced-command process owns one screen, never stored in SQLite or a file."""
    run = msg.get("run")
    workspace = msg.get("workspace")
    require(isinstance(run, str) and isinstance(workspace, str), "Invalid share")
    member = paired(db, run, binding, workspace)
    with address(run, binding) as path, socket.socket(socket.AF_UNIX) as server:
        # An unclean gateway exit can leave a socket inode. Only reclaim a
        # refused endpoint under the private state directory.
        if Path(path).is_socket():
            with socket.socket(socket.AF_UNIX) as probe:
                probe.settimeout(0.25)
                try:
                    probe.connect(path)
                except ConnectionRefusedError:
                    Path(path).unlink(missing_ok=True)
        server.bind(path)
        try:
            os.chmod(path, 0o600)
            server.listen(4)
            server.settimeout(0.25)
            print(json.dumps({"ok": member["slot"]}), flush=True)
            frame = None
            deadline = time.monotonic() + TTL
            while time.monotonic() < deadline:
                ready = select.select(
                    [sys.stdin, server],
                    [],
                    [],
                    min(0.8, max(0, deadline - time.monotonic())),
                )[0]
                paired(db, run, binding, workspace)
                if sys.stdin in ready:
                    line = sys.stdin.buffer.readline(524289)
                    if not line or len(line) > 524288 or not line.endswith(b"\n"):
                        return
                    message = json.loads(line)
                    require(
                        isinstance(message, dict) and message.get("action") == "screen",
                        "Invalid screen update",
                    )
                    if "frame" in message:
                        frame = (
                            json.dumps(clean_frame(message["frame"])).encode() + b"\n"
                        )
                    deadline = time.monotonic() + TTL
                    print('{"ok":true}', flush=True)
                if server in ready:
                    with server.accept()[0] as client:
                        client.settimeout(0.25)
                        if frame and time.monotonic() < deadline:
                            try:
                                client.sendall(frame)
                            except OSError:
                                pass
        finally:
            Path(path).unlink(missing_ok=True)


def share(args):
    from . import accounts, remote

    require(not policy.isolated, "Unavailable offline")
    require(re.fullmatch("relay-[a-f0-9]{32}", args.run), "Expected claimed run ID")
    accounts.inspect(args.workspace)
    pane = (
        args.pane
        or tmux(
            args.socket,
            "display-message",
            "-p",
            "-t",
            "=" + args.run + ":",
            "#{pane_id}",
        ).strip()
    )
    ident = identity(args.socket, pane, args.run)[0]
    with remote.connection(args.host) as send:
        slot = send("share", run=args.run, workspace=args.workspace)
        print("Sharing Codex CLI for", slot, "· Ctrl+C to disconnect", flush=True)
        last = None
        while True:
            frame = capture(args.socket, pane, ident, args.run)
            send("screen", **({"frame": frame} if frame != last else {}))
            last = frame
            time.sleep(0.8)
