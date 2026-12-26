"""Real hub, Git publication, local managed protocol fixture and sandbox."""

import json
import os
import tempfile
import time
import unittest
from unittest.mock import patch

from orvyn import devrunner, goals
from orvyn.demo import Pilot
from orvyn.store import Problem, connect
from tests.test_automation import CLI
from tests.test_operations import iso
from tests.test_parallel import task
from tests.test_shared import stub


class Goals(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        p = self.p = Pilot(tmp.name)
        self.addCleanup(p.stop)
        bin_dir = p.root / "bin"
        bin_dir.mkdir()
        stub(
            bin_dir / "codex",
            CLI.replace('turn = "turn_"', 'turn = str(os.getpid()) + "turn_"').replace(
                'write_text("fixture")',
                'write_text("fixture" if not Path("feature").exists() else "repair")',
            ),
        )
        p.env.update(
            PATH=str(bin_dir) + os.pathsep + p.env["PATH"], FIXTURE=str(p.root)
        )
        p.boot()
        if self._testMethodName in ("test_barrier", "test_final_reservation"):
            p.cli("mode", "parallel", "--slots", "2")
            manifest = p.root / "manifest"
            manifest.write_text(
                json.dumps([task("One", "feature"), task("Two", "second")])
            )
            p.cli("plan", "Feature", "--file", p.plan, "--tasks", manifest)
        else:
            p.draft()
        p.cli("approve", "plan", "1")
        env = patch.dict(os.environ, ORVYN_HOME=p.env["ORVYN_HOME"])
        env.start()
        self.addCleanup(env.stop)
        self.db = connect()
        self.addCleanup(self.db.close)
        self.plan = json.loads(p.cli("goal", "template"))
        self.plan.update(
            start=iso(time.time() - 3),
            calls=2,
            repairs=1,
            workspace="Studio",
            reserve=50,
            cents=100,
        )
        self.plan["milestones"][0]["model"] = "fixture"
        self.plan["gates"] = [
            {
                "name": "feature",
                "argv": ["python3", "-c", "assert open('feature').read()=='repair'"],
            }
        ]

    def arm(self):
        if not devrunner.capabilities()["run"]:
            self.skipTest("requires isolated runner")
        self.key = goals.draft(self.db, self.plan)["digest"]
        goals.transition(self.db, "approve", self.key)
        goals.transition(self.db, "arm", self.key)

    def wait(self, state, count=1):
        for _ in range(180):
            r = goals.report(self.db)
            if len(r["actions"]) == count and r["actions"][-1]["state"] == state:
                return r
            if r["state"] == "paused":
                break
            time.sleep(0.1)
        self.fail(str((r["state"], r["reason"], r["actions"], r["gates"])))

    def publish(self, n=1):
        # Context flags can precede retrieval. Never modify a provider's live tree.
        for _ in range(200):
            if self.db.execute(
                "SELECT 1 FROM plans p JOIN goal_actions a USING(run) WHERE p.id=? AND a.state='publication'",
                (n,),
            ).fetchone():
                break
            time.sleep(0.05)
        else:
            self.fail(f"T{n} did not return a checked tree")
        t = self.db.execute("SELECT run FROM plans WHERE id=?", (n,)).fetchone()
        path = self.db.execute(
            "SELECT workspace FROM attempts WHERE run=?", (t["run"],)
        ).fetchone()[0]
        for args in (
            ("add", "."),
            ("commit", "-qm", "result"),
            ("push", "origin", "HEAD"),
        ):
            self.p.git("-C", path, *args)
        self.p.cli("provider", "sync", t["run"], "--workspace", "Studio")

    def test_repair(self):
        self.arm()
        r = self.wait("publication")
        self.assertEqual(r["gates"][0]["status"], "failed")
        self.publish()
        self.wait("publication", 2)
        self.publish()
        r = self.wait("passed", 2)
        self.assertEqual(r["calls_left"], 0)
        self.assertEqual(r["committed_cents"], 100)
        self.assertIn(r["actions"][-1]["sha"], r["documentation"])
        self.assertEqual(
            self.db.execute("SELECT failures FROM repairs").fetchone()[0], 1
        )

        self.assertFalse(r["quality"][0]["checks"]["Scope and source"])
        self.assertTrue(r["quality"][1]["checks"]["Test · feature"])
        self.plan["milestones"][0]["outcome"] = "Recheck before submission"
        goals.draft(self.db, self.plan)
        self.assertIn("newer goal", self.p.cli("submit", "--stopped", fail=True))

    def test_superseded(self):
        self.plan["start"] = iso(time.time() + 120)
        self.arm()
        self.plan["milestones"][0]["outcome"] = "updated"
        new = goals.draft(self.db, self.plan)
        self.assertTrue(new["diff"])
        for key in (self.key, new["digest"]):
            with self.assertRaises(Problem):
                goals.transition(self.db, "arm", key)
        self.p.cli("start", "--manual", "--model", "fixture", fail=True)
        self.assertFalse(goals.report(self.db)["actions"])

    def test_invalid(self):
        self.plan["milestones"][0]["depends"] = [1]
        with self.assertRaises(Problem):
            goals.draft(self.db, self.plan)

    def test_barrier(self):
        # Let W02 finish its turn and enter a slow test before W01 crosses 90%.
        fixture = CLI.replace(
            'turn = "turn_"', 'turn = str(os.getpid()) + "turn_"'
        ).replace(
            'Path(os.getenv("FILE","feature")).write_text("fixture")',
            """import time
            if "second" in params["input"][0]["text"].split("Paths: ")[1].splitlines()[0]:
                Path("second").write_text("fixture")
                os.environ["SAMPLE"]="20"
            else:
                for i in range(400):
                    if (root/"testing").exists(): break
                    time.sleep(.05)
                Path("feature").write_text("fixture")""",
        )
        stub(self.p.root / "bin" / "codex", fixture)
        self.plan["milestones"][1].update(worker="W02", model="fixture")
        self.plan.update(concurrency=2, repairs=0, test_slots=2)
        self.plan["gates"][0]["argv"] = [
            "python3",
            "-c",
            "import os,time;time.sleep(4 if os.path.exists('second') else 0)",
        ]
        self.arm()
        for _ in range(150):
            if self.db.execute(
                "SELECT 1 FROM goal_checks JOIN goal_actions USING(run) WHERE task=2 AND status='running'"
            ).fetchone():
                break
            time.sleep(0.05)
        else:
            self.fail("W02 never entered the test runner")
        (self.p.root / "testing").touch()
        for _ in range(180):
            if self.db.execute("SELECT count(*) FROM batch").fetchone()[0] == 2:
                break
            time.sleep(0.1)
        self.assertEqual(self.db.execute("SELECT count(*) FROM batch").fetchone()[0], 2)
        self.assertEqual(
            self.db.execute("SELECT state FROM goal_actions WHERE task=2").fetchone()[
                0
            ],
            "testing",
        )
        self.publish(1)
        self.assertFalse(
            self.db.execute(
                "SELECT 1 FROM sessions WHERE archived IS NOT NULL"
            ).fetchone()
        )
        self.publish(2)
        for _ in range(150):
            if not self.db.execute("SELECT 1 FROM batch").fetchone():
                break
            time.sleep(0.1)
        self.assertEqual(
            [
                r[0]
                for r in self.db.execute(
                    "SELECT worker FROM sessions WHERE archived IS NOT NULL"
                )
            ],
            ["W01"],
        )
        self.assertEqual(
            [r[0] for r in self.db.execute("SELECT state FROM goal_actions")],
            ["passed", "passed"],
        )

    def test_stop_during_repair_and_recovery(self):
        self.arm()
        self.wait("publication")
        stub(
            self.p.root / "bin" / "codex",
            CLI.replace('turn = "turn_"', 'turn = "second_"').replace(
                'if os.getenv("WAIT"):', "if True:"
            ),
        )
        self.publish()
        self.wait("dispatch", 2)
        self.p.cli("stop", "all")
        self.p.stop(crash=True)
        self.p.boot()
        self.assertEqual(self.db.execute("SELECT recovery FROM hub").fetchone()[0], 1)
        with self.assertRaises(Problem):
            goals.transition(self.db, "resume", self.key)
        self.assertEqual(goals.report(self.db)["state"], "paused")
        self.assertEqual(len(goals.report(self.db)["actions"]), 2)
        self.assertEqual(
            self.db.execute("SELECT count(*) FROM attempts").fetchone()[0], 2
        )

    def stop_at_repair_boundary(self, *, after_request):
        self.arm()
        self.wait("publication")
        root = self.p.root
        where = (
            'if method=="turn/start":'
            if after_request
            else 'if method in ("thread/start","thread/resume"):'
        )
        stub(
            root / "bin" / "codex",
            CLI.replace('turn = "turn_"', 'turn = "retry_"').replace(
                where,
                where
                + """
            import time
            (root/"gap").touch()
            for i in range(600):
                if (root/"release").exists(): break
                time.sleep(.05)""",
                1,
            ),
        )
        self.publish()
        for i in range(300):
            if (root / "gap").exists():
                break
            time.sleep(0.1)
        self.addCleanup(lambda: (root / "release").touch())
        self.assertTrue((root / "gap").exists())
        self.p.cli("stop", "all")
        self.p.stop(crash=True)
        (root / "release").touch()
        self.p.boot()
        # Repeated requests cannot revive the interrupted occurrence.
        for i in range(2):
            with self.assertRaises(Problem):
                goals.transition(self.db, "resume", self.key)
        r = goals.report(self.db)
        self.assertEqual(r["state"], "paused")
        self.assertTrue(r["recovery"])
        self.assertEqual(r["provider_calls_reserved"], 2)
        self.assertEqual(r["unsettled_cents"], 100)
        self.assertEqual(len(r["actions"]), 2)
        self.assertEqual(
            (root / "requests").read_text().splitlines().count("turn/start"),
            2 if after_request else 1,
        )
        self.assertEqual(r["actions"][1]["state"], "unknown")
        self.p.cli("goal", "settle", r["actions"][1]["run"], "0", "unknown", fail=True)

    def test_stop_before_repair_turn(self):
        self.stop_at_repair_boundary(after_request=False)

    def test_stop_before_repair_receipt(self):
        self.stop_at_repair_boundary(after_request=True)

    def test_no_repairs(self):
        self.plan["repairs"] = 0
        self.arm()
        self.wait("publication")
        self.publish()
        report = self.wait("blocked")
        self.assertIn(
            "Gate feature exited 1 · repairs exhausted", report["actions"][0]["reason"]
        )
        self.assertEqual(report["calls_left"], 1)

    def test_budget(self):
        self.plan["cents"] = 50
        self.arm()
        self.wait("publication")
        self.publish()
        report = self.wait("retry")
        time.sleep(1.5)
        self.assertEqual(len(goals.report(self.db)["actions"]), 1)
        self.assertEqual(report["remaining_cents"], 0)
        self.p.cli("goal", "settle", report["actions"][0]["run"], "0", "free")
        self.wait("publication", 2)
        self.p.cli(
            "goal", "settle", report["actions"][0]["run"], "0", "free", fail=True
        )

    def test_backup_disarmed(self):
        import sqlite3
        from contextlib import closing

        from orvyn import backup

        self.plan["start"] = iso(time.time() + 120)
        self.arm()
        path = self.p.root / "backup"
        backup.export(self.db, path)
        with closing(sqlite3.connect(path)) as db:
            self.assertEqual(
                db.execute("SELECT state,lease FROM goals").fetchone(),
                ("disarmed", None),
            )
        self.assertEqual(goals.latest(self.db)["state"], "armed")

    def test_session_and_simulation(self):
        from orvyn import owner

        self.plan["start"] = iso(time.time() + 120)
        session = owner.Session("4321")
        session.connected = True
        result = owner.api(self.db, session, "goal", {"op": "draft", "plan": self.plan})
        key = result["digest"]
        with self.assertRaises(Problem):
            owner.api(self.db, session, "goal", {"op": "approve", "digest": key})
        request = {"id": "goal", "payload": {"op": "approve", "digest": key}}
        request.update(owner.api(self.db, session, "challenge", request))
        with self.assertRaises(Problem):
            session.confirm(self.db, request)
        request.update(owner.api(self.db, session, "challenge", request))
        request["payload"]["op"] = "arm"
        request["pin"] = "4321"
        with (
            patch("time.monotonic", return_value=session.challenge[3] + 3),
            self.assertRaisesRegex(Problem, "Changed action"),
        ):
            session.confirm(self.db, request)
        preview = json.loads(self.p.cli("goal", "simulate"))
        self.assertEqual(preview["waves"], [[1]])
        self.assertEqual(goals.latest(self.db)["state"], "draft")
        self.assertFalse((self.p.root / "requests").exists())

    def test_window(self):
        from orvyn import overnight

        self.plan.update(
            start=iso(time.time() + 60), policy="finish", finish_seconds=60
        )
        self.arm()
        end = json.loads(goals.latest(self.db)["body"])["end"]
        with patch.object(goals, "now", return_value=end - 3):
            overnight.tick(self.db)
            overnight.tick(self.db)
        self.assertIn("Finishing", goals.latest(self.db)["reason"])
        with patch.object(goals, "now", return_value=end):
            overnight.tick(self.db)
        self.assertEqual(goals.latest(self.db)["state"], "expired")
        self.assertFalse(goals.report(self.db)["actions"])
        with self.assertRaises(Problem):
            goals.stamp("2026-03-08T02:15:00", "America/New_York")

    def test_stale_scope_and_revocation(self):
        self.plan["start"] = iso(time.time() + 120)
        self.arm()
        goals.transition(self.db, "pause", self.key)
        from orvyn.store import write

        with write(self.db):
            self.db.execute("""UPDATE plans SET paths='["elsewhere"]'""")
        with self.assertRaisesRegex(Problem, "inputs changed"):
            goals.transition(self.db, "resume", self.key)
        self.assertEqual(goals.latest(self.db)["state"], "paused")

    def test_failed_final_repair(self):
        self.plan["gates"][0]["argv"] = ["python3", "-c", "import sys; sys.exit(7)"]
        self.arm()
        for n in (1, 2):
            self.wait("publication", n)
            self.publish()
        result = self.wait("blocked", 2)
        self.assertIn("Gate feature exited 7", result["actions"][-1]["reason"])
        self.assertEqual(
            self.db.execute("SELECT failures FROM repairs").fetchone()[0], 2
        )
        self.assertEqual(len(result["gates"]), 2)

    def test_browser(self):
        if not devrunner.capabilities()["preview"]:
            self.skipTest("Chromium unavailable")
        import threading

        from playwright.sync_api import sync_playwright

        from orvyn import owner

        server = owner.server()
        self.addCleanup(server.server_close)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.shutdown)
        self.plan["start"] = iso(time.time() + 120)
        with sync_playwright() as pw:
            browser = pw.chromium.launch(executable_path="/usr/bin/chromium")
            page = browser.new_page(viewport={"width": 390, "height": 844})
            errors = []
            page.on("pageerror", lambda err: errors.append(str(err)))
            page.set_default_timeout(10000)
            page.goto(server.link)
            page.get_by_role("button", name="Goals", exact=True).click()
            page.locator("#goal-plan").fill(json.dumps(self.plan))
            page.get_by_role("button", name="Save new revision").click()
            for label in ("Approve plan", "Arm window"):
                page.get_by_role("button", name=label, exact=True).click()
                page.locator("#hold").focus()
                page.keyboard.down("Space")
                page.locator("dialog").wait_for(state="hidden")
                page.keyboard.up("Space")
            page.get_by_role("button", name="Disarm", exact=True).click()
            page.get_by_text("Live run · disarmed").wait_for()
            self.assertEqual(errors, [])
            browser.close()

    def test_schema_11_recovery(self):
        p = self.p
        p.stop(crash=True)
        self.db.executescript("""
            DROP TABLE goal_reports;
            DROP TABLE goal_checks;
            DROP TABLE goal_actions;
            DROP TABLE goals;
            PRAGMA user_version=11;
        """)
        p.boot()
        self.assertEqual(self.db.execute("PRAGMA user_version").fetchone()[0], 13)
        self.assertEqual(p.status()["task"]["state"], "approved")
        self.assertTrue(p.status()["recovery"])
        self.assertIsNone(goals.latest(self.db))
        self.assertFalse(self.db.execute("PRAGMA foreign_key_check").fetchall())

    def test_missing_runner_never_arms(self):
        key = goals.draft(self.db, self.plan)["digest"]
        with (
            patch.object(devrunner, "capabilities", return_value={"run": False}),
            self.assertRaisesRegex(Problem, "runner unavailable"),
        ):
            goals.transition(self.db, "approve", key)
        self.assertEqual(goals.latest(self.db)["state"], "draft")
        self.assertFalse(goals.report(self.db)["actions"])

    def test_infrastructure_escalation(self):
        self.plan["gates"][0]["argv"] = ["orvyn-test-no-such-executable"]
        self.arm()
        r = self.wait("unknown")
        self.assertEqual(r["state"], "paused")
        self.assertEqual(r["gates"][0]["status"], "infrastructure")
        self.assertFalse(self.db.execute("SELECT 1 FROM repairs").fetchone())

    def test_current_source_and_candidate(self):
        from orvyn import integration, workflow

        self.plan["gates"][0]["argv"] = [
            "python3",
            "-c",
            "assert open('feature').read()=='fixture'",
        ]
        self.arm()
        self.wait("publication")
        self.publish()
        self.wait("passed")
        t = dict(workflow.current(self.db, 1))
        goals.require_source(self.db, t)
        for field in ("checkpoint", "target_sha"):
            with self.assertRaises(Problem):
                goals.require_source(self.db, t | {field: "0" * 40})
        self.p.cli("submit", "--stopped")
        self.p.cli("candidate")
        t = workflow.current(self.db, 1)
        self.assertTrue(t["candidate"])
        with self.assertRaisesRegex(Problem, "Missing passing ci"):
            integration.require_evidence(self.db, t)
        with (
            patch("orvyn.goal_quality.environment", return_value="changed"),
            self.assertRaises(Problem),
        ):
            goals.require_source(self.db, t)
        p = self.p
        review = p.root / "review"
        review.write_text("PASS\nVerified goal fixture")
        p.cli("review", "--file", review, "--sha", t["checkpoint"])
        ci = p.root / "ci.json"
        ci.write_text(
            json.dumps(
                {
                    "source": t["checkpoint"],
                    "candidate": t["candidate"],
                    "target": t["target_sha"],
                    "pr": 1,
                    "checks": [
                        {
                            "name": "tests",
                            "sha": t["candidate"],
                            "status": "pass",
                            "url": "https://example.invalid/fixture",
                        }
                    ],
                }
            )
        )
        p.cli("ci", "--file", ci, "--simulated")
        p.cli(
            "build",
            "--sha",
            t["candidate"],
            "--",
            "python3",
            "-c",
            "assert open('feature').read()=='fixture'",
        )
        approval = [
            "approve",
            "merge",
            t["checkpoint"],
            "--target",
            "main",
            "--target-sha",
            t["target_sha"],
            "--candidate",
            t["candidate"],
        ]
        self.assertIn("documentation", p.cli(*approval, fail=True))
        p.cli(
            "goal",
            "document",
            t["run"],
            "--candidate",
            "0" * 40,
            "--reviewed",
            fail=True,
        )
        p.cli("goal", "document", t["run"], "--candidate", t["candidate"], "--reviewed")
        p.cli(*approval)
        p.git("push", "-q", "origin", t["candidate"] + ":refs/heads/main")
        p.cli("complete")
        self.assertEqual(p.status()["task"]["state"], "done")

    def test_edit_between_reservation_and_provider_turn(self):
        # Block after the provider thread handshake, before the billable turn.
        stub(
            self.p.root / "bin" / "codex",
            CLI.replace(
                'if method in ("thread/start","thread/resume"):',
                """if method in ("thread/start","thread/resume"):
            import time
            (root/"reserved").touch()
            for i in range(500):
                if (root/"release").exists(): break
                time.sleep(.02)""",
            ),
        )
        self.arm()
        for _ in range(180):
            if (self.p.root / "reserved").is_file():
                break
            time.sleep(0.1)
        self.assertTrue((self.p.root / "reserved").is_file())
        self.plan["milestones"][0]["outcome"] = "Changed acceptance"
        new = goals.draft(self.db, self.plan)
        (self.p.root / "release").touch()
        for _ in range(120):
            old = goals.report(self.db, 1)
            if old["actions"][0]["state"] == "unknown":
                break
            time.sleep(0.1)
        self.assertEqual(old["state"], "superseded")
        self.assertEqual(old["actions"][0]["state"], "unknown")
        self.assertEqual(new["state"], "draft")
        self.assertNotIn(
            "turn/start", (self.p.root / "requests").read_text().splitlines()
        )

    def test_handoff_requires_stopped_published_attempt(self):
        p = self.p
        t = p.status()["task"]
        p.git("switch", "-qc", t["branch"], t["base"])
        p.cli("start", "--manual", "--model", "fixture")
        sha = p.commit("print('published')\n")
        p.cli("checkpoint", sha, "--next", "Check handoff")
        self.plan.update(calls=0, repairs=0, cents=0, reserve=0)
        self.plan["milestones"][0]["handoff"] = True
        self.plan["gates"][0]["argv"] = ["python3", "app.py"]
        with self.assertRaises(Problem):
            goals.draft(self.db, self.plan)
        p.cli("pause", "--stopped", "--reason", "Complete")
        self.arm()
        r = self.wait("passed")
        self.assertEqual(r["actions"][0]["sha"], sha)
        self.assertEqual(r["provider_calls_reserved"], 0)
        self.assertFalse((p.root / "requests").exists())
        self.assertEqual(
            self.db.execute("SELECT count(*) FROM attempts").fetchone()[0], 1
        )

    def test_policy_and_history(self):
        from orvyn.store import write

        self.plan.update(start=iso(time.time() + 120))
        with write(self.db):
            self.db.execute("INSERT INTO budgets(scope,workers) VALUES('project',1)")
        self.arm()
        goals.transition(self.db, "pause", self.key)
        with write(self.db):
            self.db.execute("DELETE FROM budgets")
        with self.assertRaisesRegex(Problem, "budget relaxed"):
            goals.transition(self.db, "resume", self.key)
        key = goals.report(self.db)["history"][0]["id"]
        saved = json.loads(self.p.cli("goal", "report", "--snapshot", str(key)))
        self.assertEqual(saved["state"], "paused")

    def test_revised_plan_preserves_failures(self):
        self.plan["repairs"] = 0
        self.arm()
        self.wait("publication")
        self.publish()
        self.wait("blocked")
        self.plan["objective"] = "Same defect, changed wording"
        self.arm()
        time.sleep(2.5)
        self.assertFalse(goals.report(self.db)["actions"])
        self.assertIn("Repair starts exhausted", goals.report(self.db)["reason"])

    def test_offline_handoff(self):
        from pathlib import Path

        from orvyn import policy

        if not policy.supported() or not devrunner.capabilities()["run"]:
            self.skipTest("requires local isolation")
        p = self.p
        p.stop()
        p.env["ORVYN_HOME"] = str(p.root / "offline")
        p.git("remote", "remove", "origin")
        p.cli("init", "--offline")
        p.boot()
        p.draft()
        p.cli("approve", "plan", "1")
        p.cli("start", "--manual", "--model", "fixture", "--worker", "W01")
        t = p.status()["task"]
        (Path(t["workspace"]) / "app.py").write_text("print(42)")
        p.cli("local", "save", t["run"], "--file", "app.py", "--next", "Review")
        p.cli("pause", "--reason", "finished", "--stopped")
        plan = p.root / "goal.json"
        plan.write_text(json.dumps(self.plan))
        p.cli("goal", "draft", plan, fail=True)
        self.plan.update(calls=0, repairs=0, reserve=0, cents=0)
        self.plan["milestones"][0]["handoff"] = True
        self.plan["gates"][0]["argv"] = ["python3", "app.py"]
        plan.write_text(json.dumps(self.plan))
        key = json.loads(p.cli("goal", "draft", plan))["digest"]
        for op in ("approve", "arm"):
            p.cli("goal", op, key)
        for _ in range(30):
            report = json.loads(p.cli("goal", "status"))
            if report["state"] not in ("running", "armed"):
                break
            time.sleep(0.2)
        self.assertEqual(report["state"], "complete", report["reason"])
        p.cli("submit", "--stopped")
        self.assertFalse(p.git("remote"))

    def test_final_reservation(self):
        self.plan["milestones"][1].update(worker="W02", model="fixture")
        self.plan.update(concurrency=2, cents=50)
        stub(
            self.p.root / "bin" / "codex", CLI.replace('"SAMPLE","91"', '"SAMPLE","10"')
        )
        self.arm()
        r = self.wait("publication")
        self.assertEqual(r["remaining_cents"], 0)
        self.assertEqual(r["calls_left"], 1)
        self.assertIn("budget", r["reason"])
        self.assertEqual(
            self.db.execute("SELECT count(*) FROM attempts").fetchone()[0], 1
        )
        self.assertEqual(
            (self.p.root / "requests").read_text().splitlines().count("turn/start"), 1
        )

    def test_successor_keeps_exhaustion(self):
        from orvyn.store import write

        with write(self.db):
            self.db.execute("INSERT INTO repairs VALUES(1,4)")
        self.p.cli("close", "1", "--reason", "same defect")
        self.p.cli("plan", "Renamed issue", "--file", self.p.plan)
        self.p.cli("approve", "plan", "2")
        self.plan["milestones"][0].update(task=2, successor_of=1)
        self.plan["start"] = iso(time.time() + 150)
        self.arm()
        self.assertEqual(
            self.db.execute("SELECT failures FROM repairs WHERE task=2").fetchone()[0],
            4,
        )
