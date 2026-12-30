"""Per-test process boundaries and restartable, revision-scoped results."""

import json
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

import orvyn
from orvyn import devrunner, providers

TERMINAL = {
    "tests.test_audit.Audit.test_compact_menu_navigation",
    "tests.test_live.Screen.test_follow_and_replacement",
    "tests.test_live.SharedScreen.test_paired_stream",
    "tests.test_parallel.Parallel.test_mirrors_two_real_panes",
    "tests.test_terminal.Terminal.test_read_only_and_codex_adapter",
    "tests.test_terminal.Terminal.test_worker_usage_snapshot",
    "tests.test_tui.TerminalLayout.test_live_scroll_resize_and_stop",
}
RECOVERY = sorted(TERMINAL) + [
    "tests.test_distribution.Distribution.test_signed_updates_install_and_rollback",
    "tests.test_goals.Goals.test_window",
    "tests.test_collaboration.Collaboration.test_owner_collaboration_browser",
    "tests.test_android",
]
BROWSER = {
    "tests.test_collaboration.Collaboration.test_owner_collaboration_browser",
    "tests.test_develop.Develop.test_owner_browser",
    "tests.test_develop.Develop.test_usage_browser",
    "tests.test_goals.Goals.test_browser",
    "tests.test_timeline.Timeline.test_replay_browser",
    "tests.test_workspace.Workspace.test_owner_browser_approval",
    "tests.test_connect.Browser.test_workspace",
    "tests.test_living.Living.test_scene",
    "tests.test_timeline.Timeline.test_live_success_once",
    "tests.test_develop.Develop.test_live_preview",
    "tests.test_develop.Develop.test_preview_navigation_and_authority",
}
SMOKE = """
from playwright.sync_api import sync_playwright
with sync_playwright() as api:
    browser = api.chromium.launch(executable_path="/usr/bin/chromium",timeout=15000)
    page = browser.new_page()
    page.set_content('<p>ready</p>',timeout=5000)
    if page.locator('p').inner_text(timeout=5000) != 'ready':
        raise SystemExit(1)
    browser.close()
"""


def bounded(command, seconds):
    # GNU timeout controls the child process group, including the browser driver.
    return subprocess.run(
        ["timeout", "--kill-after=8s", str(seconds), *command],
        stdin=subprocess.DEVNULL,
        check=False,
    ).returncode


def probe(path, no_browser):
    issues = {"terminal": providers.terminal_check(), "browser": ""}
    if no_browser:
        issues["browser"] = "Browser checks disabled by --no-browser."
    elif bounded([sys.executable, "-c", SMOKE], 35):
        issues["browser"] = (
            "Chromium smoke test unavailable or timed out. See probe log."
        )
    issues["isolation"] = devrunner.capabilities()
    print(json.dumps(issues))
    path.write_text(json.dumps(issues))


def flatten(suite):
    for test in suite:
        if isinstance(test, unittest.TestSuite):
            yield from flatten(test)
        else:
            yield test.id()


def needs_browser(test):
    return test in BROWSER


def blocker(test, capabilities):
    if test in TERMINAL:
        return capabilities["terminal"]
    if needs_browser(test):
        return capabilities["browser"]
    return ""


def execute(test, dest):
    suite = unittest.defaultTestLoader.loadTestsFromName(test)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    if result.errors or result.failures:
        status = "ERROR" if result.errors else "FAIL"
        detail = (result.errors or result.failures)[0][1][-3000:]
    elif result.unexpectedSuccesses or result.testsRun != 1:
        status, detail = "ERROR", "Unexpected success or missing test"
    elif result.skipped or result.expectedFailures:
        status, detail = "SKIP", (result.skipped or result.expectedFailures)[0][1]
    else:
        status, detail = "PASS", ""
    dest.write_text(json.dumps([status, detail]))


def run_case(test, dest):
    dest.unlink(missing_ok=True)
    limit = 90 if needs_browser(test) else 240
    rc = bounded([sys.executable, __file__, "case", test, str(dest)], limit)
    if rc in (124, 137):
        return "TIMEOUT", f"Exceeded the {limit} second case deadline."
    if rc or not dest.exists():
        return "ERROR", f"Test process exited {rc} without a usable result."
    return json.loads(dest.read_text())


def completed(path):
    if not path.is_file():
        return {}
    results = {}
    for line in path.read_text().splitlines():
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            continue  # interrupted final write
        if row["status"] == "PASS":
            results[row["test"]] = row
    return results


def run(dest, package, probe_path, previous, *names):
    if Path(orvyn.__file__).resolve().parent != Path(package).resolve() / "orvyn":
        raise SystemExit("Unexpected Orvyn import path")
    capabilities = json.loads(Path(probe_path).read_text())
    if names == ("recheck",):
        names = RECOVERY
    suite = unittest.defaultTestLoader.loadTestsFromNames(names)
    ids = list(flatten(suite))
    if not ids or len(ids) != len(set(ids)):
        raise SystemExit("Empty or duplicate test inventory")
    prior = completed(Path(previous) / dest.name) if previous else {}
    failed = partial = False
    with tempfile.TemporaryDirectory() as tmp, dest.open("x") as f:
        for n, test in enumerate(ids, 1):
            print(f"[{n}/{len(ids)}] {test}", flush=True)
            reason = blocker(test, capabilities)
            if test in prior and not reason:
                row = dict(prior[test], resumed=True)
            else:
                start = time.monotonic()
                status, detail = (
                    ("SKIP", reason)
                    if reason
                    else run_case(test, Path(tmp) / "result.json")
                )
                if status == "TIMEOUT" and needs_browser(test):
                    capabilities["browser"] = (
                        f"Browser timed out in {test}. Retry with --resume."
                    )
                    Path(probe_path).write_text(json.dumps(capabilities))
                row = {
                    "test": test,
                    "status": status,
                    "seconds": round(time.monotonic() - start, 4),
                    "detail": detail,
                }
            print(json.dumps(row), file=f, flush=True)
            print(
                " ->",
                row["status"],
                "previous run" if row.get("resumed") else f"{row['seconds']}s",
                row["detail"] if row["status"] in ("SKIP", "TIMEOUT") else "",
                flush=True,
            )
            failed |= row["status"] not in ("PASS", "SKIP")
            partial |= row["status"] == "SKIP"
    return 1 if failed else 3 if partial else 0


if __name__ == "__main__":
    mode, *args = sys.argv[1:]
    if mode == "probe":
        probe(Path(args[0]), args[1] == "1")
    elif mode == "case":
        execute(args[0], Path(args[1]))
    elif mode == "suite":
        sys.exit(run(Path(args[0]), *args[1:]))
    else:
        sys.exit("Unknown mode")
