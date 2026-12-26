"""All provider events in this module come from a local CLI fixture."""

import json
import os
import subprocess
import tempfile
import time
import unittest
import urllib.request
from pathlib import Path

from orvyn.demo import Pilot
from tests.test_parallel import task
from tests.test_shared import stub

CLI = r"""
import json,os,sys
from pathlib import Path

argv=sys.argv[1:]
thread = "thread_" + os.getenv("NAME","fixture")
turn = "turn_" + os.getenv("NAME","fixture")
root=Path(os.environ["FIXTURE"])
def log(s):
    with (root/"requests").open("a") as f:
        print(s,file=f)
def emit(msg):
    print(json.dumps(msg),flush=True)
def account():
    return {"type":"chatgpt","planType":"business","workspaceName":"Studio"}
if argv==["--version"]:
    print("codex-cli 0.172.0-alpha.2")
elif argv[0]=="cloud":
    cmd=argv[1]
    log(" ".join(argv))
    if "--help" in argv:
        print("--env --branch --json --attempts TASK_ID")
    elif cmd=="list":
        emit({"tasks":[]})
    elif cmd=="exec":
        assert argv[-1]=="-" and "Task branch:" in sys.stdin.read()
        with (root/"launches").open("a") as f:
            print(argv[argv.index("--branch")+1],file=f)
        if os.getenv("DROP"):
            sys.exit(1)
        print("https://chatgpt.com/codex/tasks/task_fixture")
    elif cmd=="status":
        state=(root/"state.txt").read_text()
        print("["+state+"] Private title")
        sys.exit(0 if state=="READY" else 1)
    elif cmd=="diff":
        sys.stdout.buffer.write((root/"fixture.patch").read_bytes())
    else:
        sys.exit(2)
else:
    assert argv==["app-server"]
    for line in sys.stdin:
        msg=json.loads(line)
        method=msg["method"]
        log(method)
        if "id" not in msg:
            continue
        params=msg["params"]
        result={}
        if method=="account/rateLimits/read":
            result={"rateLimits":{"primary":{"usedPercent":47,"windowDurationMins":300}}}
        if method=="account/read":
            result={"account":account()}
        if method in ("thread/start","thread/resume"):
            assert params["sandbox"]=="workspace-write" and params["approvalPolicy"]=="never"
            result={"thread":{"id":thread},"model":"fixture","modelProvider":"openai",
                    "sandbox":{"type":"workspaceWrite"},"approvalPolicy":"never","cwd":os.getcwd()}
        if method=="turn/start":
            result={"turn":{"id":turn}}
        if method=="thread/read":
            result={"thread":{"id":thread,"turns":[{"id":turn,"status":"completed"}]}}
        emit({"id":msg["id"],"result":result})
        if method=="turn/start":
            if os.getenv("OUTAGE"):
                import time
                while not (root/"offline").exists():
                    time.sleep(.02)
            Path(os.getenv("FILE","feature")).write_text("fixture")
            for thread,turn,tokens in [("wrong",turn,95),(thread,"wrong",98),
                 (thread,turn,int(os.getenv("SAMPLE","91"))),
                 (thread,turn,30)]:
                emit({"method":"thread/tokenUsage/updated","params":{"threadId":thread,"turnId":turn,
                      "tokenUsage":{"last":{"totalTokens":tokens},"total":{"totalTokens":999999},
                                    "modelContextWindow":100}}})
            if os.getenv("OUTAGE"):
                (root/"events_sent").touch()
            if os.getenv("WAIT"):
                continue
            if os.getenv("DISCONNECT"):
                sys.exit()
        if method in ("turn/start","turn/interrupt"):
            if method=="turn/interrupt":
                assert params=={"turnId":turn,"threadId":thread}
            emit({"method":"turn/completed","params":{"threadId":thread,
                  "turn":{"id":turn,"status":"completed" if method=="turn/start" else "interrupted"}}})
        if method=="thread/compact/start":
            emit({"method":"item/completed","params":{"threadId":thread,"item":{"type":"contextCompaction"}}})
"""


class Automation(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        p = self.p = Pilot(tmp.name)
        self.addCleanup(p.stop)
        self.bin = p.root / "bin"
        self.bin.mkdir()
        stub(self.bin / "codex", CLI)
        p.env.update(
            PATH=str(self.bin) + os.pathsep + p.env["PATH"], FIXTURE=str(p.root)
        )
        p.boot()
        (p.root / "state.txt").write_text("PENDING")

    def plan(self, count=1):
        p = self.p
        p.cli("mode", "parallel", "--slots", "4")
        manifest = p.root / "manifest"
        manifest.write_text(
            json.dumps(
                [
                    task(f"A{i}", "feature" if i == 1 else f"f{i}")
                    for i in range(1, count + 1)
                ]
            )
        )
        p.cli("plan", "Feature", "--file", p.plan, "--tasks", manifest)
        p.cli("approve", "plan", "1")

    def start(self, i=1, kind="--managed"):
        self.p.cli(
            "start",
            "--task",
            str(i),
            "--worker",
            f"W0{i}",
            kind,
            "--model",
            "cloud-default" if kind == "--cloud" else "fixture",
        )
        return self.task(i)

    def task(self, i=1):
        return next(t for t in self.p.status()["tasks"] if t["id"] == i)

    def provider(self, action, t, *args, fail=False):
        return self.p.cli(
            "provider", action, t["run"], "--workspace", "Studio", *args, fail=fail
        )

    def cloud_job(self):
        self.plan()
        t = self.start(kind="--cloud")
        self.p.git("push", "origin", t["start"] + ":refs/heads/" + t["branch"])
        return t

    def launch(self, t, fail=False):
        return self.provider(
            "cloud", t, "--env", "env_fixture", "--confirm-environment", fail=fail
        )

    def test_single_use_cloud_and_retrieved_tree(self):
        p = self.p
        t = self.cloud_job()
        p.cli(
            "provider",
            "cloud",
            t["run"],
            "--workspace",
            "Wrong",
            "--env",
            "env_fixture",
            "--confirm-environment",
            fail=True,
        )
        self.assertIn("Submitted task_fixture", self.launch(t))
        self.launch(t, fail=True)
        self.assertEqual((p.root / "launches").read_text().splitlines(), [t["branch"]])
        self.assertIn("pending", self.provider("sync", t))
        self.assertNotIn("Private title", p.cli("report"))
        p.git("switch", "-qc", t["branch"])
        (p.repo / "feature").write_text("test\n")
        p.git("add", "feature")
        (p.root / "fixture.patch").write_text(p.git("diff", "--cached") + "\n")
        p.git("commit", "-qm", "Result")
        (p.root / "state.txt").write_text("READY")
        self.assertIn("Retrieved private patch", self.provider("sync", t, fail=True))
        self.assertEqual(self.task()["provider_job"]["state"], "retrieved")
        p.git("push", "origin", "HEAD")
        self.assertIn("verified", self.provider("sync", t))
        self.assertEqual(self.task()["checkpoint"], p.git("rev-parse", "HEAD"))
        self.assertEqual(self.task()["state"], "paused")
        p.cli("submit", "--stopped", fail=True)
        self.provider("sync", t, fail=True)
        self.assertNotIn("rateLimits", (p.root / "requests").read_text())

    def test_ambiguous_launch_and_manual_cancel(self):
        p = self.p
        policy = p.root / "budget.json"
        policy.write_text(
            json.dumps(
                {
                    "scope": "project",
                    "mode": "estimate",
                    "currency": "USD",
                    "period": "month",
                    "zone": "UTC",
                    "warnings": [50],
                    "cents": 50,
                    "reserve": 50,
                }
            )
        )
        key = json.loads(p.cli("budget", "preview", policy))["digest"]
        p.cli("budget", "approve", key)
        t = self.cloud_job()
        p.env["DROP"] = "1"
        self.assertIn("uncertain", self.launch(t, fail=True))
        p.stop(crash=True)
        p.boot()
        self.launch(t, fail=True)
        p.cli("insights", "settle", t["run"], "0", "premature", fail=True)
        self.assertEqual(
            json.loads(p.cli("insights", "reconcile"))["budgets"][0]["pending"], 50
        )
        self.provider("bind", t, "--cloud", "task_fixture")
        self.assertIn("pending", self.provider("sync", t))
        p.cli("recover", "--approve", "--run", t["run"], "--outcome", "running")
        self.launch(t, fail=True)
        self.assertEqual(len((p.root / "launches").read_text().splitlines()), 1)
        p.cli("provider", "cancel", t["run"])
        self.assertEqual(self.task()["state"], "running")
        self.assertIn("pending", self.provider("sync", t))
        p.cli("pause", "--reason", "bypass", "--stopped", fail=True)
        p.cli(
            "provider",
            "stop",
            t["run"],
            "--stopped",
            "--reason",
            "Confirmed externally",
        )
        self.assertEqual(self.task()["state"], "paused")
        self.provider("sync", t, fail=True)
        p.cli("insights", "settle", t["run"], "32", "fixture")
        p.cli("insights", "settle", t["run"], "32", "fixture", fail=True)
        self.assertEqual(
            json.loads(p.cli("insights", "summary"))["budgets"][0]["available"], 18
        )

    def test_metered_turn(self):
        p = self.p
        stub(
            self.bin / "codex",
            CLI.replace(
                '"totalTokens":999999',
                '"inputTokens":10000,"cachedInputTokens":2000,"outputTokens":1000',
            ),
        )
        self.plan(2)
        p.cli("insights", "classify", "1", "regression")
        path = p.root / "rates.json"
        path.write_text(
            json.dumps(
                {
                    "source": "managed",
                    "model": "fixture",
                    "reference": "fixture",
                    "currency": "USD",
                    "start": 0,
                    "end": 4102444800,
                    "input": 2000000,
                    "cached": 500000,
                    "output": 8000000,
                }
            )
        )
        key = json.loads(p.cli("rates", "preview", path))["digest"]
        p.cli("rates", "approve", key)
        path.write_text(
            json.dumps(
                {
                    "scope": "project",
                    "mode": "estimate",
                    "currency": "USD",
                    "period": "month",
                    "zone": "UTC",
                    "warnings": [50],
                    "cents": 50,
                    "reserve": 50,
                }
            )
        )
        key = json.loads(p.cli("budget", "preview", path))["digest"]
        p.cli("budget", "approve", key)
        t = self.start()
        self.assertIn(
            "allowance",
            p.cli(
                "start",
                "--task",
                "2",
                "--worker",
                "W02",
                "--managed",
                "--model",
                "fixture",
                fail=True,
            ),
        )
        self.provider("local", t, fail=True)
        summary = json.loads(p.cli("insights", "workers", "--family", "regression"))
        self.assertEqual(summary["total"]["tokens"], 11000)
        self.assertEqual(summary["total"]["estimates"], {"USD": "0.025"})
        self.assertEqual(summary["budgets"][0]["pending"], 50)

    def test_native_identity_usage_compaction_and_refresh(self):
        p = self.p
        self.plan(2)
        t = self.start()
        sid = p.status()["context"]["sessions"][0]["session"]
        self.provider("local", t, "--context-events", fail=True)
        self.assertEqual(self.task()["provider_job"]["compact"], "completed")
        ops = json.loads(p.cli("insights", "reconcile"))["operations"]
        self.assertIn("compact-" + t["run"], [op["run"] for op in ops])
        snapshot = p.status()["context"]
        self.assertTrue(snapshot["hold"])
        self.assertEqual(snapshot["sessions"][0]["percent"], 30)
        self.assertEqual(snapshot["sessions"][0]["session"], sid)
        self.assertTrue((Path(t["workspace"]) / "feature").exists())
        self.assertIn(
            "Context",
            p.cli(
                "start",
                "--task",
                "2",
                "--worker",
                "W02",
                "--model",
                "test",
                "--manual",
                fail=True,
            ),
        )
        for args in [
            ("add", "."),
            ("commit", "-qm", "result"),
            ("push", "origin", "HEAD"),
        ]:
            p.git("-C", t["workspace"], *args)
        self.provider("sync", t)
        session = p.status()["context"]["sessions"][0]
        self.assertEqual(session["parent"], sid)
        self.assertNotEqual(session["session"], sid)
        self.assertIsNone(session["percent"])
        self.assertEqual(len(json.loads(p.cli("context", "history"))), 2)
        self.start(2)

    def test_native_interrupt_requires_matching_confirmation(self):
        self.plan()
        t = self.start()
        p = self.p
        p.env.update(WAIT="1", SAMPLE="12")
        proc = subprocess.Popen(
            [
                *p.app,
                "provider",
                "local",
                t["run"],
                "--workspace",
                "Studio",
                "--context-events",
            ],
            cwd=p.repo,
            env=p.env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        try:
            for _ in range(40):
                if self.task().get("provider_job", {}).get("state") == "running":
                    break
                time.sleep(0.05)
            self.assertFalse(p.status()["context"]["hold"])
            p.cli(
                "provider",
                "stop",
                t["run"],
                "--stopped",
                "--reason",
                "still running",
                fail=True,
            )
            p.cli("provider", "cancel", t["run"])
            out, err = proc.communicate(timeout=10)
            self.assertEqual(proc.returncode, 0, err)
            self.assertIn(b"interrupted", out)
            self.assertEqual(self.task()["state"], "paused")
            self.assertIn("turn/interrupt", (p.root / "requests").read_text())
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.communicate()

    def test_native_disconnect_read_only_reconnect(self):
        self.plan()
        t = self.start()
        self.p.env["DISCONNECT"] = "1"
        self.provider("local", t, fail=True)
        self.assertEqual(self.task()["provider_job"]["state"], "unknown")
        self.provider("local", t, fail=True)
        for args in [
            ("add", "."),
            ("commit", "-qm", "result"),
            ("push", "origin", "HEAD"),
        ]:
            self.p.git("-C", t["workspace"], *args)
        self.assertIn("Verified", self.provider("sync", t))
        log = (self.p.root / "requests").read_text().splitlines()
        self.assertEqual(log.count("turn/start"), 1)
        self.assertIn("thread/read", log)
        self.assertFalse(self.p.status()["context"]["hold"])

    def test_four_workers_sticky_flags_restart_and_fifth(self):
        p = self.p
        self.plan(5)
        runs = [self.start(i, "--manual") for i in range(1, 5)]
        before = {s["worker"]: s["session"] for s in p.status()["context"]["sessions"]}
        p.cli("context", "set", "--worker", "W03", "--threshold", "85")
        for i, value in [(1, 90), (1, 50), (3, 86)]:
            w = f"W0{i}"
            p.cli(
                "context",
                "sample",
                w,
                "--session",
                before[w],
                "--used",
                str(value),
                "--window",
                "100",
                "--run",
                runs[i - 1]["run"],
            )
        self.assertEqual(len(p.status()["context"]["batch"]), 4)
        p.cli(
            "context",
            "sample",
            "W01",
            "--session",
            before["W01"],
            "--used",
            "95",
            "--window",
            "100",
            "--run",
            runs[2]["run"],
            fail=True,
        )
        for t in runs:
            (Path(t["workspace"]) / t["paths"][0]).write_text("pass")
            for args in [
                ("add", "."),
                ("commit", "-qm", "result"),
                ("push", "origin", "HEAD"),
            ]:
                p.git("-C", t["workspace"], *args)
            sha = p.git("-C", t["workspace"], "rev-parse", "HEAD")
            p.cli(
                "checkpoint",
                sha,
                "--next",
                "Check",
                "--task",
                str(t["id"]),
                "--run",
                t["run"],
            )
            if t["id"] != 4:
                p.cli(
                    "pause",
                    "--reason",
                    "returned",
                    "--stopped",
                    "--task",
                    str(t["id"]),
                    "--run",
                    t["run"],
                )
                p.cli("resolve", t["run"], "--sha", sha)
        self.assertEqual(self.task(5)["group"], "blocked")
        p.stop(crash=True)
        p.boot()
        p.cli("context", "sync")
        self.assertTrue(p.status()["context"]["hold"])
        self.assertEqual(
            {s["worker"]: s["session"] for s in p.status()["context"]["sessions"]},
            before,
        )
        p.cli("recover", "--approve", "--run", runs[3]["run"], "--outcome", "stopped")
        self.assertTrue(p.status()["context"]["hold"])
        self.assertEqual(
            {s["worker"]: s["session"] for s in p.status()["context"]["sessions"]},
            before,
        )
        self.assertEqual(self.task(5)["group"], "blocked")
        p.cli("resolve", runs[3]["run"], "--sha", sha)
        p.cli("context", "sync")
        after = {s["worker"]: s["session"] for s in p.status()["context"]["sessions"]}
        self.assertEqual({w for w in before if before[w] != after[w]}, {"W01", "W03"})
        self.assertEqual(len(json.loads(p.cli("context", "history"))), 6)
        p.cli("context", "refresh", "W01", "--session", before["W01"], fail=True)
        p.cli("start", "--next", "--manual", "--model", "test")
        self.assertEqual(self.task(5)["state"], "running")

    def test_manual_flag_requires_checkpoint_or_closure(self):
        self.plan(2)
        t = self.start(kind="--manual")
        p = self.p
        s = p.status()["context"]["sessions"][0]
        for _ in range(2):
            p.cli("context", "refresh", "W01", "--session", s["session"])
        p.cli(
            "pause",
            "--reason",
            "unpublished",
            "--stopped",
            "--task",
            "1",
            "--run",
            t["run"],
        )
        self.assertTrue(p.status()["context"]["hold"])
        self.assertIn("handoff", p.cli("context", "sync", fail=True))
        p.cli("close", "1", "--reason", "Abandon unpublished work")
        self.assertFalse(p.status()["context"]["hold"])

    def test_probe_usage_and_racing_launch_with_status_only_viewer(self):
        p = self.p
        t = self.cloud_job()
        probe = json.loads(
            p.cli("provider", "probe", "--workspace", "Studio", "--env", "env_fixture")
        )
        self.assertEqual(probe["cloud_cancel"], "manual")
        self.assertFalse((p.root / "launches").exists())
        args = [
            *p.app,
            "provider",
            "cloud",
            t["run"],
            "--workspace",
            "Studio",
            "--env",
            "env_fixture",
            "--confirm-environment",
        ]
        procs = [
            subprocess.Popen(
                args,
                cwd=p.repo,
                env=p.env,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
            )
            for _ in range(2)
        ]
        for proc in procs:
            proc.communicate(timeout=20)
        self.assertEqual(sorted(proc.returncode for proc in procs), [0, 1])
        self.assertEqual((p.root / "launches").read_text().splitlines(), [t["branch"]])
        self.provider("sync", t)
        viewer = subprocess.Popen(
            [*p.app, "watch", "--status-only", "--port", "0"],
            cwd=p.repo,
            env=p.env,
            stdout=subprocess.PIPE,
            text=True,
        )
        try:
            viewer.stdout.readline()
            url, key = viewer.stdout.readline().strip().split("#")
            req = urllib.request.Request(
                url + "frames", headers={"Authorization": "Bearer " + key}
            )
            with urllib.request.urlopen(req, timeout=5) as response:
                data = json.load(response)
            from orvyn import goals, owner
            from orvyn.store import Problem

            session = owner.Session(None)
            session.connected = True
            for op in (
                *goals.ACTIONS,
                "draft",
                "document",
                "resolve",
                "settle",
                "report",
            ):
                with self.subTest(op=op):
                    request = urllib.request.Request(
                        url + "api/goal",
                        data=json.dumps({"op": op}).encode(),
                        headers={"Authorization": "Bearer " + key},
                    )
                    with self.assertRaises(urllib.error.HTTPError) as denied:
                        urllib.request.urlopen(request, timeout=5)
                    self.assertEqual(denied.exception.code, 501)
                    denied.exception.close()
                    with self.assertRaisesRegex(Problem, "Access denied"):
                        session.auth(request.headers, "goal")
            self.assertEqual(data["frames"], [])
            self.assertIsNone(data["context"]["sessions"][0]["percent"])
            self.assertEqual(data["tasks"][0]["provider_job"]["state"], "pending")
            for secret in (
                t["run"],
                "task_fixture",
                "env_fixture",
                "Private title",
                "Studio",
            ):
                self.assertNotIn(secret, str(data))
        finally:
            viewer.terminate()
            viewer.communicate(timeout=5)
        self.assertNotIn("rateLimits", (p.root / "requests").read_text())
        self.assertEqual(
            json.loads(p.cli("account", "usage"))["windows"][0]["used"], 47
        )
        self.assertEqual(
            (p.root / "requests").read_text().count("account/rateLimits/read"), 1
        )

    def test_watch_stale_result_and_recovery(self):
        p = self.p
        t = self.cloud_job()
        self.launch(t)
        p.git("switch", "-qc", t["branch"])
        feature = p.repo / "feature"
        feature.write_text("expected\n")
        p.git("add", "feature")
        (p.root / "fixture.patch").write_text(p.git("diff", "--cached") + "\n")
        feature.write_text("wrong\n")
        p.git("commit", "-qam", "Mismatched result")
        p.git("push", "origin", "HEAD")
        (p.root / "state.txt").write_text("READY")
        p.stop(crash=True)
        p.boot()
        self.assertIn("uncertain", p.status()["operations"]["controls"][0]["status"])
        self.assertIn("retrieved", self.provider("sync", t, "--watch"))
        self.assertIn("finished", p.status()["operations"]["controls"][0]["status"])
        self.assertTrue(p.status()["recovery"])
        self.assertIsNone(self.task()["checkpoint"])
        p.cli("recover", "--approve", "--run", t["run"], "--outcome", "finished")
        original = (p.root / "fixture.patch").read_text()
        (p.root / "fixture.patch").write_text(
            original.replace("+expected", "+tampered")
        )
        self.assertIn("changed result tree", self.provider("sync", t, fail=True))
        (p.root / "fixture.patch").write_text(original)
        self.assertIn("differs", self.provider("sync", t, fail=True))
        self.assertIsNone(self.task()["checkpoint"])
        feature.write_text("expected\n")
        p.git("commit", "-qam", "Restore provider result")
        p.git("push", "origin", "HEAD")
        self.assertIn("verified", self.provider("sync", t))
        self.assertEqual(self.task()["checkpoint"], p.git("rev-parse", "HEAD"))

    def test_refuse_unexpected_scope_and_unrecognized_status(self):
        p = self.p
        t = self.cloud_job()
        self.launch(t)
        (p.root / "state.txt").write_text("INVENTED")
        self.provider("sync", t, fail=True)
        self.assertEqual(self.task()["provider_job"]["state"], "unknown")
        (p.repo / "outside").write_text("unapproved\n")
        p.git("add", "outside")
        (p.root / "fixture.patch").write_text(p.git("diff", "--cached") + "\n")
        (p.root / "state.txt").write_text("READY")
        self.provider("sync", t, fail=True)
        self.assertEqual(self.task()["provider_job"]["state"], "unknown")
        self.assertFalse(list((p.root / "state").glob("*.patch")))
        self.assertIsNone(self.task()["checkpoint"])

    def test_managed_controllers_run_and_stop_independently(self):
        self.plan(2)
        p = self.p
        workers = [self.start(i) for i in (1, 2)]
        processes = []
        try:
            for t in workers:
                processes.append(
                    subprocess.Popen(
                        [
                            *p.app,
                            "provider",
                            "local",
                            t["run"],
                            "--workspace",
                            "Studio",
                        ],
                        cwd=p.repo,
                        env=dict(p.env, WAIT="1", NAME=t["worker"], FILE=t["paths"][0]),
                        stdout=subprocess.PIPE,
                        stderr=subprocess.PIPE,
                    )
                )
            for _ in range(60):
                rows = p.status()["tasks"]
                if all(
                    row.get("provider_job", {}).get("state") == "running"
                    for row in rows
                ):
                    break
                time.sleep(0.05)
            else:
                self.fail("Both turns must be live before either ends")
            self.assertFalse(p.status()["context"]["hold"])
            for index, t in enumerate(workers):
                self.assertTrue((Path(t["workspace"]) / t["paths"][0]).exists())
                self.assertFalse(
                    (Path(t["workspace"]) / workers[1 - index]["paths"][0]).exists()
                )
                self.assertEqual(self.task(t["id"])["provider_job"]["state"], "running")
                self.assertIsNone(processes[index].poll())
                p.cli("provider", "cancel", t["run"])
                out, err = processes[index].communicate(timeout=10)
                self.assertIn(b"interrupted", out, err)
                self.assertEqual(
                    self.task(t["id"])["provider_job"]["state"], "interrupted"
                )
        finally:
            for proc in processes:
                if proc.poll() is None:
                    proc.kill()
                    proc.communicate()

    def test_relay_automated_check_uses_verified_worktree(self):
        p = self.p
        p.draft()
        p.cli("approve", "plan", "1")
        t = self.start()
        original = p.git("rev-parse", "HEAD")
        self.assertIn("Result retrieved", self.provider("local", t, fail=True))
        for args in [
            ("add", "."),
            ("commit", "-qm", "managed"),
            ("push", "origin", "HEAD"),
        ]:
            p.git("-C", t["workspace"], *args)
        self.provider("sync", t)
        self.assertIn(
            "PASS",
            p.cli("check", "--", "git", "ls-files", "--error-unmatch", "feature"),
        )
        p.cli("submit", "--stopped")
        self.assertEqual(p.git("rev-parse", "HEAD"), original)
        self.assertEqual(self.task()["state"], "submitted")
        history = json.loads(p.cli("context", "history", "--worker", "W01"))
        self.assertEqual(history[0]["passed"], 1)
        self.assertEqual(history[0]["checkpoint"], self.task()["checkpoint"])

    def test_turn_finishes_and_flags_while_hub_is_down(self):
        self.plan()
        p = self.p
        t = self.start()
        proc = subprocess.Popen(
            [
                *p.app,
                "provider",
                "local",
                t["run"],
                "--workspace",
                "Studio",
                "--context-events",
            ],
            cwd=p.repo,
            env=dict(p.env, OUTAGE="1"),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        try:
            for _ in range(40):
                if self.task().get("provider_job", {}).get("state") == "running":
                    break
                time.sleep(0.05)
            else:
                self.fail("No live turn")
            p.stop(crash=True)
            (p.root / "offline").touch()
            for _ in range(100):
                if (p.root / "events_sent").exists():
                    break
                time.sleep(0.05)
            self.assertTrue((p.root / "events_sent").exists())
            time.sleep(0.2)
            self.assertIsNone(proc.poll())
            p.boot()
            out, err = proc.communicate(timeout=12)
            self.assertEqual(proc.returncode, 0, err)
            self.assertIn(b"recovery approval", out)
            self.assertTrue(p.status()["context"]["hold"])
            self.assertEqual(p.status()["context"]["sessions"][0]["percent"], 30)
            self.assertEqual(self.task()["provider_job"]["state"], "retrieved")
            self.assertIsNone(self.task()["checkpoint"])
            for args in [
                ("add", "."),
                ("commit", "-qm", "managed"),
                ("push", "origin", "HEAD"),
            ]:
                p.git("-C", t["workspace"], *args)
            p.cli("recover", "--approve", "--run", t["run"], "--outcome", "finished")
            self.assertTrue(p.status()["context"]["hold"])
            self.provider("sync", t)
            self.assertFalse(p.status()["context"]["hold"])
            self.assertEqual(
                (p.root / "requests").read_text().splitlines().count("turn/start"), 1
            )
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.communicate()
