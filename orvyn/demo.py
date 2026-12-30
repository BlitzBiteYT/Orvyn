"""A disposable Relay walkthrough. All Git remotes and identities are local."""

import json
import os
import signal
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from .store import require


class Pilot:
    def __init__(self, root):
        self.root = Path(root)
        self.repo = self.root / "checkout"
        self.repo.mkdir()
        self.env = {
            **os.environ,
            "ORVYN_HOME": str(self.root / "state"),
            "PYTHONPATH": str(Path(__file__).resolve().parent.parent),
            "GIT_CONFIG_GLOBAL": os.devnull,
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_TERMINAL_PROMPT": "0",
            "PYTHONDONTWRITEBYTECODE": "1",
        }
        for key in list(self.env):
            if key.startswith("GIT_") and key not in (
                "GIT_CONFIG_GLOBAL",
                "GIT_CONFIG_NOSYSTEM",
                "GIT_TERMINAL_PROMPT",
            ):
                del self.env[key]
        self.hub = None
        self.app = [sys.executable, "-m", "orvyn"]
        self.plan = self.root / "plan.md"
        self.plan.write_text("Add a --version switch and test its exact output.")
        self.git(
            "init",
            "--quiet",
            "--bare",
            "--initial-branch=main",
            self.root / "origin.git",
        )
        self.git("init", "--quiet", "--initial-branch=main")
        self.git("config", "user.name", "Orvyn demo")
        self.git("config", "user.email", "demo@example.invalid")
        self.git("remote", "add", "origin", self.root / "origin.git")
        self.commit("print('hello')\n")
        self.cli("init")

    def call(self, args, fail=False):
        r = subprocess.run(
            args,
            check=False,
            cwd=self.repo,
            env=self.env,
            capture_output=True,
            text=True,
            # A local model can take up to three minutes on a CPU-only host.
            timeout=210
            if args[len(self.app) : len(self.app) + 2] == ["local", "generate"]
            else 30,
        )
        require(
            (r.returncode == 0) != fail,
            f"Unexpected exit {r.returncode} from {args}: {r.stderr} {r.stdout}",
        )
        return (r.stderr if fail else r.stdout).strip()

    def git(self, *args):
        return self.call(["git", *args])

    def cli(self, *args, fail=False):
        return self.call([*self.app, *args], fail)

    def status(self):
        return json.loads(self.cli("status", "--json"))

    def commit(self, content):
        (self.repo / "app.py").write_text(content)
        self.git("add", ".")
        self.git("commit", "-qm", "Demo change")
        self.git("push", "-q", "origin", "HEAD")
        return self.git("rev-parse", "HEAD")

    def boot(self):
        self.hub = subprocess.Popen(
            [*self.app, "hub"],
            cwd=self.repo,
            env=self.env,
            stdout=subprocess.PIPE,
            text=True,
        )
        require("Orvyn" in self.hub.stdout.readline(), "Could not start the demo hub.")

    def stop(self, crash=False):
        hub = self.hub
        if not hub:
            return
        try:
            if hub.poll() is None:
                hub.send_signal(signal.SIGKILL if crash else signal.SIGINT)
                try:
                    hub.communicate(timeout=15)
                except subprocess.TimeoutExpired:
                    # Only escalate the disposable child owned by this Pilot.
                    print(
                        "Demo hub did not stop on interrupt. Terminating.",
                        file=sys.stderr,
                    )
                    hub.terminate()
                    try:
                        hub.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        hub.kill()
                        hub.wait(timeout=5)
        finally:
            hub.stdout.close()

    def draft(self):
        self.cli("plan", "Add version output", "--file", self.plan)

    def assign(self, revision=1):
        self.cli("approve", "plan", str(revision))
        task = self.status()["task"]
        self.git("switch", "-qc", task["branch"], task["base"])
        self.cli("start", "--manual", "--model", "scripted-demo")

    def test(self, fail=False):
        interpreter = "python3" if getattr(sys, "frozen", False) else sys.executable
        return self.cli("check", "--", interpreter, "test_version.py", fail=fail)

    def submit(self):
        self.cli("submit", "--stopped")
        sha = self.status()["task"]["checkpoint"]
        review = self.root / "review.txt"
        review.write_text(
            "PASS\nVerified the version flag against the expected output."
        )
        self.cli("review", "--file", review, "--sha", sha)
        return sha


TEST = """import subprocess,sys
out=subprocess.check_output([sys.executable,'app.py','--version'],text=True)
if out.strip()!='0.1': sys.exit('missing version')
"""
FIX = """import sys
print('0.1' if '--version' in sys.argv else 'hello')
"""


def run():
    print(
        "ORVYN  /  OFFLINE DEMO  ·  Local Git and scripted inputs. No model or Cloud calls.",
        flush=True,
    )
    with TemporaryDirectory(prefix="orvyn-demo-") as folder:
        pilot = Pilot(folder)
        try:
            pilot.boot()
            pilot.draft()
            pilot.cli("reject", "1", "--reason", "Preserve existing output.")
            pilot.plan.write_text(
                pilot.plan.read_text() + " Leave the greeting unchanged."
            )
            pilot.draft()
            pilot.assign(2)
            print("1  Rejected P1, approved P2 and assigned W01.", flush=True)
            (pilot.repo / "test_version.py").write_text(TEST)
            first = pilot.commit("print('hello')\n")
            pilot.cli("checkpoint", first, "--next", "Implement --version")
            pilot.test(fail=True)
            print(f"2  Verified {first[:10]} and saved the failing test.", flush=True)
            pilot.stop(crash=True)
            pilot.boot()
            data = pilot.status()
            require(
                data["recovery"] and data["task"]["checkpoint"] == first,
                "Recovery invariant failed.",
            )
            pilot.cli("start", "--manual", "--model", "scripted-demo", fail=True)
            pilot.cli(
                "recover",
                "--approve",
                "--run",
                data["task"]["run"],
                "--outcome",
                "running",
            )
            print("3  Recovered the existing attempt after owner approval.", flush=True)
            sha = pilot.commit(FIX)
            pilot.cli("checkpoint", sha, "--next", "Review the results")
            pilot.test()
            pilot.submit()
            pilot.cli("approve", "merge", sha, "--target", "main")
            pilot.git("push", "-q", "origin", "HEAD:main")
            pilot.cli("complete")
            print(
                f"4  Passing test, imported review, verified merge of {sha[:10]}.",
                flush=True,
            )
            report = json.loads(pilot.cli("report"))
            require(
                report["task"]["state"] == "done" and report["task"]["attempt"] == 1,
                "Unexpected final state.",
            )
            return f"PASS  /  {len(report['events'])} events · one attempt · temporary project removed."
        finally:
            pilot.stop()
