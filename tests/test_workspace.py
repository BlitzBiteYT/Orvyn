"""Disposable owner projects. The Codex fixture never contacts a provider."""

import io
import json
import os
import tempfile
import threading
import unittest
import zipfile
from contextlib import ExitStack
from http.client import HTTPConnection
from unittest.mock import patch

from orvyn import attachments, manager, owner, planning, profiles, store, workflow
from orvyn.demo import Pilot

from .test_shared import stub

MODEL = "gpt-5.4"
PLAN = {
    "objective": "Add search to the project library",
    "risks": "Large libraries may slow down filtering.",
    "rollback": "Revert the search component and its index.",
    "tasks": [
        {
            "worker": "W02",
            "name": "SearchUI",
            "goal": "Build a keyboard-accessible search field with an empty state.",
            "paths": ["ui/search"],
            "acceptance": "Escape clears the query.",
            "checks": ["ui-tests"],
            "priority": 2,
        },
        {
            "worker": "W03",
            "name": "LocalIndex",
            "goal": "Index titles and tags locally without sending queries off device.",
            "paths": ["lib/index"],
            "acceptance": "Search 1,000 entries in under 100 ms.",
            "checks": ["index-tests"],
            "priority": 1,
        },
    ],
}
STUB = r"""
import sys,json
def send(**kw):print(json.dumps(kw),flush=True)
if sys.argv[1]!="app-server":
 import time
 print("Local worker fixture",flush=True)
 time.sleep(25)
 sys.exit()
for line in sys.stdin:
 msg=json.loads(line)
 if "id" not in msg:continue
 p=msg["params"]
 a=msg["method"]
 if a=="initialize":r={}
 if a=="account/read":r={"account":{"type":"chatgpt"}}
 if a=="model/list":r={"data":[{"model":m,"supportedReasoningEfforts":[{"reasoningEffort":e} for e in ("minimal","low","medium","high","xhigh")],"additionalSpeedTiers":["fast"]} for m in ["gpt-5.4","gpt-5.4-mini","gpt-5.3-codex"]]}
 if a=="thread/start":
  assert p["approvalPolicy"]=="never" and p["sandbox"]=="read-only"
  r=dict(p,thread={"id":"thread"},sandbox={"type":"readOnly"})
 if a=="turn/start":
  assert p.get("effort")=="high"
  r={"turn":{"id":"turn"}}
 send(id=msg["id"],result=r)
 if a=="turn/start":
  text=json.dumps(PLAN) if "Return only JSON" in p["input"][0]["text"] else "**Two workers can start in parallel.** Pixel can build the search field while Vector indexes titles and tags locally. Their paths are separate.\n\nShould we include keyboard navigation and a latency check in the acceptance criteria?"
  base={"threadId":"thread","turnId":"turn"}
  send(method="item/agentMessage/delta",params=dict(base,delta=text))
  send(method="thread/tokenUsage/updated",params=dict(base,tokenUsage={"last":{"totalTokens":3264},"modelContextWindow":128000}))
  send(method="turn/completed",params=dict(base,turn={"id":"turn","status":"completed"}))
"""


def setup(p):
    p.boot()
    p.cli("mode", "parallel", "--slots", "4")
    folder = p.root / "bin"
    folder.mkdir()
    stub(folder / "codex", "PLAN=" + repr(PLAN) + "\n" + STUB)
    p.env["PATH"] = str(folder) + os.pathsep + p.env["PATH"]
    os.environ.update(p.env)
    db = store.connect()
    profiles.discover(db)
    profiles.save(
        db,
        {
            s: dict(
                profiles.profile(db, s),
                model=[
                    MODEL,
                    "gpt-5.3-codex",
                    MODEL,
                    "gpt-5.3-codex",
                    "gpt-5.4-mini",
                    "gpt-5.4-mini",
                ][i],
                effort=["high", "high", "medium", "high", "xhigh", "low"][i],
                speed="fast" if i in (2, 5) else "default",
                retry=1,
            )
            for i, s in enumerate(profiles.SLOTS)
        },
    )
    return db


class Workspace(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        self.stack.enter_context(patch.dict(os.environ))
        self.p = Pilot(tmp.name)
        self.addCleanup(self.p.stop)
        self.db = setup(self.p)
        self.addCleanup(self.db.close)
        self.chat = manager.change(self.db, None)
        self.s = owner.Session(None)

    def draft(self):
        r = manager.ask(self.db, self.chat, "Plan search", "Plan", [], False)
        self.assertIn("proposal", r)
        d = planning.get(self.db, r["proposal"])
        return {"id": d["id"], "digest": d["digest"]}

    def challenge(self, d):
        d["nonce"] = owner.api(self.db, self.s, "challenge", d)
        self.s.challenge = (*self.s.challenge[:3], self.s.challenge[3] - 3)

    def test_approval_and_replay(self):
        db = self.db
        d = self.draft()
        self.assertFalse(store.tasks(db))
        with self.assertRaises(store.Problem):
            self.s.confirm(db, d)
        d["nonce"] = owner.api(db, self.s, "challenge", d)
        with self.assertRaises(store.Problem):
            self.s.confirm(db, d)
        self.challenge(d)
        self.assertEqual(self.s.confirm(db, d), 1)
        with self.assertRaises(store.Problem):
            self.s.confirm(db, d)
        self.assertEqual(len(store.tasks(db)), 2)
        self.p.cli(
            "start",
            "--task",
            "T1",
            "--worker",
            "W01",
            "--manual",
            "--model",
            MODEL,
            fail=True,
        )
        self.p.cli("stop", "all")
        with self.assertRaisesRegex(store.Problem, "Emergency"):
            planning.launch(db, 1)

    def test_stale_profile_stop_and_rejection(self):
        db = self.db
        d = self.draft()
        self.challenge(d)
        profiles.save(db, {"W02": dict(profiles.profile(db, "W02"), effort="low")})
        with self.assertRaisesRegex(store.Problem, "changed"):
            self.s.confirm(db, d)
        new = self.draft()
        self.challenge(new)
        self.p.cli("stop", "all")
        with self.assertRaisesRegex(store.Problem, "Emergency"):
            self.s.confirm(db, new)
        planning.reject(db, new["id"], "Fewer tasks", True)
        self.assertFalse(store.tasks(db))
        self.assertEqual(planning.get(db, d["id"])["state"], "superseded")

    def test_managed_proposal_requires_goal_approval(self):
        from orvyn import devrunner, goals

        for worker in ("W02", "W03"):
            profile = profiles.profile(self.db, worker)
            profile.update(provider="managed", effort="default", speed="default")
            profiles.save(self.db, {worker: profile})
        d = self.draft()
        self.challenge(d)
        self.s.confirm(self.db, d)
        plan = goals.template(self.db)
        plan.update(workspace="Studio", concurrency=2)
        self.assertEqual([m["worker"] for m in plan["milestones"]], ["W02", "W03"])
        key = goals.draft(self.db, plan)["digest"]
        with self.assertRaisesRegex(store.Problem, "Goal-controlled"):
            planning.launch(self.db, 1)
        with patch.object(devrunner, "capabilities", return_value={"run": True}):
            goals.transition(self.db, "approve", key)
            self.assertEqual(goals.latest(self.db)["state"], "approved")
            self.assertFalse(goals.report(self.db)["actions"])

    def test_settings_and_manual_dispatch(self):
        db = self.db
        profiles.preset(db, "Balanced", "apply")
        profiles.save(
            db,
            {
                "W02": dict(
                    profiles.profile(db, "W02"), provider="manual", effort="default"
                )
            },
        )
        profiles.preset(db, "Test", "save")
        profiles.preset(db, "Test", "apply")
        n = planning.propose(db, self.chat, json.loads(json.dumps(PLAN)))
        planning.approve(db, n, planning.get(db, n)["digest"])
        self.assertEqual(planning.launch(db, 1), "running")
        self.assertIn("SearchUI", workflow.brief(db, workflow.current(db, 1)))
        self.assertEqual(workflow.current(db, 2)["state"], "approved")

    def test_files(self):
        db = self.db
        for size in [0, 500000001]:
            with self.assertRaises(store.Problem):
                attachments.begin(db, "test", size)
        data = io.BytesIO()
        with zipfile.ZipFile(data, "w") as z:
            z.writestr("../escape", "Stop")
        for name, raw in [("notes.md", b"alpha"), ("unsafe.zip", data.getvalue())]:
            k = attachments.begin(db, name, len(raw))["id"]
            attachments.append(db, k, 0, raw[:2])
            self.assertEqual(attachments.begin(db, name, len(raw), k)["offset"], 2)
            r = attachments.append(db, k, 2, raw[2:])
            if name == "notes.md":
                self.assertEqual(attachments.preview(db, k), "alpha")
                with self.assertRaisesRegex(store.Problem, "Confirm sharing"):
                    manager.ask(db, self.chat, "Discuss", "Chat", [k], False)
                attachments.path(r["digest"]).write_bytes(b"x" * len(raw))
            with self.assertRaises(store.Problem):
                attachments.preview(db, k)
            attachments.drop(db, k)

    def test_session(self):
        srv = self.stack.enter_context(owner.server())
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.shutdown)
        link, key = srv.link.split("/#")
        headers = {"Origin": link, "Authorization": "Bearer " + key}

        def post(a, h):
            c = HTTPConnection("127.0.0.1", srv.server_port)
            c.request("POST", "/api/" + a, "{}", h)
            r = c.getresponse()
            return r.status, json.load(r)

        self.assertEqual(
            post("login", dict(headers, Origin="https://invalid.example"))[0], 403
        )
        result = post("login", headers)[1]["result"]
        self.assertEqual(post("login", headers)[0], 403)
        headers["Authorization"] = "Bearer " + result["token"]
        self.assertEqual(post("state", headers)[0], 403)
        headers["X-CSRF"] = result["csrf"]
        self.assertEqual(post("state", headers)[0], 200)
        self.assertEqual(post("logout", headers)[0], 200)
        self.assertEqual(post("state", headers)[0], 403)

    def test_pin_and_integrity(self):
        d = self.draft()
        self.s.pin = "012345"
        self.challenge(d)
        with self.assertRaisesRegex(store.Problem, "PIN"):
            self.s.confirm(self.db, d)
        self.challenge(d)
        self.db.execute("UPDATE proposals SET body=replace(body,'library','network')")
        with self.assertRaisesRegex(store.Problem, "integrity"):
            self.s.confirm(self.db, dict(d, pin="012345"))
        self.assertFalse(store.tasks(self.db))

    def test_config_and_worker_flags(self):
        from orvyn import providers

        p = profiles.profile(self.db, "W02")
        with self.assertRaises(store.Problem):
            profiles.save(self.db, {"W02": dict(p, effort="unknown")})
        with patch.object(providers, "tmux") as launch:
            providers.launch(self.p.repo, "fixture", p["model"], "private", profile=p)
            self.assertIn('service_tier="fast"', launch.call_args.args)
            self.assertIn('model_reasoning_effort="medium"', launch.call_args.args)
            self.assertNotIn("private", launch.call_args.args)
        self.assertIn("W02", self.p.cli("models", "list"))
        self.assertIn("Maximum speed", self.p.cli("presets", "list"))
        self.assertIn("Chat", self.p.cli("chat", "Talk about search"))

    def test_resume_archive_and_secrets(self):
        db = self.db
        raw = b"api_key=example"
        k = attachments.begin(db, "notes", len(raw))["id"]
        attachments.append(db, k, 0, raw)
        with self.assertRaisesRegex(store.Problem, "credentials"):
            attachments.excerpts(db, [k])
        d = self.draft()
        manager.change(db, self.chat, title="Renamed", archived=True)
        with self.assertRaises(store.Problem):
            self.challenge(d)
        manager.change(db, self.chat, archived=False)
        self.assertTrue(manager.history(db, self.chat))

    @unittest.skipUnless(
        os.getenv("ORVYN_LARGE_UPLOAD"),
        "set ORVYN_LARGE_UPLOAD=1 for a 500 MB disk test",
    )
    def test_exact_upload_limit(self):
        import hashlib

        db = self.db
        block = b"x" * attachments.CHUNK
        r = attachments.begin(db, "limit.bin", attachments.LIMIT)
        h = hashlib.sha256()
        while not r["digest"]:
            data = block[: attachments.LIMIT - r["offset"]]
            h.update(data)
            r = attachments.append(db, r["id"], r["offset"], data)
        self.assertEqual(r["digest"], h.hexdigest())
        self.assertEqual(r["offset"], 500_000_000)
        attachments.drop(db, r["id"])

    def test_owner_browser_approval(self):
        import shutil

        if not shutil.which("chromium"):
            self.skipTest("Chromium unavailable")
        try:
            from playwright.sync_api import sync_playwright
        except ImportError:
            self.skipTest("Playwright unavailable")
        srv = self.stack.enter_context(owner.server())
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.shutdown)
        with sync_playwright() as api:
            browser = api.chromium.launch(executable_path=shutil.which("chromium"))
            page = browser.new_page()
            page.set_default_timeout(10000)
            page.goto(srv.link)
            page.select_option("#mode", "Plan")
            page.fill("#text", "Prepare a search plan")
            page.locator('[data-do="ask"]').click()
            page.locator('[data-do="plan"]').first.click()
            page.locator('[data-do="confirm"]').click()
            page.locator("#hold").click()
            page.wait_for_timeout(2200)
            self.assertFalse(store.tasks(self.db))
            page.locator("#hold").focus()
            page.keyboard.down("Space")
            page.locator('[data-do="dispatch"]').first.wait_for()
            page.keyboard.up("Space")
            self.assertEqual(
                [t["state"] for t in store.tasks(self.db)], ["approved", "approved"]
            )
            browser.close()

    def test_reserve_needs_paired_activation(self):
        body = json.loads(json.dumps(PLAN))
        body["tasks"][0]["worker"] = "R01"
        with self.assertRaisesRegex(store.Problem, "activate R01"):
            planning.propose(self.db, self.chat, body)
        self.assertFalse(store.tasks(self.db))

    def test_challenge_cannot_survive_hub_restart_or_logout(self):
        d = self.draft()
        self.challenge(d)
        self.p.stop()
        self.p.boot()
        with self.assertRaises(store.Problem):
            self.s.confirm(self.db, d)
        self.challenge(d)
        self.s.expires = 0
        with self.assertRaises(store.Problem):
            self.s.confirm(self.db, d)
        self.assertFalse(store.tasks(self.db))

    def test_stop_during_rate_limit_and_local_status(self):
        s = self.s
        credentials = s.auth({"Authorization": "Bearer " + s.token}, "login")
        headers = {"Authorization": "Bearer " + s.token, "X-CSRF": credentials["csrf"]}
        s.requests.extend([s.requests[-1]] * 1200)
        with self.assertRaises(store.Problem):
            s.auth(headers, "state")
        s.auth(headers, "stop")
        owner.api(self.db, s, "stop", {"slot": "W03"})
        with patch.object(manager, "codex", side_effect=AssertionError):
            reply = manager.ask(self.db, self.chat, "/status", "Chat", [], False)
        self.assertIn("W03", reply["text"])
        d = self.draft()
        with self.assertRaisesRegex(store.Problem, "Emergency"):
            self.challenge(d)

    def test_delayed_plan_cannot_overwrite_owner_revision(self):
        db = self.db
        original = self.draft()

        def newer(*args):
            planning.propose(
                db, self.chat, dict(PLAN, objective="Newer scope"), original["id"]
            )
            return json.dumps(PLAN)

        with patch.object(manager, "codex", side_effect=newer):
            result = manager.ask(
                db, self.chat, "/plan search", "Chat", [], False, depth="Detailed"
            )
        self.assertIn("newer decision", result["notice"])
        self.assertEqual(planning.revision_marker(db, self.chat), (2, "pending"))
        self.assertEqual(planning.get(db, 2)["body"]["objective"], "Newer scope")

    def test_resume_must_match_prefix_and_no_link_following(self):
        db = self.db
        k = attachments.begin(db, "test.md", 8)["id"]
        attachments.append(db, k, 0, b"abcd")
        with self.assertRaisesRegex(store.Problem, "mismatch"):
            attachments.verify_prefix(db, k, 0, b"evil")
        attachments.verify_prefix(db, k, 0, b"abcd")
        attachments.append(db, k, 4, b"efgh")
        self.assertEqual(attachments.preview(db, k), "abcdefgh")
        k = attachments.begin(db, "link", 8)["id"]
        attachments.path(k).symlink_to(self.p.plan)
        with self.assertRaisesRegex(store.Problem, "Unsafe"):
            attachments.append(db, k, 0, b"anything")

    def test_approved_fallback_and_lock(self):
        from orvyn import operations

        db = self.db
        p = dict(
            profiles.profile(db, "W02"),
            locked=False,
            alternates=["gpt-5.4-mini", "gpt-5.3-codex"],
        )
        profiles.save(db, {"W02": p})
        d = self.draft()
        self.challenge(d)
        self.s.confirm(db, d)
        inventory = profiles.catalog(db)
        del inventory[MODEL]
        operations.save(db, "model_catalog", inventory)
        t = workflow.current(db, 1)
        with self.assertRaises(store.Problem):
            profiles.guard(db, t, "W02", "codex", "gpt-5.3-codex")
        self.assertEqual(
            profiles.guard(db, t, "W02", "codex", "gpt-5.4-mini")["model"], MODEL
        )
        operations.save(db, "model_W02", dict(p, locked=True))
        with self.assertRaisesRegex(store.Problem, "lock"):
            profiles.guard(db, t, "W02", "codex", "gpt-5.4-mini")
        operations.save(db, "model_catalog", {})
        with self.assertRaisesRegex(store.Problem, "eligible"):
            planning.launch(db, 1)
        self.assertEqual(workflow.current(db, 1)["state"], "approved")

    def test_planning_commands_and_attachment_provenance(self):
        db = self.db
        k = attachments.begin(db, "spec.pdf", 6)["id"]
        r = attachments.append(db, k, 0, b"%PDF-1")
        with patch.object(
            manager, "codex", return_value="Evidence unavailable"
        ) as call:
            manager.ask(
                db, self.chat, "/research options", "Chat", [k], True, depth="Quick"
            )
        prompt = call.call_args.args[2]
        self.assertIn("PDF pages unread", prompt)
        self.assertIn(r["digest"], prompt)
        self.assertEqual(
            manager.history(db, self.chat)[0]["metadata"]["mode"], "Research"
        )
        self.assertFalse(store.tasks(db))
        owner.api(db, self.s, "threshold", {"id": "W01", "threshold": 85})
        self.assertEqual(profiles.snapshot(db, "W01")["threshold"], 85)
        with self.assertRaises(store.Problem):
            owner.api(db, self.s, "threshold", {"id": "W01", "threshold": 91})
