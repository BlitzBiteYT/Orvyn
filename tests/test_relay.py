"""Exercise public commands across process boundaries and real Git remotes."""

import json
import subprocess
import sys
import tempfile
import unittest

from orvyn.demo import FIX, TEST, Pilot


class Relay(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.p = p = Pilot(temp.name)
        self.addCleanup(p.stop)
        p.boot()

    def record(self):
        p = self.p
        (p.repo / "test_version.py").write_text(TEST)
        sha = p.commit(FIX)
        p.cli("checkpoint", sha, "--next", "Inspect tests")
        return sha

    def test_exclusive_owner_and_approval(self):
        p = self.p
        self.assertIn("already running", p.cli("hub", fail=True))
        p.draft()
        p.cli("start", "--manual", "--model", "demo", fail=True)
        p.cli("reject", "1", "--reason", "try again")
        p.draft()
        p.cli("approve", "plan", "1", fail=True)
        p.assign(2)
        p.cli("plan", "other", "--file", p.plan, fail=True)
        p.cli("start", "--manual", "--model", "demo", fail=True)
        self.assertEqual(1, p.status()["task"]["attempt"])
        p.stop()
        p.cli("checkpoint", "noop", "--next", "wait", fail=True)

    def test_crash_resume_after_operator_confirmation(self):
        p = self.p
        p.draft()
        p.assign()
        sha = self.record()
        run = p.status()["task"]["run"]
        p.stop(crash=True)
        self.assertFalse(p.status()["online"])
        p.boot()
        self.assertTrue(p.status()["recovery"])
        self.assertIn("Recovery hold", p.cli("check", "--", "true", fail=True))
        p.cli("recover", "--approve", fail=True)
        p.cli(
            "recover", "--approve", "--run", "wrong", "--outcome", "stopped", fail=True
        )
        p.cli("recover", "--approve", "--run", run, "--outcome", "stopped")
        p.cli("start", "--cloud", "run-42", "--worker", "W02", "--model", "demo")
        task = p.status()["task"]
        self.assertEqual(
            ("W02", 2, sha, "cloud"),
            (task["worker"], task["attempt"], task["checkpoint"], task["source"]),
        )
        self.assertIn("Inspect tests", p.cli("brief"))
        p.cli("pause", "--reason", "usage", "--stopped")
        p.cli("start", "--cloud", "run-42", "--model", "demo", fail=True)

    def test_evidence_and_stale_merge(self):
        p = self.p
        p.draft()
        p.assign()
        p.cli("checkpoint", p.git("rev-parse", "HEAD"), "--next", "review", fail=True)
        sha = self.record()
        p.cli("checkpoint", "wrong", "--next", "later", fail=True)
        p.cli("submit", "--stopped", fail=True)
        p.test()
        p.cli("check", "--", sys.executable, "-c", "raise SystemExit(1)", fail=True)
        p.cli("submit", "--stopped", fail=True)
        p.test()
        p.submit()
        p.cli("approve", "merge", sha, "--target", "wrong", fail=True)
        p.cli("approve", "merge", "deadbeef", "--target", "main", fail=True)
        new = p.commit(FIX + "\n")
        self.assertIn(
            "Stale", p.cli("approve", "merge", sha, "--target", "main", fail=True)
        )
        p.cli("checkpoint", new, "--next", "test again")
        p.cli("submit", "--stopped", fail=True)
        p.test()
        p.submit()
        p.cli("approve", "merge", new, "--target", "main")
        p.cli("complete", fail=True)
        p.git("push", "origin", "HEAD:main")
        p.cli("complete")
        data = json.loads(p.cli("report"))
        self.assertEqual(data["task"]["state"], "done")
        self.assertEqual(data["task"]["approval"], new)
        self.assertEqual([e["passed"] for e in data["checks"]], [1, 0, 1, 1])

    def test_evidence_import_and_rework(self):
        p = self.p
        p.draft()
        p.assign()
        sha = self.record()
        evidence = p.root / "results.txt"
        evidence.write_text("1 passed")
        p.cli(
            "check", "--file", evidence, "--sha", "bad", "--outcome", "pass", fail=True
        )
        p.cli("check", "--file", evidence, "--sha", sha, "--outcome", "pass")
        p.cli("submit", "--stopped")
        evidence.write_text("PASS")
        p.cli("review", "--file", evidence, "--sha", sha, fail=True)
        evidence.write_text("CHANGES\nCheck the greeting too")
        p.cli("review", "--file", evidence, "--sha", sha)
        p.cli("approve", "merge", sha, "--target", "main", fail=True)
        self.assertIn("Check the greeting", p.cli("brief"))
        p.cli("start", "--manual", "--model", "demo")
        p.cli("submit", "--stopped", fail=True)

    def test_complete_requires_exact_source_and_merge_tree(self):
        p = self.p
        p.draft()
        p.assign()
        sha = self.record()
        p.test()
        p.submit()
        p.cli("approve", "merge", sha, "--target", "main")
        t = p.status()["task"]
        merge = p.git(
            "commit-tree",
            sha + "^{tree}",
            "-p",
            t["base"],
            "-p",
            sha,
            "-m",
            "Host merge",
        )
        extra = p.git(
            "commit-tree",
            t["base"] + "^{tree}",
            "-p",
            t["base"],
            "-p",
            sha,
            "-m",
            "Extra edits",
        )
        p.git("push", "origin", extra + ":main")
        self.assertIn("tested tree", p.cli("complete", fail=True))
        p.git("push", "--force", "origin", merge + ":main")
        p.commit(FIX + "\n")
        self.assertIn("Source has moved", p.cli("complete", fail=True))
        p.git("push", "--force", "origin", sha + ":refs/heads/" + t["branch"])
        p.cli("complete")

    def test_reject_linked_db(self):
        p = self.p
        p.stop()
        path = p.root / "state" / "state.sqlite3"
        path.rename(p.root / "moved")
        path.symlink_to(p.root / "moved")
        self.assertIn("regular state", p.cli("status", fail=True))

    def test_target_motion(self):
        p = self.p
        p.draft()
        p.commit("print(123)")
        self.assertIn("Target moved", p.cli("approve", "plan", "1", fail=True))

    def test_two_contenders(self):
        p = self.p
        p.draft()
        p.cli("approve", "plan", "1")
        procs = [
            subprocess.Popen(
                [*p.app, "start", "--manual", "--model", "demo"],
                cwd=p.repo,
                env=p.env,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
            )
            for _ in range(2)
        ]
        for proc in procs:
            proc.communicate(timeout=10)
        self.assertEqual(sorted(x.returncode for x in procs), [0, 1])
        self.assertEqual(1, p.status()["task"]["attempt"])
