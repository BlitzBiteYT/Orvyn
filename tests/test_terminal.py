"""Exercise the real tmux integration using a deterministic Codex CLI stand-in."""

import json
import os
import shutil
import subprocess
import tempfile
import time
import unittest
import urllib.request
from urllib.error import HTTPError

from orvyn.demo import FIX, TEST, Pilot

STUB = """#!/bin/sh
if [ "$1" = exec ]; then
    [ "$2" = "--sandbox" ] && [ "$3" = "read-only" ] && [ "$4" = "--output-last-message" ] || exit 1
    if grep -q 'Review the proposed'; then
        printf 'PASS\\nTests inspected.\\n' > "$5"
    else
        printf 'Implement version output and test it.\\n' > "$5"
    fi
else
    printf 'TEST TERMINAL • %s\\n' "$2"
    read -r unused
fi
"""


@unittest.skipUnless(shutil.which("tmux"), "tmux not installed")
class Terminal(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        p = self.p = Pilot(tmp.name)
        stub = p.root / "codex"
        stub.write_text(STUB)
        stub.chmod(0o700)
        p.env.update(
            PATH=str(p.root) + os.pathsep + p.env["PATH"], TMUX_TMPDIR=tmp.name
        )
        p.env.pop("TMUX", None)
        self.addCleanup(p.stop)
        p.boot()
        p.cli("plan", "add version")
        p.cli("approve", "plan", "1")
        t = p.status()["task"]
        p.git("switch", "-qc", t["branch"], t["base"])
        p.cli("start", "--codex", "--model", "stub")
        self.session = p.status()["task"]["run"]
        self.addCleanup(self.close_session)
        self.view = subprocess.Popen(
            [*p.app, "watch", "--port", "0"],
            cwd=p.repo,
            env=p.env,
            stdout=subprocess.PIPE,
            text=True,
        )
        self.addCleanup(self.stop_view)
        self.view.stdout.readline()
        self.url = self.view.stdout.readline().strip()
        self.base, self.key = self.url.split("#")

    def close_session(self):
        subprocess.run(
            ["tmux", "-L", "orvyn", "kill-session", "-t", self.session],
            check=False,
            env=self.p.env,
            stderr=subprocess.DEVNULL,
        )

    def stop_view(self):
        self.view.terminate()
        self.view.wait(timeout=10)
        self.view.stdout.close()

    def frames(self):
        req = urllib.request.Request(
            self.base + "frames", headers={"Authorization": "Bearer " + self.key}
        )
        with urllib.request.urlopen(req, timeout=5) as r:
            return json.load(r)

    def test_worker_usage_snapshot(self):
        def worker_reading():
            data = self.frames()
            return next(
                row
                for row in data["context"]["sessions"]
                if row["worker"] == data["task"]["worker"]
            )

        session = worker_reading()
        self.assertIsNone(session["percent"])
        self.p.cli(
            "context",
            "sample",
            session["worker"],
            "--session",
            session["session"],
            "--run",
            self.session,
            "--used",
            "64000",
            "--window",
            "128000",
        )
        reading = worker_reading()
        self.assertEqual(reading["used"], 64000)
        self.assertEqual(reading["window"], 128000)
        self.assertEqual(reading["percent"], 50)

    def test_read_only_and_codex_adapter(self):
        p = self.p
        with self.assertRaises(HTTPError) as denied:
            urllib.request.urlopen(self.base + "frames")
        self.assertEqual(403, denied.exception.code)
        for endpoint in (
            "activity",
            "history?days=1",
            "commits",
            "health",
            "operations",
            "playback",
            "blob",
            "diff",
            "tree",
            "changes",
        ):
            with self.assertRaises(HTTPError) as denied:
                urllib.request.urlopen(self.base + endpoint, timeout=5)
            self.assertEqual(denied.exception.code, 403)
        with self.assertRaises(HTTPError) as denied:
            urllib.request.urlopen(self.base + "frames", data=b"test")
        self.assertEqual(501, denied.exception.code)
        snapshot = self.frames()
        self.assertIn("TEST TERMINAL", snapshot["frames"][0]["screen"])
        self.assertEqual("running", snapshot["task"]["state"])
        self.assertNotIn("draft", snapshot["task"])
        (p.repo / "test_version.py").write_text(TEST)
        sha = p.commit(FIX)
        p.cli("checkpoint", sha, "--next", "Review")
        p.test()
        self.assertIn("Exit the active", p.cli("submit", "--stopped", fail=True))
        self.close_session()
        for _ in range(10):
            if not self.frames()["frames"][0].get("geo"):
                break
            time.sleep(0.1)
        self.assertNotIn("screen", self.frames()["frames"][0])
        p.cli("submit", "--stopped")
        self.assertIn("Tests inspected", p.cli("review"))
