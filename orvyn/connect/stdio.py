"""A pinned, single-file Python MCP server inside a disposable Linux namespace."""

import json
import os
import selectors
import subprocess
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path

from .. import devrunner
from ..develop import digest, encode
from ..store import Problem, require, unique_fields


def pin(source):
    require(
        isinstance(source, str)
        and 0 < len(source.encode()) <= 16384
        and "\x00" not in source,
        "Select one UTF-8 Python source file up to 16 KiB.",
    )
    return "stdio:" + digest(source.encode())


@contextmanager
def session(resource, source, check):
    from .adapters import enabled

    require(
        enabled("EXECUTABLES") and os.getenv("ORVYN_CONNECT_STDIO") == "1",
        "Enable the isolated stdio runner explicitly.",
    )
    require(
        resource == pin(source) and devrunner.capabilities()["run"],
        "Source changed or Linux isolation unavailable.",
    )
    with tempfile.TemporaryDirectory() as tmp:
        script = Path(tmp) / "plugin.py"
        script.write_bytes(source.encode())
        command = devrunner.ROOT + [
            "--disable-userns",
            "--new-session",
            "--chdir",
            "/tmp",
            "--ro-bind",
            str(script),
            "/plugin.py",
            "--ro-bind",
            str(Path(__file__).resolve().parents[1] / "sandbox.py"),
            "/isolate.py",
            "--remount-ro",
            "/",
            "/usr/bin/prlimit",
            "--as=268435456",
            "--cpu=4",
            "--nproc=1",
            "--nofile=32",
            "--fsize=1048576",
            "--core=0",
            "--",
            "/usr/bin/python3",
            "-I",
            "-S",
            "/isolate.py",
            "/usr/bin/python3",
            "-I",
            "-S",
            "-u",
            "/plugin.py",
        ]
        proc = subprocess.Popen(
            command,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            cwd=tmp,
            env={},
            bufsize=0,
        )
        deadline = time.monotonic() + 8
        total = 0
        try:
            with selectors.DefaultSelector() as poll:
                os.set_blocking(proc.stdin.fileno(), False)
                os.set_blocking(proc.stdout.fileno(), False)

                def ready(stream, mode):
                    poll.register(stream, mode)
                    try:
                        while time.monotonic() < deadline:
                            if check:
                                check()
                            if poll.select(0.1):
                                return
                        raise Problem("Local tool timed out.")
                    finally:
                        poll.unregister(stream)

                def exchange(body):
                    nonlocal total
                    pending = (encode(body) + "\n").encode()
                    while pending:
                        ready(proc.stdin, selectors.EVENT_WRITE)
                        pending = pending[os.write(proc.stdin.fileno(), pending) :]
                    if "id" not in body:
                        return None
                    data = bytearray()
                    while b"\n" not in data:
                        ready(proc.stdout, selectors.EVENT_READ)
                        chunk = os.read(proc.stdout.fileno(), 8192)
                        total += len(chunk)
                        require(
                            chunk and total <= 524288,
                            "Tool exited or exceeded output limit.",
                        )
                        data.extend(chunk)
                    line, _, tail = data.partition(b"\n")
                    require(not tail, "Unexpected extra response.")
                    return json.loads(line, object_pairs_hook=unique_fields)

                yield exchange
        finally:
            proc.kill()
            proc.wait(timeout=3)
            proc.stdin.close()
            proc.stdout.close()
