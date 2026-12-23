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


def choice(shortcuts):
    size = shutil.get_terminal_size()
    width = max(1, min(76, size.columns - 1))
    prompt = "orvyn › "
    plain = os.getenv("TERM") == "dumb" or not sys.stdout.isatty()
    if plain:
        print(panel(width, size.lines))
        return input(prompt).strip()

    def draw(index, *, redraw=True):
        text = panel(width, size.lines, index)
        if redraw:
            print(f"\r\033[{len(text.splitlines())}A", end="")
        suffix = (
            "" if index is None else str(index + 1) + " " + shortcuts[str(index + 1)]
        )
        print(text + "\n\033[K" + prompt + suffix, end="", flush=True)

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
                        index = 0 if step == 1 else 8
                    else:
                        index = (index + step) % 9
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
