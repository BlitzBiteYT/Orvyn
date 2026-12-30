#!/usr/bin/env bash
# Reproduce the local Phase 14 audit from a committed Orvyn checkout.
set -euo pipefail
umask 077

usage() {
  cat <<'HELP'
Usage: bash scripts/test-phase14.sh [--python EXE]... [--out DIR] [--full]
                                  [--require-isolation] [--remote-ref]
Tests the local codex/phase-14 commit, falling back to origin/codex/phase-14.
--remote-ref uses the cached origin ref only. No fetch, checkout or merge.
--python EXE  Select Python 3.10+ (repeat for a matrix, default python3).
              The first interpreter builds the wheel and runs tooling.
--out DIR     Parent for a unique private report folder (default .orvyn/reports).
--full        Also run all other test modules from source on the first Python.
--require-isolation  Stop if a loopback-only Bubblewrap network is unavailable.

Use a trusted local checkout. Needs Bash, git, tar, GNU timeout, Python, pip,
setuptools>=77.0.3, wheel, cryptography>=42, Playwright, Chromium, tmux,
Bubblewrap, libseccomp, Node and Ruff for complete Linux coverage.
No dependencies are downloaded. No live credentials or provider tests.
Exit 0 = passed, 1 = failure or timeout, 2 = incomplete or setup error.
HELP
}
die() { printf 'Phase 14: %s\n' "$*" >&2; exit 2; }
full=0
isolate=0
remote=0
out=
pythons=()
while (($#)); do
  case $1 in
    --help|-h) usage; exit 0 ;;
    --out) [[ -n ${2:-} ]] || die 'Supply a report folder.'; out=$2; shift ;;
    --python) [[ -n ${2:-} ]] || die 'Supply a Python executable.'; pythons+=("$2"); shift ;;
    --full) full=1 ;;
    --remote-ref) remote=1 ;;
    --require-isolation) isolate=1 ;;
    *) usage >&2; die "Unknown option $1" ;;
  esac
  shift
done
for tool in git tar timeout mktemp; do
  command -v "$tool" >/dev/null || die "Missing prerequisite $tool"
done
# Do not let a partial clone lazily fetch missing objects.
export GIT_NO_LAZY_FETCH=1 GIT_TERMINAL_PROMPT=0
root=$(git -C "$(dirname "$0")" rev-parse --show-toplevel 2>/dev/null ||
       git rev-parse --show-toplevel 2>/dev/null) || die 'Run inside an Orvyn clone.'
ref=refs/heads/codex/phase-14
if ((remote)) || ! git -C "$root" show-ref --verify --quiet "$ref"; then
  ref=refs/remotes/origin/codex/phase-14
fi
sha=$(git -C "$root" rev-parse --verify "$ref^{commit}" 2>/dev/null) ||
  die 'No local Phase 14 ref. Fetch codex/phase-14 in your Orvyn clone first.'
git -C "$root" cat-file -e "$sha:tests/test_connect.py" || die 'Connect tests absent at selected commit.'
cached=$(git -C "$root" rev-parse --verify refs/remotes/origin/codex/phase-14 2>/dev/null || echo unavailable)
if (( ! ${#pythons[@]} )); then pythons=(python3); fi
for i in "${!pythons[@]}"; do
  exe=$(command -v "${pythons[i]}") || die "Missing interpreter ${pythons[i]}"
  [[ $exe == /* ]] || exe=$PWD/$exe
  "$exe" -I -c 'import sys; sys.exit(sys.version_info < (3,10))' || die "$exe requires Python 3.10+"
  pythons[i]=$exe
done
primary=${pythons[0]}
out=${out:-"$root/.orvyn/reports"}
mkdir -p -- "$out"
out=$(cd -- "$out" && pwd -P)
start=$(date +%s)
report=$(mktemp -d "$out/phase14-$(date -u +%Y%m%dT%H%M%SZ)-${sha:0:10}.XXXXXX")
printf 'Commit %s (%s)\nReport directory %s\n' "$sha" "$ref" "$report"
tmp=$(mktemp -d /tmp/orvyn14.XXXXXXXX)
trap 'rm -rf -- "$tmp"' EXIT
trap 'echo "Interrupted. Partial logs in $report" >&2; exit 130' INT TERM
src=$tmp/src
mkdir "$src" "$tmp/home" "$tmp/wheels" "$tmp/check" "$report/logs"
git -C "$root" archive "$sha" | tar -xf - -C "$src"
cd "$src"
# An allowlist avoids passing real Connect, OAuth, SSH, model or hub settings.
# This isolates the network when supported, not the host filesystem.
clean=(env -i "PATH=$PATH" "HOME=$tmp/home" LANG=C.UTF-8 TERM=xterm-256color
       GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_NOSYSTEM=1 GIT_TERMINAL_PROMPT=0
       PIP_CONFIG_FILE=/dev/null PIP_DISABLE_PIP_VERSION_CHECK=1 PIP_NO_INDEX=1
       PYTHONDONTWRITEBYTECODE=1 PYTHONNOUSERSITE=1 PYTHONUNBUFFERED=1)
network='Local fixtures only. OS network isolation unavailable.'
sandbox=(bwrap --unshare-net --die-with-parent --bind / / --dev /dev --cap-drop ALL)
if "${clean[@]}" "${sandbox[@]}" /bin/true 2>/dev/null; then
  clean+=("${sandbox[@]}")
  network='Loopback-only Bubblewrap network namespace for every check.'
elif ((isolate)); then
  die "$network"
fi
echo "$network"
printf '%s\n' "$network" > "$report/network.txt"
: > "$report/steps.tsv"

record() {
  printf '%s\t%s\t%s\t%s\n' "$1" "$2" "$3" "$4" >> "$report/steps.tsv"
  printf '%-27s %-10s %ss\n' "$1" "$2" "$4"
}
skip() {
  echo "$2" > "$report/logs/$1.log"
  record "$1" SKIP - 0
}
run() {
  local name=$1 limit=$2 began=$SECONDS rc=0 status=PASS
  shift 2
  if ! command -v "$1" >/dev/null; then skip "$name" "Missing executable $1"; return; fi
  printf 'Running %s ...\n' "$name"
  timeout --kill-after=15s "$limit" "${clean[@]}" "$@" > "$report/logs/$name.log" 2>&1 || rc=$?
  case $rc in
    0) ;;
    124|137) status=TIMEOUT ;;
    *) status=FAIL ;;
  esac
  record "$name" "$status" "$rc" "$((SECONDS-began))"
  if ((rc)); then tail -n 8 "$report/logs/$name.log" >&2; fi
}

# Capture exact case IDs, outcomes and durations without parsing unittest prose.
cat > "$tmp/cases.py" <<'PY'
import json, pathlib, sys, time, unittest
import orvyn
dest, package, *names = sys.argv[1:]
print("Python", sys.version, "\nOrvyn", orvyn.__file__)
if pathlib.Path(orvyn.__file__).resolve().parent != pathlib.Path(package).resolve() / "orvyn":
    raise SystemExit("Unexpected import location")
class Result(unittest.TextTestResult):
    def startTest(self, test):
        self.began = time.monotonic()
        self.events = []
        super().startTest(test)
    def addSuccess(self, test):
        self.events.append(("PASS", ""))
        super().addSuccess(test)
    def addSkip(self, test, reason):
        self.events.append(("SKIP", reason))
        super().addSkip(test, reason)
    def addFailure(self, test, err):
        self.events.append(("FAIL", str(err[1])))
        super().addFailure(test, err)
    def addError(self, test, err):
        self.events.append(("ERROR", str(err[1])))
        super().addError(test, err)
    def addSubTest(self, test, subtest, err):
        if err:
            self.events.append(("FAIL", f"{subtest}: {err[1]}"))
        super().addSubTest(test, subtest, err)
    def addExpectedFailure(self, test, err):
        self.events.append(("SKIP", "Expected failure"))
        super().addExpectedFailure(test, err)
    def addUnexpectedSuccess(self, test):
        self.events.append(("FAIL", "Unexpected success"))
        super().addUnexpectedSuccess(test)
    def stopTest(self, test):
        state = max((s for s, _ in self.events), key=["PASS","SKIP","FAIL","ERROR"].index, default="ERROR")
        entry = dict(test=test.id(), status=state, seconds=round(time.monotonic()-self.began, 4),
                     detail="\n".join(d for _, d in self.events if d)[:4096])
        with open(dest, "a", encoding="utf-8") as f:
            print(json.dumps(entry), file=f)
        super().stopTest(test)

suite = unittest.defaultTestLoader.loadTestsFromNames(names)
result = unittest.TextTestRunner(verbosity=2, resultclass=Result).run(suite)
sys.exit(not (result.testsRun and result.wasSuccessful()))
PY
run lint 120 ruff check orvyn tests scripts/connect_benchmark.py scripts/connect_fixture.py examples/connect/local_mcp.py
run formatting 120 ruff format --check orvyn tests scripts/connect_benchmark.py scripts/connect_fixture.py examples/connect/local_mcp.py
for part in connect owner; do run "javascript-$part" 30 node --check "orvyn/web/$part.js"; done
run sdk-fixtures 120 "$primary" -m scripts.connect_fixture
run benchmark 180 "$primary" -m scripts.connect_benchmark
run wheel-build 240 "$primary" -m pip wheel --no-index --no-deps --no-build-isolation --no-cache-dir -w "$tmp/wheels" .
wheels=("$tmp"/wheels/orvyn-*-py3-none-any.whl)
cp -R tests examples "$tmp/check/"
cd "$tmp/check"
package=$src
if [[ -f ${wheels[0]} && ${#wheels[@]} == 1 ]]; then
  run wheel-install 120 "$primary" -m pip install --no-index --no-deps --no-compile --target "$tmp/pkg" "${wheels[0]}"
  if [[ -f $tmp/pkg/orvyn/__init__.py ]]; then package=$tmp/pkg; fi
else
  skip wheel-install 'No portable wheel produced. Running tests from source.'
fi
if [[ $package == "$tmp/pkg" ]]; then
  run packaged-assets 30 "$primary" -I -c '
import hashlib, pathlib, sys
wheel = pathlib.Path(sys.argv[1])
print(wheel.name, "sha256", hashlib.sha256(wheel.read_bytes()).hexdigest())
for name in ("connect.js","connect.css","owner.js"):
    path = pathlib.Path("orvyn/web") / name
    if (pathlib.Path(sys.argv[2])/path).read_bytes() != (pathlib.Path(sys.argv[3])/path).read_bytes():
        raise SystemExit(f"Packaged asset mismatch: {name}")
    print("Verified",name)' "${wheels[0]}" "$src" "$package"
else
  skip packaged-assets 'No installed package. Tests use source.'
fi
related=(
  tests.test_workspace.Workspace.test_stale_profile_stop_and_rejection
  tests.test_operations.Operations.test_independent_stops_and_missing_scheduled_usage
  tests.test_workspace.Workspace.test_approval_and_replay
  tests.test_workspace.Workspace.test_session
  tests.test_goals.Goals.test_backup_disarmed
  tests.test_operations.Operations.test_delivery_snapshot_scrubs_capabilities_and_coalesces
  tests.test_extensions.Project.test_plugins_are_opt_in_and_fail_closed
)
for i in "${!pythons[@]}"; do
  py=${pythons[i]}
  tag=runtime-$((i+1))
  run "$tag" 30 "$py" -c '
from importlib.metadata import version, PackageNotFoundError
import platform, sys
print(platform.python_implementation(),platform.python_version(),platform.system(),platform.machine())
print(sys.executable)
for p in ("pip","setuptools","wheel","cryptography","playwright"):
    try: print(p,version(p))
    except PackageNotFoundError: print(p,"missing")'
  run "$tag-connect" 900 env "PYTHONPATH=$tmp/check:$package" "$py" "$tmp/cases.py" \
    "$report/$tag-connect.jsonl" "$package" tests.test_connect "${related[@]}"
done
if ((full)); then
  cd "$src"
  modules=()
  for path in tests/test_*.py; do
    [[ $path == tests/test_connect.py ]] || modules+=("tests.${path:6:-3}")
  done
  run regressions 5400 env "PYTHONPATH=$src" "$primary" "$tmp/cases.py" \
    "$report/regressions.jsonl" "$src" "${modules[@]}"
fi

# Build a standalone Markdown report and a machine-readable equivalent.
"$primary" -I - "$report" "$sha" "$ref" "$cached" "$start" "$full" "$package" <<'PY'
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
import html, json, re, sys, time

folder, commit, ref, cached, started, full, package = sys.argv[1:]
base = Path(folder)
steps, cases, metrics, runtimes = [], [], [], {}
clock = int(started)
network = (base / "network.txt").read_text().strip()
def read(path):
    return (base / path).read_text(encoding="utf-8", errors="replace")

for row in read("steps.tsv").splitlines():
    name, status, rc, elapsed = row.split("\t")
    log = "logs/" + name + ".log"
    step = dict(name=name, status=status, exit_code=None if rc == "-" else int(rc),
                seconds=int(elapsed), log=log)
    if re.fullmatch(r"runtime-\d+-connect", name) or name == "regressions":
        path = base / (name + ".jsonl")
        rows = []
        if path.exists():
            for line in read(path).splitlines():
                try:
                    rows.append(dict(json.loads(line), suite=name))
                except json.JSONDecodeError:
                    step.update(status="FAIL", note="Incomplete case record")
        cases.extend(rows)
        step["counts"] = dict(Counter(c["status"] for c in rows))
        if status == "PASS":
            if not rows or any(c["status"] in {"FAIL","ERROR"} for c in rows):
                step.update(status="FAIL", note="No test records or failing cases")
            elif any(c["status"] == "SKIP" for c in rows) or "skipped=" in read(log):
                step["status"] = "PARTIAL"
    elif name.startswith("runtime-"):
        runtimes[name] = read(log).strip()
    elif name == "benchmark":
        for label, prefix, target in [("Stop acknowledgement", "Local stop commit during held delivery", 1000),
                                      ("Search 1,000 entries", "Local search with layout", 300)]:
            found = re.search("^" + re.escape(prefix) +
                r" (\d+) samples, milliseconds, p95 ([0-9.]+) maximum ([0-9.]+)$", read(log), re.M)
            if found:
                n, p95, maximum = int(found[1]), float(found[2]), float(found[3])
                verdict = "PASS" if n >= 30 and p95 < target else "FAIL"
            else:
                n, p95, maximum, verdict = 0, None, None, "MISSING"
            metrics.append(dict(name=label, samples=n, p95_ms=p95, max_ms=maximum,
                                target_ms=target, status=verdict))
            if verdict != "PASS" and status == "PASS":
                step.update(status="FAIL", note="Performance target missed or samples missing")
    steps.append(step)

# Keep shared contract tests separate from provider-specific workflows.
groups = {
    "GitHub": "reconcile_draft fixture_pr_and_stop webhook_transition github_checks_are_bounded pinned_package replay_and_revocation",
    "Drive and Workspace": "private_text_copy document_append drive_revision selected_drive_content",
    "Shared account and picker checks": "loopback_picker resource_picker oauth_state_and_pkce refresh_and_scope_drift opaque_vault_lifecycle registered_providers_share_denial_and_revoke provider_identity_fixtures",
    "Other adapters": "mail_and_teams message_provider_contracts metadata_projections scoped_reads scoped_incident_recipe",
    "MCP": "mcp_input_schema mcp_pin_and_discovery isolated_local_mcp mcp_stream",
    "Team and ownership": "handoff_and_stale_owner team_coordinator team_stores portable_recipes_and_simulation",
    "Skills, packages and chat": "skill_pins_and_template pinned_skill_integrity publisher_pin_and_diff dependency_order_and_excerpts malformed_package_and_stale_revision trial_and_revoked_excerpt draft_to_plan plugin_rollback_and_permissions",
    "Rules and spending": "rules corrupted_rule_is_paused notification_policy_and_cancellation rule_branch_and_retry billing_race_and_settlement",
    "Workspace browser": "workspace",
}
lookup = {"test_"+key: label for label, names in groups.items() for key in names.split()}
for case in cases:
    test = case["test"]
    case["area"] = (lookup.get(test.split(".")[-1], "Access, recovery and isolation")
                    if test.startswith("tests.test_connect.") else test.split(".")[1] if "." in test else "Other")
counts = Counter(c["status"] for c in cases)
verdict = ("FAIL" if any(s["status"] in ("FAIL","TIMEOUT") for s in steps)
           else "INCOMPLETE" if any(s["status"] != "PASS" for s in steps) else "PASS")
duration = int(time.time()) - clock
timestamp = datetime.fromtimestamp(clock, timezone.utc).isoformat()
report = dict(status=verdict, commit=commit, ref=ref, cached_origin=cached, started_utc=timestamp,
              seconds=duration, network=network, live_providers_tested=False,
              extended_regressions=bool(int(full)), runtimes=runtimes,
              tested_from="installed wheel" if Path(package).name=="pkg" else "source", steps=steps, counts=dict(counts), cases=cases,
              unique_cases=len({c["test"] for c in cases}), benchmarks=metrics)
(base / "report.json").write_text(json.dumps(report, indent=2)+"\n")
def cell(v):
    return html.escape(str(v)).replace("|", "&#124;").replace("\n", " ")
def block(text):
    return "\n".join("    "+line for line in text.splitlines())
lines = ["# Orvyn Phase 14 local test report", "",
         f"**{verdict}** · {timestamp} · {duration} seconds", "",
         f"Tested `{ref}` at `{commit}`. Only committed files were included.",
         f"Cached origin revision: `{cached}`. No network refresh was requested.", "",
         network, "",
         "Connect tests ran from the " + report["tested_from"] + ". " +
         " · ".join(f"{name} = {cell(info.splitlines()[0])}" for name,info in runtimes.items() if info), "",
         "The suite uses local fixtures and temporary stores. Real GitHub and Google Drive sign-in, "
         "provider permissions, delivery, charges, remote phones and native Termux remain unverified. "
         "A passing run alone does not establish merge readiness.", "",
         f"**{len(cases)} test executions** across {report['unique_cases']} distinct test IDs. "
         f"{counts['PASS']} passed, {counts['FAIL']} failed, {counts['ERROR']} errors, {counts['SKIP']} skipped.",
         "Counts include repeated cases across runtimes and any overlapping regression checks.",
         "Extended source regressions " + ("requested." if int(full) else "omitted. Use `--full` to include them."),
         "", "## Check results", "", "| Check | Result | Exit | Seconds | Test results |",
         "|---|---|---:|---:|---|"]
for s in steps:
    notes = ", ".join(f"{n} {key}" for key,n in s.get("counts",{}).items())
    lines.append(f"| [{s['name']}]({s['log']}) | {s['status']} | {s['exit_code'] if s['exit_code'] is not None else '—'} | {s['seconds']} | {cell(notes)} |")
lines += ["", "## Connector and feature coverage", "",
          "| Area | Passed | Failed | Errors | Skipped |", "|---|---:|---:|---:|---:|"]
for area in dict.fromkeys([*groups, *(c['area'] for c in cases)]):
    totals = Counter(c["status"] for c in cases if c["area"] == area)
    lines.append(f"| {cell(area)} | {totals['PASS']} | {totals['FAIL']} | {totals['ERROR']} | {totals['SKIP']} |")
lines += ["", "## Performance", "", "Local acknowledgement excludes provider cancellation. Search includes layout for the first page.",
          "", "| Measurement | Samples | p95 ms | Maximum ms | Target ms | Result |", "|---|---:|---:|---:|---:|---|"]
for m in metrics:
    lines.append(f"| {m['name']} | {m['samples']} | {m['p95_ms']} | {m['max_ms']} | < {m['target_ms']} | {m['status']} |")
lines += ["", "## Diagnostics", ""]
if verdict == "PASS":
    lines.append("No failed or skipped checks in the requested scope.")
for s in steps:
    if s["status"] == "PASS":
        continue
    lines += ["", "### "+s["name"], "", s.get("note",""), ""]
    for c in cases:
        if c["suite"] == s["name"] and c["status"] != "PASS":
            lines += [f"**{c['status']}** `{c['test']}`", "", block(c["detail"]), ""]
    if s["status"] != "PARTIAL":
        lines += ["Last log lines are shown below. See the linked log for full output.", "",
                  block("\n".join(read(s["log"]).splitlines()[-40:])), ""]
lines += ["", "## Environment and build evidence", ""]
for s in steps:
    if s["name"] in runtimes or s["name"] in {"packaged-assets","sdk-fixtures","benchmark"}:
        lines += ["### "+s["name"], "", block(read(s["log"])[:2400]), ""]
lines += ["## Individual test results", "", "| Suite | Area | Test | Result | Seconds |",
          "|---|---|---|---|---:|"]
for c in cases:
    lines.append(f"| {c['suite']} | {cell(c['area'])} | `{c['test']}` | {c['status']} | {c['seconds']:.3f} |")
lines += ["", "Keep this folder private. Review logs before sharing, especially after failures.", ""]
(base / "report.md").write_text("\n".join(lines), encoding="utf-8")
print(verdict, dict(counts), "\nReport:", base / "report.md", "\nJSON:", base / "report.json")
sys.exit({"PASS":0, "FAIL":1, "INCOMPLETE":2}[verdict])
PY
