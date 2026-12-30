"""Owner-pinned signed manifests and side-by-side, reversible installations."""

import base64
import fcntl
import hashlib
import http.client
import json
import os
import re
import secrets
import subprocess
import sys
import tempfile
from pathlib import Path
from urllib.parse import urlsplit

from . import __version__, backup, policy
from .store import (
    Problem,
    config,
    event,
    home,
    lease_lock,
    require,
    unique_fields,
    write,
)


def read(source, limit):
    require(not policy.isolated, "Update checks disabled offline.")
    url = urlsplit(source)
    if url.scheme:
        require(
            url.scheme == "https"
            and url.hostname
            and url.username is None
            and url.password is None
            and url.path.startswith("/")
            and not url.path.startswith("//")
            and not url.query
            and not url.fragment
            and url.port in (None, 443),
            "Use credential-free HTTPS.",
        )
        conn = http.client.HTTPSConnection(url.hostname, timeout=30)
        try:
            conn.request("GET", url.path)
            response = conn.getresponse()
            require(response.status == 200, "Update download failed or redirected.")
            data = response.read(limit + 1)
        except http.client.HTTPException as exc:
            raise Problem("Invalid update response.") from exc
        finally:
            conn.close()
    else:
        path = Path(source)
        require(
            path.is_file() and path.stat().st_size <= limit,
            "Missing or oversized update file.",
        )
        with path.open("rb") as stream:
            data = stream.read(limit + 1)
    require(len(data) <= limit, "Update file too large.")
    return data


def version(value):
    require(
        isinstance(value, str)
        and re.fullmatch(
            r"[0-9]{1,5}\.[0-9]{1,5}\.[0-9]{1,5}(\.dev[0-9]{1,5})?", value
        ),
        "Invalid package version.",
    )
    base, _, dev = value.partition(".dev")
    return (*map(int, base.split(".")), int(dev) if dev else 100000)


def check(db, a):
    try:
        from cryptography.exceptions import InvalidSignature
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    except ImportError as exc:
        raise Problem("Install cryptography for update verification.") from exc
    document = json.loads(read(a.source, 65536), object_pairs_hook=unique_fields)
    require(
        isinstance(document, dict)
        and set(document) == {"signed", "signature"}
        and isinstance(document["signature"], str),
        "Invalid release envelope.",
    )
    manifest = document["signed"]
    raw = json.dumps(
        manifest, sort_keys=True, separators=(",", ":"), allow_nan=False
    ).encode()
    require(
        a.key.is_file() and a.key.stat().st_size == 32,
        "Supply the trusted 32-byte public key.",
    )
    key = Ed25519PublicKey.from_public_bytes(a.key.read_bytes())
    try:
        key.verify(base64.b64decode(document["signature"], validate=True), raw)
    except InvalidSignature as exc:
        raise Problem("Invalid update signature.") from exc
    require(
        isinstance(manifest, dict)
        and set(manifest)
        == {
            "project",
            "version",
            "python",
            "notes",
            "sha256",
            "from_schema",
            "to_schema",
        }
        and manifest["project"] == "BlitzBiteYT/Orvyn"
        and isinstance(manifest["notes"], str)
        and isinstance(manifest["sha256"], str)
        and re.fullmatch("[0-9a-f]{64}", manifest["sha256"])
        and isinstance(manifest["python"], str)
        and re.fullmatch(r"3\.[0-9]{1,2}", manifest["python"])
        and type(manifest["from_schema"]) == int
        and type(manifest["to_schema"]) == int,
        "Invalid signed release fields.",
    )
    schema = db.execute("PRAGMA user_version").fetchone()[0]
    compatible = (
        tuple(sys.version_info[:2]) >= tuple(map(int, manifest["python"].split(".")))
        and schema == manifest["from_schema"] <= manifest["to_schema"]
    )
    return dict(
        manifest,
        source=a.source,
        installed=__version__,
        compatible=compatible,
        newer=version(manifest["version"]) > version(__version__),
        approval=hashlib.sha256(raw).hexdigest(),
    )


def managed():
    require(
        os.environ.get("ORVYN_INSTALL") and not getattr(sys, "frozen", False),
        "Use the managed installation for activation.",
    )
    root = Path(os.environ["ORVYN_INSTALL"]).resolve()
    require(
        root.stat().st_uid == os.getuid() and not root.stat().st_mode & 0o022,
        "Use an owner-controlled installation directory.",
    )
    active = (root / "current").resolve(strict=True)
    require(
        active.parent == root / "versions" and Path(sys.prefix).resolve() == active,
        "Run the current managed launcher.",
    )
    return root, active


def run(python, args, **env):
    result = subprocess.run(
        [str(python), "-I", *args],
        env=dict(os.environ, **env),
        check=False,
        capture_output=True,
        text=True,
        timeout=180,
    )
    require(
        not result.returncode,
        "Version staging or migration validation failed. Current version retained.",
    )
    return result.stdout.strip()


def stage(db, a, release, root):
    target = release["version"]
    filename = f"orvyn-{target}-py3-none-any.whl"
    source = (
        a.source.rsplit("/", 1)[0] + "/" + filename
        if urlsplit(a.source).scheme
        else str(Path(a.source).with_name(filename))
    )
    data = read(source, 64 * 1024 * 1024)
    require(
        hashlib.sha256(data).hexdigest() == release["sha256"],
        "Update wheel digest mismatch.",
    )
    directory = root / "versions" / (target + "-" + secrets.token_hex(6))
    with tempfile.TemporaryDirectory(dir=home()) as tmp:
        package = Path(tmp) / filename
        package.write_bytes(data)
        run(
            Path(sys.executable).resolve(),
            ["-m", "venv", "--system-site-packages", str(directory)],
        )
        python = directory / "bin/python"
        run(
            python,
            [
                "-m",
                "pip",
                "--isolated",
                "install",
                "--no-index",
                "--no-deps",
                "--ignore-installed",
                str(package),
            ],
        )
        run(
            sys.executable,
            [str(Path(__file__).with_name("managed_deps.py")), str(directory)],
        )
        package_digest(directory)
        require(
            run(python, ["-m", "orvyn", "--version"], ORVYN_HOME=tmp) == target,
            "Package version mismatch.",
        )
        # Migration rehearsal uses a disposable, credential-free copy.
        backup.export(db, Path(tmp) / "state.sqlite3")
        script = """from orvyn.store import connect
import cryptography
db=connect()
if db.execute("PRAGMA integrity_check").fetchone()[0] != "ok" or db.execute("PRAGMA foreign_key_check").fetchone():
    raise SystemExit(1)
print(db.execute("PRAGMA user_version").fetchone()[0])
"""
        require(
            run(python, ["-c", script], ORVYN_HOME=tmp) == str(release["to_schema"]),
            "Migration schema mismatch.",
        )
    return directory


def file_digest(path):
    require(
        path.is_file() and not path.is_symlink(), "Missing or linked rollback file."
    )
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def package_digest(directory):
    # Check the retained application before running its interpreter on rollback.
    packages = list(directory.glob("lib/python*/site-packages/orvyn"))
    require(
        len(packages) == 1 and not packages[0].is_symlink(), "Missing managed package."
    )
    require(
        (packages[0] / "__main__.py").is_file()
        and (packages[0] / "__init__.py").is_file(),
        "Incomplete managed application.",
    )
    files = [directory / "pyvenv.cfg"]
    site = packages[0].parent
    # Include vendored runtime dependencies in the rollback integrity check.
    for path in site.rglob("*"):
        top = path.relative_to(site).parts[0]
        if top != "orvyn" and not top.startswith(
            ("cryptography", "cffi", "_cffi_backend.", "typing_extensions", "pycparser")
        ):
            continue
        require(not path.is_symlink(), "Linked application files are unsupported.")
        if path.is_file() and "__pycache__" not in path.parts:
            files.append(path)
    inventory = [(str(p.relative_to(directory)), file_digest(p)) for p in sorted(files)]
    inventory.append(("bin/python", file_digest((directory / "bin/python").resolve())))
    return hashlib.sha256(json.dumps(inventory).encode()).hexdigest()


def activate(root, directory):
    link = root / (".next-" + secrets.token_hex(6))
    link.symlink_to(directory.relative_to(root))
    os.replace(link, root / "current")


def command(db, a):
    require(not policy.isolated, "Updates disabled offline.")
    if a.action != "rollback":
        release = check(db, a)
        if a.action == "check":
            return json.dumps(release, indent=2)
        require(
            release["compatible"]
            and release["newer"]
            and release["approval"] == a.approve,
            "Require a newer compatible release and exact approval digest.",
        )
    root, current = managed()
    lease = lease_lock()
    require(lease, "Stop the hub before updating.")
    with lease, (root / "update.lock").open("a+") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        require(
            (root / "current").resolve() == current
            and not config(db)["lease"]
            and not config(db)["recovery"]
            and not db.execute(
                "SELECT 1 FROM plans WHERE state IN ('running','offered','launching','reporting')"
            ).fetchone(),
            "Drain work, reconcile recovery and stop the current hub first.",
        )
        if a.action == "rollback":
            journal = current / "rollback.json"
            require(
                journal.is_file(),
                "No verified rollback record for this version. Use the manual recovery procedure.",
            )
            old = json.loads(journal.read_text(), object_pairs_hook=unique_fields)
            require(
                isinstance(old, dict)
                and all(
                    isinstance(old.get(k), str)
                    for k in (
                        "active",
                        "home",
                        "previous",
                        "version",
                        "snapshot",
                        "package_hash",
                        "snapshot_hash",
                    )
                )
                and type(old.get("schema")) == int
                and Path(old["snapshot"]).name == old["snapshot"]
                and Path(old["previous"]).name == old["previous"],
                "Invalid rollback record.",
            )
            require(
                old["active"] == current.name and old["home"] == str(home()),
                "Rollback belongs to a different version or hub.",
            )
            previous = (root / "versions" / old["previous"]).resolve()
            require(previous.parent == root / "versions", "Invalid rollback directory.")
            source = home() / "updates" / old["snapshot"]
            require(
                file_digest(source) == old["snapshot_hash"],
                "Pre-update snapshot changed.",
            )
            require(
                package_digest(previous) == old["package_hash"],
                "Previous package changed.",
            )
            python = previous / "bin/python"
            require(
                run(python, ["-m", "orvyn", "--version"]) == old["version"],
                "Previous installation changed.",
            )
            # Verification must never open the newer live database with old code.
            with tempfile.TemporaryDirectory(dir=home()) as tmp:
                run(
                    python,
                    ["-m", "orvyn", "verify-backup", str(source)],
                    ORVYN_HOME=tmp,
                )
            message = "Restored previous version. Current state retained."
            if db.execute("PRAGMA user_version").fetchone()[0] != old["schema"]:
                # Never replace a database containing post-upgrade work.
                restored = home().with_name(
                    home().name + "-rollback-" + secrets.token_hex(6)
                )
                run(
                    python,
                    ["-m", "orvyn", "restore", str(source), "--approve"],
                    ORVYN_HOME=str(restored),
                )
                message = f"Previous version restored. Set ORVYN_HOME to {restored} and reconcile before dispatch. Newer state preserved."
            with write(db, admin=True):
                event(db, "update.rollback", state=old["version"])
            activate(root, previous)
            return message
        snap = json.loads(backup.snapshot(db, reason="pre-update", private=True))
        source = home() / "updates" / snap["snapshot"]
        snapshot_hash = file_digest(source)
        package_hash = package_digest(current)
        run(sys.executable, ["-m", "orvyn", "verify-backup", str(source)])
        candidate = stage(db, a, release, root)
        require(
            file_digest(source) == snapshot_hash
            and package_digest(current) == package_hash,
            "Rollback material changed while staging.",
        )
        record = {
            "home": str(home()),
            "previous": current.name,
            "version": __version__,
            "schema": release["from_schema"],
            "active": candidate.name,
            "snapshot": snap["snapshot"],
            "snapshot_hash": snapshot_hash,
            "package_hash": package_hash,
        }
        # Switching current publishes the rollback record and its exact release
        # together. A failed activation cannot overwrite the active undo record.
        with (candidate / "rollback.json").open("x") as journal:
            json.dump(record, journal)
            journal.flush()
            os.fsync(journal.fileno())
        with write(db, admin=True):
            event(
                db, "update.approved", sha=release["approval"], state=release["version"]
            )
        activate(root, candidate)
        return f"Activated {release['version']}. Pre-update snapshot {record['snapshot']}. Run doctor before restarting."
