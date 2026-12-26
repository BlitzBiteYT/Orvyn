"""Shared relay with separate device keys, a private Git origin and simulated Codex profiles."""

import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
import zlib

from orvyn.accounts import windows
from orvyn.demo import FIX, TEST, Pilot

APP = r"""
import json,os,sys
for line in sys.stdin:
    rpc=json.loads(line)
    if "id" not in rpc:
        continue
    result={}
    if rpc["method"]=="account/read":
        result={"account":{"type":"chatgpt","email":"private@example.invalid","planType":os.getenv("PLAN","business"),"workspaceName":"Studio"}}
    if rpc["method"]=="account/rateLimits/read":
        result={"accountId":"secret","rateLimitsByLimitId":{"codex":{"primary":{"usedPercent":34,"windowDurationMins":300}}}}
    print(json.dumps({"id":rpc["id"],"result":result}),flush=True)
"""
SSH = r"""
import os,sys,shlex
alias=sys.argv[-2]
assert sys.argv[-1]=="orvyn-relay"
os.environ['SSH_ORIGINAL_COMMAND']=sys.argv[-1]
token=open(os.path.join(os.environ["KEYS"],alias)).read().split('"')[1]
cmd=shlex.split(token)
# Source checkout under test. The live OpenSSH test uses -I and a wheel.
cmd.remove("-I")
os.execv(cmd[0],cmd)
"""


def stub(path, code):
    path.write_text("#!" + sys.executable + "\n" + code)
    path.chmod(0o700)


@unittest.skipUnless(shutil.which("ssh-keygen"), "OpenSSH not installed")
class Shared(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.p = p = Pilot(tmp.name)
        self.addCleanup(p.stop)
        p.boot()
        self.bin = p.root / "bin"
        self.bin.mkdir()
        stub(self.bin / "codex", APP)
        stub(self.bin / "ssh", SSH)
        p.env.update(PATH=str(self.bin) + os.pathsep + p.env["PATH"], KEYS=str(p.root))
        self.sql = sqlite3.connect(p.root / "state" / "state.sqlite3")
        self.addCleanup(self.sql.close)

    def scene(self):
        row = self.sql.execute(
            "SELECT scene FROM timeline ORDER BY id DESC LIMIT 1"
        ).fetchone()
        return json.loads(zlib.decompress(row[0]))

    def register(self, slot):
        p = self.p
        key = p.root / (slot + ".key")
        p.call(["ssh-keygen", "-t", "ed25519", "-q", "-N", "", "-f", key])
        entry = p.cli(
            "accounts",
            "pair",
            slot,
            "--workspace",
            "Studio",
            "--key",
            str(key) + ".pub",
        )
        self.assertTrue(entry.startswith('restrict,command="'))
        (p.root / slot).write_text(entry + "\n")

    def remote(self, slot, *args, fail=False):
        result = self.p.cli("remote", slot, *args, fail=fail)
        return result if fail else json.loads(result)

    def pair(self, slot):
        self.register(slot)
        self.remote(slot, "pair", "--workspace", "Studio")

    def assign(self, slot, cmd="assign"):
        self.p.cli(cmd, "T1", slot, "--model", "demo")
        return self.remote(slot, "inbox")["ticket"]

    def claim(self, slot, ticket, fail=False):
        return self.remote(slot, "claim", ticket, "--workspace", "Studio", fail=fail)

    def checkpoint(self, slot, task, sha):
        return self.remote(
            slot,
            "checkpoint",
            task["run"],
            sha,
            "--next",
            "Run tests",
            "--summary",
            "Implemented version flag",
        )

    def test_collect_result_while_stopped_under_recovery(self):
        p = self.p
        self.pair("W01")
        self.pair("W02")
        p.draft()
        p.cli("approve", "plan", "1")
        job = self.claim("W01", self.assign("W01"))
        p.git("switch", "-qc", job["branch"], job["start"])
        sha = p.commit(FIX)
        p.stop(crash=True)
        p.boot()
        p.cli("stop", "all")
        inbox = self.remote("W01", "inbox")
        self.assertTrue(inbox["recovery_hold"])
        self.assertEqual(inbox["pause_requested"], "emergency")
        self.checkpoint("W01", job, sha)
        result = ("result", job["run"], sha, "--stopped", "--evidence", p.plan)
        self.remote("W02", *result, fail=True)
        self.assertEqual(self.remote("W01", *result)["state"], "reporting")
        self.remote("W01", *result, fail=True)
        status = p.status()
        self.assertTrue(status["recovery"])
        self.assertIn("finished", status["operations"]["controls"][0]["status"])
        p.cli(
            "recover",
            "--approve",
            "--run",
            job["run"],
            "--outcome",
            "running",
            fail=True,
        )
        p.cli("recover", "--approve", "--run", job["run"], "--outcome", "finished")
        status = p.status()
        self.assertEqual(status["operations"]["stops"], ["all"])
        self.assertEqual(status["task"]["state"], "paused")
        self.assertEqual(status["task"]["checkpoint"], sha)
        self.assertEqual(status["task"]["attempt"], 1)
        self.assertFalse(status["recovery"])
        self.assertEqual(len(json.loads(p.cli("report"))["worker_evidence"]), 1)

    def test_worker_pause_does_not_complete_context_batch(self):
        p = self.p
        self.pair("W01")
        p.draft()
        p.cli("approve", "plan", "1")
        job = self.claim("W01", self.assign("W01"))
        p.git("switch", "-qc", job["branch"], job["start"])
        sha = p.commit(FIX)
        p.cli(
            "context",
            "sample",
            "W01",
            "--session",
            p.status()["context"]["sessions"][0]["session"],
            "--run",
            job["run"],
            "--used",
            "90",
            "--window",
            "100",
        )
        self.checkpoint("W01", job, sha)
        self.remote("W01", "pause", job["run"], "--reason", "interrupted", "--stopped")
        self.assertTrue(p.status()["context"]["hold"])
        self.assertEqual(self.scene()["flags"], ["W01"])
        self.assertEqual(
            self.scene()["batch"], [{"worker": "W01", "task": 1, "state": "paused"}]
        )
        p.cli("resolve", job["run"], "--sha", sha)
        self.assertFalse(self.scene()["flags"])
        self.assertFalse(self.scene()["batch"])
        self.assertFalse(p.status()["context"]["hold"])

    def test_task_messages_use_verified_device_and_run(self):
        p = self.p
        self.pair("W01")
        self.pair("W02")
        p.draft()
        p.cli("approve", "plan", "1")
        one = self.claim("W01", self.assign("W01"))

        def send(slot, data, success):
            response = subprocess.run(
                [*p.app, "remote", slot, "collaborate", one["run"]],
                input=json.dumps(data),
                capture_output=True,
                cwd=p.repo,
                env=p.env,
                text=True,
                timeout=30,
                check=False,
            )
            self.assertEqual(response.returncode == 0, success, response.stderr)
            if success:
                return json.loads(response.stdout)

        send("W02", {"op": "thread"}, False)
        send("W01", {"op": "approve", "id": 1}, False)
        send(
            "W01",
            {
                "op": "ask",
                "recipient": "W02",
                "actor": "owner",
                "task": 1,
                "body": "Please review the contract.",
            },
            True,
        )
        self.assertEqual(send("W01", {"op": "thread"}, True)[0]["actor"], "W01")
        p.cli("accounts", "revoke", "W01")
        send("W01", {"op": "thread"}, False)

    def test_handoff(self):
        p = self.p
        self.pair("W01")
        self.pair("W02")
        p.draft()
        p.cli("approve", "plan", "1")
        ticket = self.assign("W01")
        self.assertIn("unauthorized", self.claim("W02", ticket, fail=True))
        one = self.claim("W01", ticket)
        self.claim("W01", ticket, fail=True)
        self.remote("W01", "attach", one["run"], "--cloud", "cloud-1")
        p.cli("handoff", "T1", "W02", "--model", "demo", fail=True)
        p.git("switch", "-qc", one["branch"], one["start"])
        (p.repo / "test_version.py").write_text(TEST)
        sha = p.commit("print('hello')\n")
        self.remote(
            "W02",
            "checkpoint",
            one["run"],
            sha,
            "--next",
            "untrusted",
            "--summary",
            "other",
            fail=True,
        )
        self.checkpoint("W01", one, sha)
        p.test(fail=True)
        self.remote("W01", "pause", one["run"], "--reason", "usage", "--stopped")
        ticket = self.assign("W02", "handoff")
        offered = self.scene()["tasks"][0]
        self.assertEqual((offered["worker"], offered["offered_to"]), ("W01", "W02"))
        p.stop(crash=True)
        p.boot()
        self.assertIn("Recovery", self.claim("W02", ticket, fail=True))
        p.cli("recover", "--approve")
        two = self.claim("W02", ticket)
        claimed = self.scene()["tasks"][0]
        self.assertEqual(
            (claimed["worker"], claimed["offered_to"], claimed["attempt"]),
            ("W02", None, 2),
        )
        actions = [
            c
            for row in self.sql.execute("SELECT cues FROM timeline ORDER BY id")
            for c in json.loads(row[0])
            if c["kind"] == "assigned"
        ]
        self.assertEqual(
            [(c["from"], c["worker"]) for c in actions], [(None, "W01"), ("W01", "W02")]
        )
        self.assertEqual(two["start"], sha)
        self.assertNotEqual(one["branch"], two["branch"])
        self.assertEqual(two["handoff"]["summary"], "Implemented version flag")
        self.assertFalse(two["handoff"]["last_check"]["passed"])
        self.assertIn(
            "Stale",
            self.remote(
                "W01",
                "result",
                one["run"],
                sha,
                "--stopped",
                "--evidence",
                p.plan,
                fail=True,
            ),
        )
        self.assertEqual(len(json.loads(p.cli("report"))["late_reports"]), 1)
        self.assertEqual(p.status()["task"]["attempt"], 2)
        p.git("switch", "-qc", two["branch"], sha)
        new = p.commit(FIX)
        self.checkpoint("W02", two, new)
        self.remote("W02", "result", two["run"], new, "--stopped", "--evidence", p.plan)
        p.cli("submit", "--stopped", fail=True)
        p.test()
        p.submit()
        self.assertEqual(p.status()["task"]["state"], "reviewed")

    def test_pair_expiry_workspace_and_revocation(self):
        p = self.p
        self.register("W01")
        self.assertIn(
            "mismatch", self.remote("W01", "pair", "--workspace", "Other", fail=True)
        )
        p.env["PLAN"] = "plus"
        self.assertIn(
            "mismatch", self.remote("W01", "pair", "--workspace", "Studio", fail=True)
        )
        p.env.pop("PLAN")
        self.sql.execute("UPDATE members SET expires=0")
        self.sql.commit()
        self.assertIn(
            "expired", self.remote("W01", "pair", "--workspace", "Studio", fail=True)
        )
        self.pair("W02")
        self.remote("W02", "pair", "--workspace", "Studio", fail=True)
        p.draft()
        p.cli("approve", "plan", "1")
        self.claim("W02", self.assign("W02"))
        p.cli("accounts", "revoke", "W02")
        self.assertTrue(p.status()["recovery"])
        self.remote("W02", "inbox", fail=True)

    def test_reserve_and_cancel(self):
        p = self.p
        self.pair("R01")
        p.draft()
        p.cli("approve", "plan", "1")
        p.cli("assign", "T1", "R01", "--model", "demo", fail=True)
        p.cli("accounts", "activate", "--reason", "scheduled coverage")
        ticket = self.assign("R01")
        p.cli("cancel", "T1")
        self.claim("R01", ticket, fail=True)
        self.claim("R01", self.assign("R01"))
        self.assertFalse(
            self.sql.execute("SELECT enabled FROM members WHERE slot='R01'").fetchone()[
                0
            ]
        )

    def test_usage(self):
        p = self.p
        self.pair("W01")
        self.pair("W02")
        p.cli("accounts", "local", "--workspace", "Studio")
        proc = subprocess.Popen(
            [*p.app, "remote", "W01", "listen", "--workspace", "Studio"],
            cwd=p.repo,
            env=p.env,
            stdout=subprocess.PIPE,
        )
        try:
            self.assertIn(b"Connected", proc.stdout.readline())
            rows = json.loads(p.cli("usage", "--all", "--timeout", "4", "--json"))
            self.assertEqual([r["slot"] for r in rows], ["M01", "W01", "W02"])
            self.assertEqual(rows[0]["windows"], rows[1]["windows"])
            self.assertEqual(rows[1]["windows"][0]["used"], 34)
            self.assertIsNone(rows[1]["windows"][0]["reset"])
            self.assertIn("Offline", rows[2]["error"])
            self.assertNotIn("secret", str(rows))
            self.assertNotIn("private@", str(rows))
        finally:
            proc.terminate()
            proc.wait(timeout=5)
            proc.stdout.close()

    def test_workspace_switch_blocks_manager(self):
        p = self.p
        p.cli("accounts", "local", "--workspace", "Studio")
        p.env["PLAN"] = "plus"
        self.assertIn("mismatch", p.cli("plan", "hello", fail=True))
        self.assertIsNone(p.status()["task"])

    def test_existing_phase_one_database(self):
        p = self.p
        p.draft()
        p.stop()
        self.sql.executescript(
            "DROP TABLE offers; DROP TABLE late_reports; DROP TABLE members; PRAGMA user_version=0;"
        )
        p.boot()
        self.assertEqual(p.status()["task"]["state"], "draft")
        self.assertEqual(self.sql.execute("PRAGMA user_version").fetchone()[0], 13)
        self.pair("W01")
        p.cli("approve", "plan", "1")

    def test_worker_cannot_call_owner_operations(self):
        self.pair("W01")
        p = self.p
        p.draft()
        gateway = [str(self.bin / "ssh"), "W01", "orvyn-relay"]
        for action in (
            "approve",
            "recover",
            "start",
            "usage",
            "revoke",
            "report",
            "check",
        ):
            proc = subprocess.run(
                gateway,
                input=json.dumps({"action": action, "slot": "M01"}) + "\n",
                text=True,
                cwd=p.repo,
                env=p.env,
                capture_output=True,
                check=True,
            )
            self.assertIn("error", json.loads(proc.stdout))
        self.assertEqual(p.status()["task"]["state"], "draft")

    def test_legacy_bucket(self):
        row = windows(
            {"rateLimits": {"secondary": {"usedPercent": 0, "resetsAt": 1700000000}}}
        )[0]
        self.assertEqual(row["window"], "secondary")
        self.assertEqual(row["used"], 0)

    def test_parallel_claim_race_and_revocation(self):
        from tests.test_parallel import MANIFEST

        p = self.p
        for slot in ("W01", "W02", "W03"):
            self.pair(slot)
        p.cli("mode", "parallel", "--slots", "3")
        manifest = p.root / "tasks.json"
        manifest.write_text(json.dumps(MANIFEST))
        p.cli("plan", "Split work", "--file", p.plan, "--tasks", manifest)
        p.cli("approve", "plan", "1")
        ticket = self.assign("W01")
        self.claim("W02", ticket, fail=True)
        p.cli("assign", "T2", "W01", "--model", "demo", fail=True)
        p.cli("assign", "T2", "W02", "--model", "demo")
        self.assertIn(
            "conflict", p.cli("assign", "T3", "W03", "--model", "demo", fail=True)
        )
        commands = [
            [*p.app, "remote", "W01", "claim", ticket, "--workspace", "Studio"]
            for _ in range(2)
        ]
        clients = [
            subprocess.Popen(
                cmd,
                cwd=p.repo,
                env=p.env,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
            )
            for cmd in commands
        ]
        results = [proc.communicate(timeout=15) for proc in clients]
        self.assertEqual(sorted(proc.returncode for proc in clients), [0, 1], results)
        one = self.remote("W01", "inbox")
        self.assertEqual(one["task"], 1)
        self.assertEqual(one["handoff"]["paths"], ["src/api"])
        two = self.claim("W02", self.remote("W02", "inbox")["ticket"])
        self.assertEqual(two["task"], 2)
        self.assertEqual(len(json.loads(p.cli("report"))["attempts"]), 2)
        self.remote("W02", "attach", one["run"], "--cloud", "wrong", fail=True)
        self.remote("W02", "attach", two["run"], "--cloud", "fixture-two")
        self.remote("W01", "attach", one["run"], "--cloud", "fixture-one")
        p.cli("accounts", "revoke", "W01")
        self.assertTrue(p.status()["recovery"])
        p.cli("recover", "--approve", "--run", one["run"], "--outcome", "stopped")
        self.assertTrue(p.status()["recovery"])
        p.cli("recover", "--approve", "--run", two["run"], "--outcome", "running")
        self.assertEqual(self.remote("W02", "inbox")["cloud"], "fixture-two")
        self.remote("W01", "inbox", fail=True)
        p.git("switch", "-qc", two["branch"], two["start"])
        folder = p.repo / "src/cli"
        folder.mkdir(parents=True)
        (folder / "mod").write_text("B")
        p.git("add", ".")
        p.git("commit", "-qm", "B")
        p.git("push", "origin", "HEAD")
        sha = p.git("rev-parse", "HEAD")
        p.stop(crash=True)
        p.boot()
        p.cli("recover", "--approve", "--run", two["run"], "--outcome", "finished")
        p.cli("assign", "T2", "W02", "--model", "demo", fail=True)
        self.assertEqual(self.remote("W02", "inbox")["state"], "reporting")
        self.checkpoint("W02", two, sha)
        self.remote("W02", "result", two["run"], sha, "--stopped", "--evidence", p.plan)
        p.cli("assign", "T2", "W02", "--model", "demo")
        new = self.claim("W02", self.remote("W02", "inbox")["ticket"])
        self.assertEqual(new["start"], sha)
        self.assertNotEqual(new["branch"], two["branch"])
        self.assertIn(
            "quarantined",
            self.remote(
                "W02",
                "result",
                two["run"],
                sha,
                "--stopped",
                "--evidence",
                p.plan,
                fail=True,
            ),
        )
        self.assertEqual(self.remote("W02", "inbox")["run"], new["run"])

    def test_schema_two_upgrade_with_pending_and_interrupted_work(self):
        from orvyn.store import SCHEMA, SHARED_SCHEMA

        p = self.p
        self.pair("W01")
        p.draft()
        p.cli("approve", "plan", "1")
        ticket = self.assign("W01")
        for phase in ("pending", "claimed"):
            p.stop(crash=True)
            # Copy only columns that existed in the shipped v2 schema, including
            # actual key bindings, tickets, hub lease, history and run references.
            old = p.root / phase
            old.mkdir(mode=0o700)
            legacy = sqlite3.connect(old / "state.sqlite3")
            with legacy:
                legacy.executescript(SCHEMA + SHARED_SCHEMA)
                legacy.execute(
                    "ATTACH DATABASE ? AS src",
                    (p.env["ORVYN_HOME"] + "/state.sqlite3",),
                )
                for table in (
                    "hub",
                    "plans",
                    "events",
                    "members",
                    "offers",
                    "checks",
                    "late_reports",
                ):
                    names = ",".join(
                        r[1] for r in legacy.execute(f"PRAGMA main.table_info({table})")
                    )
                    legacy.execute(
                        f"INSERT INTO main.{table} SELECT {names} FROM src.{table}"
                    )
            legacy.close()
            p.env["ORVYN_HOME"] = str(old)
            # Use this fixture's upgraded state in the simulated forced command.
            entry = p.root / "W01"
            import shlex

            fields = entry.read_text().split('"')
            cmd = shlex.split(fields[1])
            cmd[-2] = str(old)
            fields[1] = shlex.join(cmd)
            entry.write_text('"'.join(fields))
            p.boot()
            self.assertTrue(p.status()["recovery"])
            self.assertEqual(p.status()["mode"], "relay")
            if phase == "pending":
                self.claim("W01", ticket, fail=True)
                p.cli("recover", "--approve")
                self.assertEqual(self.remote("W01", "inbox")["ticket"], ticket)
                job = self.claim("W01", ticket)
                self.remote("W01", "attach", job["run"], "--cloud", "fixture")
            else:
                self.assertEqual(p.status()["task"]["run"], job["run"])
                p.cli(
                    "recover", "--approve", "--run", job["run"], "--outcome", "running"
                )
                self.assertEqual(self.remote("W01", "inbox")["cloud"], "fixture")
                report = json.loads(p.cli("report"))
                self.assertEqual(report["attempts"][0]["branch"], job["branch"])
                self.assertEqual(report["revisions"][0]["id"], 1)
                self.assertIn("plan.approved", [e["action"] for e in report["events"]])

    def test_cloud_automation_stays_on_assigned_device(self):
        from tests.test_automation import CLI

        p = self.p
        stub(self.bin / "codex", CLI)
        p.env.update(FIXTURE=str(p.root))
        self.pair("W01")
        self.pair("W02")
        p.draft()
        p.cli("approve", "plan", "1")
        p.cli("assign", "T1", "W01", "--model", "cloud-default")
        one = self.claim("W01", self.remote("W01", "inbox")["ticket"])
        p.git("push", "origin", one["start"] + ":refs/heads/" + one["branch"])
        args = (
            "cloud",
            one["run"],
            "--workspace",
            "Studio",
            "--confirm-environment",
            "--env",
            "env_fixture",
        )
        p.cli("remote", "W02", *args, fail=True)
        self.assertFalse((p.root / "launches").exists())
        p.cli("remote", "W01", *args)
        p.cli("remote", "W01", *args, fail=True)
        self.assertEqual(self.remote("W01", "inbox")["cloud"], "task_fixture")
        p.cli("provider", "sync", one["run"], "--workspace", "Studio", fail=True)
        p.cli("remote", "W02", "sync", one["run"], "--workspace", "Studio", fail=True)
        (p.root / "state.txt").write_text("READY")
        p.git("switch", "-qc", one["branch"])
        (p.repo / "feature").write_text("new\n")
        p.git("add", "feature")
        (p.root / "fixture.patch").write_text(p.git("diff", "--cached") + "\n")
        p.git("commit", "-qm", "worker")
        p.git("push", "origin", "HEAD")
        p.cli("remote", "W01", "sync", one["run"], "--workspace", "Studio")
        self.assertEqual(p.status()["task"]["checkpoint"], p.git("rev-parse", "HEAD"))
        self.assertEqual(p.status()["task"]["state"], "paused")
        self.assertEqual(len((p.root / "launches").read_text().splitlines()), 1)

    def test_permissions_scoped_read_and_one_use_change(self):
        p = self.p
        self.pair("W01")
        p.draft()
        p.cli("approve", "plan", "1")
        self.remote("W01", "inspect", fail=True)
        p.cli(
            "permission",
            "W01",
            "read-only",
            "--task",
            "T1",
            "--file",
            "../secret",
            fail=True,
        )
        p.cli("permission", "W01", "read-only", "--task", "T1", "--file", "app.py")
        self.assertIn("hello", self.remote("W01", "inspect")["file"]["text"])
        p.cli("assign", "T1", "W01", "--model", "test", fail=True)
        grant = ("permission", "W01", "elevated", "--task", "T1", "--priority", "5")
        p.cli(*grant)
        with self.sql:
            self.sql.execute("UPDATE permissions SET expires=0")
        self.remote("W01", "elevated", fail=True)
        self.remote("W01", "inspect", fail=True)
        p.cli(*grant)
        p.cli("priority", "T1", "7")
        self.remote("W01", "elevated", fail=True)
        self.assertEqual(p.status()["task"]["priority"], 7)
        p.cli(*grant)
        self.remote("W01", "elevated")
        self.remote("W01", "elevated", fail=True)
        self.remote("W01", "inspect", fail=True)
        self.assertEqual(p.status()["task"]["priority"], 5)
        p.cli("permission", "W01", "development")
        ticket = self.assign("W01")
        p.cli("stop", "W01")
        self.claim("W01", ticket, fail=True)
        self.assertEqual(p.status()["task"]["state"], "approved")
