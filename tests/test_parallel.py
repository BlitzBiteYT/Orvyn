"""Phase 3 acceptance. Real processes, worktrees and bare origin, simulated CI."""

import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.request
from pathlib import Path

from orvyn import scheduler
from orvyn.demo import Pilot
from orvyn.store import Problem
from tests.test_terminal import STUB


def task(name, path, priority=0, deps=()):
    return {
        "name": name,
        "goal": "Implement " + name,
        "paths": [path],
        "depends": list(deps),
        "priority": priority,
        "acceptance": "Verify contents and integration",
    }


MANIFEST = [
    task("A", "./src/api/", 10),
    task("B", "src/cli", 9),
    task("C", "src/api/routes.py"),
    task("D", "tests/integration", 20, ["A", "B"]),
]

WORKER = """
import sys,time
from pathlib import Path
root = Path(sys.argv[1])
(root/'ready').touch()
for i in range(600):
    if (root/'release').exists():
        break
    time.sleep(.05)
else:
    sys.exit(1)
path = Path(sys.argv[2])
path.parent.mkdir(parents=True)
path.write_text(sys.argv[3])
"""


class Parallel(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.p = p = Pilot(tmp.name)
        self.addCleanup(p.stop)
        p.boot()
        self.assertEqual(p.status()["mode"], "relay")
        p.cli("mode", "parallel", "--slots", "3")
        self.manifest = p.root / "tasks.json"

    def plan(self, manifest=MANIFEST):
        p = self.p
        self.manifest.write_text(json.dumps(manifest))
        p.cli("plan", "Four tasks", "--file", p.plan, "--tasks", self.manifest)
        p.cli("start", "--task", "T1", "--manual", "--model", "fixture", fail=True)
        p.cli("approve", "plan", "1")

    def get(self, name):
        return next(t for t in self.p.status()["tasks"] if t["name"] == name)

    def start(self, number, slot, kind="--manual", fail=False):
        pick = ["--next"] if number is None else ["--task", "T" + str(number)]
        return self.p.cli(
            "start", *pick, "--worker", slot, kind, "--model", "fixture", fail=fail
        )

    def command(self, t, cmd, *args, fail=False):
        return self.p.cli(
            *cmd.split(), "--task", str(t["id"]), "--run", t["run"], *args, fail=fail
        )

    def push(self, t):
        def git(*args):
            return self.p.git("-C", t["workspace"], *args)

        git("add", ".")
        git("commit", "-qm", t["name"])
        git("push", "-q", "origin", "HEAD")
        return git("rev-parse", "HEAD")

    def review(self, t, sha):
        self.command(
            t,
            "check",
            "--",
            sys.executable,
            "-c",
            f"from pathlib import Path; assert Path('{t['paths'][0]}/mod').read_text()=='{t['name']}'",
        )
        self.command(t, "submit", "--stopped")
        self.command(t, "candidate")
        file = self.p.root / "review"
        file.write_text("PASS\nFixture diff inspected")
        self.command(t, "review", "--file", file, "--sha", sha)
        return self.get(t["name"])

    def ci(self, t, status="pass", stale=False):
        report = {
            "pr": t["id"],
            "source": t["checkpoint"],
            "target": t["target_sha"],
            "candidate": t["candidate"],
            "checks": [
                {
                    "name": "tests",
                    "sha": s,
                    "status": status,
                    "url": "https://example.invalid/fixture",
                }
                for s in sorted({t["checkpoint"], t["candidate"]})
            ],
        }
        if stale:
            report["target"] = "0" * 40
        file = self.p.root / "ci.json"
        file.write_text(json.dumps(report))
        return self.command(
            t, "ci", "--file", file, "--simulated", fail=stale or status != "pass"
        )

    def build(self, t, both=False, fail=False):
        test = "from pathlib import Path\n"
        for name in ("A", "B") if both else (t["name"],):
            path = "src/api/mod" if name == "A" else "src/cli/mod"
            test += f"assert Path('{path}').read_text() == '{name}'\n"
        if fail:
            test += "raise SystemExit(7)"
        return self.command(
            t,
            "build",
            "--sha",
            t["candidate"],
            "--",
            sys.executable,
            "-c",
            test,
            fail=fail,
        )

    def approve(self, t, fail=False):
        return self.command(
            t,
            "approve merge",
            t["checkpoint"],
            "--target",
            "main",
            "--target-sha",
            t["target_sha"],
            "--candidate",
            t["candidate"],
            fail=fail,
        )

    def merge(self, t):
        self.p.git("push", "-q", "origin", t["candidate"] + ":refs/heads/main")
        self.command(t, "complete")
        self.assertEqual(self.get(t["name"])["group"], "completed")

    def spawn(self, *args, cwd=None, **kwargs):
        proc = subprocess.Popen(args, cwd=cwd or self.p.repo, env=self.p.env, **kwargs)

        def cleanup():
            if proc.poll() is None:
                proc.kill()
            proc.wait(timeout=10)
            if proc.stdout:
                proc.stdout.close()

        self.addCleanup(cleanup)
        return proc

    def test_acceptance(self):
        self.plan()
        p = self.p
        p.cli("brief", fail=True)
        self.start(None, "W01")
        self.start(None, "W02")
        a, b = self.get("A"), self.get("B")
        self.assertEqual((a["worker"], b["worker"]), ("W01", "W02"))
        for key in ("run", "branch", "workspace"):
            self.assertNotEqual(a[key], b[key])
        self.assertEqual(a["start"], b["start"])
        self.assertEqual(a["start"], p.git("rev-parse", "HEAD"))
        procs = []
        for t in (a, b):
            sync = p.root / t["name"]
            sync.mkdir()
            procs.append(
                self.spawn(
                    sys.executable,
                    "-c",
                    WORKER,
                    sync,
                    t["paths"][0] + "/mod",
                    t["name"],
                    cwd=t["workspace"],
                )
            )
        for _ in range(200):
            if all((p.root / n / "ready").exists() for n in "AB"):
                break
            time.sleep(0.02)
        for proc, t in zip(procs, (a, b)):
            self.assertTrue((p.root / t["name"] / "ready").exists())
            self.assertIsNone(proc.poll())
            self.assertEqual(self.get(t["name"])["group"], "active")
        self.assertEqual(p.status()["slots"], 3)
        self.assertIn("Path conflict with T1", self.start(3, "W03", fail=True))
        self.assertIn("Depends on T1, T2", self.start(4, "W03", fail=True))
        self.assertIn("Path conflict", self.get("C")["reason"])
        p.cli("mode", "relay", fail=True)
        p.stop(crash=True)
        (p.root / "A" / "release").touch()
        self.assertEqual(procs[0].wait(timeout=10), 0)
        sha_a = self.push(a)
        p.boot()
        self.assertTrue(all(self.get(n)["uncertain"] for n in "AB"))
        self.assertIn("Recovery hold", self.start(3, "W03", fail=True))
        p.cli("recover", "--approve", "--run", a["run"], "--outcome", "stopped")
        self.assertTrue(p.status()["recovery"])
        self.start(1, "W01", fail=True)
        p.cli("recover", "--approve", "--run", b["run"], "--outcome", "running")
        self.assertFalse(p.status()["recovery"])
        self.assertEqual(self.get("B")["run"], b["run"])
        (p.root / "B" / "release").touch()
        self.assertEqual(procs[1].wait(timeout=10), 0)
        sha_b = self.push(b)
        for t, sha in ((a, sha_a), (b, sha_b)):
            self.command(t, "checkpoint", sha, "--next", "Test")
        a = self.review(a, sha_a)
        b = self.review(b, sha_b)
        for t in (a, b):
            self.build(t)
            self.approve(t, fail=True)
            self.ci(t)
            self.approve(t)
        self.start(4, "W03", fail=True)
        self.merge(a)
        self.assertEqual(self.get("C")["group"], "queued")
        self.assertEqual(self.get("D")["reason"], "Depends on T2")
        self.assertIsNone(self.get("B")["approval"])
        self.command(b, "complete", fail=True)
        self.approve(b, fail=True)
        p.cli("refresh", "--task", "T2", "--target-sha", sha_a)
        self.command(b, "submit", "--stopped", fail=True)
        previous = b
        b = self.review(b, sha_b)
        self.assertNotEqual(b["candidate"], previous["candidate"])
        self.ci(b, stale=True)
        self.ci(b, "pending")
        self.build(b, both=True, fail=True)
        self.ci(b)
        self.assertIn("build", self.approve(b, fail=True))
        self.build(b, both=True)
        self.approve(previous, fail=True)
        self.approve(b)
        self.merge(b)
        self.start(4, "W03")
        self.assertEqual(self.get("D")["start"], b["candidate"])
        report = json.loads(p.cli("report"))
        self.assertEqual(len(report["attempts"]), 3)
        self.assertTrue(
            any(
                e["candidate"] == b["candidate"]
                and e["kind"] == "build"
                and e["passed"]
                for e in report["integrations"]
            )
        )

    def test_priority_capacity_and_major_decision(self):
        self.plan([task(n, n) for n in "ABCDE"])
        p = self.p
        p.cli("priority", "T3", "8")
        p.cli("major", "--task", "T3", "--reason", "Change design within C")
        self.start(3, "W01", fail=True)
        p.cli("approve", "change", "1")
        p.cli("approve", "change", "1", fail=True)
        self.start(None, "W01", "--cloud")
        t = self.get("C")
        self.command(t, "attach", "--cloud", "fixture-1")
        self.start(1, "W01", fail=True)
        self.start(1, "W02", "--cloud")
        self.command(self.get("A"), "attach", "--cloud", "fixture-1", fail=True)
        self.start(2, "W03")
        self.assertIn("capacity", self.start(4, "W04", fail=True))
        p.cli("mode", "parallel", "--slots", "4")
        self.start(4, "W04")
        self.assertEqual(self.get("E")["reason"], "Worker capacity")
        self.command(t, "pause", "--stopped", "--reason", "done")
        self.start(3, "W01")
        self.command(t, "pause", "--stopped", "--reason", "late", fail=True)
        self.assertEqual(self.get("C")["attempt"], 2)
        self.assertNotEqual(t["branch"], self.get("C")["branch"])

    def test_out_of_scope_and_ambiguous_actions(self):
        self.plan()
        self.start(1, "W01")
        t = self.get("A")
        (Path(t["workspace"]) / "other").write_text("unapproved")
        sha = self.push(t)
        self.p.cli("checkpoint", sha, "--next", "review", fail=True)
        self.p.cli("checkpoint", "--task", "T1", sha, "--next", "review", fail=True)
        self.assertIn(
            "outside", self.command(t, "checkpoint", sha, "--next", "review", fail=True)
        )
        self.assertIsNone(self.get("A")["checkpoint"])

    def test_invalid_graph_and_paths(self):
        for path in (
            "../src",
            "/abs",
            ".git/config",
            "a/../b",
            "a\\b",
            "C:/dev",
            "*.py",
            "",
        ):
            with self.assertRaises(Problem):
                scheduler.parse([task("A", path)])
        for manifest in (
            [task("A", "a", deps=["B"])],
            [task("A", "a", deps=["B"]), task("B", "b", deps=["A"])],
        ):
            with self.assertRaises(Problem):
                scheduler.parse(manifest)
        self.assertTrue(scheduler.overlaps([], ["a"]))
        self.assertTrue(scheduler.overlaps(["dir/file"], ["dir"]))
        self.assertFalse(scheduler.overlaps(["dir"], ["directory"]))

    @unittest.skipUnless(shutil.which("tmux"), "tmux required")
    def test_mirrors_two_real_panes(self):
        p = self.p
        self.plan()
        stub = p.root / "codex"
        stub.write_text(STUB)
        stub.chmod(0o700)
        p.env.update(
            PATH=str(p.root) + os.pathsep + p.env["PATH"], TMUX_TMPDIR=str(p.root)
        )
        p.env.pop("TMUX", None)
        for i in (1, 2):
            self.start(i, "W0" + str(i), "--codex")
            self.addCleanup(
                p.call,
                [
                    "tmux",
                    "-L",
                    "orvyn",
                    "kill-session",
                    "-t",
                    self.get("AB"[i - 1])["run"],
                ],
            )
        # Simulate a crash after tmux created its pane but before the database
        # received the launch response. The other attempt was fully recorded.
        a, b = self.get("A"), self.get("B")
        p.stop(crash=True)
        db = sqlite3.connect(p.root / "state/state.sqlite3")
        with db:
            db.execute("UPDATE plans SET state='launching',pane=NULL WHERE id=1")
        db.close()
        p.boot()
        p.cli(
            "recover", "--approve", "--run", a["run"], "--outcome", "stopped", fail=True
        )
        for t in (a, b):
            p.cli("recover", "--approve", "--run", t["run"], "--outcome", "running")
        self.assertEqual(self.get("A")["pane"], a["pane"])
        viewer = self.spawn(
            *p.app, "watch", "--port", "0", stdout=subprocess.PIPE, text=True
        )
        viewer.stdout.readline()
        url, key = viewer.stdout.readline().strip().split("#")
        req = urllib.request.Request(
            url + "frames", headers={"Authorization": "Bearer " + key}
        )
        with urllib.request.urlopen(req, timeout=5) as response:
            data = json.load(response)
        self.assertEqual(len(data["frames"]), 2)
        self.assertTrue(
            all("TEST TERMINAL" in frame["screen"] for frame in data["frames"])
        )
        self.assertEqual(len(data["tasks"]), 4)
        self.assertIn("Path conflict", str(data["tasks"]))
        self.assertEqual(
            next(t["deps"] for t in data["tasks"] if t["name"] == "D"), [1, 2]
        )
        for t in data["tasks"]:
            self.assertFalse(set(t) & {"draft", "workspace", "run", "cloud", "ticket"})

    def test_slow_check_does_not_lock_or_overwrite_new_checkpoint(self):
        p = self.p
        self.plan()
        self.start(1, "W01")
        a = self.get("A")
        file = Path(a["workspace"]) / "src/api/mod"
        file.parent.mkdir(parents=True)
        file.write_text("A")
        first = self.push(a)
        self.command(a, "checkpoint", first, "--next", "check")
        sync = p.root / "check"
        sync.mkdir()
        slow = self.spawn(
            *p.app,
            "check",
            "--task",
            "T1",
            "--run",
            a["run"],
            "--",
            sys.executable,
            "-c",
            WORKER,
            sync,
            str(sync / "temp/value"),
            "old",
            stderr=subprocess.DEVNULL,
        )
        for _ in range(250):
            if (sync / "ready").exists():
                break
            time.sleep(0.02)
        self.assertTrue((sync / "ready").exists())
        self.start(2, "W02")
        file.write_text("new")
        second = self.push(a)
        self.command(a, "checkpoint", second, "--next", "check")
        (sync / "release").touch()
        self.assertEqual(slow.wait(timeout=10), 1)
        self.assertEqual(self.get("A")["checkpoint"], second)
        self.assertIsNone(self.get("A")["result"])

    def test_timeline_all_required_evidence(self):
        self.plan(MANIFEST[:2])
        db = sqlite3.connect(self.p.root / "state/state.sqlite3")
        self.addCleanup(db.close)

        def celebrations():
            return sum(
                "checks.passed" in cues
                for (cues,) in db.execute("SELECT cues FROM timeline")
            )

        for n, name in enumerate(("A", "B"), 1):
            self.start(n, "W0" + str(n))
            task = self.get(name)
            file = Path(task["workspace"]) / task["paths"][0] / "mod"
            file.parent.mkdir(parents=True)
            file.write_text(name)
            sha = self.push(task)
            self.command(task, "checkpoint", sha, "--next", "check")
            task = self.review(task, sha)
            self.build(task)
            self.ci(task, "fail")
            self.assertEqual(celebrations(), 0)
            self.ci(task)
            self.assertEqual(celebrations(), int(n == 2))
        self.ci(task)
        self.assertEqual(celebrations(), 1)

    def test_external_target_and_failed_evidence_refresh(self):
        self.plan()
        self.start(1, "W01")
        a = self.get("A")
        file = Path(a["workspace"]) / "src/api/mod"
        file.parent.mkdir(parents=True)
        file.write_text("A")
        sha = self.push(a)
        self.command(a, "checkpoint", sha, "--next", "check")
        a = self.review(a, sha)
        self.build(a)
        self.ci(a)
        self.approve(a)
        self.ci(a, stale=True)
        self.assertIsNone(self.get("A")["approval"])
        self.approve(a, fail=True)
        self.ci(a)
        moved = self.p.commit("print('moved')\n")
        self.assertIn("Target moved", self.approve(a, fail=True))
        self.p.cli("refresh", "--task", "T1", "--target-sha", moved)
        self.assertIsNone(self.get("A")["ci"])
        self.assertIsNone(self.get("A")["build"])
        self.assertIsNone(self.get("A")["review"])
        self.approve(a, fail=True)

    def test_github_binding_and_required_runs(self):
        from unittest.mock import patch

        from orvyn import github, integration

        t = {
            "branch": "feature",
            "checkpoint": "a" * 40,
            "target_sha": "b" * 40,
            "candidate": "c" * 40,
            "required_checks": '["unit"]',
        }
        cfg = {"repo": "fixture", "target": "main"}
        repo = {"full_name": "owner/test"}
        pr = {
            "number": 12,
            "state": "open",
            "head": {"ref": "feature", "repo": repo, "sha": t["checkpoint"]},
            "base": {"ref": "main", "repo": repo, "sha": t["target_sha"]},
        }

        def api(endpoint):
            self.assertTrue(endpoint.startswith("repos/owner/test/"))
            if endpoint.endswith("/pulls/12"):
                return pr
            sha = endpoint.split("/")[4]
            return {
                "total_count": 1,
                "check_runs": [
                    {
                        "id": 1,
                        "head_sha": sha,
                        "name": "unit",
                        "status": "completed",
                        "conclusion": "success",
                        "completed_at": "2026-01-01T00:00:00Z",
                        "html_url": "https://example.invalid/actions",
                    }
                ],
            }

        with (
            patch.object(
                github.git, "git", return_value="git@github.com:owner/test.git"
            ),
            patch.object(github, "read", side_effect=api),
        ):
            evidence = github.snapshot(cfg, t, 12)
            self.assertTrue(integration.report(evidence, t))
            evidence["checks"][1]["name"] = "other"
            self.assertFalse(integration.report(evidence, t))
            evidence["checks"].pop()
            self.assertFalse(integration.report(evidence, t))
            pr["base"]["sha"] = "d" * 40
            with self.assertRaises(Problem):
                github.snapshot(cfg, t, 12)

    def test_return_to_default_and_keep_legacy_commands(self):
        self.plan([task("A", "a"), task("B", "b")])
        p = self.p
        p.cli("mode", "relay", fail=True)
        p.cli("close", "1", "--reason", "Withdraw")
        p.cli("close", "2", "--reason", "Withdraw")
        p.cli("mode", "relay")
        p.draft()
        p.cli("approve", "plan", "1", fail=True)
        p.assign(3)
        self.assertEqual(p.status()["mode"], "relay")
        self.assertEqual(p.status()["task"]["id"], 3)
        self.assertEqual(p.status()["task"]["state"], "running")
        p.cli("start", "--manual", "--worker", "W02", "--model", "demo", fail=True)
