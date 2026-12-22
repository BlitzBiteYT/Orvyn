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
        [ "$#" = 2 ] && printf '%s\n' "$2" | grep -Exq '[0-9a-f]{40}' || exit 2
        git init -q "$tmp/source"
        git -C "$tmp/source" -c protocol.allow=never -c protocol.https.allow=always fetch --depth 1 --no-tags https://github.com/BlitzBiteYT/Orvyn.git "$2"
        [ "$(git -C "$tmp/source" rev-parse FETCH_HEAD)" = "$2" ] || exit 1
        git -C "$tmp/source" -c core.hooksPath=/dev/null checkout --quiet --detach "$2"
        package="$tmp/source"
        id="$2"
        ;;
    --wheel)
        [ "$#" = 4 ] && [ "$3" = --sha256 ] || exit 2
        package="$tmp/$(basename "$2")"
        cp -- "$2" "$package"
        "$python" -I -c 'import hashlib,pathlib,sys
p=pathlib.Path(sys.argv[1])
if p.suffix != ".whl" or hashlib.sha256(p.read_bytes()).hexdigest()!=sys.argv[2]: sys.exit("Invalid wheel checksum")' "$package" "$4"
        id="$4"
        ;;
    *) echo "Usage: sh install.sh --commit FULL_SHA | --wheel FILE --sha256 DIGEST" >&2; exit 2;;
esac
mkdir -p "$prefix/bin" "$prefix/versions"
version="$prefix/versions/$id"
mkdir "$version"
"$python" -I -m venv --system-site-packages "$version"
"$version/bin/python" -I -m pip --isolated install --no-index --no-build-isolation --no-deps --ignore-installed "$package"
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
