#!/bin/sh
# Bootstrap a reviewed GitHub commit or an independently verified local wheel.
set -eu
umask 077
prefix=${ORVYN_INSTALL:-"$HOME/.local/share/orvyn-tools"}
python=${PYTHON:-python3}
case "$prefix" in /*) ;; *) echo "Use an absolute ORVYN_INSTALL path." >&2; exit 2;; esac
if [ -e "$prefix/current" ] || [ -L "$prefix/current" ]; then
    echo "Already installed. Use orvyn update or a fresh prefix." >&2
    exit 1
fi
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
case "${1:-}" in
    --commit)
        [ "$#" = 2 ] && [ "${#2}" = 40 ] && printf '%s\n' "$2" | grep -Exq '[0-9a-f]{40}' || exit 2
        unset GIT_DIR GIT_WORK_TREE GIT_INDEX_FILE GIT_COMMON_DIR GIT_OBJECT_DIRECTORY GIT_ALTERNATE_OBJECT_DIRECTORIES
        export GIT_NO_REPLACE_OBJECTS=1
        git init --template= -q "$tmp/source"
        git -C "$tmp/source" -c core.hooksPath=/dev/null -c protocol.allow=never -c protocol.https.allow=always fetch --depth 1 --no-tags https://github.com/BlitzBiteYT/Orvyn.git "$2"
        [ "$(git -C "$tmp/source" rev-parse FETCH_HEAD)" = "$2" ] || exit 1
        git -C "$tmp/source" -c core.hooksPath=/dev/null checkout --quiet --detach "$2"
        package="$tmp/source"
        id="$2"
        ;;
    --wheel)
        [ "$#" = 4 ] && [ "$3" = --sha256 ] || exit 2
        package="$tmp/$(basename "$2")"
        cp -- "$2" "$package"
        "$python" -I -c 'import hashlib,pathlib,re,sys
p=pathlib.Path(sys.argv[1])
if not re.fullmatch(r"orvyn-[0-9]+\.[0-9]+\.[0-9]+(?:\.dev[0-9]+)?-py3-none-any\.whl",p.name): sys.exit("Expected the Orvyn Python wheel")
if hashlib.sha256(p.read_bytes()).hexdigest()!=sys.argv[2]: sys.exit("Invalid wheel checksum")' "$package" "$4"
        id="$4"
        ;;
    *) echo "Usage: sh install.sh --commit FULL_SHA | --wheel FILE --sha256 DIGEST" >&2; exit 2;;
esac
"$python" -I -c 'import os,pathlib,sys
root=pathlib.Path(sys.argv[1])
for path in (root, root/"bin", root/"versions"):
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    if path.is_symlink() or path.stat().st_uid != os.getuid() or path.stat().st_mode & 0o022:
        sys.exit("Use an owner-controlled installation directory")
if (root/"bin/orvyn").exists() or (root/"bin/orvyn").is_symlink():
    sys.exit("Refusing to overwrite an existing launcher")' "$prefix"
version="$prefix/versions/$id"
mkdir "$version"
base=$("$python" -I -c 'import pathlib,sys; print(pathlib.Path(sys.executable).resolve())')
"$base" -I -m venv --system-site-packages "$version"
"$version/bin/python" -I -m pip --isolated install --no-index --no-build-isolation --no-deps --ignore-installed "$package"
"$version/bin/python" -I -c 'import importlib.util,pathlib,sys
spec=importlib.util.find_spec("orvyn")
if not spec or not pathlib.Path(spec.origin).resolve().is_relative_to(pathlib.Path(sys.prefix).resolve()):
    sys.exit("Orvyn was not installed in the managed environment")'
# A child venv cannot see the invoking venv's optional crypto dependencies.
helper=$("$version/bin/python" -I -c 'import pathlib,sysconfig; print(pathlib.Path(sysconfig.get_path("purelib"))/"orvyn/managed_deps.py")')
if [ -f "$helper" ]; then
    "$python" -I "$helper" "$version"
fi
"$version/bin/python" -I -m orvyn --version
shell=$(command -v sh)
{
    printf '#!%s\n' "$shell"
    cat <<'LAUNCH'
set -eu
ORVYN_INSTALL=$(CDPATH= cd "$(dirname "$0")/.." && pwd -P)
export ORVYN_INSTALL
exec "$ORVYN_INSTALL/current/bin/python" -I -m orvyn "$@"
LAUNCH
} > "$prefix/bin/orvyn"
chmod 700 "$prefix/bin/orvyn"
ln -s "versions/$id" "$prefix/current"
printf 'Installed %s/bin/orvyn\n' "$prefix"
