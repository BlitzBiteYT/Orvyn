"""Viewer scope, private history, and encrypted frame lifecycle."""

import importlib.util
import os
import time
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from orvyn import accounts, dashboard, menu, metrics, recording
from orvyn.store import Problem
from tests import test_operations


class Dashboard(unittest.TestCase):
    setUp = test_operations.Operations.setUp

    def view(self, *refs):
        return dashboard.Dashboard(
            self.db, SimpleNamespace(files=refs, playback=[], share_audit=False)
        )

    def test_pinned_source(self):
        p = self.p
        first = p.git("rev-parse", "HEAD")
        (p.repo / "link.py").symlink_to("/etc/passwd")
        (p.repo / ".env.py").write_text("dummy")
        (p.repo / "unsafe.py").write_text("password='example'")
        second = p.commit("print('next')\n")
        viewer = self.view(first, second)
        args = {"base": first, "ref": second, "path": "app.py"}
        self.assertIn("+print('next')", viewer.read(self.db, "/diff", args))
        for path in ["link.py", "../app.py", "/etc/passwd", ".env.py", "unsafe.py"]:
            with self.assertRaises((Problem, KeyError)):
                viewer.read(self.db, "/blob", {**args, "path": path})
        with self.assertRaises(KeyError):
            self.view().read(self.db, "/tree", args)
        with self.assertRaises(Problem):
            viewer.read(self.db, "/activity", {})

    def test_reading_and_interval(self):
        self.db.execute(
            "INSERT INTO members(slot,workspace,role,request) VALUES('W01','Studio','worker','pending')"
        )
        data = [{"bucket": "test", "window": "primary", "used": 54}]
        accounts.save_reading(self.db, "W01", "expired", data, None)
        self.assertEqual(metrics.history(self.db, 7)["samples"], [])
        accounts.save_reading(self.db, "W01", "pending", data, None)
        now = int(time.time())
        self.db.execute(
            "INSERT INTO intervals(task,worker,state,started,ended) VALUES(200,'W01','active',?,?)",
            (now - 86500, now - 10),
        )
        with patch("orvyn.metrics.time.time", return_value=now):
            result = metrics.history(self.db, 1)
        self.assertEqual(result["stats"]["W01"]["active"], 86390)
        self.assertEqual(result["samples"][0]["value"], 54)
        with self.assertRaises(Problem):
            metrics.history(self.db, -1)

    @unittest.skipUnless(
        importlib.util.find_spec("cryptography"), "Install backup extra"
    )
    def test_recording(self):
        key = self.p.root / "key"
        key.write_bytes(os.urandom(32))
        key.chmod(0o600)
        with patch.dict(os.environ, ORVYN_BACKUP_KEY=str(key)):
            cap = recording.Capture(self.db, "W01")
            frame = {"screen": "ordinary test content", "geo": [80, 24, 0, 0, 0]}
            cap.append(frame)
            cap.append(frame)
            self.assertEqual(cap.count, 1)
            self.assertEqual(
                recording.read(self.db, cap.rid, 0)["screen"], frame["screen"]
            )
            with self.assertRaises(Problem):
                self.view().read(self.db, "/playback", {"id": cap.rid, "frame": "0"})
            path = cap.path / "0.frame"
            data = path.read_bytes()
            self.assertNotIn(frame["screen"].encode(), data)
            path.write_bytes(data[:-1] + bytes([data[-1] ^ 1]))
            with self.assertRaises(ValueError):
                recording.read(self.db, cap.rid, 0)
            with (
                patch(
                    "orvyn.recording.shutil.disk_usage",
                    return_value=SimpleNamespace(free=10),
                ),
                self.assertRaises(Problem),
            ):
                cap.append({"screen": "next"})
            recording.delete(self.db, cap.rid)
            self.assertFalse(cap.path.exists())
            self.assertEqual(recording.listing(self.db), [])


class Layout(unittest.TestCase):
    def test_guided_menu(self):
        with patch.dict(os.environ, NO_COLOR="1"):
            for title, items in menu.SECTIONS.items():
                for height in (10, 16, 17, 24):
                    rows = menu.guided(
                        39, height, 0, title, items, ("Project", "ONLINE")
                    ).splitlines()
                    self.assertTrue(all(len(r) == 39 for r in rows))
                    self.assertLess(len(rows), height)
                    self.assertIn("Stop all", "".join(rows))

    def test_sensitive_screen(self):
        for text in ["Sign in", "pass\x1b[0mword", "Api_Key=123", "Authorization: x"]:
            self.assertTrue(dashboard.sensitive(text))
