"""Keep optional verification dependencies when bootstrapping from a venv.

Run under the installing interpreter in isolated mode. A nested venv with
system-site-packages sees the base interpreter, not its parent's packages.
"""

import importlib.metadata
import importlib.util
import shutil
import subprocess
import sys
from pathlib import Path

PACKAGES = {
    "cryptography": ("cryptography", "cryptography.libs"),
    "cffi": ("cffi", "cffi.libs"),
    "pycparser": ("pycparser",),
    "typing_extensions": ("typing_extensions.py",),
}


def copy_distribution(dist, dest):
    name = dist.name.lower().replace("-", "_")
    roots = PACKAGES[name]
    for item in dist.files or ():
        path = Path(item)
        if path.is_absolute() or ".." in path.parts or "__pycache__" in path.parts:
            continue
        first = path.parts[0]
        if not (
            first in roots
            or (first.lower().startswith(name + "-") and first.endswith(".dist-info"))
            or (
                name == "cffi"
                and first.startswith("_cffi_backend.")
                and first.endswith(".so")
            )
        ):
            continue
        src = Path(dist.locate_file(item))
        if not src.is_file() or src.is_symlink():
            raise SystemExit("Invalid dependency file: " + str(path))
        target = dest / path
        target.parent.mkdir(parents=True, exist_ok=True)
        with src.open("rb") as reader, target.open("xb") as writer:
            shutil.copyfileobj(reader, writer)


def provision(directory):
    if importlib.util.find_spec("cryptography") is None:
        return  # Minimal installs remain supported.
    directory = Path(directory).resolve()
    python = directory / "bin/python"
    dest = Path(
        subprocess.check_output(
            [
                python,
                "-I",
                "-c",
                "import sysconfig; print(sysconfig.get_path('purelib'))",
            ],
            text=True,
            timeout=20,
        ).strip()
    ).resolve()
    if not dest.is_relative_to(directory):
        raise SystemExit("Invalid managed environment.")
    for name in PACKAGES:
        try:
            dist = importlib.metadata.distribution(name)
        except importlib.metadata.PackageNotFoundError:
            continue
        # System packages are already visible. Never link the parent site directory.
        if sys.prefix != sys.base_prefix and Path(
            dist.locate_file("")
        ).resolve().is_relative_to(Path(sys.prefix).resolve()):
            copy_distribution(dist, dest)
    subprocess.run(
        [
            python,
            "-I",
            "-c",
            (
                "from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey; "
                "from cryptography.hazmat.primitives.ciphers.aead import AESGCM; AESGCM(bytes(32))"
            ),
        ],
        check=True,
        timeout=30,
    )


if __name__ == "__main__":
    provision(sys.argv[1])
