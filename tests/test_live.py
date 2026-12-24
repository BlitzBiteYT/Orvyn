import json
import os
import shutil
import subprocess
import tempfile
import time
import unittest
import urllib.request
from unittest.mock import patch

from orvyn import live, remote
from orvyn.demo import Pilot
from orvyn.store import Problem
from tests import test_shared
from tests.test_terminal import STUB


def stop(proc):
    if proc.poll() is None:
        proc.terminate()
    proc.wait(timeout=5)
    proc.stdout.close()


def watch(case, *args):
    p = case.p
    proc = subprocess.Popen(
        [*p.app, "watch", "--port", "0", *args],
        cwd=p.repo,
        env=p.env,
        stdout=subprocess.PIPE,
        text=True,
    )
    case.addCleanup(stop, proc)
    proc.stdout.readline()
    base, key = proc.stdout.readline().strip().split("#")

    def frames(**headers):
        req = urllib.request.Request(
            base + "frames", headers={"Authorization": "Bearer " + key, **headers}
        )
        with urllib.request.urlopen(req, timeout=5) as response:
            return json.load(response)["frames"]

    return frames


def wait_until(condition):
    for _ in range(80):
        if condition():
            return
        time.sleep(0.08)
    raise AssertionError("Timed out waiting for screen")


class Screen(unittest.TestCase):
    def test_validation(self):
        geo = [80, 24, 1, 1, 1]
        for screen in ("Sign in to Codex", "api_key: sample", "Password: "):
            self.assertEqual(
                live.clean_frame({"geo": geo, "screen": screen}), {"paused": True}
            )
        frame = live.clean_frame(
            {"geo": geo, "screen": "\x1b[32m+ hello\x1b[0m\x1b[2J"}
        )
        self.assertIn("\x1b[32m", frame["screen"])
        self.assertNotIn("\x1b[2J", frame["screen"])
        for geo in ([10**8, 2, 1, 1, 1], [8, 24, -1, 0, 0], [1, 2, True, 1, 1], []):
            with self.assertRaises(Problem):
                live.clean_frame({"geo": geo, "screen": "ok"})
        with patch.object(live.policy, "isolated", True), self.assertRaises(Problem):
            live.receive(None, "example")

    def test_cloud_has_no_cli(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        p = self.p = Pilot(tmp.name)
        self.addCleanup(p.stop)
        p.boot()
        p.draft()
        p.cli("approve", "plan", "1")
        p.cli("start", "--cloud", "cloud-example", "--worker", "W01", "--model", "demo")
        self.assertEqual(watch(self, "--codex")(), [])

    @unittest.skipUnless(shutil.which("tmux"), "requires tmux")
    def test_follow_and_replacement(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        p = self.p = Pilot(tmp.name)
        self.addCleanup(p.stop)
        stub = p.root / "codex"
        stub.write_text(STUB)
        stub.chmod(0o700)
        p.env.update(
            PATH=str(p.root) + os.pathsep + p.env["PATH"], TMUX_TMPDIR=tmp.name
        )
        p.boot()
        get = watch(self, "--codex", "--workers", "W01")
        self.assertEqual(get(), [])
        p.draft()
        p.cli("approve", "plan", "1")
        t = p.status()["task"]
        p.git("switch", "-qc", t["branch"], t["base"])
        p.cli("start", "--manual", "--no-daemon", "--model", "stub", fail=True)
        p.cli("start", "--codex", "--no-daemon", "--model", "stub")
        mux = ["tmux", "-L", "orvyn"]
        self.addCleanup(subprocess.run, [*mux, "kill-server"], env=p.env, check=False)
        pane = p.status()["task"]["pane"]
        self.assertIn(
            "--no-daemon",
            p.call(
                [*mux, "display-message", "-p", "-t", pane, "#{pane_start_command}"]
            ),
        )
        frame = get()[0]
        self.assertIn("TEST TERMINAL", frame["screen"])
        same = get(**{"X-Orvyn-Seen": frame["revision"]})[0]
        self.assertTrue(same["unchanged"])
        self.assertNotIn("screen", same)
        self.assertEqual(watch(self, "--workers", "W02")(), [])
        self.assertEqual(watch(self, "--status-only")(), [])
        p.call(
            [
                *mux,
                "respawn-pane",
                "-k",
                "-t",
                pane,
                "sh",
                "-c",
                "echo PRIVATE; exec cat",
            ]
        )
        self.assertNotIn("screen", get()[0])
        self.assertIn(
            "PRIVATE", watch(self, "--terminal", "Test=" + pane)()[0]["screen"]
        )
        p.cli("watch", "--attach", "M01=" + pane, fail=True)


@unittest.skipUnless(
    shutil.which("tmux") and shutil.which("ssh-keygen"), "requires tmux and OpenSSH"
)
class SharedScreen(unittest.TestCase):
    setUp = test_shared.Shared.setUp
    pair = test_shared.Shared.pair
    register = test_shared.Shared.register
    remote = test_shared.Shared.remote
    claim = test_shared.Shared.claim
    assign = test_shared.Shared.assign

    def test_gateway_filter_and_expiry(self):
        p = self.p
        self.pair("W01")
        p.draft()
        p.cli("approve", "plan", "1")
        run = self.claim("W01", self.assign("W01"))["run"]
        get = watch(self)
        # Exercise the gateway even if a sending client skips its own filter.
        with patch.dict(os.environ, p.env), remote.connection("W01") as send:
            self.assertEqual(send("share", run=run, workspace="Studio"), "W01")
            geo = [80, 24, 0, 0, 1]
            send("screen", frame={"geo": geo, "screen": "Pass\x1b[1mword: sample"})
            self.assertTrue(get()[0]["paused"])
            send("screen", frame={"geo": geo, "screen": "Ready"})
            self.assertEqual(get()[0]["screen"], "Ready")
            time.sleep(live.TTL + 0.3)
            self.assertNotIn("screen", get()[0])

    def test_paired_stream(self):
        p = self.p
        p.env.update(TMUX_TMPDIR=str(p.root))
        self.pair("W01")
        self.pair("W02")
        p.draft()
        p.cli("approve", "plan", "1")
        run = self.claim("W01", self.assign("W01"))["run"]
        get = watch(self)
        self.assertNotIn("screen", get()[0])
        stub = self.bin / "codex"
        stub.write_text("""#!/bin/sh
if [ "$1" = app-server ]; then exec "$(dirname "$0")/identity" "$@"; fi
echo 'REMOTE TEST'
read -r unused
""")
        test_shared.stub(self.bin / "identity", test_shared.APP)
        mux = ["tmux", "-L", "orvyn"]
        p.call([*mux, "new-session", "-d", "-s", run, "codex", "--model", "demo"])
        self.addCleanup(subprocess.run, [*mux, "kill-server"], env=p.env, check=False)
        args = ["--run", run, "--workspace", "Studio"]
        p.cli("remote", "W02", "share", *args, fail=True)
        proc = subprocess.Popen(
            [*p.app, "remote", "share", "W01", *args],
            cwd=p.repo,
            env=p.env,
            stdout=subprocess.PIPE,
            text=True,
        )
        self.addCleanup(stop, proc)
        wait_until(lambda: "REMOTE TEST" in get()[0].get("screen", ""))
        self.assertEqual(get()[0]["source"], "Remote")
        self.assertIn("live only", p.cli("watch", "--record", "W01", fail=True))
        self.sql.execute("UPDATE members SET binding=NULL WHERE slot='W01'")
        self.sql.commit()
        self.assertNotIn("screen", get()[0])
        proc.wait(timeout=6)
