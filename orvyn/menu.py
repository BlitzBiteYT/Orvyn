"""Small TTY selector with a plain line-mode fallback for limited terminals."""

import codecs
import os
import select
import shutil
import sys
import termios
import tty

from .store import home
from .tui import bar, fit, render

ITEMS = (
    ("Status", "Check tasks, holds and recovery"),
    ("Brief", "Read the approved assignment"),
    ("Hub", "Open the live operations console"),
    ("Monitor", "Mirror selected terminals"),
    ("Demo", "Try a disposable Relay project"),
    ("Accounts", "Inspect connected profiles"),
    ("Sign in", "Connect a Codex profile"),
    ("Usage", "Request account readings"),
    ("Doctor", "Check local tools and capabilities"),
)


def panel(width, height, index=None):
    rows = [("inverse", bar(" ORVYN", "RELAY / PARALLEL ", width))]
    if 17 <= height < 19:
        rows.append(("heading", " COMMANDS ".ljust(width, "─")))
    if height >= 16:
        for n, (title, detail) in enumerate(ITEMS):
            groups = {0: "PROJECT", 5: "ACCOUNTS", 8: "SYSTEM"}
            if height >= 19 and n in groups:
                rows.append(("heading", f" {groups[n]} ".ljust(width, "─")))
            selected = n == index
            label = f"{'›' if selected else ' '} {n + 1}  {title}"
            if width >= 55:
                label = label.ljust(19) + detail
            rows.append(("inverse" if selected else "body", label))
    else:
        for start in (0, 3, 6):
            labels = []
            for n in range(start, start + 3):
                labels.append(f"{'›' if index == n else ' '}{n + 1} {ITEMS[n][0]}")
            rows.append(("body", "".join(fit(label, width // 3) for label in labels)))
    rows.extend(
        [
            ("heading", "─" * width),
            ("body", " ! Stop all   w Stop worker   !1–!4"),
            ("body", " ↑↓ Select   Enter Run   Esc Back"),
            ("body", " ? Help   ?word Search   q Quit"),
        ]
    )
    return render(rows, width)


def choice(shortcuts, section=None):
    legacy = os.getenv("ORVYN_MENU") == "legacy"
    items = SECTIONS[section] if section else [(k, "Open") for k in SECTIONS]
    project = workspace() if not legacy else None

    def screen(index):
        if legacy:
            return panel(width, size.lines, index)
        return guided(
            width,
            10 if os.getenv("ORVYN_COMPACT") == "1" else size.lines,
            index,
            section,
            items,
            project,
        )

    size = shutil.get_terminal_size()
    width = max(1, min(76, size.columns - 1))
    prompt = "orvyn › "
    plain = os.getenv("TERM") == "dumb" or not sys.stdout.isatty()
    if plain:
        print(screen(None))
        return input(prompt).strip()

    def draw(index, *, redraw=True):
        text = screen(index)
        if redraw:
            print(f"\r\033[{len(text.splitlines())}A", end="")
        suffix = (
            ""
            if index is None
            else str(index + 1)
            + " "
            + (shortcuts[str(index + 1)] if legacy else items[index][0])
        )
        print(text + "\n\033[K" + prompt + suffix, end="", flush=True)

    if not legacy and "NO_COLOR" not in os.environ:
        print("\033[2J\033[H", end="")
    draw(None, redraw=False)
    fd = sys.stdin.fileno()
    saved = termios.tcgetattr(fd)

    decode = codecs.getincrementaldecoder("utf8")("replace")
    line = ""
    index = None
    try:
        tty.setcbreak(fd, termios.TCSANOW)
        while True:
            first = os.read(fd, 1)
            if first in (b"", b"\x04"):
                raise EOFError
            if first == b"\x1b":
                if not select.select([fd], [], [], 0.15)[0]:
                    print()
                    return ""
                prefix = os.read(fd, 1)
                if (
                    prefix not in (b"[", b"O")
                    or not select.select([fd], [], [], 0.15)[0]
                ):
                    continue
                key = os.read(fd, 1)
                if not line and key in (b"A", b"B", b"C", b"D"):
                    step = 1 if key in (b"B", b"C") else -1
                    if index is None:
                        index = 0 if step == 1 else len(items) - 1
                    else:
                        index = (index + step) % len(items)
                    draw(index)
                continue
            if first in (b"\r", b"\n"):
                print()
                return line.strip() if index is None else str(index + 1)
            if index is not None:
                draw(None)
            index = None
            if first in (b"\x7f", b"\x08"):
                line = line[:-1]
            elif first == b"\x15":
                line = ""
            else:
                char = decode.decode(first)
                if char.isprintable():
                    line += char
            available = max(1, width - len(prompt))
            print("\r\033[K" + prompt + line[-available:], end="", flush=True)
    finally:
        termios.tcsetattr(fd, termios.TCSANOW, saved)


def leaving():
    import sqlite3
    from contextlib import closing

    from .store import Problem, connect, online

    try:
        if not (home() / "state.sqlite3").is_file():
            return "No local hub configured."
        with closing(connect()) as db:
            return "Hub remains online." if online(db) else "Hub offline."
    except (Problem, OSError, sqlite3.Error):
        return "Hub status unavailable."


# A trailing + opens a guided argument prompt backed by the real command parser.
SECTIONS = {
    "Project": [
        ("Project status", "status"),
        ("Initialize project", "init+"),
        ("Select project", "@home"),
        ("Assignment brief", "brief+"),
        ("Parallel mode", "mode parallel+"),
        ("Relay mode", "mode relay+"),
        ("Initialize offline", "init --offline+"),
        ("Simulation", "simulate+"),
        ("Manager workspace", "workspace"),
    ],
    "Tasks & Planning": [
        ("Create plan", "plan+"),
        ("Task board", "status"),
        ("Start / resume", "start+"),
        ("Offer to worker", "assign+"),
        ("Dependencies", "status"),
        ("Approve decision", "approve+"),
        ("Set priority", "priority+"),
        ("Task history", "audit"),
        ("Review task", "review+"),
    ],
    "Live Hub": [
        ("Start console", "hub"),
        ("Active assignments", "status"),
        ("Messages", "inbox"),
        ("Approval requests", "inbox"),
        ("Holds & recovery", "status"),
        ("Refresh status", "context status"),
        ("Manager chat", "chat+"),
        ("Plan approvals", "approvals+"),
    ],
    "Dashboard": [
        ("Open Codex Live", "watch --codex"),
        ("Status dashboard", "watch --status-only"),
        ("Select workers", "watch --workers+"),
        ("Remote sharing", "remote share+"),
        ("Terminal mirror", "watch --terminal+"),
        ("Manage recordings", "recordings+"),
        ("Playback", "watch --status-only --playback+"),
        ("Private access", "@access"),
        ("Dashboard preferences", "@preferences"),
    ],
    "Workers & Accounts": [
        ("Accounts", "accounts"),
        ("Sign in", "account login"),
        ("Manage slots", "accounts+"),
        ("Worker models", "models+"),
        ("Team presets", "presets+"),
        ("Reserve access", "accounts activate+"),
        ("Worker permissions", "permission+"),
        ("Connectivity", "doctor"),
        ("Account limits", "usage+"),
    ],
    "Usage & Context": [
        ("Account readings", "accounts"),
        ("Request all", "usage --all"),
        ("Session status", "context status"),
        ("Set threshold", "context set+"),
        ("Refresh", "context refresh+"),
        ("Handoff history", "context history+"),
        ("Usage history", "inspect history"),
    ],
    "Git & Recovery": [
        ("Current changes", "inspect changes"),
        ("Checkpoints", "local history+"),
        ("Verify checkpoint", "checkpoint+"),
        ("Branches", "inspect branches"),
        ("Recovery state", "status"),
        ("Recover", "recover+"),
        ("Restore backup", "restore+"),
        ("Merge history", "audit"),
        ("Local restore", "local restore+"),
    ],
    "Operations": [
        ("Schedules", "schedule+"),
        ("Encrypted backups", "backup+"),
        ("Resource budgets", "budget+"),
        ("Notifications", "notify+"),
        ("Emergency stop", "stop+"),
        ("Reconcile stop", "clear-stop+"),
        ("Audit history", "audit"),
        ("Health report", "health"),
        ("Inbox", "inbox"),
    ],
    "Settings & Tools": [
        ("Theme", "theme+"),
        ("Display density", "@density"),
        ("Permissions", "permission+"),
        ("Local models", "local models"),
        ("Plugins", "plugin+"),
        ("Diagnostics", "doctor"),
        ("Updates / rollback", "update+"),
        ("Help", "--help"),
        ("Simulation", "demo"),
    ],
}


def workspace():
    import sqlite3
    from contextlib import closing
    from pathlib import Path

    from .store import Problem, config, connect, online

    if (home() / "state.sqlite3").is_file():
        try:
            with closing(connect()) as db:
                c = config(db)
                state = "ONLINE" if online(db) else "OFFLINE"
                if c["recovery"]:
                    state = "RECOVERY"
                if db.execute("SELECT 1 FROM stops").fetchone():
                    state = "STOP ACTIVE"
                return Path(c["repo"]).name + "  /  " + c["mode"].upper(), state
        except (Problem, sqlite3.Error, OSError):
            return "Unavailable", "CHECK HUB"
    return "Select or initialize a project", "SETUP"


def guided(width, height, index, section, items, project):
    title = section or "Workspace"
    rows = [("inverse", bar(" ORVYN   /   " + title, " " + project[1] + " ", width))]
    if height >= 17:
        rows.extend([("body", " " + project[0]), ("heading", "─" * width)])
    if height >= 16:
        for i, (name, cmd) in enumerate(items):
            label = (" › " if i == index else "   ") + str(i + 1) + "  " + name
            if width >= 54:
                hint = {
                    "@home": "Choose state directory",
                    "@density": "Toggle compact mode",
                    "@access": "SSH instructions",
                    "@preferences": "Browser options",
                }.get(cmd, cmd.rstrip("+") + (" …" if cmd.endswith("+") else ""))
                label = bar(label, hint + "  ", width)
            rows.append(("inverse" if i == index else "body", label))
    else:
        for start in range(0, len(items), 3):
            rows.append(
                (
                    "body",
                    "".join(
                        fit(
                            ("›" if index == i else "")
                            + str(i + 1)
                            + " "
                            + items[i][0],
                            width // 3,
                        )
                        for i in range(start, min(start + 3, len(items)))
                    ),
                )
            )
    if height >= 19:
        rows.append(("heading", "─" * width))
    rows.extend(
        [
            ("body", " ! Stop all   w Stop worker   !1–!4"),
            ("body", " ↑↓ Select   Enter Open   Esc Back"),
            ("body", " ? Search    q Quit"),
        ]
    )
    return render(rows, width)


def action(cmd):
    from pathlib import Path

    if cmd == "@home":
        value = input("Existing private state directory › ").strip()
        if value:
            folder = Path(value).expanduser().resolve()
            if (folder / "state.sqlite3").is_file():
                os.environ["ORVYN_HOME"] = str(folder)
            else:
                print("No hub at that location.")
    elif cmd == "@access":
        print(
            "On the client run ssh -N -L 8765:127.0.0.1:8765 user@host\nOpen the private link from watch. Keep sign-in screens separate."
        )
    elif cmd == "@preferences":
        print(
            "Open Preferences in the dashboard for display settings. Use Codex Live → Layout for named presets."
        )
    elif cmd == "@density":
        os.environ["ORVYN_COMPACT"] = "0" if os.getenv("ORVYN_COMPACT") == "1" else "1"
    else:
        return cmd
    return None
