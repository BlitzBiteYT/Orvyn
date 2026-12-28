"""Offline verification of raw GitHub issues.labeled delivery envelopes."""

import hashlib
import hmac
import json
from datetime import datetime

from ..store import require, unique_fields, write
from . import adapters, library, service


def ingest(db, alias, delivery, signature, raw):
    service.guard(db)
    adapters.online(db)
    row = service.connection(db, alias)
    version = row["version"]
    credentials = adapters.unlock(db, row)
    secret = credentials.get("webhook", "")
    require(
        isinstance(raw, bytes) and 0 < len(raw) <= 65536 and len(secret) >= 20,
        "Use a bounded event and private webhook secret.",
    )
    expected = "sha256=" + hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()
    require(hmac.compare_digest(expected, signature), "Invalid GitHub signature.")
    data = json.loads(raw, object_pairs_hook=unique_fields)
    issue = data["issue"]
    stamp = datetime.fromisoformat(issue["updated_at"].replace("Z", "+00:00"))
    require(
        stamp.tzinfo
        and -30 <= service.now() - stamp.timestamp() <= 300
        and data["action"] == "labeled"
        and data["label"]["name"] == "bug"
        and "pull_request" not in issue
        and data["sender"]["type"] == "User",
        "Expected a fresh bug label from a human.",
    )
    repo = data["repository"]
    require(
        type(repo["id"]) is int
        and type(issue["id"]) is int
        and type(issue["number"]) is int
        and issue["number"] > 0,
        "Missing stable identifiers.",
    )
    with write(db):
        service.guard(db)
        adapters.online(db)
        require(adapters.enabled("RULES"), "Rules disabled.")
        row, level = service.grant(db, alias, "M01", "github.issue.read")
        require(
            row["version"] == version
            and credentials.get("repository_id") == repo["id"]
            and credentials.get("expires", service.now() + 60) > service.now()
            and level == "read"
            and row["provider"] == "github"
            and row["resource"] == repo["full_name"],
            "Select a matching GitHub read grant.",
        )
        require(
            db.execute(
                "SELECT 1 FROM cx_rules WHERE enabled=1 AND json_extract(body,'$.trigger')='github.issue.labeled' AND json_extract(body,'$.source')=?",
                (alias,),
            ).fetchone(),
            "Enable a rule for this GitHub connection.",
        )
        keys = [
            library.key(["github", row["identity"], library.label(delivery)]),
            library.key(
                [
                    "github.issue.labeled",
                    repo["id"],
                    issue["id"],
                    "bug",
                    int(stamp.timestamp()),
                ]
            ),
        ]
        if any(
            db.execute("SELECT 1 FROM cx_seen WHERE id=?", (k,)).fetchone()
            for k in keys
        ):
            return {"duplicate": True}
        db.executemany(
            "INSERT INTO cx_seen VALUES(?,?)", [(k, service.now()) for k in keys]
        )
        service.trigger(
            db, "github.issue.labeled", keys[1], alias=alias, number=issue["number"]
        )
        service.log(db, "github.issue.labeled", keys[1])
        return {"duplicate": False, "issue": issue["number"]}


def receiver(db, alias, port):
    """Bind one alias and one hub lease to a loopback-only HTTP receiver."""
    from http.server import BaseHTTPRequestHandler, HTTPServer

    from ..store import config

    adapters.online(db)
    service.guard(db)
    version = service.connection(db, alias)["version"]
    lease = config(db)["lease"]
    require(adapters.enabled("RULES"), "Rules disabled.")

    class Handler(BaseHTTPRequestHandler):
        def setup(self):
            super().setup()
            self.connection.settimeout(3)

        def log_message(self, *args):
            pass

        def do_POST(self):
            try:
                require(
                    self.path == "/github"
                    and not self.headers.get_all("Transfer-Encoding")
                    and all(
                        len(self.headers.get_all(k, [])) == 1
                        for k in (
                            "Content-Length",
                            "X-GitHub-Event",
                            "X-GitHub-Delivery",
                            "X-Hub-Signature-256",
                        )
                    )
                    and self.headers["X-GitHub-Event"] == "issues",
                    "Invalid delivery.",
                )
                size = int(self.headers["Content-Length"])
                require(0 < size <= 65536, "Invalid size.")
                raw = self.rfile.read(size)
                require(
                    len(raw) == size
                    and config(db)["lease"] == lease
                    and service.connection(db, alias)["version"] == version,
                    "Restart receiver.",
                )
                ingest(
                    db,
                    alias,
                    self.headers["X-GitHub-Delivery"],
                    self.headers["X-Hub-Signature-256"],
                    raw,
                )
            except Exception:  # noqa: BLE001 - never disclose request or vault details
                self.send_response(400)
            else:
                self.send_response(204)
            self.end_headers()

    return HTTPServer(("127.0.0.1", port), Handler)
