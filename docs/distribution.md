# Distribution and maintenance

[Quick start](../README.md) · [Upgrade from older schemas](parallel.md#install-or-upgrade) · [Offline projects](extensions.md) · [Validation](validation.md)

This branch builds Orvyn 0.6.0.dev0. No package has been published by this work. Do not assume that the name on a package index identifies this project. Verify the source commit or artifact digest through an independent trusted channel. Keep the installer, tools directory, code and public key under owner control, outside worker checkouts.

## Dashboard review branch

See [installation, migration and rollback](dashboard.md) for schema 12. Encrypted playback and recording require the backup extra. All viewer assets ship in the package. The browser needs no build step.

## Choose an installation

Use Python 3.10+ with venv and pip, Git 2.38+ and a POSIX filesystem. The Python core has no required third-party packages. For a source build, provision setuptools 77.0.3+ and wheel in advance. Install cryptography 42+ for encrypted backups and update verification. Install zone data for schedules, tmux for mirroring, OpenSSH for paired devices and the relevant CLIs for optional integrations.

- **Python package** works from a reviewed checkout or verified wheel. In an activated virtual environment run `python -m pip install .` or `python -m pip install --no-index --no-deps "$WHEEL"`. For signed activation and rollback use the managed installer below.
- **Termux** should use private home storage. Start with `pkg install python python-pip git openssh tmux` and add `python-cryptography` for backups. Use a venv with `--system-site-packages` to see Termux packages. Connected operations need neither Ollama nor the offline filter. Check `orvyn doctor` before choosing an offline project. Native Android operation remains unverified.
- **Linux x86_64 executable** contains its own Python runtime, web assets and cryptography when built as below. Check `sha256sum -c SHA256SUMS` with all three build outputs present and compare against independently trusted digests. Run `chmod 700 orvyn-linux-x86_64` and `./orvyn-linux-x86_64 doctor`. Use an executable temporary filesystem. Git and optional tools remain external. The demo uses system python3 for the sample project. The glibc build is specific to the validated environment. No Android, ARM, Windows or macOS executable is supplied.
- **Offline mode and simulation** require Linux libseccomp and a kernel accepting the runner filter. Provision the required dependencies, wheels and local model before disconnection. Ollama is a separate, trusted same-host service. See the [offline instructions](extensions.md).

## Managed installer

Read the installer from the reviewed commit before running it. Set `COMMIT` to its exact 40-character lowercase Git ID. The script fetches the requested GitHub object, checks the returned ID and installs from a temporary checkout. Run without sudo. Ensure the selected base Python has pip, venv, setuptools, wheel and cryptography available. Set `PYTHON` to select its path.

```sh
export ORVYN_INSTALL="$HOME/.local/share/orvyn-tools"
sh install.sh --commit "$COMMIT"
export PATH="$ORVYN_INSTALL/bin:$PATH"
orvyn --version
orvyn doctor
```

For local installation without a fetch, substitute `sh install.sh --wheel "$WHEEL" --sha256 "$DIGEST"` using a reviewed wheel and its trusted lowercase SHA-256. The script uses pip without an index or dependency downloads. Each version has a separate venv inheriting trusted system packages. The launcher resolves the current version on each invocation. Retain old version directories. Use one managed prefix per project. Bootstrap refuses to replace an existing installation or launcher. The prefix, bin and versions directories must be owner-controlled directories without group or public write access. Use the standard `orvyn-VERSION-py3-none-any.whl` filename. The installer verifies that Orvyn resolves inside the new environment. Use a fresh prefix after a failed bootstrap.

Diagnostics report OS, machine, Python, SQLite, Git version, discovered executables, cryptography and a real network-filter probe. Discovery establishes tool presence only. It never signs in or queries provider usage. Use explicit provider or local inventory commands to check service availability.

## Signed updates

There is no official feed or bundled signing key. Use only an independently trusted publisher. Obtain its raw 32-byte Ed25519 **public** key separately, verify its fingerprint and keep it outside the project. The signing key never belongs on a hub. The publisher controls installed code and migrations.

For an initialized connected hub, set `SOURCE` to an absolute manifest path or a credential-free HTTPS URL on port 443. Use the managed launcher and the same state directory throughout. Offline projects reject update operations. Checks are explicit. No background updater runs.

```sh
orvyn update check "$SOURCE" --key "$PUBLIC_KEY"
```

Check the displayed project, source, release notes, version, Python minimum, schema transition, compatibility and approval hash. Stop here to decline. To proceed, drain work, reconcile recovery, stop the hub and all other writers, and keep a complete private copy of state and Git history. Upgrade paired clients and forced commands together. Follow [key setup](operations.md) to set `ORVYN_BACKUP_KEY` to the private recovery key file outside the project, state and backup destinations. Use `orvyn backup keygen` once if no key exists. Supply the exact approved manifest hash.

```sh
orvyn update apply "$SOURCE" --key "$PUBLIC_KEY" --approve "$APPROVAL"
orvyn doctor
orvyn status --json
```

Apply verifies the signature again, requires a newer compatible version, obtains the hub lease lock, creates and verifies an encrypted local snapshot under `$ORVYN_HOME/updates`, checks the wheel digest and stages the package separately. It checks the installed version, rehearses migration on a sanitized copy, checks integrity and foreign keys, records rollback information and atomically switches the launcher. The first database connection migrates real state. Check recovery and permissions before restarting. An unsuccessful rehearsal leaves the old version active. Staged files and backups can remain on disk.

### Publisher format

Duplicate JSON keys are rejected. The JSON envelope has exactly `signed` and `signature`. Sign the bytes produced by Python `json.dumps(signed, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()` using Ed25519. Encode the signature with standard Base64. The approval hash is SHA-256 of those same bytes. Example fields below are illustrative and do not identify a release.

```json
{
  "signed": {
    "project": "BlitzBiteYT/Orvyn",
    "version": "0.6.1",
    "python": "3.10",
    "from_schema": 7,
    "to_schema": 7,
    "notes": "Describe changes, risks and recovery.",
    "sha256": "<64 lowercase hexadecimal digits of the wheel digest>"
  },
  "signature": "<base64 Ed25519 signature>"
}
```

Place `orvyn-0.6.1-py3-none-any.whl` beside this example manifest. Use a three-part version with optional `.devN` suffix. Manifest and wheel limits are 64 KiB and 64 MiB. Remote redirects, URL credentials, queries and fragments are refused. The [integration test](../tests/test_distribution.py) creates a temporary signing key and sample packages.

### Roll back one activation

Stop writers, account for new decisions and external jobs, and back up current work. From the original project checkout, use the same managed installation, state path and recovery key.

```sh
orvyn update rollback --approve
```

The activation record lives in the staged version at `current/rollback.json`. Activation switches the record and executable together. Rollback checks the exact ciphertext digest, retained application files, Python executable and environment configuration before running the older verifier. Another authentic snapshot cannot substitute for the pre-update snapshot. The previous installation then verifies its version and authenticates the snapshot. Keep the entire tools directory and its system dependencies under trusted owner control. The record detects changes to retained files and does not protect against an attacker who controls the owner account. If an older development build created only the former unbound rollback record, use manual recovery. A matching schema retains current state. A different schema restores the snapshot into a new sibling directory and prints the new `ORVYN_HOME`. Set that path before starting the older client. The newer database remains untouched. Reconcile work and holds since the snapshot, re-pair devices and reapprove grants omitted from portable backups. Follow [recovery instructions](operations.md) before allowing dispatch. Rollback cannot undo external commits, consumed credentials or remote actions. If the launcher or migrated database cannot open, use the saved full copy with the previous installation as described in the [manual rollback procedure](parallel.md#install-or-upgrade).

## Build locally

From a clean reviewed source tree in a dedicated build environment on the target platform, run

```sh
python -m pip install 'setuptools>=77.0.3' wheel build pyinstaller cffi pycparser 'cryptography>=42'
python -m build --no-isolation
sh scripts/build-linux.sh
cd dist
sha256sum orvyn-linux-x86_64 *.whl *.tar.gz > SHA256SUMS
sha256sum -c SHA256SUMS
```

The build creates a source archive, Python wheel and one-file Linux executable. Local checksums detect changes after building. Authenticate any publicly distributed artifacts separately. Preserve the MIT license, bundled xterm.js notice and applicable third-party notices. No models are bundled. Recheck package-name ownership, dependency licenses, architecture, clean installs and platform tests before any publication.
