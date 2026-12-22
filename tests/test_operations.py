"""Use isolated homes, a real hub process, Git origin and disposable SSH identities."""

import importlib.util
import json
import os
import tempfile
import time
import unittest
from datetime import datetime, timezone
from unittest.mock import patch

from orvyn import operations, reporting, windows
from orvyn.demo import FIX, Pilot
from orvyn.store import connect
from tests.test_shared import SSH, stub


def iso(ts):
    return (
        datetime.fromtimestamp(ts, timezone.utc)
        .replace(tzinfo=None, microsecond=0)
        .isoformat()
    )


class Operations(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.p = p = Pilot(tmp.name)
        p.env["ORVYN_BACKUP_KEY"] = str(p.root / "key")
        self.addCleanup(p.stop)
        p.boot()
        p.draft()
        env = patch.dict(os.environ, ORVYN_HOME=p.env["ORVYN_HOME"])
        env.start()
        self.addCleanup(env.stop)
        self.db = connect()
        self.addCleanup(self.db.close)

    def wait(self, check):
        for _ in range(80):
            if check():
                return
            time.sleep(0.1)
        self.fail("timed out waiting for operations service")

    def schedule(self, policy="finish", **kwargs):
        now = int(time.time())
        return self.p.cli(
            "schedule",
            "add",
            "work",
            "--task",
            "T1",
            "--worker",
            "W01",
            "--model",
            "test",
            "--via",
            "manual",
            "--zone",
            "UTC",
            "--start",
            iso(now - 60),
            "--end",
            iso(now + 600),
            "--repeat",
            "daily",
            "--policy",
            policy,
            **kwargs,
        )

    def test_stop_during_git_verification_prevents_check_launch(self):
        from orvyn import cli, git, workflow
        from orvyn.store import Problem

        p = self.p
        p.assign()
        sha = p.commit(FIX)
        p.cli("checkpoint", sha, "--next", "Review")
        marker = p.root / "unexpected"
        args = cli.parser().parse_args(["check", "--", "touch", str(marker)])
        original = git.clean_at

        def stop(*args):
            original(*args)
            operations.emergency(self.db, "all")

        with (
            patch("orvyn.git.clean_at", side_effect=stop),
            self.assertRaisesRegex(Problem, "Emergency stop"),
        ):
            workflow.record_check(self.db, args)
        self.assertFalse(marker.exists())

    def test_sleep_over_expired_offer_reopens_next_window_once(self):
        from orvyn.store import write

        p = self.p
        p.cli("approve", "plan", "1")
        now = int(time.time())
        start, end = now - 86460, now - 85800
        # Recreate sleep with a reserved, unclaimed ticket and a new window due.
        with write(self.db):
            self.db.execute(
                """INSERT INTO members(slot,role,workspace,binding,joined,enabled)
                VALUES('W01','worker','Studio','device',?,1)""",
                (start,),
            )
            self.db.execute(
                """INSERT INTO schedules(kind,task,worker,model,via,start,end,zone,repeat,policy,checked)
                VALUES('work',1,'W01','test','ssh',?,?,'UTC','daily','finish',?)""",
                (iso(start), iso(end), start + 20),
            )
            self.db.execute(
                "INSERT INTO occurrences VALUES(1,?,?,'reserved')", (start, end)
            )
            self.db.execute(
                """INSERT INTO offers(ticket,plan,binding,worker,state,previous,context)
                VALUES('expired',1,'device','W01','pending','approved',?)""",
                (json.dumps({"expires": end}),),
            )
            self.db.execute("UPDATE plans SET state='offered'")
        windows.tick(self.db)
        windows.tick(self.db)
        self.assertEqual(
            [r[0] for r in self.db.execute("SELECT state FROM offers ORDER BY rowid")],
            ["cancelled", "pending"],
        )
        self.assertEqual(
            [r[0] for r in self.db.execute("SELECT status FROM occurrences")],
            ["reserved", "reserved"],
        )

    def test_schedule_conflict_crash_and_stacked_stops(self):
        p = self.p
        self.schedule(fail=True)
        p.cli("approve", "plan", "1")
        p.cli("stop", "all")
        p.cli("stop", "W01")
        self.schedule()
        self.assertIn("conflict", self.schedule(fail=True))
        self.wait(
            lambda: self.db.execute(
                "SELECT 1 FROM occurrences WHERE status LIKE 'waiting%'"
            ).fetchone()
        )
        p.stop(crash=True)
        p.boot()
        p.cli("clear-stop", "all", "--approve")
        p.cli("clear-stop", "W01", "--approve")
        self.wait(
            lambda: self.db.execute(
                "SELECT 1 FROM occurrences WHERE status LIKE '%Recovery%'"
            ).fetchone()
        )
        self.assertEqual(p.status()["task"]["attempt"], 0)
        p.cli("recover", "--approve")
        self.wait(lambda: self.db.execute("SELECT 1 FROM attempts").fetchone())
        run = p.status()["task"]["run"]
        p.stop(crash=True)
        p.boot()
        p.cli("stop", "all")
        p.cli("recover", "--approve", "--run", run, "--outcome", "running", fail=True)
        p.cli("clear-stop", "all", "--approve", fail=True)
        p.cli("recover", "--approve", "--run", run, "--outcome", "stopped")
        self.assertEqual(p.status()["operations"]["stops"], ["all"])
        p.cli("clear-stop", "all", "--approve")
        windows.tick(self.db)
        self.assertEqual(p.status()["task"]["attempt"], 1)
        self.assertEqual(
            self.db.execute("SELECT count(*) FROM occurrences").fetchone()[0], 1
        )

    def test_paused_checkpoint_holds_flag_until_resolution(self):
        p = self.p
        p.cli("approve", "plan", "1")
        p.git("switch", "-qc", p.status()["task"]["branch"])
        self.schedule("pause")
        self.wait(lambda: self.db.execute("SELECT 1 FROM attempts").fetchone())
        t = p.status()["task"]
        sid = p.status()["context"]["sessions"][0]["session"]
        p.cli(
            "context",
            "sample",
            "W01",
            "--session",
            sid,
            "--run",
            t["run"],
            "--used",
            "90",
            "--window",
            "100",
        )
        self.assertFalse(p.status()["operations"]["controls"])
        operations.enforce(self.db, time.time() + 1200)
        sha = p.commit(FIX)
        p.cli("checkpoint", sha, "--next", "Review")
        p.cli("pause", "--reason", "window", "--stopped")
        self.assertTrue(p.status()["context"]["hold"])
        p.cli("resolve", t["run"], "--sha", "wrong", fail=True)
        p.cli("resolve", t["run"], "--sha", sha)
        self.assertFalse(p.status()["context"]["hold"])

    def test_independent_stops_and_missing_scheduled_usage(self):
        p = self.p
        p.cli("approve", "plan", "1")
        p.cli("budget", "set", "project", "--usage", "75")
        self.schedule()
        self.wait(lambda: operations.status(self.db)["scheduled_waits"])
        self.assertIn("request fresh usage for W01", p.cli("status"))
        self.assertEqual(p.status()["task"]["attempt"], 0)
        for scope in ("W01", "all", "all"):
            p.cli("stop", scope)
        alerts = [
            n
            for n in reporting.inbox(self.db, "terminal")
            if "stop.requested" in n["ref"]
        ]
        self.assertEqual(sorted(n["count"] for n in alerts), [1, 2])

    def test_finish_and_duration(self):
        p = self.p
        p.cli("approve", "plan", "1")
        self.schedule()
        self.wait(lambda: self.db.execute("SELECT 1 FROM attempts").fetchone())
        operations.enforce(self.db, time.time() + 1200)
        self.assertEqual(p.status()["operations"]["controls"], [])
        p.cli("budget", "set", "hub", "--seconds", "60")
        p.cli("budget", "set", "project", "--seconds", "600")
        operations.enforce(self.db, time.time() + 61)
        self.assertEqual(p.status()["operations"]["controls"][0]["reason"], "duration")

    def test_budget_reading_and_permissions(self):
        p = self.p
        p.cli("approve", "plan", "1")
        start = ("start", "--manual", "--model", "demo")
        p.cli("permission", "W01", "read-only", "--task", "T1")
        p.cli(*start, fail=True)
        p.cli("permission", "W01", "development")
        p.cli("budget", "set", "hub", "--cents", "100")
        p.cli("budget", "set", "project", "--usage", "70")
        self.assertIn("spending", p.cli(*start, fail=True))
        p.cli("budget", "spent", "hub", "100")
        self.assertIn("cap", p.cli(*start, fail=True))
        p.cli("budget", "spent", "hub", "50")
        self.assertIn("usage", p.cli(*start, fail=True))
        p.cli("budget", "clear", "project")
        p.cli(*start)
        p.cli("permission", "W01", "read-only", fail=True)

    @unittest.skipUnless(
        importlib.util.find_spec("cryptography"), "backup extra required"
    )
    def test_restore_from_second_destination_and_exhaust_repairs(self):
        p = self.p
        p.assign()
        sha = p.commit(FIX)
        p.cli("checkpoint", sha, "--next", "Retry")
        for _ in range(3):
            p.cli("check", "--", "false", "sensitive-argument", fail=True)
        p.cli("stop", "all")
        p.cli("backup", "keygen")
        for name in ("one", "two"):
            p.cli("backup", "add", name, "local", str(p.root / name))
        p.cli("backup", "add", "bad", "local", str(p.plan))
        self.assertIn("failed", p.cli("backup", "run", fail=True))
        file = next((p.root / "two").glob("*.ovb"))
        data = file.read_bytes()
        self.assertNotIn(sha.encode(), data)
        (p.root / "one").rename(p.root / "offline")
        p.cli("verify-backup", str(file))
        p.cli("restore", str(file), "--approve", fail=True)
        p.stop(crash=True)
        p.env["ORVYN_HOME"] = str(p.root / "restored")
        file.write_bytes(data[:-1] + bytes([data[-1] ^ 255]))
        self.assertIn(
            "authentication", p.cli("restore", str(file), "--approve", fail=True)
        )
        file.write_bytes(data)
        p.cli("restore", str(file), "--approve")
        p.boot()
        status = p.status()
        self.assertTrue(status["recovery"])
        self.assertEqual(status["operations"]["stops"], ["all"])
        self.assertEqual(status["task"]["checkpoint"], sha)
        self.assertNotIn("sensitive-argument", p.cli("report"))
        p.cli(
            "recover",
            "--approve",
            "--run",
            status["task"]["run"],
            "--outcome",
            "stopped",
        )
        p.cli("clear-stop", "all", "--approve")
        p.cli("check", "--", "false", fail=True)
        self.assertIn("limit", p.cli("check", "--", "true", fail=True))
        self.assertEqual(
            sum(n["topic"] == "exhausted" for n in json.loads(p.cli("inbox"))), 1
        )

    def test_documentation_ages_out_with_approved_revision(self):
        p = self.p
        self.assertEqual(
            json.loads(p.cli("health"))["approvals"], [{"task": 1, "kind": "plan"}]
        )
        p.cli("approve", "plan", "1")
        quality = p.root / "quality.json"
        quality.write_text(
            json.dumps(
                {"documents": {"README.md": 1, "docs/run.md": None}, "coverage": 78}
            )
        )
        report = json.loads(p.cli("health", "--quality", str(quality)))
        self.assertEqual(report["metrics"]["docs"], 50)
        self.assertGreaterEqual(report["age_seconds"]["docs"], 0)
        self.assertEqual(
            [d["status"] for d in report["documents"]], ["current", "missing"]
        )
        quality.write_text(json.dumps({"documents": {"README.md": 2}}))
        p.cli("health", "--quality", str(quality), fail=True)
        p.cli("close", "1", "--reason", "superseded")
        p.draft()
        p.cli("approve", "plan", "2")
        report = json.loads(p.cli("health"))
        self.assertIsNone(report["metrics"]["docs"])
        self.assertEqual(report["documents"][0]["status"], "outdated")

    def test_private_theme_health_and_audit(self):
        p = self.p
        p.cli("audit", "--level", "detailed")
        p.cli("notify", "terminal", "failure", "off")
        p.assign()
        sha = p.commit(FIX)
        p.cli("checkpoint", sha, "--next", "secret-123")
        p.cli("check", "--", "false", "secret-456", fail=True)
        self.assertIn("false [arguments omitted]", p.cli("audit"))
        self.assertNotIn("secret", p.cli("audit"))
        self.assertNotIn("secret-456", p.cli("report"))
        self.assertNotIn("failure", p.cli("inbox"))
        self.assertIn("failure", p.cli("inbox", "--channel", "dashboard"))
        report = json.loads(p.cli("health"))
        self.assertEqual(report["score"], 0)
        self.assertEqual(report["period_failures"], [{"task": 1, "failures": 1}])
        self.assertEqual(report["evidence"]["tests"]["latest"]["passed"], 0)
        theme = p.root / "palette"
        p.cli("theme", "use", "--preset", "contrast")
        p.cli("theme", "export", str(theme))
        p.cli("theme", "edit", "--logo", "ASCII")
        p.cli("theme", "import", str(theme))
        self.assertEqual(reporting.palette(self.db), reporting.PRESETS["contrast"])
        theme.write_text(json.dumps(dict(reporting.PRESETS["night"], logo="\x1b[2J")))
        p.cli("theme", "import", str(theme), fail=True)

    def test_mobile_forced_command_expiry_and_revocation(self):
        p = self.p
        stub(p.root / "ssh", SSH.replace("orvyn-relay", "orvyn-control"))
        p.env.update(PATH=str(p.root) + os.pathsep + p.env["PATH"], KEYS=str(p.root))
        p.call(["ssh-keygen", "-t", "ed25519", "-q", "-N", "", "-f", p.root / "device"])

        def pair():
            line = p.cli("device", "pair", "phone", "--key", str(p.root / "device.pub"))
            (p.root / "phone").write_text(line)

        pair()
        p.cli("mobile", "phone", "approve", "plan", "1")
        p.cli("mobile", "phone", "stop", "all")
        self.assertIn("mobile/phone", p.cli("audit"))
        for cmd in (
            "hub",
            "check",
            "audit",
            "watch",
            "backup",
            "device",
            "lock",
            "remote",
        ):
            p.cli("mobile", "phone", cmd, fail=True)
        p.cli("device", "revoke", "phone")
        p.cli("mobile", "phone", "status", fail=True)
        pair()
        self.db.execute("UPDATE devices SET expires=0")
        p.cli("mobile", "phone", "clear-stop", "all", "--approve", fail=True)
        self.assertEqual(p.status()["operations"]["stops"], ["all"])

    def test_scheduled_managed_stop_reaches_real_controller(self):
        from tests.test_automation import CLI

        p = self.p
        stub(p.root / "codex", CLI)
        p.env.update(
            PATH=str(p.root) + os.pathsep + p.env["PATH"], FIXTURE=str(p.root), WAIT="1"
        )
        p.stop()
        p.boot()
        p.cli("approve", "plan", "1")
        now = int(time.time())
        p.cli(
            "schedule",
            "add",
            "work",
            "--task",
            "T1",
            "--worker",
            "W01",
            "--model",
            "fixture",
            "--workspace",
            "Studio",
            "--via",
            "managed",
            "--context-events",
            "--zone",
            "UTC",
            "--start",
            iso(now - 30),
            "--end",
            iso(now + 300),
        )
        self.wait(
            lambda: self.db.execute("SELECT 1 FROM sessions WHERE flagged=1").fetchone()
        )
        self.assertEqual(p.status()["task"]["state"], "running")
        p.cli("stop", "W01")
        self.wait(
            lambda: self.db.execute(
                "SELECT 1 FROM jobs WHERE state='interrupted'"
            ).fetchone()
        )
        self.assertIn("turn/interrupt", (p.root / "requests").read_text())
        self.assertEqual(p.status()["task"]["state"], "paused")
        self.assertTrue(p.status()["context"]["hold"])
        self.assertEqual(
            (p.root / "requests").read_text().splitlines().count("turn/start"), 1
        )

    @unittest.skipUnless(
        importlib.util.find_spec("cryptography"), "backup extra required"
    )
    def test_delivery_snapshot_scrubs_capabilities_and_coalesces(self):
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM

        from orvyn import backup

        p = self.p
        p.cli("backup", "keygen")
        p.cli("backup", "add", "vault", "local", str(p.root / "vault"))
        p.stop()
        db = self.db
        db.execute(
            "INSERT INTO devices VALUES('phone','PRIVATE_BINDING','PRIVATE_FINGERPRINT',9999999999)"
        )
        db.execute(
            "INSERT INTO members(slot,role,workspace,binding,request) VALUES('W01','worker','Studio','PRIVATE_WORKER','PRIVATE_TICKET')"
        )
        operations.save(db, "unlock", {"hash": "PRIVATE_PIN"})
        db.executemany(
            "INSERT INTO triggers VALUES('backup',?)", [("completion",), ("schedule",)]
        )
        with patch.dict(os.environ, ORVYN_BACKUP_KEY=p.env["ORVYN_BACKUP_KEY"]):
            result = json.loads(backup.snapshot(db, automatic=True))
            self.assertIsNone(backup.snapshot(db, automatic=True))
        self.assertEqual(set(result["triggers"]), {"schedule", "completion"})
        data = (p.root / "vault" / result["snapshot"]).read_bytes()
        k = (p.root / "key").read_bytes()
        n = len(backup.HEADER)
        plain = AESGCM(k).decrypt(data[n : n + 12], data[n + 12 :], backup.HEADER)
        self.assertNotIn(b"PRIVATE_", plain)

    @unittest.skipUnless(
        importlib.util.find_spec("cryptography"), "backup extra required"
    )
    def test_interrupted_snapshot_and_preparation_failures_are_visible(self):
        from orvyn import backup
        from orvyn.store import Problem

        p = self.p
        p.env["ORVYN_BACKUP_KEY"] = str(p.repo / "misplaced")
        p.cli("backup", "keygen", fail=True)
        self.assertFalse((p.repo / "misplaced").exists())
        p.env["ORVYN_BACKUP_KEY"] = str(p.root / "key")
        p.cli("backup", "add", "vault", "local", str(p.root / "vault"))
        p.cli("backup", "run", fail=True)
        self.assertEqual(
            json.loads(p.cli("backup", "list"))["deliveries"][0]["state"], "failed"
        )
        p.cli("backup", "keygen")
        p.stop()
        db = self.db
        db.execute("INSERT INTO deliveries VALUES('old','vault','pending')")
        with patch.dict(os.environ, ORVYN_BACKUP_KEY=p.env["ORVYN_BACKUP_KEY"]):
            result = json.loads(backup.snapshot(db, automatic=True))
        self.assertIn("interrupted", result["triggers"])
        self.assertEqual(result["delivery"], {"vault": "verified"})
        self.assertEqual(
            db.execute("SELECT state FROM deliveries WHERE snapshot='old'").fetchone()[
                0
            ],
            "interrupted",
        )
        db.execute("DROP TABLE stops")
        with self.assertRaisesRegex(Problem, "Incomplete snapshot schema"):
            backup.verify(db)

    def test_schedule_and_completion_reports(self):
        p = self.p
        now = time.time()
        p.cli(
            "schedule",
            "add",
            "report",
            "--zone",
            "UTC",
            "--start",
            iso(now - 30),
            "--end",
            iso(now + 300),
        )
        self.wait(lambda: self.db.execute("SELECT 1 FROM reports").fetchone())
        from orvyn.store import event, write

        with write(self.db):
            event(self.db, "completed", task_id=1, approved="a" * 40)
        self.wait(
            lambda: self.db.execute("SELECT count(*) FROM reports").fetchone()[0] == 2
        )
        self.assertEqual(
            json.loads(p.cli("health", "--history"))[0]["merged"][0]["sha"], "a" * 40
        )

    def test_unlock_throttle_and_expiry(self):
        from types import SimpleNamespace

        from orvyn import access
        from orvyn.store import Problem

        a = SimpleNamespace(command="lock", action="set", ttl=60)
        db = self.db
        with patch("getpass.getpass", return_value="Password 123"):
            access.local(db, a)
        a.action = "unlock"
        with patch("getpass.getpass", return_value="bad"), self.assertRaises(Problem):
            access.local(db, a)
        with patch("getpass.getpass", return_value="Password 123"):
            with self.assertRaisesRegex(Problem, "Wait"):
                access.local(db, a)
            with patch("orvyn.access.time.time", return_value=time.time() + 10):
                access.local(db, a)
                access.local(db, SimpleNamespace(command="status"))
        with (
            patch("orvyn.access.time.time", return_value=time.time() + 100),
            self.assertRaises(Problem),
        ):
            access.local(db, SimpleNamespace(command="status"))

    def test_missed_occurrence_never_catches_up_after_recovery(self):
        p = self.p
        p.cli("approve", "plan", "1")
        p.cli("stop", "all")
        self.schedule()
        p.stop(crash=True)
        # Move the scheduled interval and last scheduler heartbeat across a missed window.
        now = int(time.time())
        self.db.execute("DELETE FROM occurrences")
        self.db.execute(
            "UPDATE schedules SET start=?,end=?,checked=?",
            (iso(now - 300), iso(now - 60), now - 360),
        )
        p.boot()
        self.wait(
            lambda: self.db.execute(
                "SELECT 1 FROM occurrences WHERE status='missed'"
            ).fetchone()
        )
        p.cli("recover", "--approve")
        p.cli("clear-stop", "all", "--approve")
        p.cli("start", "--manual", "--model", "fixture", fail=True)
        self.assertEqual(p.status()["task"]["attempt"], 0)

    def test_outbound_routes_group_disable_and_minimize(self):
        from orvyn.store import event, write

        p = self.p
        p.cli("notify", "telegram", "approval", "on")
        p.cli("notify", "discord", "approval", "off")
        # Exercise transport selection synchronously, without real external calls.
        with (
            patch("orvyn.reporting.send") as send,
            patch("orvyn.reporting.write", lambda db, recover: write(db, admin=True)),
        ):
            p.stop()
            with write(self.db, admin=True):
                for _ in range(2):
                    event(self.db, "draft", task_id=1, reason="private")
            reporting.deliver(self.db)
            send.assert_called_once_with("telegram", "Orvyn · approval · T1")
        self.assertEqual(reporting.inbox(self.db, "telegram")[0]["count"], 2)

    def test_stale_usage_blocks_in_both_scopes(self):
        p = self.p
        p.cli("budget", "set", "hub", "--usage", "90")
        p.cli("budget", "set", "project", "--usage", "75")
        now = int(time.time())
        self.db.execute(
            "INSERT INTO members(slot,workspace,role,reading,observed) VALUES('W01','Studio','worker',?,?)",
            (json.dumps([{"used": 76, "reset": None}]), now),
        )
        self.assertEqual(
            list(operations.limits(self.db, "W01")),
            ["project budget · usage threshold"],
        )
        self.db.execute("UPDATE members SET observed=observed-301")
        self.assertEqual(len(list(operations.limits(self.db, "W01"))), 2)
        self.assertIsNone(self.db.execute("SELECT request FROM members").fetchone()[0])


class Unit(unittest.TestCase):
    def test_spring_gap_and_fall_fold(self):
        s = {
            "zone": "America/New_York",
            "repeat": "daily",
            "start": "2026-03-07T02:15",
            "end": "2026-03-07T02:45",
        }
        slots = list(windows.spans(s, 0, 2))
        self.assertEqual(slots[1][0] - slots[0][0], 47 * 3600)
        s.update(start="2026-10-31T01:15", end="2026-10-31T01:45")
        slots = list(windows.spans(s, 0, 3))
        self.assertEqual(slots[2][0] - slots[1][0], 25 * 3600)

    def test_score_rounds_after_combining_weights(self):
        policy = {
            "weights": {"tests": 1, "builds": 1, "delivery": 1},
            "required": [],
            "threshold": 100,
        }
        result = reporting.score(dict.fromkeys(policy["weights"], 100), policy)
        self.assertEqual(result["score"], 100)
        self.assertEqual(result["rating"], "healthy")

    def test_score_explains_missing_inputs(self):
        policy = {
            "weights": {"tests": 75, "delivery": 25, "docs": 10},
            "required": ["tests"],
            "threshold": 70,
        }
        self.assertEqual(
            reporting.score({"tests": 80, "delivery": 60, "docs": None}, policy)[
                "score"
            ],
            75,
        )
        self.assertIsNone(
            reporting.score({"tests": None, "delivery": 60, "docs": 90}, policy)[
                "score"
            ]
        )
