"""Phase 6 exercises real Git, kernel isolation, the CLI and temporary state."""

import importlib.util
import json
import os
import socket
import sqlite3
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from orvyn import local, plugins, policy, store
from orvyn.demo import Pilot


def manifest(file="app.py"):
    return {
        "api": 1,
        "name": "size",
        "version": "1.0.0",
        "on": "manual",
        "metric": "file-lines",
        "minimum": 1,
        "permissions": {
            "repository": True,
            "files": [file],
            "network": [],
            "notifications": ["terminal"],
        },
    }


class Project(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.p = Pilot(tmp.name)
        self.addCleanup(self.p.stop)

    def install(self, spec):
        p = self.p
        file = p.root / "plugin.json"
        file.write_text(json.dumps(spec))
        digest = json.loads(p.cli("plugin", "inspect", file))["sha256"]
        p.cli("plugin", "install", file, "--approve", "wrong", fail=True)
        p.cli("plugin", "install", file, "--approve", digest)

    def test_plugins_are_opt_in_and_fail_closed(self):
        p = self.p
        p.boot()
        self.install(manifest())
        result = json.loads(p.cli("plugin", "run", "size"))
        self.assertEqual(result["value"], 1)
        self.assertNotIn("hello", str(result))
        self.assertIn("Plugin size", p.cli("inbox"))
        p.cli("plugin", "disable", "size")
        p.cli("plugin", "run", "size", fail=True)
        file = p.root / "plugin.json"
        for spec in [
            manifest("../plan.md"),
            manifest(".env"),
            dict(manifest(), api=2),
            dict(manifest(), command="false"),
            dict(manifest(), permissions={}),
        ]:
            file.write_text(json.dumps(spec))
            p.cli("plugin", "inspect", file, fail=True)
        self.install(manifest("missing"))
        p.cli("plugin", "run", "size", fail=True)
        self.assertFalse(json.loads(p.cli("plugin", "list"))[0]["enabled"])
        p.draft()
        p.assign()
        self.assertEqual(p.status()["task"]["state"], "running")

    def test_plugin_grant_is_limited_to_reviewed_repository(self):
        p = self.p
        p.boot()
        path = p.root / "malformed.json"
        path.write_text('{"api": 2,' + json.dumps(manifest())[1:])
        self.assertIn("Duplicate", p.cli("plugin", "inspect", path, fail=True))
        self.install(manifest())
        p.git("remote", "set-url", "origin", str(p.root / "another"))
        p.cli("plugin", "run", "size", fail=True)
        self.assertFalse(json.loads(p.cli("plugin", "list"))[0]["enabled"])
        self.assertTrue(p.status()["online"])

    def test_background_extension_failure_cannot_stop_queue(self):
        p = self.p
        p.boot()
        self.install(dict(manifest("missing"), on="completion"))
        db = sqlite3.connect(p.root / "state/state.sqlite3")
        self.addCleanup(db.close)
        with db:
            db.execute("INSERT INTO events(action,details) VALUES('completed','{}')")
        for _ in range(100):
            if not db.execute("SELECT enabled FROM plugins").fetchone()[0]:
                break
            time.sleep(0.05)
        self.assertEqual(db.execute("SELECT enabled FROM plugins").fetchone()[0], 0)
        p.draft()
        p.assign()
        self.assertTrue(p.status()["online"])

    def test_migration_v5(self):
        p = self.p
        p.boot()
        p.draft()
        p.stop(crash=True)
        db = sqlite3.connect(p.root / "state/state.sqlite3")
        self.addCleanup(db.close)
        db.executescript(
            "DROP TABLE plugins; DROP TABLE local_models; PRAGMA user_version=5;"
        )
        p.boot()
        self.assertTrue(p.status()["recovery"])
        self.assertEqual(p.status()["task"]["state"], "draft")
        self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], 11)
        self.assertFalse(db.execute("PRAGMA foreign_key_check").fetchall())

    @unittest.skipUnless(policy.supported(), "requires kernel runner isolation")
    def test_simulation_does_not_touch_live_state(self):
        p = self.p
        p.boot()
        p.draft()
        p.cli("stop", "all")
        before = p.cli("report")
        refs = p.git("show-ref")
        result = json.loads(p.cli("simulate"))
        self.assertEqual(result["mode"], "SIMULATED")
        timeline = [(x["at"], x["event"]) for x in result["events"]]
        self.assertIn((5, "team refresh"), timeline)
        self.assertNotIn((2, "team refresh"), timeline)
        self.assertIn((8, "fail"), timeline)
        scenario = p.root / "scenario"
        scenario.write_text(
            json.dumps(
                {
                    "start": 100,
                    "workers": [{"limited_until": 107, "outcomes": ["offline"]}],
                }
            )
        )
        result = json.loads(p.cli("simulate", "--config", scenario))
        self.assertTrue(result["recovery"])
        self.assertEqual(result["events"][-1]["at"], 108)
        self.assertEqual(p.git("show-ref"), refs)
        self.assertEqual(p.cli("report"), before)

    def offline(self, *, model_project=False):
        p = self.p
        if not policy.supported():
            self.skipTest("requires kernel runner isolation")
        p.env["ORVYN_HOME"] = str(p.root / "private")
        p.git("remote", "remove", "origin")
        p.cli("init", "--offline")
        p.boot()
        if model_project:
            p.plan.write_text(
                "Create one script answer.py printing 42; require exact output 42."
            )
            p.cli("plan", "Print 42", "--file", p.plan)
        else:
            p.draft()
        p.cli("approve", "plan", "1")
        return p

    def test_offline_guard_including_standalone_commands(self):
        p = self.offline()
        for args in [
            ("account", "login"),
            ("provider", "probe", "--workspace", "test"),
            ("usage", "--all"),
            ("remote", "test", "inbox"),
            ("mobile", "phone", "status"),
            ("backup", "add", "server", "sftp", "test:archive"),
            ("verify-backup", "rclone:test:archive"),
            ("notify", "telegram", "failure", "on"),
            ("start", "--codex", "--model", "test"),
            ("start", "--cloud", "--model", "test"),
            ("ci", "--pr", "1"),
            ("update", "check", "https://example.invalid/manifest", "--key", "missing"),
        ]:
            self.assertIn("offline", p.cli(*args, fail=True), args)
        spec = manifest()
        spec["permissions"]["network"] = ["https://example.invalid/events"]
        path = p.root / "plugin"
        path.write_text(json.dumps(spec))
        self.assertIn("Offline", p.cli("plugin", "inspect", path, fail=True))
        self.assertEqual(p.status()["task"]["attempt"], 0)

    def test_offline_schedule_obeys_stops_and_recovery(self):
        from tests.test_operations import iso

        p = self.offline()
        now = time.time()
        args = (
            "schedule",
            "add",
            "work",
            "--task",
            "T1",
            "--worker",
            "W01",
            "--model",
            "local",
            "--zone",
            "UTC",
            "--start",
            iso(now - 5),
            "--end",
            iso(now + 300),
            "--via",
        )
        p.cli("stop", "all")
        self.assertIn("offline", p.cli(*args, "codex", fail=True))
        p.cli(*args, "manual")
        db = sqlite3.connect(p.root / "private/state.sqlite3")
        self.addCleanup(db.close)

        def wait_for(sql):
            for _ in range(100):
                if db.execute(sql).fetchone():
                    return
                time.sleep(0.1)
            self.fail(sql)

        wait_for("SELECT 1 FROM occurrences WHERE status LIKE '%stop%'")
        p.stop(crash=True)
        p.boot()
        p.cli("clear-stop", "all", "--approve")
        wait_for("SELECT 1 FROM occurrences WHERE status LIKE '%Recovery%'")
        self.assertEqual(p.status()["task"]["attempt"], 0)
        p.cli("recover", "--approve")
        wait_for("SELECT 1 FROM plans WHERE state='running'")
        t = p.status()["task"]
        self.assertEqual(t["source"], "manual")
        self.assertTrue(Path(t["workspace"]).is_dir())
        self.assertEqual(t["attempt"], 1)

    def test_local_evidence_history_and_exact_target(self):
        p = self.offline()
        p.cli("start", "--manual", "--model", "operator")
        t = p.status()["task"]
        (Path(t["workspace"]) / "app.py").write_text("print(42)")
        p.cli("local", "save", t["run"], "--file", "app.py", "--next", "verify")
        sha = p.status()["task"]["checkpoint"]
        self.assertIn("untested", p.cli("local", "history"))
        self.assertIn(
            "offline",
            p.cli(
                "check", "--file", p.plan, "--sha", sha, "--outcome", "pass", fail=True
            ),
        )
        p.cli("submit", "--stopped", fail=True)
        p.cli("check", "--", sys.executable, "app.py")
        self.assertIn("PASS", p.cli("local", "history"))
        detail = p.cli("local", "history", "--sha", sha)
        self.assertIn('"passed": 1', detail)
        self.assertIn("+print(42)", detail)
        p.cli("local", "history", "--sha", "HEAD", fail=True)
        p.cli("submit", "--stopped")
        review = p.root / "review"
        review.write_text("PASS\nChecked locally.")
        p.cli("review", "--file", review, "--sha", sha)
        p.cli("approve", "merge", sha, "--target", "main")
        p.git("merge", "--ff-only", sha)
        p.git("commit", "--allow-empty", "-m", "Extra unapproved change")
        self.assertIn("exact approved commit", p.cli("complete", fail=True))
        self.assertEqual(p.status()["task"]["state"], "authorized")

    def test_local_save_rejects_an_unverified_parent(self):
        p = self.offline()
        p.cli("start", "--manual", "--model", "operator")
        t = p.status()["task"]
        work = Path(t["workspace"])
        p.git("-C", work, "commit", "--allow-empty", "-m", "Manual change")
        parent = p.git("-C", work, "rev-parse", "HEAD")
        (work / "answer.py").write_text("print(42)")
        save = ("local", "save", t["run"], "--file", "answer.py", "--next", "check")
        self.assertIn("Branch changed", p.cli(*save, fail=True))
        self.assertEqual(p.git("-C", work, "rev-parse", "HEAD"), parent)
        p.cli("checkpoint", parent, "--next", "continue")
        p.cli(*save)
        self.assertNotEqual(p.status()["task"]["checkpoint"], parent)

    @unittest.skipUnless(policy.supported(), "requires Linux libseccomp")
    def test_parallel_local_checks_cover_exact_candidate(self):
        p = self.p
        p.env["ORVYN_HOME"] = str(p.root / "offline")
        # Even a checkout which has a remote must not consult it.
        p.git("remote", "set-url", "origin", "https://example.invalid/never")
        p.cli("init", "--offline")
        p.boot()
        p.cli("mode", "parallel")
        tasks = p.root / "batch"
        tasks.write_text(
            json.dumps(
                [
                    {
                        "name": "code",
                        "goal": "return value",
                        "paths": ["app.py"],
                        "acceptance": "prints 42",
                        "checks": ["unit"],
                    }
                ]
            )
        )
        p.cli("plan", "test", "--tasks", tasks, "--file", p.plan)
        p.cli("approve", "plan", "1")
        p.cli("start", "--next", "--manual", "--model", "fixture")
        t = p.status()["task"]
        (Path(t["workspace"]) / "app.py").write_text("print(42)")
        p.cli("local", "save", t["run"], "--file", "app.py", "--next", "review")
        p.cli("check", "--", sys.executable, "app.py")
        p.cli("submit", "--stopped")
        p.cli("candidate")
        t = p.status()["task"]
        checks = p.root / "checks"
        checks.write_text(json.dumps({"other": ["true"]}))
        p.cli("ci", "--local", checks, fail=True)
        checks.write_text(json.dumps({"unit": [sys.executable, "app.py"]}))
        p.cli("ci", "--local", checks)
        self.assertIn(
            "offline",
            p.cli(
                "build",
                "--sha",
                t["candidate"],
                "--file",
                checks,
                "--outcome",
                "pass",
                fail=True,
            ),
        )
        p.cli("build", "--sha", t["candidate"], "--", sys.executable, "app.py")
        review = p.root / "review"
        review.write_text("PASS\nVerified.")
        p.cli("review", "--file", review, "--sha", t["checkpoint"])
        p.cli(
            "approve",
            "merge",
            t["checkpoint"],
            "--target",
            "main",
            "--target-sha",
            t["target_sha"],
            "--candidate",
            t["candidate"],
        )
        p.git("merge", "--ff-only", t["candidate"])
        p.cli("complete")
        self.assertEqual(p.status()["task"]["state"], "done")

    @unittest.skipUnless(importlib.util.find_spec("cryptography"), "backup extra")
    def test_offline_restore_keeps_policy_and_omits_grants(self):
        p = self.offline()
        self.install(manifest())
        p.env["ORVYN_BACKUP_KEY"] = str(p.root / "key")
        p.cli("backup", "keygen")
        p.cli("backup", "add", "disk", "local", p.root / "vault")
        p.cli("backup", "run")
        p.stop()
        (snapshot,) = (p.root / "vault").glob("*.ovb")
        p.env["ORVYN_HOME"] = str(p.root / "restore")
        p.cli("restore", snapshot, "--approve")
        p.boot()
        self.assertTrue(p.status()["offline"])
        self.assertTrue(p.status()["recovery"])
        self.assertEqual(json.loads(p.cli("plugin", "list")), [])
        self.assertIn("offline", p.cli("account", "login", fail=True))

    def test_local_checkpoint_crash_stop_and_network_filter(self):
        p = self.offline()
        p.cli("start", "--manual", "--model", "operator")
        t = p.status()["task"]
        work = Path(t["workspace"])
        self.assertNotEqual(work, p.repo)
        (work / "app.py").write_text("print(42)")
        p.cli("local", "save", t["run"], "--file", "app.py", "--next", "test")
        sha = p.status()["task"]["checkpoint"]
        self.assertEqual(p.git("rev-parse", "refs/orvyn/checkpoints/" + sha), sha)
        p.stop(crash=True)
        p.boot()
        self.assertTrue(p.status()["recovery"])
        p.cli("stop", "all")
        p.cli("recover", "--approve", "--run", t["run"], "--outcome", "stopped")
        p.cli("check", "--", "true", fail=True)
        p.cli("clear-stop", "all", "--approve")
        self.assertIn(
            "PermissionError",
            p.cli(
                "check",
                "--",
                sys.executable,
                "-c",
                "import os,socket;assert 'ORVYN_HOME' not in os.environ;socket.socket()",
                fail=True,
            ),
        )
        self.assertIn("42", p.cli("check", "--", sys.executable, "app.py"))
        p.cli("local", "restore", sha)
        p.cli("local", "restore", sha, "--approve")
        rescue = next((p.root / "private").glob("rescue-*"))
        self.assertEqual((rescue / "app.py").read_text(), "print(42)")
        self.assertEqual(p.git("branch", "--show-current"), "main")
        self.assertEqual(p.git("remote"), "")

    @unittest.skipUnless(
        os.environ.get("ORVYN_TEST_MODEL"),
        "set ORVYN_TEST_MODEL for real local inference",
    )
    def test_local_model(self):
        p = self.offline(model_project=True)
        p.cli("start", "--ollama", "--model", os.environ["ORVYN_TEST_MODEL"])
        t = p.status()["task"]
        p.cli(
            "local",
            "generate",
            t["run"],
            "--file",
            "answer.py",
            "--instruction",
            'The exact Python source code is print(42). Return {"content":"print(42)"}',
        )
        self.assertIn("local.generated", p.cli("audit"))
        # Only run the expected single statement, even in the isolated fixture.
        self.assertEqual(
            (Path(t["workspace"]) / "answer.py").read_text().strip(), "print(42)"
        )
        p.cli("local", "save", t["run"], "--file", "answer.py", "--next", "Verify 42")
        sha = p.status()["task"]["checkpoint"]
        self.assertIn(
            "42", p.cli("check", "--", sys.executable, "answer.py").splitlines()
        )
        p.cli("submit", "--stopped")
        review = p.root / "review"
        review.write_text("PASS\nFixture verified the source and expected output.")
        p.cli("review", "--file", review, "--sha", sha)
        p.cli("approve", "merge", sha, "--target", "main")
        p.git("merge", "--ff-only", sha)
        p.cli("complete")
        self.assertEqual(p.status()["task"]["state"], "done")


class LocalPolicy(unittest.TestCase):
    def test_plugin_refuses_private_or_mixed_dns_answers(self):
        answers = [
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, 443))
            for ip in ("1.1.1.1", "127.0.0.1")
        ]
        with (
            patch("orvyn.plugins.socket.getaddrinfo", return_value=answers),
            patch("orvyn.plugins.socket.socket") as connect,
        ):
            with self.assertRaisesRegex(store.Problem, "public addresses"):
                plugins.post("https://example.org/events", {})
            connect.assert_not_called()

    def test_model_rejects_interrupted_and_remote_responses(self):
        for extra in (
            {"done_reason": "cancelled"},
            {"remote_model": "other"},
            {"done_reason": "length"},
        ):
            reply = dict(model="sample:v1", done=True, response="unexpected", **extra)
            with (
                patch("orvyn.local.api", return_value=reply),
                patch("orvyn.local.model_digest", return_value="same"),
                self.assertRaises(store.Problem),
            ):
                local.generate("sample:v1", "same", "test")

    def test_reject_cloud_capable_ollama(self):
        with patch(
            "orvyn.local.api", return_value={"cloud": {"disabled": False}}
        ) as api:
            with self.assertRaises(store.Problem):
                local.model_digest("foo:latest")
            api.assert_called_once_with("status")
        with (
            patch(
                "orvyn.local.api",
                side_effect=[
                    {"cloud": {"disabled": True}},
                    {
                        "models": [
                            {
                                "name": "foo:latest",
                                "digest": "a" * 64,
                                "remote_host": "remote",
                            }
                        ]
                    },
                ],
            ),
            self.assertRaises(store.Problem),
        ):
            local.model_digest("foo:latest")
