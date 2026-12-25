"""Browser and TTY acceptance run. Use a disposable, local-only Git fixture."""

import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
import zipfile
from pathlib import Path

from playwright.sync_api import sync_playwright

from orvyn.demo import Pilot
from orvyn.menu import SECTIONS
from tests.test_parallel import task

out = Path(sys.argv[1]).resolve()
out.mkdir(parents=True, exist_ok=True)
images = []


def shot(page, name):
    print(name, flush=True)
    viewport = page.viewport_size
    if name.startswith("mobile-"):
        page.set_viewport_size(
            {
                "width": viewport["width"],
                "height": page.evaluate("document.documentElement.scrollHeight"),
            }
        )
    page.screenshot(path=out / (name + ".png"), full_page=True)
    if name.startswith("mobile-"):
        page.set_viewport_size(viewport)
    images.append(name)


def gallery():
    html = """<!doctype html><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1"><title>Orvyn · Interface gallery</title>
    <style>body{background:#090909;color:white;font:16px system-ui;margin:5%}main{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(350px,100%),1fr));gap:22px}a{color:white;text-decoration:none;border:1px solid #333;border-radius:12px;padding:16px;display:block}img{width:100%;height:290px;object-fit:contain;object-position:top;margin-top:16px}p{color:#bbb}</style>
    <h1>Orvyn / Interface gallery</h1><p>Disposable project with simulated telemetry and real local tmux screens. Select any image for full resolution.</p><main>"""
    (out / "index.html").write_text(
        html
        + "".join(
            f'<a href="{n}.png">{i:02} · {n.replace("-", " ").title()}<img loading="lazy" src="{n}.png" alt="{n}"></a>'
            for i, n in enumerate(images, 1)
        )
        + "</main>"
    )
    with zipfile.ZipFile(out.with_suffix(".zip"), "w", zipfile.ZIP_DEFLATED) as z:
        for n in ["index.html"] + [i + ".png" for i in images]:
            z.write(out / n, n)


def start(*args):
    global watch
    watch = subprocess.Popen(
        [*p.app, "watch", "--socket", "preview", "--port", "0", *args, *panes],
        cwd=p.repo,
        env=p.env,
        stdout=subprocess.PIPE,
        text=True,
    )
    assert "Read-only" in watch.stdout.readline()
    return watch.stdout.readline().strip()


def cli_screens(browser):
    page = browser.new_page(viewport={"width": 840, "height": 490})
    page.set_content('<body style="background:#000;margin:28px"><div id="term"></div>')
    page.add_style_tag(path="orvyn/web/xterm.css")
    page.add_script_tag(path="orvyn/web/xterm.js")
    page.evaluate(
        """()=>{window.t=new Terminal({cols:76,rows:21,fontSize:17,theme:{background:'#000'},disableStdin:true});t.open(document.querySelector('#term'))}"""
    )
    target = p.call(
        [
            *mux,
            "new-session",
            "-d",
            "-P",
            "-F",
            "#{pane_id}",
            "-x",
            "76",
            "-y",
            "21",
            *p.app,
        ]
    )

    def wait(text):
        for _ in range(100):
            screen = p.call([*mux, "capture-pane", "-p", "-e", "-t", target])
            if text in screen:
                return screen
            time.sleep(0.06)
        raise AssertionError(screen)

    def snap(label, text):
        data = wait(text)
        page.evaluate(
            r"""data=>new Promise(resolve=>{t.reset();t.write(data.replaceAll('\n','\r\n')+'\x1b[?25l',resolve)})""",
            data,
        )
        page.wait_for_timeout(110)
        shot(page, "menu-" + label)

    snap("0-main", "orvyn ›")
    for i, (name, items) in enumerate(SECTIONS.items(), 1):
        p.call([*mux, "send-keys", "-t", target, str(i), "Enter"])
        snap(
            str(i) + "-" + name.lower().replace(" & ", "-").replace(" ", "-"),
            items[0][0],
        )
        p.call([*mux, "send-keys", "-t", target, "Escape"])
        wait(" /   Workspace")
    page.close()


with tempfile.TemporaryDirectory() as td:
    p = Pilot(td)
    p.env.pop("NO_COLOR", None)
    p.env.pop("ORVYN_MENU", None)
    mux = ["tmux", "-L", "preview"]
    p.env.update(TMUX_TMPDIR=td, ORVYN_BACKUP_KEY=td + "/demo-key")
    Path(td + "/demo-key").write_bytes(os.urandom(32))
    Path(td + "/demo-key").chmod(0o600)
    watch = None
    try:
        first = p.git("rev-parse", "HEAD")
        (p.repo / "notes.md").write_text(
            "# Workspace\n\nReview the local checks before publication.\n"
        )
        second = p.commit(
            'def greet(name):\n    return "Hello, " + name\n\nprint(greet("Orvyn"))\n'
        )
        p.boot()
        p.cli("mode", "parallel", "--slots", "4")
        spec = p.root / "tasks"
        spec.write_text(
            json.dumps(
                [
                    task("Session-recovery", "sessions", 10),
                    task("Dashboard-layout", "ui", 9),
                    task("Offline-checkpoints", "git", 8),
                    task("Integration-tests", "tests", 7),
                    task(
                        "Update-runbook",
                        "docs",
                        5,
                        ["Session-recovery", "Integration-tests"],
                    ),
                    task("Package-validation", "package", 3, ["Dashboard-layout"]),
                ]
            )
        )
        p.cli("plan", "Monitor improvements", "--tasks", spec, "--file", p.plan)
        p.cli("approve", "plan", "1")
        for i, usage in enumerate([64, 38, 76, 52], 1):
            w = f"W0{i}"
            p.cli(
                "start",
                "--task",
                f"T{i}",
                "--worker",
                w,
                "--manual",
                "--model",
                "manual",
            )
            s = p.status()
            t = s["tasks"][i - 1]
            p.cli(
                "context",
                "sample",
                w,
                "--session",
                s["context"]["sessions"][i - 1]["session"],
                "--run",
                t["run"],
                "--used",
                str(usage * 1280),
                "--window",
                "128000",
            )
        with sqlite3.connect(p.root / "state" / "state.sqlite3") as db:
            now = int(time.time())
            for i, (a, b) in enumerate(
                [(28, 44), (56, 23), (19, 35), (67, 54), (0, 0), (14, 12)], 1
            ):
                slot = f"W0{i}" if i < 5 else "R01" if i == 5 else "M01"
                data = [
                    {
                        "bucket": "Codex",
                        "window": "primary",
                        "minutes": 300,
                        "used": a,
                        "reset": now + 9200,
                    },
                    {
                        "bucket": "Codex",
                        "window": "secondary",
                        "minutes": 10080,
                        "used": b,
                        "reset": now + 303200,
                    },
                ]
                db.execute(
                    "INSERT INTO members(slot,workspace,role,joined,enabled,observed,reading) VALUES(?, 'Studio', ?,1,?,?,?)",
                    (
                        slot,
                        "manager" if i == 6 else "worker",
                        int(i != 5),
                        now if a else None,
                        json.dumps(data) if a else None,
                    ),
                )
                if a:
                    db.executemany(
                        "INSERT INTO samples(stamp,slot,kind,value) VALUES(?,?,?,?)",
                        [
                            (
                                now - (19 - j) * 240,
                                slot,
                                "Codex primary",
                                round(a * (j + 1) / 20),
                            )
                            for j in range(20)
                        ],
                    )
            db.execute(
                "INSERT INTO budgets(scope,workers,seconds,usage) VALUES('*',4,7200,85)"
            )
            db.execute(
                "UPDATE session_runs SET checkpoint=?,state='running' WHERE run=?",
                (second, t["run"]),
            )
        panes = []
        for i, cmd in enumerate(
            [
                "python -m orvyn status | grep ^T",
                "git log -5 --oneline --no-decorate",
                "git show --stat -1 --oneline",
                "python app.py",
            ],
            1,
        ):
            pane = p.call(
                [
                    *mux,
                    "new-session",
                    "-d",
                    "-P",
                    "-F",
                    "#{pane_id}",
                    "-x",
                    "60",
                    "-y",
                    "10",
                    "sh",
                    "-c",
                    f"printf '$ {cmd}\\n'; {cmd}; exec cat",
                ]
            )
            panes.append(f"W0{i}=" + pane)
        start("--record", "W04")
        time.sleep(1.4)
        p.call([*mux, "send-keys", "-t", pane, "Ready for review", "Enter"])
        time.sleep(1.3)
        watch.terminate()
        watch.wait()
        recording = json.loads(p.cli("recordings"))[0]
        assert recording["frames"] >= 2
        url = start(
            "--files",
            first,
            "--files",
            second,
            "--share-audit",
            "--share-timeline",
            "--playback",
            recording["id"],
        )
        with sync_playwright() as api:
            browser = api.chromium.launch(
                executable_path=shutil.which("chromium"), headless=True
            )
            cli_screens(browser)
            errors = []
            for width, label in [(1366, "desktop"), (390, "mobile")]:
                page = browser.new_page(
                    viewport={"width": width, "height": 960 if width > 500 else 844}
                )
                page.on("pageerror", lambda e: errors.append(str(e)))
                page.goto(url)
                page.wait_for_selector(".xterm", timeout=9000)
                page.wait_for_timeout(800)
                names = page.locator("#rail button").all_text_contents()
                assert len(names) == 17
                for name in names:
                    if width <= 900:
                        page.locator("#toggle").click()
                    page.locator(f'#rail button[data-page="{name}"]').click()
                    assert page.locator("h1").inner_text() == name
                    page.wait_for_timeout(400)
                    text = page.locator("#extra").inner_text()
                    assert "unavailable" not in text.lower(), (name, text)
                    if name in ("Files", "Changes"):
                        assert "greet" in text, text
                    if name == "Changes":
                        for cls, sign, color in [
                            ("plus", "+", "rgb(144, 244, 176)"),
                            ("minus", "-", "rgb(255, 170, 168)"),
                        ]:
                            row = page.locator(".patch ." + cls).first
                            assert row.inner_text().startswith(sign)
                            assert (
                                row.evaluate("el=>getComputedStyle(el).color") == color
                            )
                    if name == "Playback":
                        assert "Hello" in text, text
                    if name == "Workers":
                        assert "M01" in text and "R01" in text and "W04" in text
                    if name == "Living Hub":
                        assert page.locator("#living .lhBot").count() == 6
                        page.locator('[data-slot="W01"]').click()
                        assert (
                            "Session recovery"
                            in page.locator("#lhDetails").inner_text()
                        )
                        page.locator("#lhClose").click()
                    if name == "Terminals":
                        assert page.locator(".tile:visible").count() == 4
                    assert page.evaluate("document.body.scrollWidth<=innerWidth"), (
                        width,
                        name,
                    )
                    shot(page, label + "-" + name.lower())
                    if name == "Living Hub":
                        page.click("#lhReplay")
                        page.click("#lhJump")
                        page.locator("#lhFacts", has_text="launching").wait_for(
                            timeout=6000
                        )
                        page.click("#lhNext")
                        page.locator("#lhFacts", has_text="running").wait_for(
                            timeout=6000
                        )
                        shot(page, label + "-session-replay")
                        page.click("#lhReturn")
                        page.wait_for_selector("#lhPlayer", state="hidden")
                    if name == "Tasks":
                        page.locator(".ticket").first.click()
                        page.locator("dialog", has_text="Plan approved").wait_for(
                            timeout=2500
                        )
                        page.locator("#dismiss").click()
                    if name == "Changes":
                        for cls, sign, color in [
                            ("plus", "+", "rgb(144, 244, 176)"),
                            ("minus", "-", "rgb(255, 170, 168)"),
                        ]:
                            row = page.locator(".patch ." + cls).first
                            assert row.inner_text().startswith(sign)
                            assert (
                                row.evaluate("el=>getComputedStyle(el).color") == color
                            )
                    if name == "Playback":
                        page.get_by_text("Play", exact=True).click()
                        page.locator("pre", has_text="Ready for review").wait_for(
                            timeout=5000
                        )
                for size in [1920, 768] if width > 500 else [320]:
                    page.set_viewport_size({"width": size, "height": 850})
                    for name in names:
                        page.evaluate("name=>go(name)", name)
                        page.wait_for_timeout(100)
                        assert page.evaluate("document.body.scrollWidth<=innerWidth"), (
                            size,
                            name,
                        )
                page.close()
            page = browser.new_page(viewport={"width": 1366, "height": 900})
            page.goto(url)
            page.wait_for_selector(".xterm")
            page.locator("#split").click()
            page.locator("#pair select").last.select_option("W04")
            assert page.locator(".tile:visible strong").all_text_contents() == [
                "W01",
                "W04",
            ]
            page.locator("#all").click()
            assert page.locator(".tile:visible").count() == 4
            page.locator(".tile button").first.click()
            page.wait_for_timeout(350)
            shot(page, "expanded-terminal")
            page.locator("#all").click()
            page.locator("#layout summary").click()
            page.fill("#layout input", "Review")
            page.get_by_text("Save preset", exact=True).click()
            page.locator("#stack").click()
            page.get_by_text("Restore preset", exact=True).click()
            assert not page.locator("#grid.single").count()
            page.locator("#layout summary").click()
            p.cli(
                "context",
                "sample",
                "W04",
                "--session",
                s["context"]["sessions"][3]["session"],
                "--run",
                t["run"],
                "--used",
                "120000",
                "--window",
                "128000",
            )
            page.wait_for_selector("#context>.offline")
            shot(page, "context-hold")
            p.cli("stop", "all")
            page.locator("#holds", has_text="Emergency stop").wait_for()
            shot(page, "emergency-stop")
            p.stop(crash=True)
            page.locator("#summary", has_text="Recovery hold").wait_for()
            shot(page, "recovery-hold")
            p.boot()
            # A manual assignment and its unrelated shell are not Codex.
            watch.terminate()
            watch.wait()
            panes = []
            page.goto(start("--codex"))
            page.locator("h1", has_text="Codex Live").wait_for(timeout=6000)
            assert not page.locator(".xterm").count()
            assert "Status only" in page.locator("#extra").inner_text()
            assert not errors, errors
            browser.close()
        gallery()
    finally:
        if watch:
            watch.terminate()
            watch.wait()
        subprocess.run([*mux, "kill-server"], env=p.env, check=False)
        p.stop()
