#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
[ "$(uname -sm)" = "Linux x86_64" ] || { echo "Only tested on Linux x86_64" >&2; exit 1; }
mkdir -p build
# Include runtime notices alongside the application and web licenses.
python - <<'PY'
from importlib.metadata import distribution
from pathlib import Path
import shutil
import sysconfig

notices = Path("build/notices")
notices.mkdir(exist_ok=True)
shutil.copy(Path(sysconfig.get_path("stdlib")) / "LICENSE.txt", notices / "Python.txt")
for project in ("pyinstaller", "cryptography", "cffi", "pycparser"):
    package = distribution(project)
    for path in package.files or ():
        if path.name.startswith(("LICENSE", "COPYING")):
            shutil.copy(package.locate_file(path), notices / (project + "-" + path.name))
for package in ("libseccomp2", "libgcc-s1"):
    path = Path("/usr/share/doc") / package / "copyright"
    if path.is_file():
        shutil.copy(path, notices / (package + ".txt"))
for name in ("LGPL-2.1", "GPL-3"):
    path = Path("/usr/share/common-licenses") / name
    if path.is_file():
        shutil.copy(path, notices / name)
PY
python -m PyInstaller --clean --noconfirm --onefile --name orvyn-linux-x86_64 \
  --paths . --specpath build --add-data "$PWD/orvyn/devchild.py:orvyn" --add-data "$PWD/orvyn/web:orvyn/web" \
  --add-data "$PWD/LICENSE:." --add-data "$PWD/build/notices:notices" scripts/standalone.py
dist/orvyn-linux-x86_64 --version
dist/orvyn-linux-x86_64 doctor
sha256sum dist/orvyn-linux-x86_64 > dist/orvyn-linux-x86_64.sha256
