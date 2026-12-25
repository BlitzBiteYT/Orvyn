"""Worker client. Only the SSH host alias and a fixed endpoint enter ssh argv."""

import json
import re
import select
import subprocess
import time
from contextlib import contextmanager

from . import accounts
from .store import Problem, require
from .workflow import text_file


@contextmanager
def connection(host, mobile=False):
    require(
        re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.@-]*", host),
        "Use a trusted SSH host alias.",
    )
    with subprocess.Popen(
        [
            "ssh",
            "-T",
            "-oBatchMode=yes",
            "-oStrictHostKeyChecking=yes",
            "-oConnectTimeout=10",
            "-oClearAllForwardings=yes",
            "-oForwardAgent=no",
            "-oControlPath=none",
            host,
            "orvyn-control" if mobile else "orvyn-relay",
        ],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
    ) as proc:

        def send(action, **params):
            line = json.dumps({"action": action, **params}).encode() + b"\n"
            require(len(line) <= 524288, "Request too large.")
            proc.stdin.write(line)
            proc.stdin.flush()
            require(
                select.select(
                    [proc.stdout], [], [], 10 if action in ("screen", "share") else 210
                )[0],
                "No reply. Check inbox before retrying.",
            )
            try:
                reply = json.loads(proc.stdout.readline(4 * 1024 * 1024))
            except ValueError:
                raise Problem(
                    "Invalid SSH reply. Verify pairing, key restrictions and hub status."
                ) from None
            require(
                isinstance(reply, dict) and "ok" in reply,
                reply.get("error", "Request failed.")
                if isinstance(reply, dict)
                else "Invalid reply.",
            )
            return reply["ok"]

        try:
            yield send
        finally:
            proc.stdin.close()
            try:
                proc.wait(timeout=2)
            except subprocess.TimeoutExpired:
                proc.kill()


def work(args):
    params = vars(args).copy()
    action = params.pop("action")
    host = params.pop("host")
    params.pop("command")
    if action == "collaborate":
        import sys

        params["data"] = json.load(sys.stdin)
    if action == "share":
        from .live import share

        return share(args)
    if action in ("cloud", "bind", "sync"):
        from . import automation, git

        with connection(host) as send:
            return automation.connector(args, send, git.root())
    if action in ("pair", "claim", "listen"):
        accounts.inspect(args.workspace)
    if action == "result":
        params["evidence"] = text_file(args.evidence)
    with connection(host) as send:
        if action != "listen":
            return json.dumps(send(action, **params), indent=2, ensure_ascii=False)
        print(
            "Connected for owner-requested usage only. Ctrl+C to disconnect.",
            flush=True,
        )
        while True:
            info = send("poll", workspace=args.workspace)
            if info["request"]:
                try:
                    rows = accounts.inspect(args.workspace, usage=True)["windows"]
                except (Problem, OSError):
                    rows = None
                send(
                    "reading",
                    workspace=args.workspace,
                    request=info["request"],
                    windows=rows,
                )
            time.sleep(1)
