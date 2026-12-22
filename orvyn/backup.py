"""Portable authenticated SQLite snapshots. No key material lives in hub state."""

import fcntl
import json
import os
import re
import secrets
import sqlite3
import stat
import subprocess
import tempfile
import time
from contextlib import closing
from pathlib import Path

from . import git
from .operations import save
from .store import Problem, config, event, hold_recovery, home, require, write

HEADER = b"orvyn-snapshot-v5\0"
LIMIT = 128 * 1024 * 1024


def key_path():
    path = os.environ.get("ORVYN_BACKUP_KEY")
    require(
        path,
        "Set ORVYN_BACKUP_KEY to a private key file outside the state and backup directories.",
    )
    path = Path(path).expanduser().resolve()
    require(
        not path.is_relative_to(home()), "Keep recovery material outside ORVYN_HOME."
    )
    return path


def cipher():
    try:
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    except ImportError as exc:
        raise Problem(
            "Install the backup extra or Termux python-cryptography."
        ) from exc
    key = key_path()
    info = key.stat()
    require(
        stat.S_ISREG(info.st_mode)
        and info.st_size == 32
        and info.st_uid == os.getuid()
        and not info.st_mode & 0o077,
        "Expected a private 32-byte owner key.",
    )
    return AESGCM(key.read_bytes())


def verify(db):
    require(
        db.execute("PRAGMA user_version").fetchone()[0] == 5
        and db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        and not db.execute("PRAGMA foreign_key_check").fetchone(),
        "Invalid snapshot schema or integrity.",
    )
    config(db)


def export(db, path):
    with closing(sqlite3.connect(path)) as copy:
        db.backup(copy, pages=128)
        copy.execute("PRAGMA secure_delete=ON")
        # Keep seat and workflow history, revoke all logins and outstanding capabilities.
        copy.executescript("""
          UPDATE hub SET lease=NULL;
          DELETE FROM devices;
          DELETE FROM settings WHERE name='unlock' OR name LIKE 'file_%';
          UPDATE schedules SET enabled=0 WHERE via='ssh';
          UPDATE permissions SET task=NULL WHERE level!='development';
          DELETE FROM spending;
          DELETE FROM worker_evidence;
          DELETE FROM destinations;
          DELETE FROM triggers;
          UPDATE routes SET enabled=0 WHERE channel NOT IN ('terminal','dashboard');
          DELETE FROM notices WHERE channel NOT IN ('terminal','dashboard');
          UPDATE members SET binding=NULL,fingerprint=NULL,expires=NULL,joined=NULL,enabled=0,
            last_seen=NULL,request=NULL,deadline=NULL,reading=NULL,observed=NULL,error=NULL;
          UPDATE permissions SET level='read-only',priority=NULL,expires=NULL WHERE level='elevated';
          UPDATE plans SET state=(SELECT previous FROM offers WHERE plan=plans.id AND state='pending')
            WHERE state='offered';
          UPDATE offers SET binding=NULL,ticket=lower(hex(randomblob(16))),state=CASE WHEN state='pending' THEN 'cancelled' ELSE state END;
          UPDATE events SET details=json_remove(details,'$.ticket','$.fingerprint','$.cloud','$.command','$.output','$.evidence_text','$.report','$.summary','$.reason');
          UPDATE events SET details=json_remove(details,'$.evidence') WHERE action='worker.result';
          UPDATE checks SET command=NULL,output=NULL;
          UPDATE integrations SET evidence='{}' WHERE kind='build';
          UPDATE late_reports SET evidence=NULL;
          VACUUM;
        """)
        verify(copy)


def remote_path(value):
    require(
        re.fullmatch(r"[a-zA-Z0-9_][a-zA-Z0-9_.-]*:[a-zA-Z0-9_./ -]*", value)
        and ".." not in value.split("/"),
        "Use a preconfigured rclone remote:path.",
    )
    return value


def transfer(src, dst):
    subprocess.run(
        ["rclone", "copyto", "--retries", "1", "--", str(src), str(dst)],
        check=True,
        timeout=180,
        capture_output=True,
    )


def publish(dest, name, data, file):
    if dest["kind"] == "local":
        root = Path(dest["path"])
        require(not key_path().is_relative_to(root.resolve()), "Keep keys separate.")
        root.mkdir(mode=0o700, parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=root) as out:
            out.write(data)
            out.flush()
            os.fsync(out.fileno())
            os.link(out.name, root / name)
        require((root / name).read_bytes() == data, "Backup read-back failed.")
    else:
        remote = remote_path(dest["path"]).rstrip("/") + "/" + name
        transfer(file, remote)
        check = file.with_suffix("." + dest["name"] + ".check")
        transfer(remote, check)
        require(check.read_bytes() == data, "Backup read-back failed.")


def snapshot(db, automatic=False, reason="manual"):
    with (
        (home() / "backup.lock").open("a+") as lock,
        tempfile.TemporaryDirectory(dir=home()) as folder,
    ):
        fcntl.flock(lock, fcntl.LOCK_EX)
        with write(db, admin=True):
            pending = [
                r[0]
                for r in db.execute("SELECT reason FROM triggers WHERE kind='backup'")
            ]
            if automatic and not pending:
                return
            db.execute("DELETE FROM triggers WHERE kind='backup'")
            destinations = db.execute(
                "SELECT * FROM destinations ORDER BY name"
            ).fetchall()
            event(db, "backup.requested", state=reason)
        require(destinations, "Configure a backup destination.")
        aes = cipher()
        nonce = secrets.token_bytes(12)
        plain = Path(folder) / "snapshot"
        export(db, plain)
        require(
            plain.stat().st_size <= LIMIT, "Database exceeds portable backup limit."
        )
        data = HEADER + nonce + aes.encrypt(nonce, plain.read_bytes(), HEADER)
        name = f"orvyn-{int(time.time())}-{secrets.token_hex(6)}.ovb"
        file = Path(folder) / name
        file.write_bytes(data)
        results = {}
        for dest in destinations:
            try:
                publish(dest, name, data, file)
                state = "verified"
            except (Problem, OSError, subprocess.SubprocessError):
                state = "failed"
            results[dest["name"]] = state
            with write(db, admin=True):
                db.execute(
                    "INSERT INTO deliveries VALUES(?,?,?)", (name, dest["name"], state)
                )
                event(db, "backup." + state)
        result = json.dumps(
            {
                "snapshot": name,
                "delivery": results,
                "triggers": pending + ([] if automatic else [reason]),
            }
        )
        if "failed" in results.values() and not automatic:
            raise Problem(result)
        return result


def restore(a):
    aes = cipher()
    from cryptography.exceptions import InvalidTag

    directory = home()
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    require(
        directory.stat().st_uid == os.getuid() and not directory.stat().st_mode & 0o077,
        "Use a private directory.",
    )
    if a.command == "restore":
        require(
            not any(directory.iterdir()),
            "Restore only into an empty ORVYN_HOME. Retire the old writer first.",
        )
    with tempfile.TemporaryDirectory(dir=directory) as folder:
        path = Path(folder) / "snapshot"
        if a.source.startswith("rclone:"):
            src = Path(folder) / "encrypted"
            transfer(remote_path(a.source[7:]), src)
        else:
            src = Path(a.source)
        require(
            src.is_file() and src.stat().st_size <= LIMIT + 128, "Unsupported backup."
        )
        data = src.read_bytes()
        require(
            data.startswith(HEADER) and len(data) > len(HEADER) + 28,
            "Not an Orvyn v5 snapshot.",
        )
        n = len(HEADER)
        try:
            path.write_bytes(aes.decrypt(data[n : n + 12], data[n + 12 :], HEADER))
        except InvalidTag as exc:
            raise Problem("Snapshot authentication failed.") from exc
        with closing(sqlite3.connect(path, isolation_level=None)) as db:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA foreign_keys=ON")
            verify(db)
            if a.command == "verify-backup":
                return "Authenticated snapshot. SQLite integrity and foreign keys verified."
            repo = git.root()
            require(
                not directory.is_relative_to(repo)
                and git.remote_id(repo) == config(db)["remote"],
                "Use the original origin and a separate private state directory.",
            )
            with write(db, admin=True):
                db.execute("UPDATE hub SET repo=?,lease=NULL", (str(repo),))
                hold_recovery(db)
                event(db, "backup.restored")
            verify(db)
        os.link(path, directory / "state.sqlite3")
    return "Restored under recovery hold. Reconcile all providers and re-pair devices."


def command(db, a):
    if a.action == "run":
        return snapshot(db, reason=a.reason)
    if a.action == "list":
        return json.dumps(
            {
                "destinations": [
                    dict(r) for r in db.execute("SELECT * FROM destinations")
                ],
                "deliveries": [
                    dict(r)
                    for r in db.execute(
                        "SELECT * FROM deliveries ORDER BY rowid DESC LIMIT 100"
                    )
                ],
            },
            indent=2,
        )
    with write(db, admin=True):
        if a.action == "completion":
            save(db, "backup_completion", a.enable == "on")
        elif a.action == "remove":
            require(
                db.execute("DELETE FROM destinations WHERE name=?", (a.name,)).rowcount,
                "Unknown destination.",
            )
        else:
            require(
                re.fullmatch(r"[a-zA-Z0-9_-]{1,32}", a.name),
                "Use a short destination name.",
            )
            path = (
                str(Path(a.path).expanduser().resolve())
                if a.kind == "local"
                else remote_path(a.path)
            )
            if a.kind == "local":
                require(
                    not Path(path).is_relative_to(Path(config(db)["repo"])),
                    "Keep backups outside the checkout.",
                )
            db.execute("INSERT INTO destinations VALUES(?,?,?)", (a.name, a.kind, path))
        event(db, "backup.configured")
    return "Backup settings updated."
