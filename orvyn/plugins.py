"""Protocol v1. Extensions are bounded data programs, never imported Python."""

import hashlib
import http.client
import ipaddress
import json
import re
import socket
import ssl
import time
from urllib.parse import urlsplit

from . import git, operations, policy, scheduler
from .store import Problem, config, event, require, unique_fields, write

PERMISSIONS = {"repository", "files", "network", "notifications"}
FIELDS = {"api", "name", "version", "permissions", "on", "metric", "minimum"}
METRICS = {"tasks", "done", "blocked", "file-lines"}


def validate(spec):
    require(
        isinstance(spec, dict)
        and set(spec) == FIELDS
        and type(spec["api"]) == int
        and spec["api"] == 1,
        "Require a version 1 plugin manifest.",
    )
    require(
        isinstance(spec["name"], str)
        and re.fullmatch("[a-z][a-z0-9-]{0,39}", spec["name"])
        and isinstance(spec["version"], str)
        and re.fullmatch(r"[0-9]{1,5}\.[0-9]{1,5}\.[0-9]{1,5}", spec["version"]),
        "Invalid plugin name or version.",
    )
    p = spec["permissions"]
    require(
        isinstance(p, dict)
        and set(p) == PERMISSIONS
        and type(p["repository"]) == bool
        and all(
            type(p[k]) == list
            and len(p[k]) <= 8
            and all(isinstance(x, str) for x in p[k])
            and len(set(p[k])) == len(p[k])
            for k in ("files", "network", "notifications")
        ),
        "Declare exact permissions.",
    )
    require(
        spec["on"] in ("manual", "completion")
        and isinstance(spec["metric"], str)
        and spec["metric"] in METRICS
        and type(spec["minimum"]) == int
        and 0 <= spec["minimum"] <= 10**7,
        "Invalid trigger or metric.",
    )
    require(
        p["repository"] and bool(p["files"]) == (spec["metric"] == "file-lines"),
        "Grant project access and only the files required by this metric.",
    )
    for name in p["files"]:
        require(
            scheduler.path(name) == name
            and not re.search(
                r"(^|/)\.|secret|token|password|credential|\.key|\.pem|id_rsa|id_ed25519",
                name,
                re.IGNORECASE,
            ),
            "Unsafe project path.",
        )
    require(
        set(p["notifications"]) <= {"terminal", "dashboard"} and len(p["network"]) <= 1,
        "Only local inboxes and one HTTPS endpoint are supported.",
    )
    for url in p["network"]:
        require(not policy.isolated, "Offline projects reject network plugins.")
        require(
            re.fullmatch(r"https://[a-z0-9.-]+\.[a-z]{2,}/[a-z0-9/_-]{0,120}", url),
            "Use a public credential-free HTTPS path.",
        )


def measure(db, spec):
    metric = spec["metric"]
    if metric != "file-lines":
        rows = scheduler.board(db)
        return sum(
            metric == "tasks"
            or t["group"] == "blocked"
            and metric == "blocked"
            or t["state"] == "done"
            and metric == "done"
            for t in rows
        )
    cfg = config(db)
    repo = cfg["repo"]
    require(git.remote_id(repo) == cfg["remote"], "Plugin project changed.")
    sha = git.git(
        repo,
        "rev-parse",
        "--verify",
        "refs/heads/" + cfg["target"] + "^{commit}",
        local_only=True,
    )
    total = 0
    for path in spec["permissions"]["files"]:
        raw = git.git(
            repo,
            "ls-tree",
            "-lz",
            "--full-tree",
            sha,
            "--",
            path,
            raw=True,
            local_only=True,
        )
        header, _, filename = raw.partition(b"\t")
        entry = header.split()
        require(
            filename == path.encode() + b"\0"
            and len(entry) == 4
            and entry[0] in (b"100644", b"100755")
            and entry[1] == b"blob"
            and int(entry[3]) <= 65536,
            "Missing or unsupported file.",
        )
        total += len(
            git.git(
                repo,
                "cat-file",
                "blob",
                entry[2].decode("ascii"),
                raw=True,
                local_only=True,
            )
            .decode()
            .splitlines()
        )
    return total


class PluginConnection(http.client.HTTPSConnection):
    """Resolve once and connect to the inspected address with hostname verification."""

    def connect(self):
        require(not policy.isolated, "Network plugin denied.")
        addresses = socket.getaddrinfo(self.host, 443, type=socket.SOCK_STREAM)
        require(addresses, "Plugin destination unavailable.")
        for _, _, _, _, addr in addresses:
            ip = ipaddress.ip_address(addr[0])
            require(
                ip.is_global and not ip.is_multicast and not ip.is_reserved,
                "Plugin destinations must use public addresses.",
            )
        context = ssl.create_default_context()
        for family, kind, protocol, _, addr in addresses:
            with socket.socket(family, kind, protocol) as sock:
                sock.settimeout(self.timeout)
                try:
                    sock.connect(addr)
                except OSError:
                    continue
                self.sock = context.wrap_socket(sock, server_hostname=self.host)
                return
        raise Problem("Plugin destination unreachable.")


def post(url, payload):
    require(not policy.isolated, "Network plugin denied.")
    dest = urlsplit(url)
    conn = PluginConnection(dest.hostname, timeout=5)
    try:
        conn.request(
            "POST", dest.path, json.dumps(payload), {"Content-Type": "application/json"}
        )
        require(200 <= conn.getresponse().status < 300, "Delivery failed.")
    finally:
        conn.close()


def run(db, row, *, automatic=False):
    name, digest = row["name"], row["digest"]
    try:
        from .connect.packages import trusted

        trusted(db, digest)
        spec = json.loads(row["manifest"], object_pairs_hook=unique_fields)
        validate(spec)
        require(
            hashlib.sha256(row["manifest"].encode()).hexdigest() == digest
            and spec["name"] == name,
            "Plugin changed.",
        )
        if automatic and spec["on"] != "completion":
            return None
        value = measure(db, spec)
        payload = {"api": 1, "plugin": name, "metric": spec["metric"], "value": value}
        matched = value >= spec["minimum"]
        with write(db):
            require(not operations.stopped(db), "Global stop.")
            require(
                db.execute(
                    "SELECT 1 FROM plugins WHERE name=? AND digest=? AND enabled=1",
                    (name, digest),
                ).fetchone(),
                "Grant revoked.",
            )
            if matched:
                from .reporting import enabled

                for channel in spec["permissions"]["notifications"]:
                    if enabled(db, channel, "completion"):
                        db.execute(
                            """INSERT INTO notices(channel,topic,ref,created,count,state)
                           VALUES(?,'completion',?,?,1,'visible')""",
                            (
                                channel,
                                f"Plugin {name} · {spec['metric']} {value}",
                                int(time.time()),
                            ),
                        )
            event(db, "plugin.ran", plugin=name, count=value)
        if matched:
            for url in spec["permissions"]["network"]:
                with write(db):
                    operations.check_stop(db)
                    require(
                        db.execute(
                            "SELECT 1 FROM plugins WHERE name=? AND digest=? AND enabled=1",
                            (name, digest),
                        ).fetchone(),
                        "Grant revoked.",
                    )
                from .connect import adapters

                adapters.online(db)
                require(adapters.enabled("WRITES"), "External writes disabled.")
                post(url, payload)
        return json.dumps(dict(payload, matched=matched))
    except Exception as exc:  # noqa: BLE001 - disable this plugin, preserve hub
        # No diagnostic data from the project or network crosses the plugin boundary.
        with write(db, admin=True):
            db.execute(
                "UPDATE plugins SET enabled=0,failure=? WHERE name=? AND digest=?",
                (type(exc).__name__, name, digest),
            )
            event(db, "plugin.disabled", plugin=name, state="failed")
        raise Problem(
            "Plugin failed and was disabled. Review configuration before reinstalling."
        ) from None


def command(db, a):
    if a.action in ("inspect", "install"):
        require(
            a.manifest.is_file() and a.manifest.stat().st_size <= 16384,
            "Expected a small JSON manifest.",
        )
        raw = a.manifest.read_bytes()
        spec = json.loads(raw.decode(), object_pairs_hook=unique_fields)
        validate(spec)
        digest = hashlib.sha256(raw).hexdigest()
        if a.action == "inspect":
            return json.dumps({"sha256": digest, "requested": spec}, indent=2)
        require(a.approve == digest, "Review and approve this exact manifest.")
        with write(db):
            require(
                not operations.setting(db, "cx_signer_plugin_" + spec["name"]),
                "Use Connect to verify the pinned publisher.",
            )
            db.execute(
                "INSERT OR REPLACE INTO plugins VALUES(?,?,?,1,NULL)",
                (spec["name"], digest, raw.decode()),
            )
            operations.save(
                db,
                "cursor_" + spec["name"],
                db.execute("SELECT coalesce(max(seq),0) FROM events").fetchone()[0],
            )
            event(db, "plugin.approved", plugin=spec["name"], sha=digest)
        return "Plugin permissions granted to " + digest
    if a.action == "list":
        return json.dumps(
            [dict(row) for row in db.execute("SELECT * FROM plugins ORDER BY name")],
            indent=2,
        )
    if a.action == "disable":
        with write(db, admin=True):
            require(
                db.execute(
                    "UPDATE plugins SET enabled=0 WHERE name=?", (a.name,)
                ).rowcount,
                "Unknown plugin.",
            )
            event(db, "plugin.disabled", plugin=a.name)
        return "Plugin disabled."
    with write(db):
        operations.check_stop(db)
        row = db.execute(
            "SELECT * FROM plugins WHERE enabled=1 AND name=?", (a.name,)
        ).fetchone()
        require(row, "Unknown or disabled plugin.")
    return run(db, row)


def process(db):
    if config(db)["recovery"] or operations.stopped(db):
        return
    latest = db.execute(
        "SELECT max(seq) FROM events WHERE action='completed'"
    ).fetchone()[0]
    if not latest:
        return
    for row in db.execute("SELECT * FROM plugins WHERE enabled=1").fetchall():
        key = "cursor_" + row["name"]
        if latest <= operations.setting(db, key, 0):
            continue
        # Claim before delivery. Never repeat an ambiguous external notification.
        with write(db):
            if operations.stopped(db) or latest <= operations.setting(db, key, 0):
                continue
            if not db.execute(
                "SELECT 1 FROM plugins WHERE name=? AND enabled=1 AND digest=?",
                (row["name"], row["digest"]),
            ).fetchone():
                continue
            operations.save(db, key, latest)
        try:
            run(db, row, automatic=True)
        except Problem:
            continue
