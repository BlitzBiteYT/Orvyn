"""Consent-scoped capture. Each recording is independent of hub backups."""

import json
import re
import secrets
import shutil
import time

from .backup import cipher
from .store import event, home, require, write


def folder(rid):
    require(re.fullmatch("[0-9a-f]{32}", rid), "Invalid recording ID")
    root = home() / "recordings"
    path = root / rid
    require(not root.is_symlink() and not path.is_symlink(), "Unsafe recording path")
    return path


def listing(db):
    return [
        dict(r, frames=sum(1 for _ in folder(r["id"]).glob("*.frame")))
        for r in db.execute("SELECT * FROM recordings ORDER BY started DESC")
    ]


def delete(db, rid):
    with write(db, admin=True):
        require(
            db.execute("DELETE FROM recordings WHERE id=?", (rid,)).rowcount,
            "Unknown recording",
        )
        path = folder(rid)
        if path.exists():
            shutil.rmtree(path)
        event(db, "recording.deleted")
    return "Recording removed. Orvyn snapshots exclude recordings."


def aad(rid, n):
    return f"orvyn-recording-v1/{rid}/{n}".encode()


def read(db, rid, n):
    require(
        0 <= n < 1000000
        and db.execute("SELECT 1 FROM recordings WHERE id=?", (rid,)).fetchone(),
        "Unknown frame",
    )
    path = folder(rid) / f"{n}.frame"
    require(not path.is_symlink() and path.stat().st_size < 4000000, "Invalid frame")
    data = path.read_bytes()
    from cryptography.exceptions import InvalidTag

    try:
        return json.loads(cipher().decrypt(data[:12], data[12:], aad(rid, n)))
    except InvalidTag as exc:
        raise ValueError("Invalid frame") from exc


class Capture:
    def __init__(self, db, slot):
        self.aes = cipher()
        self.rid = secrets.token_hex(16)
        self.count = 0
        self.last = None
        self.path = folder(self.rid)
        self.path.mkdir(mode=0o700, parents=True)
        with write(db, admin=True):
            db.execute(
                "INSERT INTO recordings VALUES(?,?,?)",
                (self.rid, slot, int(time.time())),
            )
            event(db, "recording.started", worker=slot)

    def append(self, frame):
        from .dashboard import sensitive

        require(not sensitive(frame["screen"]), "Sensitive screen")
        if frame == self.last:
            return
        require(
            self.count < 1000000
            and shutil.disk_usage(self.path).free > 32 * 1024 * 1024,
            "Recording limit",
        )
        raw = json.dumps(dict(frame, stamp=time.time()), ensure_ascii=False).encode()
        nonce = secrets.token_bytes(12)
        pending = self.path / "pending"
        with pending.open("xb") as f:
            f.write(nonce + self.aes.encrypt(nonce, raw, aad(self.rid, self.count)))
        pending.rename(self.path / f"{self.count}.frame")
        self.count += 1
        self.last = frame
