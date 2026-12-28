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

from . import git, policy
from .operations import save
from .store import Problem, config, event, hold_recovery, home, require, write

LEGACY = b"orvyn-snapshot-v5\0"
HEADER = b"orvyn-snapshot-v6\0"
LIMIT = 128 * 1024 * 1024


def key_path():
    path = os.environ.get("ORVYN_BACKUP_KEY")
    require(
        path,
        "Set ORVYN_BACKUP_KEY to a private key file outside the state and backup directories.",
    )
    path = Path(path).expanduser()
    require(not path.is_symlink(), "Use a regular recovery key file.")
    path = path.resolve()
    require(
        not path.is_relative_to(home())
        and not any(
            (parent / ".git" / "HEAD").is_file() or (parent / ".git").is_file()
            for parent in path.parents
        ),
        "Keep recovery material outside ORVYN_HOME and Git checkouts.",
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
    with os.fdopen(
        os.open(key, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb"
    ) as stream:
        info = os.fstat(stream.fileno())
        require(
            stat.S_ISREG(info.st_mode)
            and info.st_nlink == 1
            and info.st_size == 32
            and info.st_uid == os.getuid()
            and not info.st_mode & 0o077,
            "Expected a private 32-byte owner key.",
        )
        return AESGCM(stream.read(32))


def verify(db):
    from .migrations import migrate
    from .store import SCHEMA, SHARED_SCHEMA

    db.execute("PRAGMA trusted_schema=OFF")
    require(
        db.execute("PRAGMA user_version").fetchone()[0] == 14
        and db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        and not db.execute("PRAGMA foreign_key_check").fetchone(),
        "Invalid snapshot schema or integrity.",
    )
    # A valid SQLite file with the right user_version can still lack safety tables.
    with closing(sqlite3.connect(":memory:")) as template:
        template.executescript(SCHEMA)
        migrate(template, SHARED_SCHEMA)
        for (table,) in template.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        ):
            required = {r[1] for r in template.execute(f"PRAGMA table_info({table})")}
            present = {r[1] for r in db.execute(f"PRAGMA table_info({table})")}
            require(required <= present, "Incomplete snapshot schema.")
        for name, sql in template.execute(
            "SELECT name,sql FROM sqlite_master WHERE type='index' AND sql IS NOT NULL"
        ):
            actual = db.execute(
                "SELECT sql FROM sqlite_master WHERE type='index' AND name=?", (name,)
            ).fetchone()
            require(
                actual and actual[0].split() == sql.split(),
                "Missing or altered snapshot index.",
            )
    require(
        not db.execute("SELECT 1 FROM sqlite_master WHERE type='trigger'").fetchone(),
        "Unexpected database trigger.",
    )
    config(db)
    from . import develop
    from .connect import library

    require(
        db.execute(
            "SELECT 1 FROM cx_team WHERE id=1 AND length(identity)=32 AND generation>0 AND revision>=0"
        ).fetchone(),
        "Invalid team identity.",
    )
    for pin, body in db.execute("SELECT digest,body FROM cx_packages"):
        require(library.key(json.loads(body)) == pin, "Damaged Connect package.")
    for key, body in db.execute("SELECT hash,body FROM dev_blobs"):
        require(develop.digest(body) == key, "Damaged owner content.")
    for text, key in db.execute("SELECT tree,digest FROM dev_revisions"):
        require(develop.digest(text.encode()) == key, "Damaged owner revision.")
        tree = json.loads(text)
        develop.validate(tree)
        for mode, oid in tree.values():
            require(
                mode in ("100644", "100755")
                and db.execute(
                    "SELECT 1 FROM dev_blobs WHERE hash=?", (oid,)
                ).fetchone(),
                "Incomplete owner content.",
            )
    require(
        db.execute("SELECT 1 FROM timeline_meta WHERE id=1 AND bytes=0").fetchone()
        and not db.execute("SELECT 1 FROM timeline").fetchone(),
        "Invalid timeline in snapshot.",
    )
    require(
        not db.execute("""SELECT 1 FROM devices
        UNION ALL SELECT 1 FROM inbox_keys
        UNION ALL SELECT 1 FROM cx_ops WHERE state IN ('queued','sending')
        UNION ALL SELECT 1 FROM settings WHERE name='cx_transfer' OR name GLOB 'cx_inventory_*' OR name GLOB 'cx_share_*' OR name GLOB 'cx_compare_*'
        UNION ALL SELECT 1 FROM cx_accounts
        UNION ALL SELECT 1 FROM cx_grants
        UNION ALL SELECT 1 FROM cx_assign
        UNION ALL SELECT 1 FROM cx_rules WHERE enabled
        UNION ALL SELECT 1 FROM cx_drafts
        UNION ALL SELECT 1 FROM plugins
        UNION ALL SELECT 1 FROM members WHERE binding IS NOT NULL OR fingerprint IS NOT NULL OR joined IS NOT NULL
        UNION ALL SELECT 1 FROM offers WHERE binding IS NOT NULL OR state='pending'
        UNION ALL SELECT 1 FROM permissions WHERE level='elevated'
        UNION ALL SELECT 1 FROM settings WHERE name='unlock' OR name LIKE 'file_%' OR name LIKE 'scope_%'
        UNION ALL SELECT 1 FROM schedules WHERE enabled AND via='ssh'
        UNION ALL SELECT 1 FROM members WHERE enabled OR request IS NOT NULL
        UNION ALL SELECT 1 FROM deliveries WHERE state='pending'
        UNION ALL SELECT 1 FROM spending
        UNION ALL SELECT 1 FROM destinations
        UNION ALL SELECT 1 FROM routes WHERE enabled AND channel NOT IN ('terminal','dashboard')
        UNION ALL SELECT 1 FROM plans p LEFT JOIN controls c USING(run) WHERE p.run IS NOT NULL AND c.run IS NULL""").fetchone(),
        "Snapshot retains capabilities or lacks run controls.",
    )


def export(db, path, *, private=False):
    with closing(sqlite3.connect(path)) as copy:
        db.backup(copy, pages=128)
        from .knowledge import reconcile

        reconcile(copy)
        copy.commit()
        copy.execute("PRAGMA secure_delete=ON")
        # Restoring a snapshot never grants command execution.
        copy.execute(
            "UPDATE goals SET state='disarmed', lease=NULL, reason='Restored copy requires fresh approval', generation=generation+1"
        )
        copy.execute("DELETE FROM dev_profiles")
        copy.execute("UPDATE dev_runs SET profile=NULL")
        if not private:
            for table in (
                "dev_blobs",
                "dev_revisions",
                "dev_runs",
                "dev_publications",
            ):
                copy.execute(f"DELETE FROM {table}")
        copy.execute(
            "UPDATE dev_runs SET state='interrupted' WHERE state IN ('running','revoked')"
        )
        # Keep seat and workflow history, revoke all logins and outstanding capabilities.
        copy.executescript("""
          UPDATE hub SET lease=NULL;
          DELETE FROM timeline;
          DELETE FROM settings WHERE name='timeline_success';
          UPDATE timeline_meta SET bytes=0,project=lower(hex(randomblob(16)));
          DELETE FROM recordings;
          DELETE FROM samples;
          DELETE FROM devices;
          DELETE FROM inbox_keys;
          DELETE FROM settings WHERE name='cx_transfer' OR name GLOB 'cx_inventory_*' OR name GLOB 'cx_share_*' OR name GLOB 'cx_compare_*';
          DELETE FROM cx_grants;
          DELETE FROM cx_accounts;
          DELETE FROM cx_assign;
          DELETE FROM cx_drafts;
          UPDATE cx_rules SET enabled=0;
          UPDATE cx_team SET generation=generation+1,revision=revision+1;
          UPDATE cx_ops SET state='cancelled',reference=NULL WHERE state='queued';
          UPDATE cx_ops SET state='unknown' WHERE state='sending';
          DELETE FROM plugins;
          DELETE FROM settings WHERE name='unlock' OR name LIKE 'file_%' OR name LIKE 'scope_%';
          UPDATE schedules SET enabled=0 WHERE via='ssh';
          UPDATE permissions SET task=NULL WHERE level!='development';
          DELETE FROM spending;
          DELETE FROM meter_reviews WHERE approved IS NULL;
          DELETE FROM worker_evidence;
          DELETE FROM destinations;
          DELETE FROM deliveries WHERE state='pending';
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
        and ".." not in value.partition(":")[2].split("/"),
        "Use a preconfigured rclone remote:path.",
    )
    return value


def transfer(src, dst):
    require(not policy.isolated, "No remote transfers offline.")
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
        root = remote_path(dest["path"])
        remote = root + ("" if root.endswith((":", "/")) else "/") + name
        transfer(file, remote)
        check = file.with_suffix("." + dest["name"] + ".check")
        transfer(remote, check)
        require(check.read_bytes() == data, "Backup read-back failed.")


def snapshot(db, automatic=False, reason="manual", *, private=False):
    with (
        (home() / "backup.lock").open("a+") as lock,
        tempfile.TemporaryDirectory(dir=home()) as folder,
    ):
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | (fcntl.LOCK_NB if automatic else 0))
        except BlockingIOError:
            return None  # a concurrent snapshot owns its pending deliveries
        name = f"orvyn-{int(time.time())}-{secrets.token_hex(6)}.ovb"
        with write(db, admin=True):
            # Only the holder of backup.lock can declare an interrupted snapshot.
            if db.execute(
                "UPDATE deliveries SET state='interrupted' WHERE state='pending'"
            ).rowcount:
                db.execute(
                    "INSERT OR IGNORE INTO triggers VALUES('backup','interrupted')"
                )
                event(db, "backup.failed", state="interrupted")
            pending = [
                r[0]
                for r in db.execute("SELECT reason FROM triggers WHERE kind='backup'")
            ]
            if automatic and not pending:
                return
            if private:
                pending = []
                destinations = [
                    {
                        "kind": "local",
                        "name": "pre-update",
                        "path": str(home() / "updates"),
                    }
                ]
            else:
                db.execute("DELETE FROM triggers WHERE kind='backup'")
                destinations = db.execute(
                    "SELECT * FROM destinations ORDER BY name"
                ).fetchall()
            db.executemany(
                "INSERT INTO deliveries VALUES(?,?,'pending')",
                [(name, d["name"]) for d in destinations],
            )
            event(db, "backup.requested", state=reason)
        try:
            require(destinations, "Configure a backup destination.")
            key = key_path()
            require(
                not key.is_relative_to(Path(config(db)["repo"]))
                and not any(
                    d["kind"] == "local"
                    and key.is_relative_to(Path(d["path"]).resolve())
                    for d in destinations
                ),
                "Keep recovery material outside the project and backup destinations.",
            )
            aes = cipher()
            nonce = secrets.token_bytes(12)
            plain = Path(folder) / "snapshot"
            export(db, plain, private=private)
            require(
                plain.stat().st_size <= LIMIT, "Database exceeds portable backup limit."
            )
            data = HEADER + nonce + aes.encrypt(nonce, plain.read_bytes(), HEADER)
            file = Path(folder) / name
            file.write_bytes(data)
        except (Problem, OSError, ValueError, sqlite3.Error):
            with write(db, admin=True):
                db.execute(
                    "UPDATE deliveries SET state='failed' WHERE snapshot=?", (name,)
                )
                event(db, "backup.failed", state="preparation")
            raise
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
                    "UPDATE deliveries SET state=? WHERE snapshot=? AND destination=?",
                    (state, name, dest["name"]),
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
        header = LEGACY if data.startswith(LEGACY) else HEADER
        require(
            data.startswith(header) and len(data) > len(header) + 28,
            "Unsupported snapshot.",
        )
        n = len(header)
        try:
            path.write_bytes(aes.decrypt(data[n : n + 12], data[n + 12 :], header))
        except InvalidTag as exc:
            raise Problem("Snapshot authentication failed.") from exc
        with closing(sqlite3.connect(path, isolation_level=None)) as db:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA foreign_keys=ON")
            if header == LEGACY or db.execute("PRAGMA user_version").fetchone()[0] in (
                6,
                7,
                8,
                9,
                10,
                11,
                12,
            ):
                from .migrations import migrate
                from .store import SHARED_SCHEMA

                require(
                    db.execute("PRAGMA user_version").fetchone()[0]
                    in ((5,) if header == LEGACY else (6, 7, 8, 9, 10, 11, 12)),
                    "Invalid legacy snapshot.",
                )
                migrate(db, SHARED_SCHEMA)
            verify(db)
            if a.command == "verify-backup":
                return "Authenticated snapshot. SQLite integrity and foreign keys verified."
            if policy.local(config(db)):
                policy.activate()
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
        return snapshot(db, reason=a.reason, private=getattr(a, "private", False))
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
