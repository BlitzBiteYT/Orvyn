"""Exercise the real viewer with controlled read-only browser telemetry."""

import importlib.util
import shutil
import subprocess
import tempfile
import unittest

from orvyn.demo import Pilot
from tests.test_live import stop


@unittest.skipUnless(
    importlib.util.find_spec("playwright") and shutil.which("chromium"),
    "Requires Playwright and Chromium",
)
class Living(unittest.TestCase):
    def test_scene(self):
        from playwright.sync_api import sync_playwright

        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        p = Pilot(tmp.name)
        self.addCleanup(p.stop)
        p.boot()
        p.draft()
        p.assign()
        server = subprocess.Popen(
            [*p.app, "watch", "--port", "0"],
            cwd=p.repo,
            env=p.env,
            stdout=subprocess.PIPE,
            text=True,
        )
        self.addCleanup(stop, server)
        server.stdout.readline()
        url = server.stdout.readline().strip()
        frame = {
            "name": "W01",
            "source": "Local",
            "geo": [60, 8, 0, 1, 0],
            "screen": "◦ Editing (3s • esc to interrupt)",
            "revision": "test",
        }
        stops = []

        def fixture(route):
            response = route.fetch()
            data = response.json()
            data["frames"] = [frame]
            data["operations"]["stops"] = stops
            route.fulfill(json=data)

        with sync_playwright() as api:
            browser = api.chromium.launch(executable_path=shutil.which("chromium"))
            page = browser.new_page(reduced_motion="reduce")
            errors = []
            page.on("pageerror", lambda err: errors.append(str(err)))
            page.route("**/frames", fixture)
            page.goto(url)
            page.wait_for_selector("#living.still .lhBot[data-state=Coding]")
            self.assertEqual(page.locator(".lhBot").count(), 6)
            page.locator("#lhOpen").click()
            page.locator('[data-slot="W01"]').click()
            page.wait_for_selector("#lhScreen .xterm")
            frame.clear()
            frame.update(name="W01", source="Remote")
            page.locator("#lhInfo", has_text="Stale or unavailable").wait_for()
            self.assertFalse(page.locator("#lhScreen .xterm").count())
            self.assertEqual(
                page.locator('[data-slot="W01"]').get_attribute("data-state"),
                "Disconnected",
            )
            frame.update(name="W01", source="Local", paused=True)
            page.wait_for_selector("#lhScreen .xterm", state="detached")
            page.locator("#lhInfo", has_text="Sensitive screen hidden").wait_for()
            page.locator("#lhClose").click()
            page.locator("#lhPrefs").click()
            page.get_by_label("Nickname").fill("<b>Scout</b>")
            page.get_by_label("Motion", exact=True).select_option("Full")
            page.locator("#lhClose").click()
            page.wait_for_selector("#living:not(.still)")
            self.assertEqual(
                page.locator('[data-slot="W01"] b').inner_text(), "W01 · <b>Scout</b>"
            )
            page.locator("#lhMotion").click()
            self.assertEqual(page.locator("#living.still").count(), 1)
            page.locator("#lhMotion").click()
            self.assertEqual(page.locator("#living.still").count(), 0)
            stops.append("all")
            page.wait_for_selector("#living.still [data-state='Stop requested']")
            self.assertEqual(page.locator(".lhBot.busy").count(), 0)
            self.assertNotIn(
                "esc to interrupt", page.evaluate("JSON.stringify(localStorage)")
            )
            page.set_viewport_size({"width": 360, "height": 800})
            self.assertTrue(page.evaluate("document.body.scrollWidth<=innerWidth"))
            self.assertFalse(errors)
            browser.close()
