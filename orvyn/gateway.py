"""Restricted OpenSSH forced command. No remote shell or owner CLI dispatch."""

import json
import os
import sqlite3
import subprocess
import sys
from contextlib import closing

from .context import maybe_advance
from .relay import dispatch
from .store import Problem, connect, unique_fields

MAX_MESSAGE = 512 * 1024


def main():
    os.umask(0o077)
    from .reporting import take_credentials

    take_credentials()
    mobile = len(sys.argv) == 4 and sys.argv[3] == "control"
    if (not mobile and len(sys.argv) != 3) or os.environ.get(
        "SSH_ORIGINAL_COMMAND"
    ) != ("orvyn-control" if mobile else "orvyn-relay"):
        return 1
    os.environ["ORVYN_HOME"] = sys.argv[1]
    with closing(connect()) as db:
        from . import policy

        if policy.isolated:
            return 1
        while True:
            line = sys.stdin.buffer.readline(MAX_MESSAGE + 1)
            if not line or len(line) > MAX_MESSAGE or not line.endswith(b"\n"):
                return 0
            try:
                message = json.loads(line, object_pairs_hook=unique_fields)
                if (
                    not mobile
                    and isinstance(message, dict)
                    and message.get("action") == "share"
                ):
                    from .live import serve

                    serve(db, sys.argv[2], message)
                    return 0
                if mobile:
                    from .access import control

                    reply = {"ok": control(db, sys.argv[2], message)}
                else:
                    reply = {"ok": dispatch(db, sys.argv[2], message)}
                if message["action"] in ("pause", "result", "provider-update"):
                    maybe_advance(db)
            except Problem as exc:
                reply = {"error": str(exc)}
            except (
                ValueError,
                TypeError,
                RecursionError,
                sqlite3.Error,
                OSError,
                subprocess.SubprocessError,
            ):
                reply = {
                    "error": "Invalid request or unavailable hub. Inspect status before retrying."
                }
            print(json.dumps(reply), flush=True)


if __name__ == "__main__":
    raise SystemExit(main())
