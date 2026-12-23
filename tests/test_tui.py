"""Terminal rendering and live hub checks on disposable projects."""

import os
import shutil
import subprocess
import tempfile
import time
import unittest
from unittest.mock import patch

from orvyn import menu, tui
from orvyn.demo import Pilot


class TerminalLayout(unittest.TestCase):
    def test_pure_black_and_white(self):
        with patch.dict(os.environ, {"TERM": "xterm-256color"}, clear=True):
            screen = menu.panel(79, 24, 2)
            self.assertIn("38;2;0;0;0;48;2;255;255;255m ORVYN", screen)
            self.assertIn("38;2;255;255;255;48;2;0;0;0m", screen)
            self.assertIn("› 3  Hub", screen)
            self.assertIn("Open the live", screen)

    def test_narrow_plain_menu(self):
        with patch.dict(os.environ, NO_COLOR="1"):
            for height in (10, 16, 24):
                screen = menu.panel(39, height, 8)
                self.assertNotIn("\x1b", screen)
                self.assertIn("Doctor", screen)
                self.assertIn("Stop all", screen)
                self.assertLess(len(screen.splitlines()), height)
                self.assertTrue(all(len(line) == 39 for line in screen.splitlines()))
        self.assertEqual(tui.fit("界界a", 3), "界 ")
        self.assertNotIn("\x1b", tui.fit("abc\x1b[2J", 8))

    @unittest.skipUnless(shutil.which("tmux"), "tmux required")
    def test_live_scroll_resize_and_stop(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Pilot(tmp)
            p.env.update(TMUX_TMPDIR=tmp)
            p.env.pop("TMUX", None)
            mux = ["tmux", "-L", "live"]

            def wait(label):
                for _ in range(70):
                    screen = p.call([*mux, "capture-pane", "-p"])
                    if label in screen:
                        return screen
                    time.sleep(0.05)
                self.fail(screen)

            p.call([*mux, "new-session", "-d", "-x", "40", "-y", "10", *p.app, "hub"])
            try:
                wait("Stop all")
                p.draft()
                wait("QUEUE")
                p.call([*mux, "send-keys", "!"])
                screen = wait("STOP  all")
                self.assertIn("j/k Scroll", screen)
                p.call(
                    [
                        *mux,
                        "send-keys",
                        "j",
                        "j",
                        "j",
                        "j",
                        "j",
                        "j",
                        "j",
                        "j",
                        "j",
                        "j",
                    ]
                )
                screen = wait("hub.started")
                self.assertIn("STOP  all", screen)
                self.assertIn("End hub", screen)
                p.call([*mux, "resize-window", "-x", "96", "-y", "30"])
                screen = wait("Add version output")
                self.assertIn("INBOX", screen)
                self.assertIn("ACTIVITY", screen)
                self.assertEqual(p.status()["operations"]["stops"], ["all"])
            finally:
                subprocess.run(
                    [*mux, "kill-server"], env=p.env, capture_output=True, check=False
                )
