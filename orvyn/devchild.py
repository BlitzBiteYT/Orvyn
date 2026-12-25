"""Inside the outer private mount and network namespace only. Python -I -S."""

import base64
import fcntl
import json
import os
import pty
import select
import shutil
import stat
import struct
import subprocess
import sys
import termios
from pathlib import Path


def emit(**fields):
    print(json.dumps(fields), flush=True)


def collect():
    # Inner PID namespace is already dead. Never follow links, even to /usr.
    files = {}
    size = 0

    def reject(exc):
        raise exc

    for directory, dirs, names, fd in os.fwalk("/work", onerror=reject):
        for name in dirs:
            if not stat.S_ISDIR(
                os.stat(name, dir_fd=fd, follow_symlinks=False).st_mode
            ):
                raise ValueError()
        for name in names:
            st = os.stat(name, dir_fd=fd, follow_symlinks=False)
            size += st.st_size
            if (
                not stat.S_ISREG(st.st_mode)
                or st.st_nlink != 1
                or size > 33554432
                or len(files) >= 10000
            ):
                raise ValueError()
            with os.fdopen(
                os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=fd),
                "rb",
            ) as f:
                data = f.read(st.st_size + 1)
            if len(data) != st.st_size:
                raise ValueError()
            files[os.path.relpath(os.path.join(directory, name), "/work")] = [
                "100755" if st.st_mode & 0o111 else "100644",
                base64.b64encode(data).decode(),
            ]
    emit(files=files)


def terminal(argv):
    master, slave = pty.openpty()

    def resize(w, h):
        fcntl.ioctl(master, termios.TIOCSWINSZ, struct.pack("HHHH", h, w, 0, 0))

    resize(80, 24)

    def own():
        os.setsid()
        fcntl.ioctl(0, termios.TIOCSCTTY, 0)

    proc = subprocess.Popen(
        argv,
        stdin=slave,
        stdout=slave,
        stderr=slave,
        preexec_fn=own,  # noqa: PLW1509 - single-threaded standalone PTY helper
    )
    os.close(slave)
    os.set_blocking(master, False)
    buf = b""
    while proc.poll() is None:
        ready = select.select([master, 0], [], [], 0.2)[0]
        if master in ready:
            try:
                emit(screen=base64.b64encode(os.read(master, 8192)).decode())
            except OSError:
                break
        if 0 in ready:
            chunk = os.read(0, 16384)
            if not chunk:
                return 1
            buf += chunk
            while b"\n" in buf:
                msg, buf = buf.split(b"\n", 1)
                item = json.loads(msg)
                if "resize" in item:
                    resize(*item["resize"])
                if "keys" in item:
                    try:
                        os.write(master, item["keys"].encode())
                    except BlockingIOError:
                        emit(error="Terminal input congested")
    proc.wait()
    try:
        collect()
    except (ValueError, OSError):
        emit(error="Unsafe or oversized terminal tree. Import refused.")
    return proc.returncode


if __name__ == "__main__":
    options = json.loads(Path("/options").read_text())
    shutil.copytree("/source", "/work", dirs_exist_ok=True)
    if options["kind"] == "preview":
        os.execv("/node", ["node", "/browser.js"])
    if options["kind"] == "terminal":
        sys.exit(terminal(options["argv"]))
    os.execv("/usr/bin/bwrap", options["argv"])
