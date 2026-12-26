"""Commit-bound integration evidence. The operator controls all publication."""

import json
import subprocess
import tempfile
from contextlib import nullcontext
from pathlib import Path
from urllib.parse import urlsplit

from . import git, github, policy, scheduler
from . import workflow as wf
from .store import Problem, config, home, require, tasks, unique_fields


def redacted_command(argv):
    # Even executable paths can be sensitive. Retain known tool names only.
    program = Path(argv[0]).name
    if program not in {
        "python",
        "python3",
        "pytest",
        "ruff",
        "node",
        "npm",
        "pnpm",
        "yarn",
        "make",
        "cmake",
        "go",
        "cargo",
        "gradle",
        "gradlew",
        "mvn",
        "sh",
        "bash",
        "true",
        "false",
    }:
        program = "local"
    return program + " [arguments omitted]"


def test(db, cfg, t, args, sha, *, isolated=False):
    argv = args.argv
    if args.file:
        require(not policy.local(cfg), "Run the test locally in offline mode.")
        require(
            not argv and args.sha == sha and args.outcome,
            "Imported evidence requires --sha and --outcome pass|fail with no command.",
        )
        return (
            "operator",
            "Imported test report",
            wf.text_file(args.file),
            args.outcome == "pass",
        )
    if argv[:1] == ["--"]:
        argv = argv[1:]
    require(
        argv and not args.outcome and (args.command == "build" or not args.sha),
        "Supply a trusted command after -- or import a report.",
    )
    workspace = (
        git.isolated(cfg, sha)
        if isolated or wf.parallel(cfg) or policy.local(cfg)
        else nullcontext(cfg["repo"])
    )
    with workspace as repo, tempfile.TemporaryFile(dir=home()) as log:
        git.clean_at(repo, sha)
        # Isolation and Git verification can take time. Check again at launch.
        with wf.commit(db, cfg, t, guarded=True):
            pass
        result = subprocess.run(
            policy.runner(argv) if policy.local(cfg) else argv,
            env=policy.environment() if policy.local(cfg) else None,
            stdin=subprocess.DEVNULL if policy.local(cfg) else None,
            check=False,
            cwd=repo,
            stdout=log,
            stderr=subprocess.STDOUT,
            timeout=900,
        )
        git.clean_at(repo, sha)
        log.seek(max(0, log.tell() - 24000))
        return (
            "local",
            redacted_command(argv),
            log.read().decode(errors="replace"),
            result.returncode == 0,
        )


def invalidate(db, t, target, *, refresh=False):
    """A new target cannot inherit any checks, reviews or approvals."""
    state = t["state"]
    if state == "offered":
        row = db.execute(
            "SELECT previous FROM offers WHERE plan=? AND state='pending'", (t["id"],)
        ).fetchone()
        db.execute(
            "UPDATE offers SET state='cancelled' WHERE plan=? AND state='pending'",
            (t["id"],),
        )
        state = row["previous"]
    if state in ("reviewed", "authorized", "submitted"):
        state = "paused"
    advance = refresh or state == "approved"
    wf.change(
        db,
        t,
        "target.refreshed" if advance else "target.invalidated",
        state=state,
        base=target
        if advance and not t["checkpoint"] and state not in scheduler.BUSY
        else t["base"],
        target_sha=target if advance else t["target_sha"],
        stale=not advance,
        approval=None,
        review=None,
        verdict=None,
        result=None,
        candidate=None,
        build=None,
        ci=None,
        details={"old": t["target_sha"], "target": target},
    )


def refresh(db, args):
    cfg, t = wf.select(
        db,
        args,
        *scheduler.READY,
        "submitted",
        "reviewed",
        "authorized",
        "running",
        "reporting",
        attempt=False,
    )
    require(
        wf.parallel(cfg)
        or (
            t["checkpoint"]
            and t["state"] in ("paused", "submitted", "reviewed", "changes")
        ),
        "Relay refresh requires a stopped, checkpointed task.",
    )
    target = git.head(cfg, cfg["target"])
    require(
        target == args.target_sha and target != t["target_sha"],
        "Supply the new target SHA.",
    )
    git.ancestor(cfg, t["target_sha"], target)
    if t["checkpoint"]:
        require(
            git.head(cfg, t["branch"]) == t["checkpoint"],
            "Checkpoint the new source first.",
        )
        git.scope(cfg, t, t["base"], t["checkpoint"])
    for row in tasks(db):
        if row["state"] == "done":
            git.ancestor(cfg, row["approval"], target)
    with wf.commit(db, cfg, t):
        invalidate(db, t, target, refresh=True)
    return "Target refreshed. Repeat checks, submission, review and integration."


def prepare(db, args):
    cfg, t = wf.select(db, args, "submitted", "reviewed")
    require(
        wf.needs_candidate(db, cfg, t),
        "Candidates require Parallel Mode or a goal attempt.",
    )
    from .threads import blocked

    require(not blocked(db, t["id"]), "Waiting for assistance.")
    try:
        sha = t["candidate"] or git.candidate(cfg, t)
    except Problem as exc:
        if "merge-tree" in str(exc):
            raise Problem(
                "Candidate merge failed. Inspect with orvyn collab inspect --task T"
                + str(t["id"])
            ) from exc
        raise
    git.verify(cfg, t)
    with wf.commit(db, cfg, t, guarded=True):
        wf.change(
            db,
            t,
            "candidate",
            candidate=sha,
            details={
                "head": t["checkpoint"],
                "target": t["target_sha"],
                "candidate": sha,
            },
        )
    return f"Candidate {sha}\nSource {t['checkpoint']}\nTarget {t['target_sha']}"


def report(data, t):
    """Validate a full operator snapshot. Nothing here polls or impersonates GitHub."""
    require(
        isinstance(data, dict)
        and data.get("source") == t["checkpoint"]
        and data.get("target") == t["target_sha"]
        and data.get("candidate") == t["candidate"],
        "Stale CI. Match source, target and candidate.",
    )
    require(type(data.get("pr")) is int and data["pr"] > 0, "Supply the PR number.")
    checks = data.get("checks")
    require(isinstance(checks, list), "Supply all required check runs.")
    covered = set()
    seen = set()
    passed = True
    for row in checks:
        require(
            isinstance(row, dict)
            and isinstance(row.get("name"), str)
            and row["name"].strip()
            and row.get("sha") in (t["checkpoint"], t["candidate"])
            and row.get("status") in ("pass", "fail", "pending", "cancelled")
            and isinstance(row.get("url"), str),
            "Invalid check run or stale SHA.",
        )
        url = urlsplit(row["url"])
        require(
            url.scheme == "https"
            and url.hostname
            and url.username is None
            and url.password is None
            and not url.fragment
            and not url.query
            and row["url"].isprintable(),
            "Supply a public-format HTTPS evidence link without credentials or query parameters.",
        )
        key = (row["sha"], row["name"])
        require(key not in seen, "Duplicate check.")
        seen.add(key)
        covered.add(row["sha"])
        passed &= row["status"] == "pass"
    required = json.loads(t["required_checks"])
    return (
        passed
        and covered == {t["checkpoint"], t["candidate"]}
        and all((sha, name) in seen for sha in covered for name in required)
    )


def local_checks(db, cfg, t, path):
    from types import SimpleNamespace

    checks = json.loads(wf.text_file(path), object_pairs_hook=unique_fields)
    require(
        isinstance(checks, dict)
        and 1 <= len(checks) <= 32
        and set(json.loads(t["required_checks"])) <= checks.keys()
        and all(
            name.strip()
            and type(argv) == list
            and argv
            and all(isinstance(v, str) for v in argv)
            for name, argv in checks.items()
        ),
        "Supply every required check and trusted argument list.",
    )
    results = []
    for sha in dict.fromkeys([t["checkpoint"], t["candidate"]]):
        for name, argv in checks.items():
            args = SimpleNamespace(
                argv=argv, file=None, outcome=None, sha=None, command="ci"
            )
            _, command, _, passed = test(db, cfg, t, args, sha, isolated=True)
            results.append(
                {"name": name, "sha": sha, "command": command, "passed": passed}
            )
    return {"checks": results}, all(r["passed"] for r in results)


def record(db, args):
    cfg, t = wf.select(db, args, "submitted", "reviewed", "authorized")
    require(
        wf.needs_candidate(db, cfg, t) and t["candidate"],
        "Prepare the candidate first.",
    )
    git.verify(cfg, t)
    kind = args.command
    if kind == "ci":
        require(
            bool(args.local) == policy.local(cfg),
            "Use --local only in offline projects.",
        )
    if kind == "build":
        require(args.sha == t["candidate"], "Specify the exact candidate SHA.")
    if t[kind]:
        # An interrupted rerun must not leave an earlier pass authorizing a merge.
        with wf.commit(db, cfg, t, guarded=True):
            wf.change(
                db,
                t,
                kind + ".refreshing",
                **{kind: None},
                approval=None,
                state="reviewed" if t["state"] == "authorized" else t["state"],
            )
            t = wf.current(db, t["id"])
    if kind == "build":
        source, command, output, passed = test(
            db, cfg, t, args, args.sha, isolated=True
        )
        evidence = {"command": command, "output": output}
    elif args.local:
        evidence, passed = local_checks(db, cfg, t, args.local)
        source = "local"
        output = "Offline candidate checks"
    else:
        try:
            if args.simulated:
                remote = git.git(cfg["repo"], "remote", "get-url", "origin")
                require(
                    args.file and remote.startswith(("/", "./", "../")),
                    "Simulation requires a local origin.",
                )
            evidence = (
                github.snapshot(cfg, t, args.pr)
                if args.pr is not None
                else json.loads(
                    wf.text_file(args.file), object_pairs_hook=unique_fields
                )
            )
            passed = report(evidence, t)
            if args.file:
                # Never archive arbitrary provider responses or credentials.
                evidence = {
                    key: evidence[key]
                    for key in ("pr", "source", "target", "candidate", "checks")
                }
                evidence["checks"] = [
                    {key: row[key] for key in ("name", "status", "sha", "url")}
                    for row in evidence["checks"]
                ]
        except (ValueError, RecursionError) as exc:
            raise Problem("Invalid CI report.") from exc
        source = (
            "simulation" if args.simulated else ("github" if args.pr else "operator")
        )
        output = f"PR #{evidence['pr']} · {source}"
    git.verify(cfg, t)
    with wf.commit(db, cfg, t, guarded=True):
        i = db.execute(
            """INSERT INTO integrations(task,run,head,target,candidate,kind,source,passed,evidence)
                         VALUES(?,?,?,?,?,?,?,?,?)""",
            (
                t["id"],
                t["run"],
                t["checkpoint"],
                t["target_sha"],
                t["candidate"],
                kind,
                source,
                passed,
                json.dumps(evidence),
            ),
        ).lastrowid
        wf.change(
            db,
            t,
            kind + ".recorded",
            **{kind: i},
            approval=None,
            state="reviewed" if t["state"] == "authorized" else t["state"],
            details={
                "evidence": i,
                "passed": passed,
                "source": source,
                "command": command if kind == "build" else None,
                "candidate": t["candidate"],
            },
        )
    if not passed:
        raise Problem(f"{output}\n{kind} failed or incomplete. Evidence #{i} saved.")
    return f"{output}\nPASS · {kind} #{i} at {t['candidate']}"


def require_evidence(db, t, refresh=None):
    for kind in ("ci", "build"):
        row = db.execute(
            """SELECT * FROM integrations WHERE id=? AND task=? AND run=? AND kind=?
                      AND head=? AND target=? AND candidate=? AND passed=1""",
            (
                t[kind],
                t["id"],
                t["run"],
                kind,
                t["checkpoint"],
                t["target_sha"],
                t["candidate"],
            ),
        ).fetchone()
        require(row, f"Missing passing {kind} at this exact candidate.")
        if policy.local(config(db)):
            require(row["source"] == "local", f"Repeat {kind} locally in offline mode.")
        elif refresh and row["source"] == "github":
            saved = json.loads(row["evidence"])
            require(
                github.snapshot(refresh, t, saved["pr"]) == saved,
                "GitHub evidence changed. Refresh CI and inspect again.",
            )
