"""Android recovery paths with simulated missing kernel facilities."""

import json
import subprocess
import tempfile
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from unittest.mock import Mock, patch

import orvyn
from orvyn import devrunner, managed_deps, providers
from orvyn.demo import Pilot
from scripts import phase14_cases as runner


class Recovery(unittest.TestCase):
    def test_terminal_probe_permission_denied_and_cleanup(self):
        denied = subprocess.CompletedProcess(
            [], 1, "", "fork failed: Permission denied"
        )
        with (
            patch.object(providers.shutil, "which", return_value="/usr/bin/tmux"),
            patch.object(providers.subprocess, "run", return_value=denied) as invoke,
        ):
            self.assertIn("PTY permission denied", providers.terminal_check())
        launch, cleanup = [call.args[0] for call in invoke.call_args_list]
        self.assertIn("new-session", launch)
        self.assertEqual(cleanup[-1], "kill-server")
        self.assertEqual(
            launch[launch.index("-S") + 1], cleanup[cleanup.index("-S") + 1]
        )
        self.assertNotIn("orvyn", cleanup)

    def test_emulated_success_does_not_enable_isolation(self):
        with (
            patch.object(devrunner.Path, "exists", return_value=True),
            patch.object(devrunner.os, "readlink", return_value="ns:[12]"),
            patch.object(
                devrunner.subprocess,
                "run",
                return_value=subprocess.CompletedProcess([], 0, b"", b""),
            ),
        ):
            self.assertEqual(devrunner.capabilities(), {"run": False, "preview": False})

    def test_demo_escalates_only_its_own_child(self):
        pilot = Pilot.__new__(Pilot)
        hub = pilot.hub = Mock()
        hub.poll.return_value = None
        hub.communicate.side_effect = subprocess.TimeoutExpired("hub", 15)
        hub.wait.side_effect = [subprocess.TimeoutExpired("hub", 5), -9]
        with patch("sys.stderr", new=StringIO()):
            pilot.stop()
        hub.terminate.assert_called_once()
        hub.kill.assert_called_once()
        hub.stdout.close.assert_called_once()
        self.assertEqual(hub.wait.call_count, 2)

    def test_dependency_allowlist(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "src"
            source.mkdir()
            (source / "typing_extensions.py").write_text("# dependency")
            dist = Mock(
                files=[
                    "typing_extensions.py",
                    "../escape",
                    "credentials",
                    "startup.pth",
                    "/unsafe",
                ]
            )
            dist.name = "typing-extensions"
            dist.locate_file.side_effect = lambda name: source / name
            dest = root / "dest"
            managed_deps.copy_distribution(dist, dest)
            self.assertEqual(list(dest.iterdir()), [dest / "typing_extensions.py"])
            dist.locate_file.assert_called_once_with("typing_extensions.py")

    def test_deadline_and_browser_block(self):
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.object(runner, "bounded", return_value=124),
        ):
            status, _ = runner.run_case("test.never", Path(tmp) / "output")
            self.assertEqual(status, "TIMEOUT")
        capabilities = {"browser": "not available", "terminal": "no PTY"}
        for name in runner.flatten(
            unittest.defaultTestLoader.loadTestsFromTestCase(Recovery)
        ):
            self.assertFalse(runner.blocker(name, capabilities))
        for name in runner.TERMINAL:
            self.assertEqual(runner.blocker(name, capabilities), "no PTY")
        self.assertEqual(
            runner.blocker(
                "tests.test_collaboration.Collaboration.test_owner_collaboration_browser",
                capabilities,
            ),
            "not available",
        )
        self.assertFalse(
            runner.blocker(
                "tests.test_connect.Connect.test_loopback_picker", capabilities
            )
        )

    def test_browser_timeout_blocks_only_later_browser_cases(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            probe = root / "probe.json"
            probe.write_text(json.dumps({"browser": "", "terminal": ""}))
            dest = root / "regressions.jsonl"
            with (
                patch.object(
                    runner, "run_case", side_effect=[("TIMEOUT", "late"), ("PASS", "")]
                ) as run,
                redirect_stdout(StringIO()),
            ):
                status = runner.run(
                    dest,
                    Path(orvyn.__file__).parent.parent,
                    probe,
                    "",
                    "tests.test_collaboration.Collaboration.test_owner_collaboration_browser",
                    "tests.test_timeline.Timeline.test_replay_browser",
                    "tests.test_collaboration.Collaboration.test_profiles_and_override",
                )
            self.assertEqual(status, 1)
            self.assertEqual(run.call_count, 2)
            self.assertEqual(
                [json.loads(line)["status"] for line in dest.read_text().splitlines()],
                ["TIMEOUT", "SKIP", "PASS"],
            )

    def test_resume_only_passes_and_continue_after_timeout(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            previous = root / "previous"
            previous.mkdir()
            probe = root / "probe.json"
            probe.write_text(json.dumps({"browser": "", "terminal": ""}))
            names = runner.RECOVERY[:3]
            progress = previous / "regressions.jsonl"
            progress.write_text(
                "".join(
                    json.dumps(
                        {"test": name, "status": status, "seconds": 1, "detail": ""}
                    )
                    + "\n"
                    for name, status in zip(names, ("PASS", "SKIP", "ERROR"))
                )
                + "{"
            )
            dest = root / progress.name
            with (
                patch.object(
                    runner, "run_case", side_effect=[("TIMEOUT", "late"), ("PASS", "")]
                ) as run,
                redirect_stdout(StringIO()),
            ):
                status = runner.run(
                    dest, Path(orvyn.__file__).parent.parent, probe, previous, *names
                )
            self.assertEqual(status, 1)
            self.assertEqual(run.call_count, 2)
            rows = [json.loads(line) for line in dest.read_text().splitlines()]
            self.assertTrue(rows[0]["resumed"])
            self.assertEqual([r["status"] for r in rows], ["PASS", "TIMEOUT", "PASS"])
