"""Phase 1. One active plan, one Relay worker and explicit owner decisions."""

import json
import shutil
import subprocess

from . import accounts, git, providers
from .store import Problem, config, event, home, latest, online, require, write


def change(db, action, *, details=None, **fields):
    # Column names come only from internal keyword arguments.
    keys = ", ".join(f"{key}=?" for key in fields)
    db.execute(
        f"UPDATE plans SET {keys} WHERE id=?", (*fields.values(), latest(db)["id"])
    )
    event(db, action, **(details or {}))


def current(db, *allowed):
    t = latest(db)
    require(t, "Create a plan first.")
    require(
        not allowed or t["state"] in allowed,
        f"Current state is {t['state']}. Expected {' or '.join(allowed)}.",
    )
    return t


def initialize(db, target):
    repo = git.root()
    require(not home().is_relative_to(repo), "Keep ORVYN_HOME outside the checkout.")
    git.git(repo, "check-ref-format", "--branch", target)
    require(
        not target.startswith("-") and not target.startswith("@"),
        "Use a literal target branch.",
    )
    with write(db, admin=True):
        require(
            not db.execute("SELECT 1 FROM hub").fetchone(), "Hub already initialized."
        )
        db.execute(
            "INSERT INTO hub(id,repo,target,remote) VALUES(1,?,?,?)",
            (str(repo), target, git.remote_id(repo)),
        )
        sha = git.head(config(db), target)
        event(db, "init", target=target, base=sha)
    return f"Registered {repo} at origin/{target}. Start orvyn hub."


def text_file(path):
    require(
        path.is_file() and path.stat().st_size < 512000,
        "Expected a text file under 500 KiB.",
    )
    data = path.read_text(encoding="utf8").strip()
    require(data, "The file is empty.")
    return data


def new_plan(db, args):
    with write(db):
        last = latest(db)
        require(
            not last or last["state"] in ("rejected", "done", "closed"),
            "Reject the draft or complete/close the previous task first.",
        )
        cfg = config(db)
        base = git.head(cfg, cfg["target"])
        require(args.goal.strip(), "Describe the goal.")
        if args.file:
            draft = text_file(args.file)
            author = "operator"
        else:
            git.clean_at(cfg["repo"], base)
            feedback = ""
            if last and last["state"] == "rejected":
                feedback = db.execute(
                    "SELECT details FROM events WHERE plan=? AND action='rejected'",
                    (last["id"],),
                ).fetchone()[0]
            accounts.verify_manager(db)
            draft = providers.plan(cfg["repo"], args.goal, base, feedback, args.model)
            author = "M01 / " + (args.model or "Codex default")
        require(draft, "No plan received.")
        i = db.execute(
            "INSERT INTO plans(goal,draft,author,base,state) VALUES(?,?,?,?,'draft')",
            (args.goal, draft, author, base),
        ).lastrowid
        branch = f"orvyn/t{i}-" + providers.run_id()[-6:]
        change(db, "draft", branch=branch, details={"author": author, "base": base})
    return f"P{i}  ·  {author}\n{draft}\n\nApprove with orvyn approve plan {i} or reject with orvyn reject {i} --reason ..."


def decide(db, args):
    with write(db):
        t = current(db, "draft")
        require(t["id"] == args.revision, "That revision is stale.")
        if args.command == "reject":
            change(db, "rejected", state="rejected", details={"reason": args.reason})
            return "Rejected. Submit a revised plan."
        cfg = config(db)
        require(
            git.head(cfg, cfg["target"]) == t["base"],
            "Target moved. Reject and replan.",
        )
        change(db, "plan.approved", state="approved", details={"revision": t["id"]})
        return brief(db)


def brief(db):
    t = current(db)
    require(
        t["state"] not in ("draft", "rejected", "closed", "done"),
        "No approved task available.",
    )
    feedback = (
        ("Review feedback: " + t["review"] + "\n") if t["verdict"] == "CHANGES" else ""
    )
    require(t["state"] != "offered", "Wait for the recipient to claim the offer.")
    if t["source"] == "ssh" and t["state"] == "running":
        branch = db.execute(
            "SELECT branch FROM offers WHERE run=?", (t["run"],)
        ).fetchone()[0]
    else:
        branch = t["branch"]
    return (
        f"T{t['id']}  /  P{t['id']}  ·  {t['goal']}\n{t['draft']}\n"
        f"Task branch: {branch}\nStart commit: {t['checkpoint'] or t['base']}\n"
        f"Next: {t['next_step'] or 'Implement the approved plan and test it.'}\n"
        f"{feedback}Stay within scope. Stop for major changes. Never merge the task yourself."
    )


def start(db, args):
    local = args.codex
    source = "tmux" if local else ("cloud" if args.cloud else "manual")
    run = args.cloud or providers.run_id()
    require(
        run.strip() and args.model.strip(), "A run reference and model are required."
    )
    with write(db):
        cfg = config(db)
        t = current(db, "approved", "paused", "changes")
        require(
            not db.execute(
                "SELECT 1 FROM members WHERE slot=?", (args.worker,)
            ).fetchone(),
            "Use assign or handoff for a registered worker.",
        )
        require(t["source"] != "ssh", "Use assign or handoff to resume shared work.")
        if t["checkpoint"]:
            git.verify(cfg, t)
        else:
            require(
                git.head(cfg, cfg["target"]) == t["base"],
                "Target moved. Close and replan.",
            )
        if local:
            providers.validate_model(args.model)
            require(
                shutil.which("tmux") and shutil.which("codex"),
                "Install tmux and Codex CLI, then sign in outside mirrored panes.",
            )
            git.clean_at(cfg["repo"], t["checkpoint"] or t["base"])
            require(
                git.git(cfg["repo"], "branch", "--show-current") == t["branch"],
                f"Use the registered checkout on {t['branch']}. See orvyn brief.",
            )
        require(
            not db.execute(
                "SELECT 1 FROM events WHERE action='assigned' AND json_extract(details,'$.run')=?",
                (run,),
            ).fetchone(),
            "Run already recorded. Inspect status before resuming.",
        )
        change(
            db,
            "assigned",
            state="launching" if local else "running",
            worker=args.worker,
            model=args.model,
            source=source,
            run=run,
            attempt=t["attempt"] + 1,
            pane=None,
            result=None,
            approval=None,
            details={
                "worker": args.worker,
                "model": args.model,
                "branch": t["branch"],
                "source": source,
                "run": run,
                "attempt": t["attempt"] + 1,
                "base": t["checkpoint"] or t["base"],
            },
        )
        prompt = brief(db)
    if not local:
        return (
            f"Registered {source} attempt {run}. Operator manages execution.\n{prompt}"
        )
    # Persist intent before invoking an external process. An uncertain outcome
    # blocks another assignment until the owner reconciles it.
    try:
        with write(db, lease=cfg["lease"]):
            current(db, "launching")
            pane = providers.launch(cfg["repo"], run, args.model, prompt)
            change(db, "launched", state="running", pane=pane, details={"pane": pane})
    except (OSError, subprocess.SubprocessError) as exc:
        raise Problem(
            f"Launch uncertain. Inspect tmux -L orvyn ls for {run}, then orvyn recover."
        ) from exc
    return f"Attach: tmux -L orvyn attach -t {run}\nMonitor: orvyn watch {args.worker}={pane}"


def checkpoint(db, args):
    with write(db):
        t = current(
            db, "running", "paused", "submitted", "reviewed", "authorized", "changes"
        )
        cfg = config(db)
        require(
            t["source"] != "ssh", "The assigned device must report its own checkpoint."
        )
        require(args.next_step.strip(), "Provide the next action.")
        sha = git.head(cfg, t["branch"])
        git.ancestor(cfg, t["checkpoint"] or t["base"], sha)
        require(sha == args.sha, "Expected SHA does not match origin's task branch.")
        require(
            t["verdict"] != "CHANGES" or sha != t["checkpoint"],
            "Push a revised commit addressing review feedback.",
        )
        state = "running" if t["state"] == "running" else "paused"
        change(
            db,
            "checkpoint",
            state=state,
            checkpoint=sha,
            next_step=args.next_step,
            approval=None,
            result=None,
            review=None,
            verdict=None,
            details={
                "sha": sha,
                "next_step": args.next_step,
                "attempt": t["attempt"],
                "run": t["run"],
            },
        )
    return f"Verified {sha}\nNext: {args.next_step}"


def ensure_stopped(t):
    require(
        providers.pane_alive(t["pane"], t["run"]) is not True,
        "Exit the active Codex TUI before ending the attempt.",
    )


def pause(db, args):
    with write(db):
        t = current(db, "running")
        ensure_stopped(t)
        change(db, "paused", state="paused", details={"reason": args.reason})
    return "Paused. Resume from the last verified checkpoint or the approved base. Later edits are unverified."


def recover(db, args):
    with write(db, recover=True):
        cfg = config(db)
        t = latest(db)
        active = t and t["state"] in ("launching", "running")
        require(
            cfg["recovery"] or (active and t["state"] == "launching"),
            "No recovery pending.",
        )
        if active:
            require(
                args.run == t["run"] and args.outcome in ("running", "stopped"),
                "Confirm the exact run ID and whether it is running or stopped.",
            )
            if args.outcome == "stopped":
                ensure_stopped(t)
                change(
                    db,
                    "reconciled",
                    state="paused",
                    details={"run": args.run, "outcome": args.outcome},
                )
            else:
                change(
                    db,
                    "reconciled",
                    state="running",
                    details={"run": args.run, "outcome": args.outcome},
                )
        else:
            require(not args.run and not args.outcome, "No active run to reconcile.")
        db.execute("UPDATE hub SET recovery=0")
        event(db, "recovery.approved")
    return "Recovery approved. No new task launched."


def record_check(db, args):
    with write(db):
        t = current(db, "running", "paused")
        cfg = config(db)
        require(t["checkpoint"], "Record a verified checkpoint first.")
        require(t["verdict"] != "CHANGES", "Checkpoint your revised commit first.")
        sha = git.verify(cfg, t)
        if args.file:
            require(
                not args.argv and args.sha == sha and args.outcome,
                "Imported evidence requires --sha and --outcome pass|fail with no command.",
            )
            output = text_file(args.file)
            passed = args.outcome == "pass"
            source = "operator"
            command = "Imported test report"
        else:
            argv = args.argv
            if argv[:1] == ["--"]:
                argv = argv[1:]
            require(
                argv and not args.outcome and not args.sha,
                "Supply a test command after -- or import a file.",
            )
            git.clean_at(cfg["repo"], sha)
            result = subprocess.run(
                argv,
                check=False,
                cwd=cfg["repo"],
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                timeout=900,
            )
            git.clean_at(cfg["repo"], sha)
            output = result.stdout[-24000:].decode(errors="replace")
            passed = result.returncode == 0
            command = json.dumps(argv)
            source = "local"
        evidence = db.execute(
            "INSERT INTO checks(plan,sha,command,output,passed,source) VALUES(?,?,?,?,?,?)",
            (t["id"], sha, command, output, passed, source),
        ).lastrowid
        change(
            db,
            "tested",
            result=evidence,
            details={
                "sha": sha,
                "source": source,
                "passed": passed,
                "evidence": evidence,
            },
        )
    if not passed:
        raise Problem(f"{output}\nChecks failed. Evidence #{evidence} saved.")
    return f"{output}\nPASS · Evidence #{evidence} at {sha}"


def submit(db):
    with write(db):
        t = current(db, "running", "paused")
        ensure_stopped(t)
        require(
            t["source"] != "ssh" or t["state"] == "paused",
            "Confirm remote stop before submission.",
        )
        require(
            t["checkpoint"] and t["checkpoint"] != t["base"],
            "Push and checkpoint a change first.",
        )
        require(
            db.execute(
                "SELECT 1 FROM checks WHERE id=? AND plan=? AND passed=1 AND sha=?",
                (t["result"], t["id"], t["checkpoint"]),
            ).fetchone(),
            "Passing checks required on the current checkpoint.",
        )
        sha = git.verify(config(db), t)
        change(
            db, "submitted", state="submitted", details={"sha": sha, "run": t["run"]}
        )
    return f"Submitted {sha} for review."


def review(db, args):
    with write(db):
        t = current(db, "submitted")
        cfg = config(db)
        sha = git.verify(cfg, t)
        if args.file:
            require(
                args.sha == sha, "Import a review for the exact checkpoint with --sha."
            )
            report = text_file(args.file)
            author = "operator"
        else:
            checks = dict(
                db.execute("SELECT * FROM checks WHERE id=?", (t["result"],)).fetchone()
            )
            accounts.verify_manager(db)
            report = providers.review(
                cfg["repo"], brief(db), git.delta(cfg, t), checks, args.model
            )
            author = "M01 / " + (args.model or "Codex default")
        verdict = report.partition("\n")[0].strip()
        require(
            verdict in ("PASS", "CHANGES") and report.partition("\n")[2].strip(),
            "Review must begin with PASS or CHANGES on its own line, then findings.",
        )
        git.verify(cfg, t)
        change(
            db,
            "reviewed",
            review=report,
            verdict=verdict,
            state="reviewed" if verdict == "PASS" else "changes",
            details={"sha": sha, "author": author, "report": report},
        )
    return f"{author} · {sha}\n{report}"


def approve_merge(db, args):
    with write(db):
        t = current(db, "reviewed")
        cfg = config(db)
        sha = git.verify(cfg, t)
        require(
            sha == args.sha and args.target == cfg["target"],
            "Approval must match the reviewed SHA and target.",
        )
        change(
            db,
            "merge.approved",
            state="authorized",
            approval=sha,
            details={"sha": sha, "target": args.target},
        )
    return "Approval recorded. Merge this commit via your Git host, then run orvyn complete."


def complete(db):
    with write(db):
        t = current(db, "authorized")
        cfg = config(db)
        target = git.head(cfg, cfg["target"])
        git.ancestor(cfg, t["approval"], target)
        change(
            db,
            "completed",
            state="done",
            details={"target": target, "approved": t["approval"]},
        )
    return "Verified approved commit in the target branch."


def close_task(db, args):
    with write(db):
        t = current(
            db, "approved", "paused", "submitted", "reviewed", "authorized", "changes"
        )
        require(args.revision == t["id"], "Wrong task ID.")
        change(
            db,
            "closed",
            state="closed",
            approval=None,
            details={"reason": args.reason},
        )
    return "Closed without marking the task complete."


def status(db):
    cfg = config(db)
    t = latest(db)
    running = online(db)
    hold = bool(
        cfg["recovery"]
        or (cfg["lease"] and not running)
        or (t and t["state"] == "launching")
    )
    data = {
        "online": running,
        "recovery": hold,
        "repo": cfg["repo"],
        "target": cfg["target"],
        "mode": "relay",
        "task": dict(t) if t else None,
    }
    if t and t["state"] == "offered":
        pending = db.execute(
            "SELECT worker,branch,model,start_sha FROM offers WHERE state='pending' AND plan=?",
            (t["id"],),
        ).fetchone()
        if pending:
            data["relay"] = dict(pending)
    elif t and t["source"] == "ssh":
        active = db.execute(
            "SELECT branch,cloud,start_sha,note FROM offers WHERE run=?", (t["run"],)
        ).fetchone()
        if active:
            data["relay"] = dict(active)
            data["task"]["branch"] = active["branch"]
    if t and t["pane"]:
        data["pane_alive"] = providers.pane_alive(t["pane"], t["run"])
    return data
