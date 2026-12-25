"""Build real wheels and exercise the installer with a temporary signing key."""

import base64
import hashlib
import importlib.util
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from orvyn import __version__
from orvyn.demo import Pilot

ROOT = Path(__file__).resolve().parents[1]


@unittest.skipUnless(
    importlib.util.find_spec("cryptography") and importlib.util.find_spec("setuptools"),
    "Install backup and packaging tools",
)
class Distribution(unittest.TestCase):
    def wheel(self, version, *, migrate=False):
        folder = self.p.root / version
        folder.mkdir()
        shutil.copytree(
            ROOT / "orvyn",
            folder / "orvyn",
            ignore=shutil.ignore_patterns("__pycache__"),
        )
        for name in ("LICENSE", "README.md", "pyproject.toml"):
            shutil.copy(ROOT / name, folder / name)
        for file in (folder / "pyproject.toml", folder / "orvyn/__init__.py"):
            file.write_text(file.read_text().replace(__version__, version))
        if migrate:
            # Forward-only fixture adds a marker table and advances the schema.
            store = folder / "orvyn/store.py"
            code = store.read_text().replace("version <= 11", "version <= 12")
            code = code.replace(
                "    if version < 11:",
                """    if version == 11:
        db.executescript("CREATE TABLE upgraded(marker TEXT); PRAGMA user_version=12;")
    if version < 11:""",
            )
            store.write_text(code)
        self.call(
            [
                sys.executable,
                "-I",
                "-m",
                "pip",
                "wheel",
                "--no-index",
                "--no-deps",
                "--no-build-isolation",
                "-w",
                self.p.root,
                folder,
            ]
        )
        return self.p.root / f"orvyn-{version}-py3-none-any.whl"

    def call(self, args, fail=False):
        proc = subprocess.run(
            args,
            env=self.p.env,
            cwd=self.p.repo,
            text=True,
            capture_output=True,
            timeout=180,
            check=False,
        )
        self.assertEqual(proc.returncode == 0, not fail, proc.stderr + proc.stdout)
        return proc.stdout.strip()

    def test_signed_updates_install_and_rollback(self):
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

        with tempfile.TemporaryDirectory() as folder:
            self.p = p = Pilot(folder)
            prefix = p.root / "tools"
            p.env.update(
                ORVYN_INSTALL=str(prefix),
                ORVYN_BACKUP_KEY=str(p.root / "key"),
                PYTHON=sys.executable,
            )
            app = prefix / "bin/orvyn"
            wheel = self.wheel(__version__)
            install = ["sh", ROOT / "install.sh", "--wheel", wheel, "--sha256"]
            self.call([*install, "0" * 64], fail=True)
            self.assertFalse(app.exists())
            digest = hashlib.sha256(wheel.read_bytes()).hexdigest()
            prefix.mkdir()
            (prefix / "bin").symlink_to(p.root)
            self.call([*install, digest], fail=True)
            (prefix / "bin").unlink()
            self.call([*install, digest])
            self.assertEqual(self.call([app, "--version"]), __version__)
            self.call([app, "backup", "keygen"])
            signing = Ed25519PrivateKey.generate()
            key = p.root / "pub"
            key.write_bytes(signing.public_key().public_bytes_raw())
            target = "0.6.1"
            update = self.wheel(target)
            manifest = p.root / "update.json"
            spec = {
                "project": "BlitzBiteYT/Orvyn",
                "version": target,
                "python": "3.10",
                "notes": "Local test fixture",
                "sha256": hashlib.sha256(update.read_bytes()).hexdigest(),
                "from_schema": 11,
                "to_schema": 11,
            }

            def sign():
                raw = json.dumps(spec, sort_keys=True, separators=(",", ":")).encode()
                sig = base64.b64encode(signing.sign(raw)).decode()
                manifest.write_text(json.dumps({"signed": spec, "signature": sig}))
                return hashlib.sha256(raw).hexdigest()

            digest = sign()
            check = [app, "update", "check", manifest, "--key", key]
            apply = [app, "update", "apply", manifest, "--key", key, "--approve"]
            original = (prefix / "current").resolve()
            self.assertEqual(json.loads(self.call(check))["approval"], digest)
            manifest.write_text('{"signature":"hidden",' + manifest.read_text()[1:])
            self.call(check, fail=True)
            sign()
            self.assertEqual((prefix / "current").resolve(), original)
            manifest.write_text(
                manifest.read_text().replace("Local test fixture", "tampered")
            )
            self.call(check, fail=True)
            sign()
            self.call([*apply, "wrong"], fail=True)
            data = update.read_bytes()
            update.write_bytes(data + b"tamper")
            self.call([*apply, digest], fail=True)
            self.assertEqual((prefix / "current").resolve(), original)
            update.write_bytes(data)
            spec["to_schema"] = 12
            self.call([*apply, sign()], fail=True)
            self.assertEqual((prefix / "current").resolve(), original)
            spec["to_schema"] = 11
            self.call([*apply, sign()])
            self.assertEqual(self.call([app, "--version"]), target)
            journal = json.loads((prefix / "current/rollback.json").read_text())
            self.call(
                [app, "verify-backup", p.root / "state/updates" / journal["snapshot"]]
            )
            # Another authentic backup under the same key is still the wrong snapshot.
            snapshot = p.root / "state/updates" / journal["snapshot"]
            backup = snapshot.read_bytes()
            alternate = next(
                path for path in snapshot.parent.glob("*.ovb") if path != snapshot
            )
            snapshot.write_bytes(alternate.read_bytes())
            self.call([app, "update", "rollback", "--approve"], fail=True)
            snapshot.write_bytes(backup)
            (old_code,) = original.glob("lib/python*/site-packages/orvyn/cli.py")
            source = old_code.read_bytes()
            old_code.write_bytes(source + b"# changed")
            self.call([app, "update", "rollback", "--approve"], fail=True)
            self.assertEqual(self.call([app, "--version"]), target)
            old_code.write_bytes(source)
            self.call([app, "update", "rollback", "--approve"])
            self.assertEqual(self.call([app, "--version"]), __version__)
            self.assertEqual((prefix / "current").resolve(), original)
            self.assertEqual(
                json.loads(self.call([app, "status", "--json"]))["repo"], str(p.repo)
            )
            # A schema-changing release must recover to a fresh home.
            spec.update(version="0.6.2", to_schema=12)
            update = self.wheel(spec["version"], migrate=True)
            spec["sha256"] = hashlib.sha256(update.read_bytes()).hexdigest()
            self.call([*apply, sign()])
            self.call([app, "status", "--json"])
            self.call([app, "update", "rollback", "--approve"])
            self.assertEqual(self.call([app, "--version"]), __version__)
            self.call([app, "status", "--json"], fail=True)
            (restored,) = p.root.glob("state-rollback-*")
            p.env["ORVYN_HOME"] = str(restored)
            self.assertTrue(
                json.loads(self.call([app, "status", "--json"]))["recovery"]
            )
