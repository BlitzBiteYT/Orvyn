"""Disposable owner runners. Only the trusted outer controller speaks JSON."""

import base64
import codecs
import importlib.util
import json
import os
import re
import subprocess
import tempfile
import threading
import time
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import unquote

from . import access, operations
from .dashboard import sensitive
from .develop import MIB, blob, digest, enabled, encode, guard, revision, validate
from .store import config, connect, event, home, online, require, write

HERE = Path(__file__).parent
BWRAP = "/usr/bin/bwrap"
ROOT = [
    BWRAP,
    "--unshare-all",
    "--unshare-user",
    "--die-with-parent",
    "--cap-drop",
    "ALL",
    "--ro-bind",
    "/usr",
    "/usr",
    "--size",
    str(MIB),
    "--tmpfs",
    "/usr/local",
    "--symlink",
    "usr/bin",
    "/bin",
    "--symlink",
    "usr/lib",
    "/lib",
    "--symlink",
    "usr/lib64",
    "/lib64",
    "--ro-bind-try",
    "/etc/fonts",
    "/etc/fonts",
    "--proc",
    "/proc",
    "--dev",
    "/dev",
    "--size",
    str(32 * MIB),
    "--tmpfs",
    "/dev/shm",
    "--size",
    str(64 * MIB),
    "--tmpfs",
    "/tmp",
    "--clearenv",
    "--setenv",
    "PATH",
    "/usr/bin:/bin",
    "--setenv",
    "LANG",
    "C.UTF-8",
    "--setenv",
    "HOME",
    "/tmp",
    "--setenv",
    "TERM",
    "xterm-256color",
]
INNER = ROOT + [
    "--share-net",
    "--disable-userns",
    "--bind",
    "/work",
    "/work",
    "--chdir",
    "/work",
    "--remount-ro",
    "/",
    "/usr/bin/prlimit",
    "--as=1610612736",
    "--nproc=128",
    "--nofile=512",
    "--fsize=33554432",
    "--cpu=90",
    "--",
]


def driver():
    spec = importlib.util.find_spec("playwright")
    if spec and spec.origin:
        return Path(spec.origin).parent / "driver"


def capabilities():
    supported = all(
        Path(p).exists() for p in (BWRAP, "/usr/bin/python3", "/usr/bin/prlimit")
    )
    # System tooling is mounted read-only. Never mount a private hub home there.
    if home().is_relative_to("/usr") or home().is_relative_to("/etc/fonts"):
        supported = False
    if supported:
        try:
            # PRoot can report successful namespace setup without an isolated
            # kernel view. Check the nested runner itself before accepting work.
            probe = """import os,socket,sys
if not all(os.readlink('/proc/self/ns/'+kind) != parent
           for kind,parent in zip(('net','mnt'),sys.argv[1:])):
    sys.exit(1)
if {name for _,name in socket.if_nameindex()} - {'lo'}:
    sys.exit(1)
if not os.statvfs('/').f_flag & os.ST_RDONLY:
    sys.exit(1)
print('isolated')
"""
            result = subprocess.run(
                ROOT
                + [
                    "--size",
                    str(MIB),
                    "--tmpfs",
                    "/work",
                    *INNER,
                    "/usr/bin/python3",
                    "-I",
                    "-S",
                    "-c",
                    probe,
                    os.readlink("/proc/self/ns/net"),
                    os.readlink("/proc/self/ns/mnt"),
                ],
                check=False,
                capture_output=True,
                timeout=5,
            )
            supported = result.returncode == 0 and result.stdout.strip() == b"isolated"
        except (OSError, subprocess.SubprocessError):
            supported = False
    return {
        "run": supported,
        "preview": bool(
            supported and driver() and Path("/usr/lib/chromium/chromium").exists()
        ),
    }


def command(folder, options):
    path = Path(folder)
    (path / "options").write_text(encode(options))
    cmd = ROOT + [
        "--new-session",
        "--ro-bind",
        str(path / "source"),
        "/source",
        "--ro-bind",
        str(path / "options"),
        "/options",
        "--size",
        str(128 * MIB),
        "--tmpfs",
        "/work",
        "--ro-bind",
        str(HERE / "devchild.py"),
        "/child.py",
    ]
    if options["kind"] == "preview":
        cmd += [
            "--ro-bind",
            str(driver()),
            "/driver",
            "--ro-bind",
            str((driver() / "node").resolve()),
            "/node",
            "--ro-bind",
            str(HERE / "web/devbrowser.js"),
            "/browser.js",
        ]
    return cmd + ["/usr/bin/python3", "-I", "-S", "/child.py"]


def profile(db, d, authorize):
    kind, argv = d["kind"], d["argv"]
    require(
        kind in ("test", "preview")
        and isinstance(argv, list)
        and 1 <= len(argv) <= 64
        and all(isinstance(x, str) and x.isprintable() and len(x) <= 512 for x in argv)
        and re.fullmatch(r"[a-zA-Z0-9_.+-]+", argv[0]),
        "Use an executable name and plain arguments.",
    )
    with write(db):
        authorize()
        guard(db, d["revision"])
        key = digest(encode([kind, argv]).encode())
        n = db.execute(
            "INSERT INTO dev_profiles(kind,argv,digest) VALUES(?,?,?)",
            (kind, encode(argv), key),
        ).lastrowid
        event(db, "develop.profile", number=n)
    return n


class Job:
    def __init__(self, s, n, lease, kind, rev, tree, options, worker):
        self.session = s
        self.id = n
        self.lease = lease
        self.kind = kind
        self.revision = rev
        self.tree = tree
        self.options = options
        self.worker = worker
        self.started = time.monotonic()
        self.proc = None
        self.done = threading.Event()
        self.lock = threading.Lock()
        self.state = "running"
        self.reason = None
        self.output = ""
        self.frame = {}
        self.changes = None
        self.pending = None
        self.decoder = codecs.getincrementaldecoder("utf-8")("replace")

    def stop(self, reason="cancelled"):
        self.reason = reason
        if self.proc and self.proc.poll() is None:
            self.proc.kill()

    def valid(self, db):
        access.local(db, SimpleNamespace(command="workspace"))
        cfg = config(db)
        operations.check_stop(db, self.worker)
        require(
            enabled("run")
            and enabled("inspect")
            and (self.kind == "test" or enabled(self.kind))
            and (
                self.state != "running"
                or db.execute(
                    "SELECT 1 FROM dev_runs WHERE id=? AND state='running'", (self.id,)
                ).fetchone()
            )
            and online(db)
            and cfg["lease"] == self.lease
            and not cfg["recovery"]
            and self.session.expires > time.monotonic()
            and not self.reason,
            "Runner revoked.",
        )

    def watch(self):
        try:
            with closing(connect()) as db:
                while self.state == "running":
                    self.valid(db)
                    if time.monotonic() - self.started > (
                        120 if self.kind == "test" else 600
                    ):
                        self.stop("timeout")
                        return
                    time.sleep(0.35)
        except Exception:  # noqa: BLE001 - revoke jobs even on unexpected supervisor errors
            self.stop(self.reason or "interrupted")

    def read(self, db):
        stream = self.proc.stdout
        if self.kind == "test":
            while data := stream.read1(16384):
                self.output = (self.output + self.decoder.decode(data))[-MIB:]
            return
        while line := stream.readline(50 * MIB):
            msg = json.loads(line)
            if "screen" in msg:
                self.output = (
                    self.output + self.decoder.decode(base64.b64decode(msg["screen"]))
                )[-262144:]
            elif "files" in msg:
                files = msg["files"]
                validate(files)
                changes = {p: None for p in self.tree.keys() - files.keys()}
                for p, (mode, raw) in files.items():
                    body = base64.b64decode(raw, validate=True)
                    if self.tree.get(p) != [mode, digest(body)]:
                        changes[p] = (mode, body)
                self.changes = changes
            elif "error" in msg:
                self.output += msg["error"]
                self.pending = None
            elif "frame" in msg:
                if len(msg["route"]) > 300 or sensitive(unquote(msg["route"])):
                    msg["route"] = "/[private]"
                self.frame = msg
                self.pending = None
            elif "element" in msg and msg["selected"] == self.frame.get("seq"):
                element = msg["element"]
                if element:
                    # DOM-derived values remain untrusted even inside an isolated browser.
                    bounds = element["bounds"]
                    require(
                        len(bounds) == 4
                        and all(type(x) is int and abs(x) < 1000000 for x in bounds),
                        "Invalid element geometry.",
                    )
                    safe = {"bounds": bounds}
                    for field in ("tag", "role", "selector", "label"):
                        value = element.get(field)
                        if (
                            isinstance(value, str)
                            and value.isprintable()
                            and len(value) <= 128
                            and not sensitive(unquote(value))
                        ):
                            safe[field] = value
                    scroll = element.get("scroll", [])
                    if len(scroll) == 2 and all(
                        type(v) in (int, float) and abs(v) < 1000000 for v in scroll
                    ):
                        safe["scroll"] = scroll
                    element = safe
                self.frame = {
                    **self.frame,
                    "element": element,
                    "selection": msg.get("selection"),
                }
                self.pending = None

    def run(self):
        code = None
        state = "interrupted"
        try:
            with (
                closing(connect()) as db,
                tempfile.TemporaryDirectory(dir=home()) as folder,
            ):
                src = Path(folder) / "source"
                src.mkdir()
                for path, (mode, key) in self.tree.items():
                    target = src / path
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_bytes(blob(db, key))
                    target.chmod(int(mode[-3:], 8))
                self.valid(db)
                with subprocess.Popen(
                    command(folder, self.options),
                    stdin=subprocess.PIPE,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT
                    if self.kind == "test"
                    else subprocess.DEVNULL,
                    env={"PATH": "/usr/bin:/bin"},
                    start_new_session=True,
                ) as proc:
                    self.proc = proc
                    try:
                        if self.reason:
                            proc.kill()
                        if self.kind == "test":
                            proc.stdin.close()
                        self.read(db)
                        code = proc.wait(timeout=3)
                    finally:
                        if proc.poll() is None:
                            proc.kill()
                self.valid(db)
                state = "passed" if code == 0 else "failed"
                if self.kind != "test" and code == 0:
                    state = "finished"
        except Exception:  # noqa: BLE001 - revoke jobs even on unexpected supervisor errors
            self.output += "\nRunner unavailable or interrupted."
        finally:
            self.state = self.reason or state
            try:
                with closing(connect()) as db, write(db, admin=True):
                    if db.execute(
                        "SELECT 1 FROM dev_runs WHERE id=? AND state='revoked'",
                        (self.id,),
                    ).fetchone():
                        self.state = "interrupted"
                        self.reason = "interrupted"
                    db.execute(
                        "UPDATE dev_runs SET state=?,elapsed=?,code=?,output=? WHERE id=? AND state IN ('running','revoked')",
                        (
                            self.state,
                            time.monotonic() - self.started,
                            code,
                            self.safe_output() if self.kind == "test" else None,
                            self.id,
                        ),
                    )
                    event(db, "develop." + self.state, number=self.id)
            finally:
                if self.kind == "test" or self.reason:
                    self.session.jobs.pop(self.id, None)
                self.done.set()

    def safe_output(self):
        out = self.output
        if self.kind == "terminal":
            return out
        return ("[earlier output truncated]\n" if len(out) >= MIB else "") + "\n".join(
            "[redacted]" if sensitive(x) else x for x in out.splitlines()
        )

    def send(self, msg):
        require(self.proc and self.proc.poll() is None, "Runner is not ready.")
        if self.kind == "terminal":
            if "resize" in msg:
                size = msg["resize"]
                require(
                    len(size) == 2
                    and all(type(x) is int and 1 <= x <= 400 for x in size),
                    "Invalid size.",
                )
                data = {"resize": size}
            else:
                require(
                    isinstance(msg["keys"], str) and len(msg["keys"].encode()) <= 4096,
                    "Input too large.",
                )
                data = {"keys": msg["keys"]}
        else:
            require(
                self.kind == "preview" and msg["seq"] == self.frame.get("seq"),
                "Preview changed.",
            )
            t = msg["type"]
            require(
                t in ("click", "inspect", "key", "wheel", "refresh"), "Invalid input."
            )
            data = {"type": t, "seq": msg["seq"]}
            if t in ("click", "inspect"):
                require(
                    0 <= msg["x"] < self.options["width"]
                    and 0 <= msg["y"] < self.options["height"],
                    "Outside frame.",
                )
                data.update(x=int(msg["x"]), y=int(msg["y"]))
            if t == "key":
                require(
                    isinstance(msg["key"], str) and len(msg["key"]) <= 20,
                    "Invalid key.",
                )
                data["key"] = msg["key"]
            if t == "wheel":
                data["delta"] = max(-1000, min(1000, int(msg["delta"])))
        with self.lock:
            if self.kind == "preview":
                require(
                    self.pending is None and data["seq"] == self.frame.get("seq"),
                    "Wait for the new frame.",
                )
                self.pending = data["seq"]
            self.proc.stdin.write((encode(data) + "\n").encode())
            self.proc.stdin.flush()


def reviewed(s, d):
    job = s.jobs.get(d["run"])
    require(
        job
        and not job.reason
        and job.revision == d["revision"]
        and job.kind == "terminal"
        and job.state in ("finished", "failed")
        and job.changes,
        "No reviewed changes.",
    )
    require(
        set(d["paths"]) <= job.changes.keys() and d["paths"], "Select changed files."
    )
    require(enabled("run") and enabled("terminal"), "Terminal disabled.")
    return {p: job.changes[p] for p in d["paths"]}


def action(db, s, d, authorize):
    op, n = d["op"], d["revision"]
    if op == "revoke":
        require(enabled("run"), "Execution disabled.")
        with write(db):
            authorize()
            guard(db, n)
            require(
                db.execute(
                    "DELETE FROM dev_profiles WHERE id=? AND digest=?",
                    (d["profile"], d["digest"]),
                ).rowcount,
                "Command changed.",
            )
            db.execute(
                "UPDATE dev_runs SET profile=NULL, state=CASE WHEN state='running' THEN 'revoked' ELSE state END WHERE profile=?",
                (d["profile"],),
            )
            event(db, "develop.revoke", number=d["profile"])
        return
    if op == "profile":
        require(
            enabled("run") and (d["kind"] == "test" or enabled("preview")),
            "Profile disabled.",
        )
        return profile(db, d, authorize)
    if op in ("poll", "input", "close"):
        job = s.jobs.get(d["run"])
        require(job and job.revision == n, "Runner closed.")
        if op == "close":
            if job.state == "running":
                job.stop()
            job.done.wait(2)
            s.jobs.pop(job.id, None)
            return
        job.valid(db)
        if op == "input":
            return job.send(d["input"])
        frame = job.frame.copy()
        frame["busy"] = job.pending is not None
        if d.get("seq") == frame.get("seq"):
            frame.pop("frame", None)
        return dict(
            state=job.state,
            output=job.safe_output(),
            **frame,
            changes={
                p: ("delete" if not item else f"{item[0]} · {len(item[1])} bytes")
                for p, item in (job.changes or {}).items()
            },
        )
    require(
        op in ("terminal", "test", "preview")
        and enabled("run")
        and (op == "test" or enabled(op)),
        "Runner disabled.",
    )
    require(
        len(s.jobs) < 4 and capabilities()["preview" if op == "preview" else "run"],
        "Runner full or missing Bubblewrap / Chromium / Playwright.",
    )
    source, tree = revision(db, n)
    profile_id = None
    argv = ["bash", "--noprofile", "--norc", "-i"]
    if op != "terminal":
        r = db.execute(
            "SELECT * FROM dev_profiles WHERE id=? AND kind=?", (d["profile"], op)
        ).fetchone()
        require(r and r["digest"] == d["digest"], "Recheck approved command.")
        profile_id = r["id"]
        argv = json.loads(r["argv"])
        require(digest(encode([op, argv]).encode()) == r["digest"], "Profile changed.")
    options = {"kind": op, "argv": INNER + argv}
    if op == "preview":
        route = d.get("route", "/")
        w, h = d["width"], d["height"]
        require(
            re.fullmatch(r"/[A-Za-z0-9_./~-]{0,300}", route)
            and not route.startswith("//")
            and type(w) is int
            and type(h) is int
            and 240 <= w <= 1920
            and 240 <= h <= 1440,
            "Invalid route or dimensions.",
        )
        options.update(route=route, width=w, height=h, capture=bool(d.get("capture")))
    cfg = config(db)
    with write(db, lease=cfg["lease"]):
        authorize()
        require(
            db.execute(
                "SELECT count(*) FROM dev_runs WHERE state IN ('running','revoked')"
            ).fetchone()[0]
            < 4,
            "Four project jobs already running.",
        )
        operations.check_stop(db, source.get("worker"))
        if profile_id:
            require(
                db.execute(
                    "SELECT 1 FROM dev_profiles WHERE id=? AND digest=?",
                    (profile_id, d["digest"]),
                ).fetchone(),
                "Command revoked.",
            )
        if op == "terminal":
            guard(db, n)
        run = db.execute(
            "INSERT INTO dev_runs(revision,profile,kind,state,environment) VALUES(?,?,?,'running',?)",
            (n, profile_id, op, digest(encode(options).encode())),
        ).lastrowid
        event(db, "develop." + op, number=run)
    job = Job(s, run, cfg["lease"], op, n, tree, options, source.get("worker"))
    s.jobs[run] = job
    threading.Thread(target=job.watch, daemon=True).start()
    threading.Thread(target=job.run, daemon=True).start()
    return run
