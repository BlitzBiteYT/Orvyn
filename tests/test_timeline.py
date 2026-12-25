"""Exercise the viewer against real commits, a local hub and restricted links."""

import importlib.util
import json
import shutil
import sqlite3
import subprocess
import tempfile
import unittest
import urllib.error
import urllib.request
from unittest.mock import patch

from orvyn import backup, migrations, store, timeline
from orvyn.demo import FIX, TEST, Pilot
from tests.test_live import stop


class Timeline(unittest.TestCase):
    def setUp(self):
        folder = self.enterContext(tempfile.TemporaryDirectory())
        self.p = Pilot(folder)
        self.addCleanup(self.p.stop)
        self.p.boot()
        self.db = sqlite3.connect(
            self.p.root / "state/state.sqlite3", isolation_level=None
        )
        self.db.row_factory = sqlite3.Row
        self.addCleanup(self.db.close)

    def watch(self, *args):
        p = self.p
        proc = subprocess.Popen(
            [*p.app, "watch", "--port", "0", "--status-only", *args],
            cwd=p.repo,
            env=p.env,
            stdout=subprocess.PIPE,
            text=True,
        )
        self.addCleanup(stop, proc)
        proc.stdout.readline()
        return proc.stdout.readline().strip()

    def get(self, link, path, **headers):
        base, token = link.split("#")
        request = urllib.request.Request(
            base + path, headers={"Authorization": "Bearer " + token, **headers}
        )
        with urllib.request.urlopen(request, timeout=5) as response:
            return json.load(response)

    def history(self):
        p = self.p
        p.draft()
        p.assign()
        (p.repo / "test_version.py").write_text(TEST)
        for fail, code in [(True, "print('hello')\n"), (False, FIX)]:
            sha = p.commit(code)
            p.cli("checkpoint", sha, "--next", "timeline-private-secret")
            p.test(fail=fail)
        p.test()
        p.submit()

    def test_permissions_and_exact_results(self):
        self.history()
        link = self.watch("--share-audit")
        self.assertNotIn("session", self.get(link, "frames")["timeline"])
        for path in ("sessions", "snapshot", "events"):
            with self.assertRaises(urllib.error.HTTPError) as error:
                self.get(link, "timeline/" + path)
            self.assertEqual(error.exception.code, 403)
        link = self.watch("--share-timeline")
        with self.assertRaises(urllib.error.HTTPError):
            self.get(link, "activity")
        self.assertEqual(self.get(link, "frames")["frames"], [])
        health = self.get(link, "frames", **{"X-Orvyn-Replay": "1"})
        self.assertEqual(
            health,
            {"replayHealth": {"online": True, "recovery": False, "stopped": False}},
        )
        row = self.get(link, "timeline/sessions")[0]
        session = row["session"]
        other = self.watch("--share-timeline")
        with self.assertRaises(urllib.error.HTTPError):
            self.get(other, "timeline/events?session=" + session)
        page = self.get(link, "timeline/events?session=" + session)
        self.assertNotIn("timeline-private-secret", json.dumps(page))
        self.assertNotIn(self.p.status()["task"]["run"], json.dumps(page))
        actions = [
            (cue["kind"], item["scene"])
            for item in page["items"]
            for cue in item["cues"]
        ]
        self.assertEqual(
            [s["passed"] for a, s in actions if a == "tested"], [False, True, True]
        )
        self.assertEqual(sum(a == "checks.passed" for a, s in actions), 1)
        self.assertEqual(page["items"][-1]["scene"]["tasks"][0]["state"], "reviewed")
        for i, item in enumerate(page["items"]):
            self.assertEqual(
                self.get(link, f"timeline/snapshot?session={session}&at={i}")["items"],
                [item],
            )
        with self.assertRaises(urllib.error.HTTPError):
            self.get(link, f"timeline/events?session={session}&until=99999")
        self.p.stop(crash=True)
        self.p.boot()
        self.assertNotEqual(self.get(link, "timeline/sessions")[0]["session"], session)
        self.assertEqual(self.get(link, "timeline/events?session=" + session), page)

    def test_upgrade_restore_and_history_boundary(self):
        self.p.draft()
        self.p.assign()
        self.p.stop()
        db = self.db
        before = tuple(
            db.execute("SELECT id,worker,run,checkpoint FROM plans").fetchone()
        )
        db.executescript(
            "DROP TABLE timeline; DROP TABLE timeline_meta; PRAGMA user_version=9;"
        )
        migrations.migrate(db, store.SHARED_SCHEMA)
        self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], 10)
        self.assertFalse(db.execute("SELECT * FROM timeline").fetchall())
        self.p.boot()
        self.assertEqual(
            before,
            tuple(db.execute("SELECT id,worker,run,checkpoint FROM plans").fetchone()),
        )
        self.assertIsNotNone(db.execute("SELECT * FROM timeline").fetchone())
        path = self.p.root / "copy.sqlite"
        backup.export(db, path)
        copy = sqlite3.connect(path)
        self.addCleanup(copy.close)
        self.assertFalse(copy.execute("SELECT * FROM timeline").fetchall())
        self.assertNotEqual(timeline.latest(copy, False), timeline.latest(db, False))

    def test_damaged_history_is_private(self):
        link = self.watch("--share-timeline")
        first = self.get(link, "timeline/sessions")[0]
        url = "timeline/snapshot?session=" + first["session"]
        self.db.execute(
            "UPDATE timeline SET cues=?",
            (json.dumps([{"kind": "assigned", "body": "private body"}]),),
        )
        with self.assertRaises(urllib.error.HTTPError) as denied:
            self.get(link, url)
        self.assertNotIn(b"private body", denied.exception.read())
        self.db.execute(
            "UPDATE timeline SET cues=?,fingerprint='damaged'",
            (json.dumps([{"kind": "hub.started"}]),),
        )
        with self.assertRaises(urllib.error.HTTPError):
            self.get(link, url)

    def test_retention_and_gaps(self):
        link = self.watch("--share-timeline")
        db = self.db
        with patch.object(timeline, "BUDGET", 2300):
            for _ in range(12):
                with store.write(db, admin=True):
                    store.event(db, "session.created", worker="W01")
        row = self.get(link, "timeline/sessions")[0]
        self.assertGreater(row["first"], 0)
        url = "timeline/events?session=" + row["session"]
        with self.assertRaises(urllib.error.HTTPError):
            self.get(link, url + "&after=-1")
        self.assertGreaterEqual(
            self.get(link, url)["items"][0]["position"], row["first"]
        )
        db.execute("DELETE FROM timeline WHERE position=?", (row["first"] + 1,))
        with self.assertRaises(urllib.error.HTTPError):
            self.get(link, url)
        snap = self.get(link, "timeline/snapshot?session=" + row["session"])
        self.assertEqual(snap["items"][0]["position"], row["last"])

    def test_bounded_transactional_history(self):
        db = self.db
        with patch.object(timeline, "LIMIT", 3):
            for i in range(8):
                with store.write(db, admin=True):
                    store.event(db, "session.created", worker="W01", prompt=str(i))
        rows = db.execute("SELECT * FROM timeline").fetchall()
        self.assertEqual([r["position"] for r in rows], [6, 7, 8])
        self.assertEqual(
            sum(r["size"] for r in rows),
            db.execute("SELECT bytes FROM timeline_meta").fetchone()[0],
        )
        with store.write(db, admin=True):
            store.event(db, "private", prompt="No public changes")
        with self.assertRaises(ValueError), store.write(db, admin=True):
            store.event(db, "session.created", worker="W02")
            raise ValueError
        self.assertEqual(
            db.execute("SELECT max(position) FROM timeline").fetchone()[0], 8
        )

    @unittest.skipUnless(
        importlib.util.find_spec("playwright") and shutil.which("chromium"),
        "Requires Playwright and Chromium",
    )
    def test_replay_browser(self):
        from playwright.sync_api import sync_playwright

        self.history()
        link = self.watch("--share-timeline")
        before = self.p.git("show-ref")

        def evidence():
            return [
                tuple(r)
                for r in self.db.execute(
                    "SELECT id,version,attempt,worker,state,run FROM plans"
                )
            ], self.db.execute("SELECT count(*) FROM jobs").fetchone()[0]

        actual = evidence()
        with sync_playwright() as api:
            browser = api.chromium.launch(executable_path=shutil.which("chromium"))
            page = browser.new_page(
                reduced_motion="reduce", viewport={"width": 320, "height": 760}
            )
            page.set_default_timeout(8000)
            errors = []
            page.on("pageerror", lambda err: errors.append(str(err)))
            page.goto(link)
            page.click("#lhOpen")
            page.click("#lhListToggle")
            page.click("#lhMapToggle")
            self.assertFalse(page.locator("#lhField").is_visible())
            self.assertEqual(page.locator("#lhList button").count(), 6)
            page.locator("#lhList button").nth(0).press("Enter")
            page.click("#lhClose")
            page.click("#lhMapToggle")
            page.locator('[data-slot="W01"]').press("Alt+ArrowRight")
            position = page.locator('[data-slot="W01"]').evaluate("el=>el.style.left")
            for width in (390, 768, 1440, 320):
                page.set_viewport_size({"width": width, "height": 800})
                self.assertTrue(page.evaluate("document.body.scrollWidth<=innerWidth"))
            for index in range(2):
                page.click("#lhReplay")
                page.click("#lhJump")
                page.locator("#lhFacts", has_text="W01").wait_for()
                page.locator("#lhSeek").press("Home")
                page.locator("#lhNotice", has_text="hub started").wait_for()
                page.click("#lhFail")
                page.locator("#lhFacts", has_text="tests failed").wait_for()
                if index == 0:
                    page.select_option("#lhRate", "0.25")
                    page.click("#lhPlay")
                    page.click("#lhPlay")
                    frozen = page.locator("#lhSeek").input_value()
                    self.p.cli("stop", "all")
                    page.locator("#lhHealth", has_text="Live stop").wait_for()
                    self.assertEqual(frozen, page.locator("#lhSeek").input_value())
                    self.assertEqual(
                        page.locator(".lhBot[data-state='Stop requested']").count(), 0
                    )
                    self.p.cli("clear-stop", "all", "--approve")
                page.select_option("#lhRate", "4")
                page.click("#lhPlay")
                page.locator("#lhFacts", has_text="reviewed").wait_for()
                page.locator('[data-slot="W01"]').click()
                self.assertIn("Recorded state", page.locator("#lhInfo").inner_text())
                self.assertEqual(page.locator("#lhScreen .xterm").count(), 0)
                page.click("#lhClose")
                self.assertTrue(page.evaluate("document.body.scrollWidth<=innerWidth"))
                self.assertEqual(page.locator(".lhCelebration").count(), 0)
                page.click("#lhReturn")
                page.wait_for_selector("#lhPlayer", state="hidden")
                self.assertEqual(
                    position,
                    page.locator('[data-slot="W01"]').evaluate("el=>el.style.left"),
                )
            self.assertEqual(errors, [])
            browser.close()
        self.assertEqual(actual, evidence())
        self.assertEqual(before, self.p.git("show-ref"))

    @unittest.skipUnless(
        importlib.util.find_spec("playwright") and shutil.which("chromium"),
        "Requires Playwright and Chromium",
    )
    def test_live_success_once(self):
        from playwright.sync_api import sync_playwright

        link = self.watch("--share-timeline")
        p = self.p
        p.draft()
        p.assign()
        (p.repo / "test_version.py").write_text(TEST)
        with sync_playwright() as api:
            browser = api.chromium.launch(executable_path=shutil.which("chromium"))
            page = browser.new_page(reduced_motion="no-preference")
            page.set_default_timeout(10000)
            page.goto(link)
            page.click("#lhOpen")
            page.locator("#lhNotice", has_text="Following").wait_for()
            page.evaluate("""() => {
              window.observedPasses=0;
              new MutationObserver(records=>{
                for(const r of records)for(const n of r.addedNodes)
                  if(n.classList?.contains('lhCelebration'))window.observedPasses++;
              }).observe(document.querySelector('#lhField'),{childList:true});
            }""")
            sha = p.commit("print('hello')\n")
            p.cli("checkpoint", sha, "--next", "run failing test")
            p.test(fail=True)
            page.locator("#lhNotice", has_text="tested").wait_for()
            self.assertEqual(page.evaluate("window.observedPasses"), 0)
            sha = p.commit(FIX)
            p.cli("checkpoint", sha, "--next", "retest")
            p.test()
            page.locator(".lhCelebration").wait_for()
            p.test()
            page.locator("#lhNotice", has_text="tested").wait_for()
            page.locator(".lhCelebration").wait_for(state="detached")
            self.assertEqual(page.evaluate("window.observedPasses"), 1)
            browser.close()
