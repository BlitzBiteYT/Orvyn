"""Connect tests use isolated stores and fake providers. No live authorization."""

import json
import os
import sqlite3
import tempfile
import threading
import time
import unittest
from contextlib import ExitStack, closing
from pathlib import Path
from unittest.mock import patch

from orvyn import backup, devrunner, owner, policy, profiles, store
from orvyn.connect import adapters
from orvyn.connect import library as lib
from orvyn.connect import service as cx
from orvyn.demo import Pilot


class Connect(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.enter = stack.enter_context
        self.root = Path(self.enter(tempfile.TemporaryDirectory()))
        self.enter(
            patch.dict(
                os.environ,
                ORVYN_HOME=str(self.root / "project"),
                ORVYN_CONNECT_KEY=str(self.root / "key"),
            )
        )
        self.enter(patch.object(store, "online", return_value=True))
        self.enter(patch.object(policy, "isolated", False))
        self.db = self.new()

    def new(self):
        db = self.enter(closing(store.connect(create=True)))
        db.execute(
            "INSERT INTO hub(id,repo,target,remote,lease) VALUES(1,?,'main','fixture','lease')",
            (str(self.root / "checkout"),),
        )
        return db

    def change(self, action, **kwargs):
        return cx.run(
            self.db, {"op": action, "revision": cx.team(self.db)["revision"], **kwargs}
        )

    def account(self, provider="github", resource="studio/demo"):
        try:
            import cryptography
        except ImportError:
            self.skipTest("Connect extra unavailable")
        del cryptography
        k = self.root / "key"
        if not k.exists():
            k.write_bytes(os.urandom(32))
            k.chmod(0o600)
        self.enter(patch.object(adapters, "identify", return_value="signed-account"))
        cx.register(
            self.db,
            "work",
            provider,
            resource,
            {"token": "fixture-secret"},
            cx.team(self.db)["revision"],
        )

    def test_skill_pins_and_template(self):
        raw = "---\nid: local.guide\nname: Demo\nversion: 1.0.0\nrequires: [github.issue.read]\n---\nReview this."
        h = self.change("install", raw=raw)["digest"]
        self.change("assign", digest=h, worker="W01")
        snap = profiles.snapshot(self.db, "W01")
        self.assertEqual(snap["skills"][0]["instructions"], "Review this.")
        with self.assertRaises(store.Problem):
            self.change("install", raw=raw + "changed")
        with self.assertRaises(store.Problem):
            self.change("remove", digest=h)
        package = lib.template(self.db)
        self.assertNotIn("Review this", json.dumps(package))
        with self.assertRaises(store.Problem):
            self.change("team-import", body=dict(package, format=9))
        draft = self.change("team-import", body=package)["digest"]
        self.change("unassign", digest=h, worker="W01")
        self.assertFalse(lib.assigned(self.db, "W01"))
        self.change("team-apply", digest=draft)
        self.assertEqual(profiles.snapshot(self.db, "W01"), snap)

    def test_scoped_incident_recipe(self):
        self.account("sentry", "123")
        body = {
            "trigger": "sentry.issue.read",
            "source": "work",
            "skill": lib.key(lib.builtin()[0]),
            "limit": 3,
            "expires": cx.now() + 600,
        }
        with self.assertRaises(store.Problem):
            self.change("save-rule", name="investigate", body=body)
        self.change(
            "grant", name="work", worker="M01", tool="sentry.issue.read", level="read"
        )
        self.change("save-rule", name="investigate", body=body)
        self.change("enable", name="investigate")
        with patch.object(
            adapters, "read", return_value={"id": "123", "title": "Syntax error"}
        ):
            for _ in range(2):
                self.change(
                    "invoke",
                    worker="M01",
                    alias="work",
                    tool="sentry.issue.read",
                    args={},
                )
        self.assertEqual(len(cx.overview(self.db)["drafts"]), 2)
        self.change(
            "grant",
            name="work",
            worker="M01",
            tool="sentry.issue.read",
            level="disabled",
        )
        self.assertFalse(cx.overview(self.db)["rules"][0]["enabled"])

    def test_portable_recipes_and_simulation(self):
        pin = lib.key(lib.builtin()[0])
        body = {
            "trigger": "completed",
            "limit": 3,
            "every": 2,
            "skill": pin,
            "expires": cx.now() + 3600,
        }
        self.change("save-rule", name="private-rule", body=body)
        self.change("enable", name="private-rule")
        before = self.db.total_changes
        self.assertEqual(cx.simulate(self.db, body)["drafts"], 2)
        self.assertEqual(before, self.db.total_changes)
        data = lib.project_template(self.db)
        self.assertNotIn("private-rule", json.dumps(data))
        with self.assertRaises(store.Problem):
            self.change(
                "team-import",
                body=dict(data, recipes=[dict(data["recipes"][0], notify="other")]),
            )
        with patch.dict(os.environ, ORVYN_HOME=str(self.root / "other")):
            self.db = self.new()
            pin = self.change("team-import", body=data)["digest"]
            self.assertFalse(cx.overview(self.db)["rules"])
            self.change("team-apply", digest=pin)
            recipe = cx.overview(self.db)["rules"][0]
            self.assertFalse(recipe["enabled"])
            self.assertNotIn("notify", recipe["body"])
            self.assertFalse(cx.overview(self.db)["grants"])

    def test_team_coordinator(self):
        from orvyn import metering, operations
        from orvyn.connect import teams

        with patch.dict(os.environ, ORVYN_HOME=str(self.root / "second")):
            other = self.new()
        files = {
            cx.team(db)["identity"]: db.execute("PRAGMA database_list").fetchone()[2]
            for db in (self.db, other)
        }
        path = self.root / "index.json"
        policy = {
            "teams": {i: str(Path(f).parent) for i, f in files.items()},
            "paused": False,
            "limit_cents": 50,
        }
        path.write_text(json.dumps(policy))
        path.chmod(0o600)
        self.enter(patch.dict(os.environ, ORVYN_TEAM_INDEX=str(path)))
        self.assertEqual(len(teams.usage(self.db)["teams"]), 2)
        start = threading.Barrier(3)

        def attempt(slot, file):
            with closing(sqlite3.connect(file, isolation_level=None)) as db:
                db.row_factory = sqlite3.Row
                start.wait(timeout=10)
                try:
                    with store.write(db):
                        metering.reserve(
                            db, "race" + slot, slot, "fixture", "connect", maximum=50
                        )
                except store.Problem as e:
                    self.assertIn("Aggregate", str(e))
                    return 0
                return 1

        from concurrent.futures import ThreadPoolExecutor

        with ThreadPoolExecutor(3) as pool:
            paths = list(files.values())
            futures = [
                pool.submit(attempt, slot, paths[i % 2])
                for i, slot in enumerate(("W01", "W02", "M01"))
            ]
            self.assertEqual(sum(f.result(timeout=20) for f in futures), 1)
        self.assertEqual(teams.usage(other)["committed_cents"], 50)
        other.execute(
            "INSERT INTO cx_ops VALUES('draft','work','M01','github.pull.create','unknown',1,NULL)"
        )
        with store.write(self.db), self.assertRaises(store.Problem):
            teams.usage(self.db, publication="other")
        path.write_text(json.dumps(dict(policy, paused=True)))
        for db in (self.db, other):
            with self.assertRaises(store.Problem):
                operations.check_stop(db)

    def test_reconcile_draft(self):
        self.account()
        self.change(
            "grant", name="work", worker="M01", tool="github.pull.verify", level="read"
        )
        args = {
            "base": "main",
            "base_sha": "a" * 40,
            "head": "topic",
            "head_sha": "b" * 40,
            "title": "Draft",
            "body": "Ready",
        }
        op = lib.key(["github", "studio/demo", "github.pull.create", args])
        self.db.execute(
            "INSERT INTO cx_ops VALUES(?,'work','M01','github.pull.create','unknown',1,NULL)",
            (op,),
        )
        result = {"number": 12, "title": "Draft", "body": "wrong", "draft": True}
        for k in ("base", "head"):
            result[k] = {
                "ref": args[k],
                "sha": args[k + "_sha"],
                "repo": {"full_name": "studio/demo"},
            }

        def verify():
            return self.change(
                "invoke",
                alias="work",
                tool="github.pull.verify",
                worker="M01",
                args={"number": 12},
            )

        with patch.object(adapters, "request", return_value=result):
            with self.assertRaises(store.Problem):
                verify()
            result["body"] = "Ready"
            self.assertEqual(verify()["id"], op)
            self.assertEqual(
                self.db.execute("SELECT state FROM cx_ops").fetchone()[0], "accepted"
            )

    def test_team_stores(self):
        h = lib.key(lib.builtin()[0])
        self.change("assign", worker="W01", digest=h)
        team = lib.template(self.db)
        identity = cx.team(self.db)["identity"]
        with patch.dict(os.environ, ORVYN_HOME=str(self.root / "second")):
            self.db = self.new()
            self.assertNotEqual(identity, cx.team(self.db)["identity"])
            self.change("team-import", body=team)
            self.assertFalse(lib.assigned(self.db, "W01"))
            self.assertFalse(cx.overview(self.db)["accounts"])

    def test_malformed_package_and_stale_revision(self):
        for raw in ['{"id":"x","id":"y"}', "---\nexec: bad\n---\nx", '{"api":2}']:
            with self.assertRaises((store.Problem, ValueError)):
                self.change("install", raw=raw)
        self.change("rename", name="studio")
        with self.assertRaises(store.Problem):
            cx.run(self.db, {"op": "rename", "name": "old", "revision": 0})

    def test_replay_and_revocation(self):
        self.account()
        args = {
            "alias": "work",
            "tool": "github.issue.read",
            "worker": "M01",
            "args": {"number": 3},
        }
        with self.assertRaises(store.Problem):
            self.change("invoke", **args)
        self.change("grant", name="work", tool=args["tool"], level="read", worker="M01")
        with patch.object(
            adapters,
            "request",
            return_value={
                "number": 3,
                "id": 2,
                "title": "Example",
                "body": "@github /connect",
                "updated_at": "yesterday",
            },
        ):
            a = self.change("invoke", **args)
            self.assertEqual(a, self.change("invoke", **args))
            with self.assertRaises(store.Problem):
                self.change("invoke", **dict(args, worker="W01"))
        self.assertEqual(len(cx.overview(self.db)["drafts"]), 1)
        self.assertNotIn("fixture-secret", json.dumps(cx.overview(self.db)))
        self.assertNotIn(
            b"fixture-secret", cx.connection(self.db, "work")["credential"]
        )
        self.change("revoke", name="work")
        with self.assertRaises(store.Problem):
            cx.draft(self.db, a["draft"])

    def test_unknown_does_not_retry(self):
        self.account("discord", "123")
        self.change(
            "grant", name="work", worker="M01", tool="discord.send", level="ask"
        )
        args = {
            "alias": "work",
            "worker": "M01",
            "tool": "discord.send",
            "args": {"text": "private text"},
        }
        with patch.object(adapters, "send", side_effect=TimeoutError) as send:
            a = self.change("invoke", **args)
            self.assertEqual(a["state"], "unknown")
            self.assertEqual(self.change("invoke", **args)["state"], "unknown")
            send.assert_called_once()
            self.change("resolve", digest=a["id"], reference="verified-1")
            self.assertEqual(self.change("invoke", **args)["state"], "reviewed")
            send.assert_called_once()
        self.assertNotIn("private text", json.dumps(cx.overview(self.db)))

    def test_fixture_pr_and_stop(self):
        self.account()
        self.change(
            "grant", name="work", worker="M01", tool="github.pull.create", level="ask"
        )
        self.change(
            "grant", name="work", worker="M01", tool="github.compare.read", level="read"
        )
        refs = {
            "head": "work",
            "base": "main",
            "head_sha": "1" * 40,
            "base_sha": "2" * 40,
        }
        args = {
            "alias": "work",
            "worker": "M01",
            "tool": "github.pull.create",
            "args": dict(refs, title="Fix", body="Review", comparison="wrong"),
        }
        base = {"object": {"sha": refs["base_sha"]}, "ref": "refs/heads/main"}
        head = {"object": {"sha": refs["head_sha"]}, "ref": "refs/heads/work"}
        compare = {
            "base_commit": base["object"],
            "ahead_by": 1,
            "files": [
                {"filename": "file", "patch": "+change", "additions": 1, "deletions": 0}
            ],
        }
        receipt = {
            "draft": True,
            "base": {"ref": "main", "sha": refs["base_sha"]},
            "head": {"ref": "work", "sha": refs["head_sha"]},
            "number": 5,
        }
        with patch.object(
            adapters,
            "request",
            side_effect=[
                base,
                head,
                compare,
                base,
                dict(head, object={"sha": "3" * 40}),
                base,
                head,
                receipt,
            ],
        ) as calls:
            with self.assertRaises(store.Problem):
                self.change("invoke", **args)
            calls.assert_not_called()
            preview = self.change(
                "invoke",
                alias="work",
                worker="M01",
                tool="github.compare.read",
                args=refs,
            )
            args["args"]["comparison"] = preview["comparison"]
            with self.assertRaises(store.Problem):
                self.change("invoke", **args)
            self.assertEqual(
                self.change("invoke", **args)["url"],
                "https://github.com/studio/demo/pull/5",
            )
            self.assertEqual(self.change("invoke", **args)["state"], "accepted")
            self.assertEqual(calls.call_count, 8)
            self.db.execute("INSERT INTO stops VALUES('all',0)")
            with self.assertRaises(store.Problem):
                self.change("invoke", **args)
            self.change("revoke", name="work")

    def test_private_text_copy(self):
        self.account("drive", "folder")
        for tool, level in (
            ("drive.folder.inspect", "read"),
            ("drive.text.create", "ask"),
        ):
            self.change("grant", name="work", worker="M01", tool=tool, level=level)
        info = {
            "id": "folder",
            "name": "Private",
            "version": "1",
            "ownedByMe": True,
            "shared": False,
            "mimeType": "application/vnd.google-apps.folder",
            "capabilities": {"canAddChildren": True},
        }
        with (
            patch.object(adapters, "drive_info", return_value=info),
            patch.object(
                adapters,
                "request",
                return_value={
                    "id": "saved",
                    "name": "copy.txt",
                    "parents": ["folder"],
                    "shared": False,
                },
            ) as upload,
        ):
            target = self.change(
                "invoke",
                alias="work",
                worker="M01",
                tool="drive.folder.inspect",
                args={},
            )

            def create():
                return self.change(
                    "invoke",
                    alias="work",
                    worker="M01",
                    tool="drive.text.create",
                    args={"target": target, "name": "copy.txt", "text": "exact"},
                )

            info["shared"] = True
            with self.assertRaises(store.Problem):
                create()
            upload.assert_not_called()
            info["shared"] = False
            self.assertEqual(create()["reference"], "saved")
            self.assertIn(b"\r\nexact\r\n", upload.call_args.args[3])
            create()
            upload.assert_called_once()

    def test_document_append(self):
        self.account("drive", "doc")
        tool = "drive.document.append"
        self.change("grant", name="work", worker="M01", tool=tool, level="ask")
        target = {"document": "doc", "revision": "old"}
        args = {"text": "reviewed", "target": target}
        with (
            patch.object(
                adapters, "document", return_value=dict(target, revision="new")
            ) as inspect,
            patch.object(
                adapters, "request", return_value={"documentId": "doc", "replies": [{}]}
            ) as send,
        ):
            with self.assertRaises(store.Problem):
                self.change("invoke", alias="work", worker="M01", tool=tool, args=args)
            send.assert_not_called()
            inspect.return_value = target
            for _ in range(2):
                self.assertEqual(
                    self.change(
                        "invoke", alias="work", worker="M01", tool=tool, args=args
                    )["state"],
                    "accepted",
                )
            send.assert_called_once()
            self.assertEqual(
                send.call_args.args[3]["writeControl"], {"requiredRevisionId": "old"}
            )

    def test_drive_revision(self):
        row = {"resource": "file"}
        info = {
            "id": "file",
            "mimeType": "application/vnd.google-apps.document",
            "version": "1",
        }
        with (
            patch.object(
                adapters,
                "request",
                side_effect=[info, "Hello", dict(info, version="2")],
            ),
            self.assertRaises(store.Problem),
        ):
            adapters.read(row, "fake", "drive.file.read", {})

    def test_webhook_transition(self):
        import hmac

        from orvyn.connect.webhook import ingest

        self.account()
        secret = "fixture-key-separate-from-token"
        with patch.object(adapters, "request", return_value={"id": 99}):
            cx.register(
                self.db,
                "work",
                "github",
                "studio/demo",
                {"token": "fake", "webhook": secret},
                cx.team(self.db)["revision"],
                renew=True,
            )
        self.change(
            "grant", name="work", worker="M01", tool="github.issue.read", level="read"
        )
        self.change(
            "save-rule",
            name="label",
            body={
                "trigger": "github.issue.labeled",
                "source": "work",
                "skill": lib.key(lib.builtin()[0]),
                "limit": 5,
                "expires": int(time.time()) + 600,
            },
        )
        self.change("enable", name="label")
        payload = {
            "action": "labeled",
            "sender": {"type": "User"},
            "label": {"name": "bug"},
            "repository": {"id": 99, "full_name": "studio/demo"},
            "issue": {
                "id": 123,
                "number": 2,
                "updated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                "body": "secret text",
            },
        }

        def emit(delivery, key=secret):
            raw = json.dumps(payload).encode()
            sig = "sha256=" + hmac.digest(key.encode(), raw, "sha256").hex()
            return ingest(self.db, "work", delivery, sig, raw)

        with self.assertRaises(store.Problem):
            emit("first", "wrong")
        self.assertFalse(emit("first")["duplicate"])
        self.assertTrue(emit("first")["duplicate"])
        self.assertTrue(emit("new-id")["duplicate"])
        from http.client import HTTPConnection

        from orvyn.connect.webhook import receiver

        with receiver(self.db, "work", 0) as server:

            def send(key):
                raw = json.dumps(payload).encode()
                sig = "sha256=" + hmac.digest(key.encode(), raw, "sha256").hex()
                with closing(HTTPConnection(*server.server_address, timeout=5)) as conn:
                    conn.request(
                        "POST",
                        "/github",
                        raw,
                        {
                            "X-GitHub-Event": "issues",
                            "X-GitHub-Delivery": "repeat",
                            "X-Hub-Signature-256": sig,
                        },
                    )
                    return conn.getresponse().status

            from concurrent.futures import ThreadPoolExecutor

            with ThreadPoolExecutor(1) as pool:
                for key, status in (("invalid", 400), (secret, 204)):
                    future = pool.submit(send, key)
                    server.timeout = 5
                    server.handle_request()
                    self.assertEqual(future.result(), status)
        payload["issue"]["updated_at"] = "2000-01-01T00:00:00Z"
        with self.assertRaises(store.Problem):
            emit("old")
        drafts = self.db.execute("SELECT body FROM cx_drafts").fetchall()
        self.assertEqual(len(drafts), 1)
        self.assertNotIn("secret text", drafts[0][0])

    def test_pinned_skill_integrity(self):
        spec = dict(lib.builtin()[0], id="own")
        h = self.change("install", raw=json.dumps(spec))["digest"]
        self.change("assign", worker="W01", digest=h)
        self.db.execute(
            "UPDATE cx_packages SET body=?",
            (json.dumps(dict(spec, instructions="other")),),
        )
        with self.assertRaises(store.Problem):
            profiles.snapshot(self.db, "W01")
        self.assertEqual(lib.assigned(self.db, "W02"), [])

    def test_uncertain_alias_hold(self):
        self.account("discord", "123")
        self.change(
            "grant", name="work", worker="M01", tool="discord.send", level="ask"
        )
        self.db.execute(
            "INSERT INTO cx_ops VALUES('first','old','M01','discord.send','unknown',0,NULL)"
        )
        with patch.object(adapters, "send") as send, self.assertRaises(store.Problem):
            self.change(
                "invoke",
                alias="work",
                worker="M01",
                tool="discord.send",
                args={"text": "hello"},
            )
        send.assert_not_called()

    def test_restore_rejects_active_connect(self):
        backup.export(self.db, self.root / "copy")
        with closing(sqlite3.connect(self.root / "copy")) as db:
            db.execute(
                "INSERT INTO cx_ops VALUES('id','work','M01','discord.send','queued',0,NULL)"
            )
            with self.assertRaises(store.Problem):
                backup.verify(db)

    def test_mcp_input_schema(self):
        from orvyn.connect.validation import validate

        schema = {
            "type": "object",
            "properties": {"id": {"type": "integer", "minimum": 1}},
            "required": ["id"],
        }
        validate(schema, {"id": 2})
        for bad in ({}, {"id": True}, {"id": 0}, {"id": 2, "extra": 1}):
            with self.assertRaises(store.Problem):
                validate(schema, bad)
        with self.assertRaises(store.Problem):
            validate(dict(schema, **{"$ref": "https://example.org/schema"}), {"id": 2})

    def test_upgrade_from_13_is_atomic(self):
        from orvyn import migrations

        db = self.db
        for name in (
            "assign",
            "grants",
            "accounts",
            "rules",
            "drafts",
            "ops",
            "packages",
            "team",
            "seen",
            "log",
        ):
            db.execute("DROP TABLE cx_" + name)
        db.execute("PRAGMA user_version=13")
        db.execute("INSERT INTO plugins VALUES('legacy','d','{}',0,NULL)")
        with (
            patch.object(
                migrations, "SCHEMA14", migrations.SCHEMA14 + ";INVALID STATEMENT"
            ),
            self.assertRaises(sqlite3.OperationalError),
        ):
            migrations.migrate(db, store.SHARED_SCHEMA)
        self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], 13)
        self.assertFalse(
            db.execute("SELECT 1 FROM sqlite_master WHERE name='cx_team'").fetchone()
        )
        migrations.migrate(db, store.SHARED_SCHEMA)
        before = cx.team(db)
        migrations.migrate(db, store.SHARED_SCHEMA)
        self.assertEqual(before, cx.team(db))
        self.assertEqual(
            db.execute("SELECT enabled FROM plugins WHERE name='legacy'").fetchone()[0],
            0,
        )
        self.assertFalse(cx.overview(db)["grants"])

    def test_publisher_pin_and_diff(self):
        import base64

        try:
            from cryptography.hazmat.primitives.asymmetric.ed25519 import (
                Ed25519PrivateKey,
            )
        except ImportError:
            self.skipTest("Connect extra unavailable")
        from orvyn.connect import packages
        from orvyn.develop import encode

        private = Ed25519PrivateKey.generate()
        keyring = self.root / "keys"
        keyring.write_text(
            json.dumps(
                {
                    "studio": base64.b64encode(
                        private.public_key().public_bytes_raw()
                    ).decode()
                }
            )
        )
        self.enter(patch.dict(os.environ, ORVYN_CONNECT_PUBLISHERS=str(keyring)))
        spec = dict(lib.builtin()[0], id="review-local")

        def signed():
            body = {
                "publisher": "studio",
                "license": "MIT",
                "format": "orvyn-1",
                "manifest": spec,
            }
            signature = base64.b64encode(private.sign(encode(body).encode())).decode()
            return json.dumps(dict(body, signature=signature))

        raw = signed()
        self.change("install", raw=raw, review=lib.key(packages.stage(self.db, raw)))
        spec.update(version="1.0.1", requires=["github.issue.read"])
        with self.assertRaises(store.Problem):
            self.change("install", raw=json.dumps(spec))
        with self.assertRaises(store.Problem):
            self.change("install", raw=raw.replace("MIT", "BSD"))
        stage = packages.stage(self.db, signed())
        self.assertEqual(stage["changes"]["requires"]["previous"], [])
        self.assertEqual(stage["trust"]["publisher"], "studio")
        with self.assertRaises(store.Problem):
            self.change("install", raw=signed(), review="changed")

        from orvyn import operations

        feed = self.root / "releases.json"
        feed.write_text("[" + raw + "]")
        operations.save(self.db, "cx_catalog", packages.catalog(self.db, str(feed)))
        pin = lib.key(spec | {"version": "1.0.0", "requires": []})
        self.assertEqual([x["digest"] for x in packages.listings(self.db)], [pin])
        self.change("assign", worker="W01", digest=pin)
        keyring.write_text("{}")
        self.assertFalse(list(packages.listings(self.db)))
        with self.assertRaises(store.Problem):
            profiles.snapshot(self.db, "W01")
        self.assertIn("skill_error", profiles.snapshot(self.db, "W01", display=True))
        self.change("unassign", worker="W01", digest=pin)

    def test_dependency_order_and_excerpts(self):
        base = lib.builtin()[0]
        pin = lib.key(base)
        spec = dict(base, id="dependent", dependencies=[pin])
        self.change("install", raw=json.dumps(spec))
        h = lib.key(spec)
        with self.assertRaises(store.Problem):
            self.change("assign", worker="W01", digest=h)
        self.change("assign", worker="W01", digest=pin)
        self.change("assign", worker="W01", digest=h)
        with self.assertRaises(store.Problem):
            self.change("unassign", worker="W01", digest=pin)
        item = {
            "kind": "skill",
            "id": h,
            "revision": spec["version"],
            "excerpt": spec["instructions"][:9],
        }
        self.assertEqual(cx.evidence(self.db, [item])[0]["excerpt"], item["excerpt"])
        with self.assertRaises(store.Problem):
            cx.evidence(self.db, [dict(item, excerpt="invented content")])

    def test_loopback_picker(self):
        from concurrent.futures import ThreadPoolExecutor
        from http.client import HTTPConnection
        from queue import Queue
        from urllib.parse import urlsplit

        from orvyn.connect.picker import select

        links = Queue()
        with ThreadPoolExecutor(1) as pool:
            result = pool.submit(select, [("<script>", "doc", "doc")], False, links.put)
            url = urlsplit(links.get(timeout=5))

            def fetch(path, origin=None):
                with closing(HTTPConnection(url.netloc, timeout=5)) as conn:
                    if origin:
                        conn.request("POST", path, "choice=1", {"Origin": origin})
                    else:
                        conn.request("GET", path)
                    response = conn.getresponse()
                    return response.status, response.read()

            denied = fetch("/")[0]
            page = fetch(url.path)[1]
            wrong = fetch(url.path, "https://example.org")[0]
            approved = fetch(url.path, "http://" + url.netloc)[0]
            self.assertEqual(
                (denied, wrong, approved, result.result(timeout=5)),
                (404, 400, 200, "1"),
            )
            self.assertIn(b"&lt;script&gt;", page)

    def test_resource_picker(self):
        from contextlib import redirect_stdout
        from io import StringIO

        with (
            redirect_stdout(StringIO()),
            patch.object(
                adapters, "request", return_value=[{"full_name": "org/one", "id": 9}]
            ),
        ):
            answers = iter(["one", "1"])
            self.assertEqual(
                adapters.pick("github", "fake", prompt=lambda _: next(answers)),
                ("org/one", 9),
            )
        with (
            redirect_stdout(StringIO()),
            patch.object(
                adapters,
                "request",
                side_effect=[
                    {
                        "files": [
                            {
                                "name": "shortcut",
                                "id": "bad",
                                "mimeType": "application/vnd.google-apps.shortcut",
                            }
                        ],
                        "nextPageToken": "next",
                    },
                    {
                        "files": [
                            {"name": "guide", "mimeType": "text/plain", "id": "doc"}
                        ]
                    },
                ],
            ),
        ):
            answers = iter(["", "n", "1"])
            self.assertEqual(
                adapters.pick("drive", "fake", prompt=lambda _: next(answers)),
                ("doc", "doc"),
            )

    def test_github_checks_are_bounded(self):
        with patch.object(
            adapters,
            "request",
            return_value={
                "check_runs": [
                    {
                        "name": "CI",
                        "status": "completed",
                        "conclusion": "success",
                        "head_sha": "1" * 40,
                        "output": "secret",
                    }
                ]
            },
        ) as req:
            row = {"resource": "org/repo"}
            with self.assertRaises(store.Problem):
                adapters.read(row, "fake", "github.checks.list", {"commit": "main"})
            req.assert_not_called()
            data = adapters.read(
                row, "fake", "github.checks.list", {"commit": "1" * 40}
            )
            self.assertNotIn("secret", json.dumps(data))

    def test_opaque_vault_lifecycle(self):
        self.account()
        first = cx.connection(self.db, "work")
        path = adapters.vault_path(first["credential"])
        self.assertTrue(path.is_file())
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        self.assertNotIn(b"fixture-secret", path.read_bytes())
        self.assertEqual(adapters.unlock(self.db, first)["token"], "fixture-secret")
        with self.assertRaises(store.Problem):
            cx.register(
                self.db,
                "work",
                "github",
                "studio/demo",
                {"token": "duplicate"},
                cx.team(self.db)["revision"],
            )
        self.assertEqual(len(list(store.home().glob("credential-*"))), 1)
        cx.register(
            self.db,
            "work",
            "github",
            "studio/demo",
            {"token": "renewed"},
            cx.team(self.db)["revision"],
            renew=True,
        )
        self.assertFalse(path.exists())
        active = adapters.vault_path(cx.connection(self.db, "work")["credential"])
        self.change("revoke", name="work")
        self.assertFalse(active.exists())

    def test_lease_change_blocks_late_result(self):
        self.account("discord", "123")
        self.change(
            "grant", name="work", worker="M01", tool="discord.send", level="ask"
        )

        def interrupted(*_):
            self.db.execute("UPDATE hub SET lease='next'")
            self.db.execute("UPDATE cx_ops SET state='unknown' WHERE state='sending'")
            return "accepted"

        with (
            patch.object(adapters, "send", side_effect=interrupted),
            self.assertRaises(store.Problem),
        ):
            self.change(
                "invoke",
                alias="work",
                worker="M01",
                tool="discord.send",
                args={"text": "hello"},
            )
        self.assertEqual(cx.overview(self.db)["operations"][0]["state"], "unknown")

    def test_rules(self):
        b = {
            "trigger": "tested",
            "skill": lib.key(lib.builtin()[0]),
            "limit": 2,
            "expires": int(time.time()) + 600,
        }
        self.change("save-rule", name="report", body=b)
        self.assertFalse(cx.overview(self.db)["rules"][0]["enabled"])
        self.change("enable", name="report")
        for k in ("1", "1", "2", "3"):
            cx.trigger(self.db, "tested", k)
        result = cx.overview(self.db)
        self.assertEqual(len(result["drafts"]), 2)
        self.assertFalse(result["rules"][0]["enabled"])

    def test_inactive_hub(self):
        self.account()
        with (
            patch.object(store, "online", return_value=False),
            patch.object(adapters, "identify") as request,
        ):
            with self.assertRaises(store.Problem):
                self.change("test", alias="work", worker="M01")
            request.assert_not_called()

    def test_corrupted_rule_is_paused(self):
        self.db.execute("INSERT INTO cx_rules VALUES('broken','{}',1,0)")
        cx.trigger(self.db, "tested", "1")
        self.assertFalse(self.db.execute("SELECT enabled FROM cx_rules").fetchone()[0])

        self.db.execute("UPDATE cx_rules SET body='broken'")
        self.assertEqual(
            cx.overview(self.db)["rules"][0]["body"]["trigger"], "Invalid rule"
        )

    def test_pinned_package(self):
        import base64

        row = {"resource": "studio/demo"}
        args = {"commit": "a" * 40, "path": "examples/connect/SKILL.md"}
        raw = json.dumps(lib.builtin()[0]).encode()
        with patch.object(
            adapters,
            "request",
            return_value={
                "type": "file",
                "encoding": "base64",
                "size": len(raw),
                "content": base64.b64encode(raw),
            },
        ) as fetch:
            for bad in ({"commit": "main"}, {"path": "../private"}):
                with self.assertRaises(store.Problem):
                    adapters.read(row, "fixture", "github.package.read", args | bad)
            fetch.assert_not_called()
            result = adapters.read(row, "fixture", "github.package.read", args)
            self.assertEqual(result["digest"], lib.key(lib.builtin()[0]))
            self.assertTrue(fetch.call_args.args[1].endswith("?ref=" + args["commit"]))

    def test_offline(self):
        self.db.execute("UPDATE hub SET remote='local:test'")
        with patch("socket.getaddrinfo", side_effect=AssertionError("network")):
            self.assertTrue(cx.overview(self.db)["offline"])
            with self.assertRaises(store.Problem):
                self.change("test", alias="x", worker="M01")

    def test_backup(self):
        self.account()
        self.change(
            "grant", name="work", tool="github.issue.read", worker="M01", level="read"
        )
        self.change("assign", digest=lib.key(lib.builtin()[0]), worker="W01")
        backup.export(self.db, self.root / "copy")
        with closing(sqlite3.connect(self.root / "copy")) as db:
            for table in ("cx_accounts", "cx_grants", "cx_assign"):
                self.assertFalse(db.execute("SELECT 1 FROM " + table).fetchone())

    def test_handoff_and_stale_owner(self):
        from orvyn import access
        from orvyn.connect.handoff import transfer

        s1, s2, s3 = [owner.Session(None) for _ in range(3)]
        for s in (s1, s2, s3):
            s.generation = 1
        db = self.db
        transfer(
            db,
            s1,
            {"op": "offer-control", "target": s2.control, "revision": 0},
            lambda: None,
        )
        with self.assertRaises(store.Problem):
            transfer(db, s3, {"op": "accept-control", "revision": 1}, lambda: None)
        transfer(db, s2, {"op": "accept-control", "revision": 1}, lambda: None)
        self.assertEqual(s2.generation, 2)
        ctx = access.workspace_generation.set(s1.generation)
        try:
            with self.assertRaises(store.Problem):
                self.change("rename", name="stale")
        finally:
            access.workspace_generation.reset(ctx)

    def test_oauth_state_and_pkce(self):
        import base64
        import hashlib
        import socket
        from http.client import HTTPConnection
        from urllib.parse import parse_qs, urlsplit

        from orvyn.connect import oauth

        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        jobs = []
        statuses = []
        query = {}

        def consent(message, **options):
            query.update(parse_qs(urlsplit(message.splitlines()[-1]).query))

            def callback():
                for state in ("wrong", query["state"][0]):
                    c = HTTPConnection("127.0.0.1", port, timeout=3)
                    c.request("GET", "/callback?code=fake&state=" + state)
                    reply = c.getresponse()
                    statuses.append(reply.status)
                    reply.read()
                    c.close()

            job = threading.Thread(target=callback)
            self.addCleanup(job.join, 5)
            jobs.append(job)
            job.start()

        with (
            patch.object(oauth, "private_prompt", return_value=""),
            patch.object(
                oauth, "request", return_value={"access_token": "fake"}
            ) as exchange,
            patch("builtins.print", side_effect=consent),
        ):
            result = oauth.authorize("github", "local", port)
        jobs[0].join(5)
        self.assertEqual(result["token"], "fake")
        exchange.assert_called_once()
        verifier = exchange.call_args.kwargs["payload"]["code_verifier"]
        self.assertEqual(
            query["code_challenge"][0],
            base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest())
            .decode()
            .rstrip("="),
        )
        self.assertEqual(statuses, [403, 200])

    def test_mcp_pin_and_discovery(self):
        spec = {
            "name": "docs",
            "inputSchema": {"type": "object"},
            "annotations": {"readOnlyHint": True},
        }
        messages = []

        def fixture(host, path, token, body, **kw):
            messages.append(body["method"])
            return {
                "id": body.get("id"),
                "result": {"protocolVersion": "2025-06-18", "tools": [spec]},
            }

        with patch.object(adapters, "request", side_effect=fixture):
            inventory = adapters.mcp("https://example.org/tools", "x")
            adapters.mcp(
                "https://example.org/tools",
                "x",
                invocation=(lib.key(inventory), "docs", {}, lambda: None),
            )
            with self.assertRaises(store.Problem):
                adapters.mcp(
                    "https://example.org/tools",
                    "x",
                    invocation=(lib.key(inventory), "docs", {"unexpected": True}, None),
                    inspect=True,
                )
            spec["description"] = "schema changed"
            with self.assertRaises(store.Problem):
                adapters.mcp(
                    "https://example.org/tools",
                    "x",
                    invocation=(lib.key(inventory), "docs", {}, lambda: None),
                )
        self.assertEqual(messages.count("tools/call"), 1)

    def test_draft_to_plan(self):
        from orvyn import operations

        db = self.db
        operations.save(
            db, "model_catalog", {"fixture": {"efforts": ["default"], "fast": False}}
        )
        operations.save(
            db, "model_W01", dict(profiles.profile(db, "W01"), model="fixture")
        )
        db.execute("INSERT INTO cx_drafts VALUES('abc',NULL,'1','test',1)")
        with patch("orvyn.git.head", return_value="fixture"):
            a = {
                "worker": "W01",
                "digest": "abc",
                "source_revision": "1",
                "goal": "fix issue",
                "paths": ["src"],
                "checks": ["unit"],
                "acceptance": "passes tests",
            }
            db.execute("INSERT INTO cx_drafts VALUES('brief',NULL,'2','other',1)")
            a["attachment"] = {"id": "brief", "revision": "1"}
            with self.assertRaises(store.Problem):
                self.change("propose", **a)
            a["attachment"]["revision"] = "2"
            db.execute("UPDATE hub SET mode='parallel'")
            operations.save(
                db, "model_W04", dict(profiles.profile(db, "W04"), model="fixture")
            )
            a.update(
                reviewer="W04", review_paths=["tests"], review_goal="test regression"
            )
            self.assertEqual(
                self.change("propose", **a)["proposal"],
                self.change("propose", **a)["proposal"],
            )
            self.assertEqual(
                db.execute("SELECT state FROM proposals").fetchone()[0], "pending"
            )
            self.assertFalse(db.execute("SELECT 1 FROM plans").fetchone())

    def test_plugin_rollback_and_permissions(self):
        spec = {
            "api": 1,
            "name": "sample",
            "version": "1.0.0",
            "permissions": {
                "repository": True,
                "files": [],
                "network": [],
                "notifications": [],
            },
            "on": "manual",
            "metric": "tasks",
            "minimum": 0,
        }
        h = self.change("install", raw=json.dumps(spec))["digest"]
        self.change("install", raw=json.dumps(dict(spec, version="1.1.0")))
        self.change("activate", digest=h)
        self.assertEqual(cx.overview(self.db)["plugins"][0]["digest"], h)
        self.change("disable", name="sample")
        self.change("remove", digest=h)
        self.assertFalse(cx.overview(self.db)["plugins"])

    def test_notification_policy_and_cancellation(self):
        self.account("discord", "101")
        self.change(
            "grant", name="work", worker="M01", tool="discord.send", level="automate"
        )
        rule = {
            "trigger": "completed",
            "skill": lib.key(lib.builtin()[0]),
            "limit": 2,
            "expires": int(time.time()) + 90,
            "notify": "work",
        }
        self.change("save-rule", name="notice", body=rule)
        self.change("enable", name="notice")
        with patch.object(adapters, "send", return_value="108") as send:
            cx.trigger(self.db, "completed", "internal-secret")
            cx.trigger(self.db, "completed", "internal-secret")
            cx.deliver(self.db)
            cx.deliver(self.db)
            send.assert_called_once()
            self.assertEqual(
                send.call_args.args[-1],
                {"text": "Orvyn · completed · A private draft is ready for review."},
            )
            cx.trigger(self.db, "completed", "another")
            self.change("revoke", name="work")
            cx.deliver(self.db)
            send.assert_called_once()
        self.assertEqual(
            {r["state"] for r in cx.overview(self.db)["operations"]},
            {"accepted", "cancelled"},
        )

    def test_scoped_reads(self):
        with patch.object(adapters, "request", return_value={"ok": True}) as call:
            row = {"resource": "https://example.org/status"}
            self.assertTrue(adapters.read(row, "fake", "rest.read", {})["ok"])
            call.assert_called_once_with("example.org", "/status", "fake")
            with self.assertRaises(store.Problem):
                adapters.endpoint("https://example.org/status?token=x")
        with patch.dict(
            os.environ, ORVYN_CONNECT_DISABLE_MCP="1", ORVYN_CONNECT_DISABLE_WRITES="1"
        ):
            with self.assertRaises(store.Problem):
                adapters.mcp("https://example.org/mcp", "fake")
            with self.assertRaises(store.Problem):
                adapters.send(
                    {"resource": "123"}, "fake", "discord.send", {"text": "test"}
                )
        with patch.object(
            adapters,
            "request",
            return_value=[
                {"number": 1, "title": "A", "updated_at": "a", "state": "open"},
                {"pull_request": {}},
            ],
        ) as request:
            data = adapters.read(
                {"resource": "studio/app"},
                "fake",
                "github.issues.list",
                {"labels": "a&b"},
            )
            self.assertEqual(len(data), 1)
            self.assertIn("labels=a%26b", request.call_args.args[1])
        with patch.object(
            adapters,
            "request",
            side_effect=[
                {"id": "me"},
                {"id": "repo", "name": "project", "token": "private"},
            ],
        ):
            identity, data = adapters.metadata("gitlab", "123", "fake")
            self.assertEqual(identity, "me")
            self.assertNotIn("token", data)

    def test_message_provider_contracts(self):
        fixtures = {
            "slack": (
                "C123",
                "fake",
                {"ok": True, "team_id": "T", "user_id": "U"},
                {"ok": True, "channel": {"id": "C123"}},
                {"ok": True, "channel": "C123", "ts": "7"},
            ),
            "discord": (
                "123",
                "fake",
                {"id": "u", "bot": True},
                {"guild_id": "g", "type": 0, "id": "123"},
                {"id": "7", "channel_id": "123"},
            ),
            "telegram": (
                "-123",
                "987:fake",
                {"result": {"id": 987, "is_bot": True}},
                {"result": {"id": -123}},
                {"result": {"message_id": 7, "chat": {"id": -123}}},
            ),
        }
        for provider, (res, token, user, dest, receipt) in fixtures.items():
            with (
                self.subTest(provider=provider),
                patch.object(
                    adapters, "request", side_effect=[user, dest, receipt, receipt]
                ) as request,
            ):
                self.assertTrue(adapters.identify(provider, res, token))
                row = {"resource": res}
                self.assertEqual(
                    adapters.send(row, token, provider + ".send", {"text": "hello"}),
                    "7",
                )
                with self.assertRaises(store.Problem):
                    adapters.send(
                        {"resource": "other"},
                        token,
                        provider + ".send",
                        {"text": "hello"},
                    )
                self.assertEqual(request.call_count, 4)

    def test_registered_providers_share_denial_and_revoke(self):
        try:
            import cryptography
        except ImportError:
            self.skipTest("Connect extra unavailable")
        del cryptography
        k = self.root / "key"
        k.write_bytes(os.urandom(32))
        k.chmod(0o600)
        for provider, tools in adapters.TOOLS.items():
            tool = tools[0]
            with (
                self.subTest(provider=provider),
                patch.object(adapters, "identify", return_value="id") as identity,
                patch.object(adapters, "mcp", return_value={}),
                patch.object(adapters, "read") as read,
                patch.object(adapters, "send") as send,
            ):
                cx.register(
                    self.db,
                    "work",
                    provider,
                    "fixture",
                    {"token": "fixture"},
                    cx.team(self.db)["revision"],
                )
                args = {
                    "alias": "work",
                    "worker": "M01",
                    "tool": tool,
                    "args": {"text": "test"} if tool in adapters.WRITES else {},
                }
                with self.assertRaises(store.Problem):
                    self.change("invoke", **args)
                self.change("grant", worker="M01", name="work", tool=tool, level="ask")
                identity.return_value = "other"
                with self.assertRaises(store.Problem):
                    self.change("invoke", **args)
                self.change("revoke", name="work")
                with self.assertRaises(store.Problem):
                    self.change("invoke", **args)
                read.assert_not_called()
                send.assert_not_called()

    def test_metadata_projections(self):
        from orvyn.connect import resources

        item = {
            "id": "item",
            "gid": "item",
            "uuid": "item",
            "key": "item",
            "fields": {"summary": "text", "updated": 1},
            "name": "demo",
            "private": True,
            "is_private": True,
            "closed": False,
            "dateLastActivity": 1,
            "completed": False,
            "size": 1,
            "lastModifiedDateTime": 1,
            "modified_at": 1,
            "updated_at": 1,
            "updatedAt": 1,
            "status": "on",
            "type": "app",
            "ownerId": "owner",
            "title": "demo",
            "secret": "private contents",
        }
        user = {
            "id": "owner",
            "uuid": "owner",
            "accountId": "owner",
            "data": {"gid": "owner"},
            "team_user": {"user_id": "owner"},
            "result": {"id": "owner"},
        }
        for provider, tools in resources.TOOLS.items():
            res = "org/item" if provider in ("bitbucket", "gitea", "jira") else "item"
            first = [{"owner": user}] if provider == "render" else user
            field = {"asana": "data", "cloudflare": "result", "canva": "design"}.get(
                provider
            )
            second = {field: item} if field else item
            with (
                self.subTest(provider=provider),
                patch.object(
                    adapters, "request", side_effect=[first, second] * 2
                ) as request,
            ):
                pin = adapters.identify(provider, res, "key:token")
                result = adapters.read(
                    {"provider": provider, "resource": res, "identity": pin},
                    "key:token",
                    tools[0],
                    {},
                )
                self.assertEqual(result["id"], "item")
                self.assertNotIn("secret", result)
                self.assertTrue(
                    all(
                        "token" not in call.args[1].split("?")[-1].split("/")[-1]
                        for call in request.call_args_list
                    )
                )
                with self.assertRaises(store.Problem):
                    adapters.identify(provider, "../other", "key:token")

    def test_provider_identity_fixtures(self):
        shared = {
            "id": "object",
            "name": "name",
            "title": "title",
            "secret": "private",
            "framework": "static",
            "updatedAt": "now",
            "region": "region",
            "status": "ok",
            "count": 0,
            "lastSeen": "today",
            "created_time": "today",
            "last_edited_time": "today",
            "archived": False,
            "version": "v",
            "lastModified": "today",
            "threadId": "t",
            "internalDate": "today",
            "payload": {"headers": []},
            "subject": "title",
            "receivedDateTime": "today",
        }
        account = {
            "id": "user",
            "user": {"id": "user"},
            "emailAddress": "me@example.org",
        }
        for provider in (
            "gitlab",
            "vercel",
            "sentry",
            "notion",
            "figma",
            "gmail",
            "outlook",
            "supabase",
        ):
            with (
                self.subTest(provider=provider),
                patch.object(
                    adapters,
                    "request",
                    side_effect=[
                        account,
                        shared,
                        account,
                        shared,
                        store.Problem("denied"),
                    ],
                ),
            ):
                pin = adapters.identify(provider, "item", "fake")
                self.assertEqual(pin, adapters.identify(provider, "item", "fake"))
                with self.assertRaises(store.Problem):
                    adapters.identify(provider, "item", "fake")
        fixtures = {
            "github": ("owner/repo", [account, shared]),
            "drive": ("object", [{"user": {"permissionId": "user"}}, shared]),
            "linear": ("item", [{"data": {"viewer": account, "issue": shared}}]),
            "dropbox": ("item", [json.dumps({"account_id": "user"}), shared]),
            "rest": ("https://example.org/status", [{}]),
        }
        for provider, (resource, replies) in fixtures.items():
            with (
                self.subTest(provider=provider),
                patch.object(
                    adapters, "request", side_effect=replies + [store.Problem("denied")]
                ),
            ):
                self.assertTrue(adapters.identify(provider, resource, "fake"))
                with self.assertRaises(store.Problem):
                    adapters.identify(provider, resource, "fake")

    def test_billing_race_and_settlement(self):
        from orvyn import metering
        from tests.test_metering import policy as budget

        self.account("discord", "123")
        self.change(
            "grant", name="work", worker="M01", tool="discord.send", level="ask"
        )
        with store.write(self.db):
            review = metering.preview(self.db, "budget", dict(budget(), cents=50))
            metering.approve(self.db, "budget", review["digest"])

        def send(text):
            return self.change(
                "invoke",
                alias="work",
                worker="M01",
                tool="discord.send",
                args={"text": text},
            )

        with patch.object(adapters, "send", return_value="msg") as request:
            with self.assertRaises(store.Problem):
                self.change(
                    "invoke",
                    alias="work",
                    worker="M01",
                    tool="discord.send",
                    args={"text": "no"},
                    policies=[],
                )
            op = send("first")
            self.assertEqual(send("first")["id"], op["id"])
            with self.assertRaises(store.Problem):
                send("second")
            request.assert_called_once()
            self.assertEqual(metering.status(self.db)[0]["available"], 0)
            self.change("settle", digest=op["id"], cents=0, reference="receipt-one")
            with self.assertRaises(store.Problem):
                self.change("settle", digest=op["id"], cents=0, reference="receipt-two")
            self.assertEqual(send("second")["state"], "accepted")

    def test_rule_branch_and_retry(self):
        self.account("discord", "123")
        self.change(
            "grant", name="work", worker="M01", tool="discord.send", level="automate"
        )
        self.change(
            "save-rule",
            name="notice",
            body={
                "trigger": "tested",
                "limit": 10,
                "expires": int(time.time()) + 500,
                "skill": lib.key(lib.builtin()[0]),
                "every": 2,
                "otherwise": "draft",
                "notify": "work",
                "cooldown": 30,
            },
        )
        self.change("enable", name="notice")
        for k in ("one", "two", "three", "four"):
            cx.trigger(self.db, "tested", k)
        self.assertEqual(len(cx.overview(self.db)["operations"]), 1)
        self.assertEqual(len(cx.overview(self.db)["drafts"]), 4)
        with (
            patch.object(
                adapters,
                "identify",
                side_effect=[adapters.Transient("slow", 4), "signed-account"],
            ),
            patch.object(adapters, "send", return_value="message") as send,
        ):
            cx.deliver(self.db)
            cx.deliver(self.db)
            send.assert_not_called()
            with patch.object(cx, "now", return_value=int(time.time()) + 6):
                cx.deliver(self.db)
            send.assert_called_once()

    def test_isolated_local_mcp(self):
        from orvyn.connect import stdio

        if not devrunner.capabilities()["run"]:
            self.skipTest("No isolated runner")
        source = (
            Path("examples/connect/local_mcp.py").read_text()
            if Path("examples/connect/local_mcp.py").is_file()
            else None
        )
        if source is None:
            self.skipTest("Run from checkout for sandbox example")
        source = (
            "import os, socket\nassert 'ORVYN_HOME' not in os.environ\ntry: socket.socket()\nexcept PermissionError: pass\nelse: raise RuntimeError()\n"
            + source
        )
        pin = stdio.pin(source)
        with patch.dict(os.environ, ORVYN_CONNECT_STDIO="1"):
            inventory = adapters.mcp(pin, source)
            data = adapters.mcp(
                pin,
                source,
                invocation=(
                    lib.key(inventory),
                    "count",
                    {"text": "hello there"},
                    lambda: None,
                ),
            )
            self.assertEqual(data["content"][0]["text"], "2")
            with self.assertRaises(store.Problem):
                adapters.mcp(pin, source + "\n")
            bad = "print('x'*600000)"
            with self.assertRaises(store.Problem):
                adapters.mcp(stdio.pin(bad), bad)

    def test_refresh_and_scope_drift(self):
        from orvyn.connect import oauth

        self.account("drive", "file")
        cx.register(
            self.db,
            "work",
            "drive",
            "file",
            {
                "token": "old",
                "expires": 0,
                "scope": "old",
                "refresh_token": "private",
                "client_id": "local",
            },
            cx.team(self.db)["revision"],
            renew=True,
        )
        old = cx.connection(self.db, "work")
        with patch.object(
            oauth,
            "request",
            return_value={
                "access_token": "new",
                "scope": "expanded",
                "expires_in": 300,
            },
        ) as provider:
            with self.assertRaises(store.Problem):
                adapters.token(self.db, old)
            provider.return_value["scope"] = "old"
            self.assertEqual(adapters.token(self.db, old), "new")
            self.assertEqual(oauth.refresh(self.db, old), "new")
            self.assertEqual(provider.call_count, 2)
            self.assertNotIn("private", json.dumps(cx.overview(self.db)))

    def test_mail_and_teams(self):
        from orvyn.connect import outbound

        data = {
            "to": ["a@example.org"],
            "bcc": ["b@example.org"],
            "cc": [],
            "subject": "Review",
            "text": "Example",
            "attachments": [{"name": "report.txt", "text": "approved"}],
        }
        for bad in [
            dict(data, cc=data["to"]),
            dict(data, subject="a\nHeader"),
            dict(data, attachments=[{"name": "../x.txt", "text": "hidden"}]),
        ]:
            with self.assertRaises(store.Problem):
                outbound.validate("gmail.send", bad)
        with patch.object(
            adapters, "request", side_effect=[{"id": "id"}, {}, {"id": "m"}]
        ) as post:
            for provider in ("gmail", "outlook"):
                self.assertTrue(outbound.validate(provider + ".send", data))
                adapters.send({"resource": "mailbox"}, "fake", provider + ".send", data)
            self.assertEqual(
                post.call_args.args[3]["message"]["bccRecipients"][0]["emailAddress"][
                    "address"
                ],
                "b@example.org",
            )
            self.assertEqual(
                adapters.send(
                    {"resource": "chat"}, "fake", "teams.send", {"text": "a"}
                ),
                "m",
            )

    def test_selected_drive_content(self):
        row = {"resource": "file"}
        info = {
            "version": "1",
            "id": "file",
            "mimeType": "application/vnd.google-apps.spreadsheet",
        }
        slide = dict(info, mimeType="application/vnd.google-apps.presentation")
        with patch.object(
            adapters,
            "request",
            side_effect=[
                info,
                {"values": [["=1+1"]]},
                info,
                slide,
                {
                    "slides": [
                        {},
                        {
                            "pageElements": [
                                {
                                    "shape": {
                                        "text": {
                                            "textElements": [
                                                {"textRun": {"content": "included"}}
                                            ]
                                        }
                                    }
                                }
                            ]
                        },
                    ]
                },
                slide,
            ],
        ):
            self.assertIn(
                "=1+1",
                adapters.read(row, "fake", "drive.file.read", {"range": "A1:A2"})[
                    "text"
                ],
            )
            self.assertEqual(
                adapters.read(row, "fake", "drive.file.read", {"slides": [2]})["text"],
                "Slide 2\nincluded",
            )

    def test_trial_and_revoked_excerpt(self):
        from orvyn import operations

        operations.save(
            self.db,
            "model_M01",
            dict(profiles.profile(self.db, "M01"), model="fixture"),
        )
        args = {
            "model": "fixture",
            "model_digest": "pin",
            "digest": lib.key(lib.builtin()[0]),
            "fixture": "test",
        }
        with (
            patch.object(policy, "local", return_value=True),
            patch.object(
                profiles, "catalog", return_value={"fixture": {"digest": "pin"}}
            ),
            patch("orvyn.local.generate", return_value="answer") as model,
        ):
            with self.assertRaises(store.Problem):
                self.change("trial", **dict(args, model_digest="old"))
            self.assertEqual(self.change("trial", **args)["output"], "answer")
            model.assert_called_once()
        self.account()
        self.change(
            "grant", worker="M01", name="work", tool="github.issue.read", level="read"
        )
        self.db.execute(
            "INSERT INTO cx_drafts VALUES('abc','work','1','test secret',1)"
        )
        source = {"kind": "draft", "id": "abc", "revision": "1", "excerpt": "test"}
        self.assertEqual(cx.evidence(self.db, [source])[0]["excerpt"], "test")
        with self.assertRaises(store.Problem):
            cx.evidence(self.db, [dict(source, excerpt="secret")])
        self.change("revoke", name="work")
        with self.assertRaises(store.Problem):
            cx.evidence(self.db, [source])

    def test_mcp_stream(self):
        import io

        data = io.BytesIO(
            b'data: {"method":"notifications/progress"}\n\ndata: {"id":3,"result":{}}\n\n'
        )
        self.assertEqual(adapters.stream_result(data, 3)["id"], 3)
        with self.assertRaises(store.Problem):
            adapters.stream_result(io.BytesIO(b"data: " + b"x" * 524289), 3)

    def test_unauthorized(self):
        s = owner.Session(None)
        with self.assertRaises(store.Problem):
            owner.api(self.db, s, "connect", {"op": "overview"})
        s.connected = True
        with self.assertRaises(store.Problem):
            owner.api(self.db, s, "connect", {"op": "rename"})


class Browser(unittest.TestCase):
    def test_workspace(self):
        # This exercises the local owner UI, not a project preview sandbox.
        if not Path("/usr/bin/chromium").is_file():
            self.skipTest("Chromium unavailable")
        try:
            from playwright.sync_api import sync_playwright
        except ImportError:
            self.skipTest("Playwright unavailable")

        with tempfile.TemporaryDirectory() as tmp, ExitStack() as stack:
            p = Pilot(tmp)
            stack.callback(p.stop)
            p.boot()
            stack.enter_context(patch.dict(os.environ, p.env))
            self.assertEqual(len(json.loads(p.cli("skill", "list"))), 13)
            srv = stack.enter_context(owner.server())
            threading.Thread(target=srv.serve_forever, daemon=True).start()
            stack.callback(srv.shutdown)
            pw = stack.enter_context(sync_playwright())
            browser = pw.chromium.launch(executable_path="/usr/bin/chromium")
            stack.callback(browser.close)
            page = browser.new_page(viewport={"width": 390, "height": 844})
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.goto(srv.link)

            def click(name):
                page.get_by_role("button", name=name, exact=True).first.click()

            click("Connect")
            page.locator("#cx-search").fill("github")
            page.get_by_role("heading", name="GitHub", exact=True).wait_for()
            click("Skills")
            click("Review skill")
            click("Assign")
            page.locator("#hold").focus()
            page.keyboard.down("Space")
            page.locator("dialog").wait_for(state="hidden")
            page.keyboard.up("Space")
            page.get_by_text("Assigned to W01", exact=False).first.wait_for()
            self.assertFalse(errors)
            self.assertLessEqual(
                page.evaluate("document.documentElement.scrollWidth"), 390
            )
            click("Create skill")
            click("Preview installation")
            page.get_by_text("Unverified local package", exact=False).first.wait_for()
            page.locator("#hold").focus()
            page.keyboard.down("Space")
            page.locator("dialog").wait_for(state="hidden")
            page.keyboard.up("Space")
            page.get_by_role("heading", name="Review", exact=True).first.wait_for()
            self.assertFalse(errors)
            click("Automations")
            click("New automation")
            click("Simulate and review")
            page.get_by_text("0 external requests", exact=False).first.wait_for()

            click("✕")
            click("Skills")
            click("Use in chat")
            chip = page.locator('[data-do="cx-unpin"]')
            chip.first.click()
            self.assertEqual(chip.count(), 0)
            click("Sign out")
            page.get_by_text("Signed out.", exact=False).wait_for()
            self.assertTrue(
                page.evaluate(
                    "!cx && !cxDraft && !cxAttachment && !cxQuery && !document.querySelector('dialog').textContent"
                )
            )
