"""Run owner development against a disposable checkout and an actual hub."""

import os
import sqlite3
import tempfile
import threading
import time
import unittest
from contextlib import ExitStack
from http.client import HTTPConnection
from unittest.mock import patch

from orvyn import backup, develop, devrunner, operations, owner, profiles, store
from orvyn.demo import Pilot


class Develop(unittest.TestCase):
    def setUp(self):
        contexts = ExitStack()
        self.addCleanup(contexts.close)
        self.managed = contexts.enter_context
        tmp = tempfile.TemporaryDirectory()
        contexts.callback(tmp.cleanup)
        self.managed(patch.dict(os.environ))
        self.p = Pilot(tmp.name)
        contexts.callback(self.p.stop)
        (self.p.repo / "index.html").write_text(
            '<button id="buy" onclick="this.remove()">Checkout</button>'
        )
        self.p.commit("print('button')\n")
        self.p.boot()
        os.environ.update(self.p.env)
        self.db = store.connect()
        contexts.callback(self.db.close)
        self.s = owner.Session(None)
        self.s.auth({"Authorization": "Bearer " + self.s.token}, "login")
        contexts.callback(self.close_jobs)
        self.sha = self.p.git("rev-parse", "HEAD")
        self.call("open", sha=self.sha, ref="refs/heads/main")

    def close_jobs(self):
        for j in list(self.s.jobs.values()):
            j.stop()
            j.done.wait(4)
        self.wait(lambda: all(j.state != "running" for j in self.s.jobs.values()))

    def call(self, op, **kw):
        return owner.api(
            self.db,
            self.s,
            "develop",
            {"op": op, "revision": develop.current(self.db), **kw},
        )

    def approve(self, op, **kw):
        d = {
            "id": "develop",
            "payload": {"op": op, "revision": develop.current(self.db), **kw},
        }
        d.update(owner.api(self.db, self.s, "challenge", d))
        self.s.challenge = (*self.s.challenge[:3], time.monotonic() - 3)
        return owner.api(self.db, self.s, "approve", d)

    def wait(self, fn):
        for _ in range(180):
            if result := fn():
                return result
            time.sleep(0.1)
        self.fail("Timed out")

    def test_edits_recovery_and_publication(self):
        self.assertIn("app.py", self.call("overview")["files"])
        h = self.call("read", path="app.py")["hash"]
        self.call("save", path="app.py", hash=h, text="new")
        with self.assertRaises(store.Problem):
            self.call("save", revision=1, path="app.py", hash=h, text="late")
        self.call("create", path="new.txt", text="abc")
        h = self.call("read", path="new.txt")["hash"]
        self.call("rename", path="new.txt", dest="moved.txt", hash=h)
        with self.assertRaises(store.Problem):
            self.call("delete", path="moved.txt", hash=h)
        self.approve("delete", path="moved.txt", hash=h)
        self.call("create", path="docs/new.txt", text="recover this")
        n = self.call("checkpoint")["revision"]
        pub = self.approve("publish")
        self.assertEqual(self.p.git("show", pub["sha"] + ":app.py"), "new")
        self.assertEqual(self.p.git("rev-parse", "HEAD"), self.sha)
        self.assertEqual(self.p.git("status", "--porcelain"), "")
        self.assertEqual(len(self.call("diff", before=1)), 2)
        r = self.approve("restore", target=1)
        self.assertEqual(self.call("read", path="app.py")["text"], "print('button')\n")
        self.assertEqual(
            self.call("read", revision=r["recovery"], path="docs/new.txt")["text"],
            "recover this",
        )
        self.assertEqual(
            develop.revision(self.db, n), develop.revision(self.db, r["recovery"])
        )
        for private in [False, True]:
            path = self.p.root / str(private)
            backup.export(self.db, path, private=private)
            with sqlite3.connect(path) as copy:
                self.assertEqual(bool(develop.current(copy)), private)

    def test_paths_and_source_drift(self):
        sentinel = self.p.root / "outside"
        sentinel.write_text("protected")
        (self.p.repo / "link").symlink_to(sentinel.parent)
        for path in (
            "link/outside",
            "../outside",
            "/etc/passwd",
            ".git/config",
            "foo\\bar",
            "d//e",
            "./x",
        ):
            with self.assertRaises(store.Problem):
                self.call("create", path=path, text="x")
        self.assertEqual(sentinel.read_text(), "protected")
        h = self.call("read", path="app.py")["hash"]
        (self.p.repo / "app.py").write_text("worker")
        with self.assertRaises(store.Problem):
            self.call("save", path="app.py", hash=h, text="new")
        self.assertEqual((self.p.repo / "app.py").read_text(), "worker")
        self.p.git("add", "app.py")
        self.p.git("commit", "-qm", "worker")
        with self.assertRaises(store.Problem):
            self.call("create", path="a", text="")
        self.assertEqual(develop.current(self.db), 1)

    def test_approval_and_viewer_rejection(self):
        srv = self.managed(owner.server())
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.shutdown)
        for op in (
            "overview",
            "lanes",
            "graph",
            "open",
            "read",
            "create",
            "rename",
            "delete",
            "save",
            "publish",
            "restore",
            "revert",
            "checkpoint",
            "diff",
            "import",
            "review",
            "output",
            "terminal",
            "profile",
            "revoke",
            "test",
            "preview",
            "poll",
            "close",
            "input",
        ):
            conn = HTTPConnection("127.0.0.1", srv.server_port)
            conn.request(
                "POST",
                "/api/develop",
                develop.encode({"op": op}),
                {
                    "Origin": f"http://127.0.0.1:{srv.server_port}",
                    "Authorization": "Bearer viewer",
                },
            )
            self.assertEqual(conn.getresponse().status, 403)
            conn.close()
        d = {"id": "develop", "payload": {"revision": 1, "op": "restore", "target": 1}}
        d.update(owner.api(self.db, self.s, "challenge", d))
        self.s.challenge = (*self.s.challenge[:3], time.monotonic() - 3)
        d["payload"]["op"] = "terminal"
        with self.assertRaises(store.Problem):
            owner.api(self.db, self.s, "approve", d)
        with self.assertRaises(store.Problem):
            self.call("restore", target=1)
        self.assertFalse(self.s.jobs)
        for op in develop.SENSITIVE:
            with self.subTest(op=op), self.assertRaises(store.Problem):
                self.call(op)

    def launch(self, kind, argv, **kw):
        if not devrunner.capabilities()["preview" if kind == "preview" else "run"]:
            self.skipTest("Runner unavailable")
        p = self.approve("profile", kind=kind, argv=argv)
        key = self.call("overview")["profiles"][0]["digest"]
        with self.assertRaises(store.Problem):
            self.call(kind, profile=p, digest="changed")
        return self.call(kind, profile=p, digest=key, **kw)

    def test_isolated_failure(self):
        run = self.launch(
            "test",
            [
                "sh",
                "-c",
                "test ! -e /options && test ! -e /source && test -z \"$ORVYN_HOME\" && echo isolated; echo 'password=hide'; echo oops; exit 7",
            ],
        )
        self.wait(lambda: run not in self.s.jobs)
        result = self.call("output", run=run)
        self.assertEqual(result["code"], 7, result)
        self.assertIn("isolated", result["output"])
        self.assertNotIn("hide", result["output"])
        self.assertGreater(result["elapsed"], 0)
        self.assertEqual(result["state"], "failed")

    def test_terminal(self):
        if not devrunner.capabilities()["run"]:
            self.skipTest("Runner unavailable")
        run = self.approve("terminal")
        self.wait(lambda: self.s.jobs[run].output)
        self.call("input", run=run, input={"keys": "echo saved > note.txt; exit\r"})
        job = self.s.jobs[run]
        self.wait(lambda: job.state != "running")
        self.assertTrue(job.changes, job.output)
        self.assertFalse((self.p.repo / "note.txt").exists())
        self.call("review", run=run, paths=["note.txt"])
        self.approve("import", run=run, paths=["note.txt"])
        self.assertEqual(self.call("read", path="note.txt")["text"], "saved\n")

    def test_live_preview(self):
        run = self.launch(
            "preview", ["python3", "-m", "http.server", "8000"], width=390, height=844
        )
        j = self.s.jobs[run]
        self.wait(lambda: j.frame or j.state != "running")
        self.assertTrue(j.frame, j.output)
        self.call(
            "input", run=run, input={"type": "inspect", "x": 25, "y": 15, "seq": 1}
        )
        self.wait(lambda: j.frame.get("element"))
        self.assertEqual(j.frame["element"]["selector"], "#buy")
        self.assertEqual(j.frame["element"]["label"], "Checkout")
        self.call("input", run=run, input={"type": "click", "x": 25, "y": 15, "seq": 1})
        self.wait(lambda: j.frame["seq"] == 2)
        with self.assertRaises(store.Problem):
            self.call(
                "input", run=run, input={"type": "click", "x": 25, "y": 15, "seq": 1}
            )
        self.s.expires = 0
        self.wait(lambda: j.state != "running")

    def test_usage_browser(self):
        if not devrunner.capabilities()["preview"]:
            self.skipTest("No isolated browser")
        from playwright.sync_api import sync_playwright

        srv = self.managed(owner.server())
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.shutdown)
        with sync_playwright() as pw:
            browser = pw.chromium.launch(executable_path="/usr/bin/chromium")
            page = browser.new_page(viewport={"width": 390, "height": 844})
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.goto(srv.link)
            page.get_by_role("button", name="Usage", exact=True).click()
            page.get_by_text("No token readings in this period.").wait_for()
            page.get_by_role("button", name="Review limit").click()
            page.get_by_role("button", name="Preview", exact=True).click()
            page.locator("#hold").focus()
            page.keyboard.down("Space")
            page.locator("dialog").wait_for(state="hidden")
            page.keyboard.up("Space")
            page.get_by_text("project · warn", exact=False).wait_for()
            self.assertFalse(errors)
            browser.close()

    def test_owner_browser(self):
        if not devrunner.capabilities()["preview"]:
            self.skipTest("No isolated browser")
        from playwright.sync_api import sync_playwright

        self.approve(
            "profile", kind="preview", argv=["python3", "-m", "http.server", "8000"]
        )
        self.approve(
            "profile", kind="test", argv=["sh", "-c", "echo 'layout failed';exit 2"]
        )
        srv = self.managed(owner.server())
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.shutdown)
        operations.save(
            self.db,
            "model_catalog",
            {"fixture": {"efforts": ["default"], "fast": False}},
        )
        operations.save(
            self.db,
            "model_M01",
            profiles.profile(self.db, "M01") | {"model": "fixture"},
        )
        provider = self.managed(
            patch("orvyn.manager.codex", return_value="Should we adjust the layout?")
        )
        with sync_playwright() as pw:
            browser = pw.chromium.launch(executable_path="/usr/bin/chromium")
            page = browser.new_page()
            page.set_default_timeout(16000)
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.goto(srv.link)

            def click(label):
                page.get_by_role("button", name=label, exact=True).first.click()

            def hold():
                page.locator("#hold").focus()
                page.keyboard.down("Space")
                page.locator("dialog").wait_for(state="hidden")
                page.keyboard.up("Space")

            try:
                click("Develop")
                click("Edit")
                click("index.html")
                page.fill("#code", '<button id="buy">Checkout now</button>')
                click("Save")
                page.get_by_text("Saved to owner draft R2").wait_for()
                click("Preview")
                click("Start R2")
                page.locator("#screen").wait_for()
                click("Inspect element")
                page.locator("#screen").click(position={"x": 20, "y": 14})
                page.fill("#comment", "Keep it visible")
                click("Mask a region")
                page.locator("#screen").click(position={"x": 25, "y": 35})
                page.locator("#screen").click(position={"x": 120, "y": 70})
                page.get_by_text("Mask applied.", exact=False).wait_for()
                page.check("#includeShot")
                page.once("dialog", lambda d: d.accept())
                click("Draft in Manager Chat")
                page.locator('[data-do="remove"]').wait_for()
                self.assertIn("Checkout now", page.input_value("#text"))
                self.assertEqual(page.input_value("#mode"), "Plan")
                self.assertFalse(store.tasks(self.db))
                self.assertEqual(provider.call_count, 0)
                page.fill("#text", "")
                click("Develop")
                page.locator("#screen").wait_for()
                click("Inspect element")
                page.locator("#screen").click(position={"x": 20, "y": 14})
                page.fill("#comment", "Plan a narrow layout")
                click("Draft in Manager Chat")
                click("Send ↑")
                page.get_by_text("Should we adjust the layout?", exact=True).wait_for()
                self.assertEqual(provider.call_count, 1)
                self.assertFalse(provider.call_args.args[6])
                self.assertIn("Plan a narrow layout", provider.call_args.args[2])
                self.assertFalse(store.tasks(self.db))
                click("Develop")
                click("Stop")
                click("Compare")
                click("Capture both")
                page.locator(".zoom img").last.wait_for()
                self.assertEqual(page.locator(".zoom img").count(), 2)
                click("Tests")
                click("Run on R2")
                page.get_by_text("layout failed", exact=True).wait_for()
                click("Terminal")
                click("Open shell…")
                hold()
                page.locator(".xterm").wait_for()
                page.on("dialog", lambda d: d.accept())
                click("Close and discard")
                page.get_by_text("Open shell…").wait_for()
                click("History")
                page.locator('[data-dev="restore"][data-value="1"]').click()
                hold()
                page.get_by_text("R3 · recovery").wait_for()
                self.assertIn(
                    "Checkout now",
                    self.call("read", path="index.html", revision=3)["text"],
                )
                self.assertNotIn(
                    "Checkout now",
                    self.call("read", path="index.html", revision=4)["text"],
                )
                page.set_viewport_size({"width": 390, "height": 844})
                self.assertTrue(
                    page.evaluate("document.documentElement.scrollWidth<=390")
                )
                self.assertFalse(errors, errors)
                self.p.stop()
                self.p.boot()
                self.assertIn(
                    "Checkout now",
                    self.call("read", path="index.html", revision=3)["text"],
                )
                self.assertNotIn(
                    "Checkout now",
                    self.call("read", path="index.html", revision=4)["text"],
                )
            except Exception:
                print(page.locator("body").inner_text()[-600:], errors)
                raise
            finally:
                browser.close()

    def test_worker_base_scope_and_new_attempt(self):
        base = self.p.git("rev-parse", "HEAD^")
        self.db.execute(
            """INSERT INTO plans(goal,draft,author,base,state,worker,attempt,checkpoint,paths)
            VALUES('button','fixture','M01',?,'review','W02',3,?,'["index.html"]')""",
            (base, self.sha),
        )
        self.call("open", sha=self.sha, ref="refs/heads/main")
        s = self.call("overview")["source"]
        self.assertEqual(s["worker"], "W02")
        self.assertEqual(develop.revision(self.db, s["baseline"])[0]["sha"], base)
        self.assertTrue(self.call("diff", before=s["baseline"]))
        with self.assertRaises(store.Problem):
            self.call("create", path="unrelated.txt", text="no")
        h = self.call("read", path="index.html")["hash"]
        self.db.execute("UPDATE plans SET attempt=attempt+1")
        with self.assertRaises(store.Problem):
            self.call("save", path="index.html", hash=h, text="late")

    def test_rollback_aborts_without_verified_copy(self):
        self.call("create", path="pending", text="keep")
        self.db.execute("""CREATE TEMP TRIGGER interrupt BEFORE INSERT ON dev_revisions
           WHEN new.kind='restore' BEGIN SELECT RAISE(ABORT,'interrupted'); END""")
        with self.assertRaises(sqlite3.Error):
            self.approve("restore", target=1)
        self.assertEqual(develop.current(self.db), 2)
        self.assertEqual(self.call("read", path="pending")["text"], "keep")
        self.db.execute("DROP TRIGGER interrupt")
        self.db.execute(
            "UPDATE dev_blobs SET body=x'00' WHERE hash=?", (develop.digest(b"keep"),)
        )
        with self.assertRaises(store.Problem):
            self.approve("restore", target=1)
        self.assertEqual(develop.current(self.db), 2)

    def test_stop_and_network_boundary(self):
        import socket

        listener = self.managed(socket.socket())
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        port = listener.getsockname()[1]
        run = self.launch(
            "test",
            [
                "python3",
                "-u",
                "-c",
                f"import socket,time; print(socket.socket().connect_ex(('127.0.0.1',{port})));time.sleep(45)",
            ],
        )
        job = self.s.jobs[run]
        self.wait(lambda: job.output)
        self.assertNotEqual(int(job.output.strip()), 0)
        self.db.execute("INSERT INTO stops(scope,created) VALUES('all',1)")
        self.wait(lambda: job.state != "running")
        self.assertEqual(job.state, "interrupted")
        with self.assertRaises(store.Problem):
            self.call("checkpoint")

    def test_encrypted_private_snapshot(self):
        import json

        self.p.env["ORVYN_BACKUP_KEY"] = str(self.p.root / "key")
        self.p.cli("backup", "keygen")
        self.approve("profile", kind="test", argv=["true"])
        self.db.execute(
            "INSERT INTO dev_runs(revision,profile,kind,state) VALUES(1,1,'test','passed')"
        )
        self.call("create", path="draft.txt", text="only in private backup")
        report = json.loads(self.p.cli("backup", "run", "--private"))
        source = self.p.root / "state" / "updates" / report["snapshot"]
        self.p.cli("verify-backup", str(source))
        self.p.env["ORVYN_HOME"] = str(self.p.root / "restored")
        self.p.stop()
        self.p.cli("restore", str(source), "--approve")
        from contextlib import closing

        with closing(
            sqlite3.connect(self.p.root / "restored" / "state.sqlite3")
        ) as copy:
            copy.row_factory = sqlite3.Row
            self.assertTrue(store.config(copy)["recovery"])
            self.assertFalse(copy.execute("SELECT * FROM dev_profiles").fetchall())
            self.assertIsNone(
                copy.execute("SELECT profile FROM dev_runs").fetchone()[0]
            )
            tree = develop.revision(copy, 2)[1]
            self.assertEqual(
                develop.blob(copy, tree["draft.txt"][1]), b"only in private backup"
            )

    def test_revoke_and_fast_clear(self):
        for action in ("revoke", "stop"):
            run = self.launch("test", ["sh", "-c", "echo start; sleep 60"])
            job = self.s.jobs[run]
            self.wait(lambda job=job: job.output)
            if action == "stop":
                operations.emergency(self.db, "all")
                operations.emergency(self.db, "all", clear=True)
            else:
                p = self.call("overview")["profiles"][0]
                self.approve("revoke", profile=p["id"], digest=p["digest"])
                with self.assertRaises(store.Problem):
                    self.call("test", profile=p["id"], digest=p["digest"])
            self.assertTrue(job.done.wait(4))
            self.assertEqual(self.call("output", run=run)["state"], "interrupted")

    def test_preview_navigation_and_authority(self):
        if not devrunner.capabilities()["preview"]:
            self.skipTest("Preview unavailable")
        srv = self.managed(owner.server())
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.shutdown)
        # A real rendered page attempts an owner request and then changes location.
        self.call(
            "create", path="second.html", text="<button id='second'>After</button>"
        )
        self.call(
            "create",
            path="probe.html",
            text=f"""<button id='before'>Before</button>
        <script>
        fetch('http://127.0.0.1:{srv.server_port}/api/stop',{{method:'POST',mode:'no-cors',body:'{{"all":true}}'}}).catch(()=>{{}});
        setTimeout(()=>location.replace('/second.html'),1500);
        </script>""",
        )
        run = self.launch(
            "preview",
            ["python3", "-m", "http.server", "8000"],
            route="/probe.html",
            width=390,
            height=844,
        )
        job = self.s.jobs[run]
        self.wait(lambda: job.frame)
        self.assertEqual(job.frame["route"], "/probe.html")
        time.sleep(1.8)
        self.call(
            "input", run=run, input={"seq": 1, "type": "inspect", "x": 20, "y": 15}
        )
        self.wait(lambda: job.frame["seq"] == 2)
        self.assertTrue(job.frame["stale"])
        self.assertNotIn("element", job.frame)
        self.assertFalse(operations.stopped(self.db))
        with patch.dict(os.environ, ORVYN_DEV_DISABLE="preview"):
            self.assertTrue(job.done.wait(4))
            self.assertEqual(job.state, "interrupted")
            self.assertIn("index.html", self.call("overview")["files"])

    def test_shared_revert_keeps_current_parent(self):
        old = self.p.git("rev-parse", "HEAD^")
        ref = next(r for r in self.call("graph") if r["sha"] == old)["refs"]
        self.call("open", sha=old, ref=ref[0] if ref else "")
        self.call("open", sha=self.sha, ref="refs/heads/main")
        self.call("create", path="notes.txt", text="current draft")
        with self.assertRaises(store.Problem):
            self.call("revert", target=2)
        result = self.approve("revert", target=2)
        self.assertEqual(
            self.call("read", revision=result["recovery"], path="notes.txt")["text"],
            "current draft",
        )
        published = self.approve("publish")
        self.assertEqual(self.p.git("rev-parse", published["sha"] + "^"), self.sha)
        self.assertEqual(
            self.p.git("rev-parse", published["sha"] + "^{tree}"),
            self.p.git("rev-parse", old + "^{tree}"),
        )
        self.assertEqual(self.p.git("rev-parse", "HEAD"), self.sha)
