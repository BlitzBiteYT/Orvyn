"""Small TTY selector with a plain line-mode fallback for limited terminals."""

import os
import select
import sys
import termios
import tty

from .store import home

TITLE = """
◈ ORVYN   /   Relay + Parallel
1 Status     2 Brief     3 Hub
4 Monitor    5 Demo      6 Accounts
7 Sign in    8 Usage     9 Doctor
S/! Stop all  W Stop worker (!1–!4)
↑↓ Select · Enter run · Esc back
? Help · ?word Search · Q Quit
Type a subcommand or select a number."""


def choice(shortcuts):
    print(TITLE)
    prompt = "orvyn › "
    if os.getenv("TERM") == "dumb" or not sys.stdout.isatty():
        return input(prompt).strip()
    fd = sys.stdin.fileno()
    saved = termios.tcgetattr(fd)
    import codecs
    import shutil

    decode = codecs.getincrementaldecoder("utf8")("replace")
    line = ""
    index = None
    print(prompt, end="", flush=True)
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
                    print(
                        "\r\033[K"
                        + prompt
                        + str(index + 1)
                        + " "
                        + shortcuts[str(index + 1)],
                        end="",
                        flush=True,
                    )
                continue
            if first in (b"\r", b"\n"):
                print()
                return line.strip() if index is None else str(index + 1)
            index = None
            if first in (b"\x7f", b"\x08"):
                line = line[:-1]
            elif first == b"\x15":
                line = ""
            else:
                char = decode.decode(first)
                if char.isprintable():
                    line += char
            width = max(8, shutil.get_terminal_size().columns - len(prompt) - 1)
            print("\r\033[K" + prompt + line[-width:], end="", flush=True)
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
