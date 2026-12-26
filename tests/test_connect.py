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
        args = {
            "alias": "work",
            "worker": "M01",
            "tool": "github.pull.create",
            "args": {
                "head": "work",
                "base": "main",
                "head_sha": "1",
                "base_sha": "2",
                "title": "Fix",
                "body": "Review",
            },
        }
        with patch.object(
            adapters,
            "request",
            side_effect=[
                {"object": {"sha": "2"}, "ref": "refs/heads/main"},
                {"object": {"sha": "1"}, "ref": "refs/heads/work"},
                {"number": 5},
            ],
        ) as calls:
            self.assertEqual(self.change("invoke", **args)["reference"], "5")
            self.assertEqual(self.change("invoke", **args)["state"], "accepted")
            self.assertEqual(calls.call_count, 3)
            self.db.execute("INSERT INTO stops VALUES('all',0)")
            with self.assertRaises(store.Problem):
                self.change("invoke", **args)
            self.change("revoke", name="work")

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

    def test_unauthorized(self):
        s = owner.Session(None)
        with self.assertRaises(store.Problem):
            owner.api(self.db, s, "connect", {"op": "overview"})
        s.connected = True
        with self.assertRaises(store.Problem):
            owner.api(self.db, s, "connect", {"op": "rename"})


class Browser(unittest.TestCase):
    def test_workspace(self):
        if not devrunner.capabilities()["preview"]:
            self.skipTest("No browser")
        from playwright.sync_api import sync_playwright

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
            click("Automations")
            click("New automation")
            click("Simulate and review")
            page.get_by_text("0 external requests", exact=False).first.wait_for()
