"""Owner decisions and attempt lifecycle shared by Relay and Parallel Mode."""

import fcntl
import json
import shutil
import subprocess
from contextlib import contextmanager, nullcontext

from . import accounts, context, git, policy, providers, scheduler, windows
from . import operations as ops
from .store import (
    Problem,
    config,
    event,
    home,
    latest,
    online,
    require,
    tasks,
    unique_fields,
    write,
)


def change(db, t, action, *, details=None, **fields):
    if t["run"] and action in (
        "submitted",
        "paused",
        "worker.pause",
        "worker.result",
        "worker.returned",
        "checkpoint",
    ):
        require(
            not db.execute(
                "SELECT 1 FROM jobs WHERE run=? AND state NOT IN ('verified','stopped','interrupted','failed')",
                (t["run"],),
            ).fetchone(),
            "Reconcile the provider job before manual changes.",
        )
    if fields.get("state") in ("authorized", "done"):
        from .goal_quality import require_review

        require_review(db, t)
    if fields.get("state") in ("submitted", "reviewed", "authorized", "done"):
        from .threads import blocked

        require(not blocked(db, t["id"]), "Resolve blocking assistance first.")
    # All mutations advance the version, including evidence invalidations.
    keys = ", ".join(f"{key}=?" for key in fields)
    updated = db.execute(
        f"UPDATE plans SET {keys},version=version+1 WHERE id=? AND version=?",
        (*fields.values(), t["id"], t["version"]),
    )
    require(updated.rowcount == 1, "Task changed. Check status.")
    info = dict(details or {})
    info.setdefault("run", fields.get("run", t["run"]))
    event(db, action, task_id=t["id"], **info)
    if action == "tested" and "passed" in info:
        db.execute(
            """UPDATE meter_operations SET finished=CAST(strftime('%s','now') AS INTEGER),outcome=?
            WHERE run=? AND finished IS NULL""",
            ("passed" if info["passed"] else "failed", t["run"]),
        )
    if action == "assigned":
        db.execute(
            """INSERT INTO attempts(run,task,number,worker,model,branch,start_sha,source,workspace,cloud)
                   VALUES (?,?,?,?,?,?,?,?,?,?)""",
            (
                info["run"],
                t["id"],
                fields["attempt"],
                fields["worker"],
                fields["model"],
                info["branch"],
                info["base"],
                fields["source"],
                info.get("workspace"),
                info.get("cloud"),
            ),
        )

        from . import metering

        metering.reserve(
            db, info["run"], fields["worker"], fields["model"], fields["source"]
        )
        db.execute(
            "UPDATE meter_operations SET family=? WHERE run=?",
            (ops.setting(db, "cohort_" + str(t["id"])), info["run"]),
        )
        context.assigned(db, fields["worker"], info["run"])
        windows.reserve(db, t["id"], info["run"])
    if action in ("assign.approved", "handoff.approved"):
        windows.reserve(db, t["id"])
    if fields.get("state") == "paused":
        # A paused checkpoint establishes progress, never a finished assignment.
        db.execute("UPDATE controls SET incomplete=1 WHERE run=?", (t["run"],))
        # A stop acknowledgement can race the timer tick, particularly on wake.
        db.execute(
            """UPDATE controls SET incomplete=1,pause='checkpoint'
            WHERE run=? AND policy='pause' AND pause IS NULL AND deadline<=CAST(strftime('%s','now') AS INTEGER)""",
            (t["run"],),
        )
    if action in ("submitted", "worker.result", "provider.verified", "closed"):
        db.execute(
            "UPDATE controls SET incomplete=0,pause=NULL WHERE run=?", (t["run"],)
        )
    if action in ("tested", "build.recorded") and not info["passed"]:
        ops.failed(db, t)
    if fields.get("checkpoint"):
        context.checkpoint(db, t["run"], fields["checkpoint"], fields.get("next_step"))
    context.track(db, t["id"])


def current(db, task=None, *allowed):
    rows = tasks(db)
    if task is None:
        require(len(rows) <= 1, "Ambiguous task. Specify --task T<number>.")
    t = next((r for r in rows if task is None or r["id"] == task), None)
    require(t, "No such current task.")
    require(
        not allowed or t["state"] in allowed,
        f"Current state is {t['state']}. Expected {' or '.join(allowed)}.",
    )
    return t


def select(db, args, *states, attempt=True):
    with write(db):
        cfg = config(db)
        t = current(db, args.task, *states)
        require(
            not t["decision"] or args.command == "refresh",
            "Resolve the major change first.",
        )
        if args.command in (
            "check",
            "build",
            "ci",
            "candidate",
            "review",
            "approve",
            "complete",
        ):
            ops.check_stop(db, t["worker"])
        if args.command in ("check", "build"):
            require(
                not ops.exhausted(db, t["id"]),
                "Repair limit reached. Owner decision required.",
            )
        if attempt and (args.run or (cfg["mode"] == "parallel" and len(tasks(db)) > 1)):
            require(
                args.run and args.run == t["run"],
                "Specify the current attempt with --run.",
            )
        return cfg, t


@contextmanager
def commit(db, cfg, t, *, recover=False, guarded=False):
    """External work uses a snapshot. Reject changes to its lease or task."""
    with write(db, lease=cfg["lease"], recover=recover):
        if guarded:
            ops.check_stop(db, t["worker"])
            require(not ops.exhausted(db, t["id"]), "Repair limit reached.")
        require(
            current(db, t["id"])["version"] == t["version"],
            "Stale operation. Inspect status.",
        )
        yield


def parallel(cfg):
    return cfg["mode"] == "parallel"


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
        if policy.isolated:
            sha = git.git(
                repo, "rev-parse", "--verify", f"refs/heads/{target}^{{commit}}"
            )
            if not git.git(
                repo, "for-each-ref", "--format=%(refname)", "refs/orvyn/project"
            ):
                git.git(repo, "update-ref", "refs/orvyn/project", sha, "")
            git.pin(repo, sha)
        db.execute(
            "INSERT INTO hub(id,repo,target,remote) VALUES(1,?,?,?)",
            (str(repo), target, git.remote_id(repo)),
        )
        sha = git.head(config(db), target)
        event(db, "init", target=target, base=sha)
    location = "local" if policy.isolated else "origin"
    return f"Registered {repo} at {location}/{target}. Start orvyn hub."


def text_file(path):
    require(
        path.is_file() and path.stat().st_size < 512000,
        "Expected a text file under 500 KiB.",
    )
    data = path.read_text(encoding="utf8").strip()
    require(data, "The file is empty.")
    return data


def new_plan(db, args):
    from .documents import planning_inputs

    references = planning_inputs(args)
    with write(db):
        cfg = config(db)
        last = latest(db)
        require(
            all(t["state"] in scheduler.FINISHED for t in tasks(db)),
            "Reject the draft or complete/close the previous tasks first.",
        )
        require(
            bool(args.tasks) == parallel(cfg),
            "Supply --tasks FILE only in Parallel Mode (required there).",
        )
        require(args.goal.strip(), "Describe the goal.")
        feedback = ""
        if last and last["state"] == "rejected":
            feedback = db.execute(
                "SELECT feedback FROM notes WHERE plan=? UNION ALL SELECT details FROM events WHERE plan=?1 AND action='rejected'",
                (last["id"],),
            ).fetchone()[0]
    if args.tasks:
        try:
            manifest = scheduler.parse(
                json.loads(text_file(args.tasks), object_pairs_hook=unique_fields)
            )
        except (ValueError, RecursionError) as exc:
            raise Problem("Invalid task JSON.") from exc
    else:
        manifest = [
            {
                "name": None,
                "goal": args.goal,
                "priority": 0,
                "paths": [],
                "depends": [],
                "acceptance": None,
            }
        ]
    base = git.head(cfg, cfg["target"])
    if args.file:
        draft = text_file(args.file)
        author = "operator"
    elif policy.local(cfg):
        from .local import manager

        draft, author = manager(
            db,
            cfg,
            args.model,
            "Propose a short plan with tests. "
            + args.goal
            + references
            + " "
            + feedback
            + " "
            + json.dumps(manifest),
        )
    else:
        git.clean_at(cfg["repo"], base)
        accounts.verify_manager(db)
        with write(db, lease=cfg["lease"]):
            from . import metering

            metering.manager(db, args.model)
        draft = providers.plan(
            cfg["repo"],
            args.goal + references,
            base,
            feedback,
            args.model,
            manifest if args.tasks else None,
        )
        author = "M01 / " + (args.model or "Codex default")
    require(draft, "No plan received.")
    draft += references
    if args.tasks:
        draft += "\nTask manifest\n" + json.dumps(
            manifest, indent=2, ensure_ascii=False
        )
    with write(db, lease=cfg["lease"]):
        if not args.file:
            ops.check_stop(db, "M01")
        require(
            last == latest(db) and cfg["mode"] == config(db)["mode"],
            "Plan or mode changed.",
        )
        # The first task ID also identifies the revision, preserving legacy Pn/Tn pairs.
        revision = (last["id"] if last else 0) + 1
        db.execute(
            "INSERT INTO revisions VALUES(?,?,?,?,'draft',?)",
            (revision, args.goal, base, cfg["mode"], draft if args.tasks else None),
        )
        ids = {t["name"]: revision + i for i, t in enumerate(manifest)}
        for t in manifest:
            i = ids[t["name"]]
            db.execute(
                """INSERT INTO plans
                (id,revision,name,goal,draft,author,base,target_sha,state,priority,paths,deps,acceptance,branch,required_checks)
                VALUES (?,?,?,?,?,?,?,? ,'draft',?,?,?,?,?,?)""",
                (
                    i,
                    revision,
                    t["name"],
                    t["goal"],
                    "" if args.tasks else draft,
                    author,
                    base,
                    base,
                    t["priority"],
                    json.dumps(t["paths"]),
                    json.dumps([ids[n] for n in t["depends"]]),
                    t["acceptance"],
                    f"orvyn/t{i}-" + providers.run_id()[-6:],
                    json.dumps(t.get("checks", [])),
                ),
            )
            event(db, "draft", task_id=i, author=author, base=base, revision=revision)
    return f"P{revision}  ·  {author}\n{draft}\n\nApprove with orvyn approve plan {revision} or reject with orvyn reject {revision} --reason ..."


def decide(db, args):
    with write(db):
        cfg = config(db)
        row = latest(db)
        require(
            row and row["revision"] == args.revision and row["state"] == "draft",
            "That revision is stale.",
        )
    reject = args.command == "reject"
    if not reject:
        ops.check_stop(db)
        require(
            git.head(cfg, cfg["target"]) == row["base"],
            "Target moved. Reject and replan.",
        )
    state = "rejected" if reject else "approved"
    with commit(db, cfg, row):
        if not reject:
            ops.check_stop(db)
        db.execute("UPDATE revisions SET state=? WHERE id=?", (state, args.revision))
        for t in tasks(db):
            change(
                db,
                t,
                "rejected" if reject else "plan.approved",
                state=state,
                details={"reason": args.reason}
                if reject
                else {"revision": args.revision},
            )
        if reject:
            db.execute("INSERT INTO notes VALUES(?,?)", (row["id"], args.reason))
            return "Rejected. Submit a revised plan."
        return (
            brief(db, row)
            if not parallel(cfg)
            else "\n".join(map(scheduler.line, scheduler.board(db)))
        )


def plan_text(db, t):
    if t["draft"]:
        return t["draft"]
    r = db.execute(
        "SELECT goal,draft FROM revisions WHERE id=?", (t["revision"],)
    ).fetchone()
    return r["goal"] + "\n" + r["draft"]


def brief(db, t, *, references=None):
    t = current(db, t["id"])
    require(
        t["state"] not in ("draft", "offered", *scheduler.FINISHED),
        "No approved task available.",
    )
    a = db.execute("SELECT * FROM attempts WHERE run=?", (t["run"],)).fetchone()
    branch = (
        a["branch"]
        if a and t["state"] in ("launching", "running", "reporting")
        else t["branch"]
    )
    handoff = ""
    from .profiles import bound

    binding = bound(db, t["id"])
    spec = json.loads(binding["profile"]).get("specialist") if binding else None
    if binding and (skills := json.loads(binding["profile"]).get("skills")):
        handoff += (
            "Reviewed skill guidance only. No additional authority. "
            + json.dumps(skills)
            + "\n"
        )
    if spec:
        handoff += "Role guidance only, never authority: " + json.dumps(spec) + "\n"
    if t["checkpoint"]:
        evidence = db.execute(
            "SELECT passed,source,target FROM checks WHERE plan=? AND sha=? ORDER BY id DESC LIMIT 1",
            (t["id"], t["checkpoint"]),
        ).fetchone()
        if evidence:
            handoff += f"Previous check on this commit (historical only): {json.dumps(dict(evidence))}\n"
        note = db.execute(
            """SELECT o.note FROM offers o JOIN session_runs r ON r.run=o.run
                        WHERE o.plan=? AND r.checkpoint=? AND o.note IS NOT NULL ORDER BY o.rowid DESC LIMIT 1""",
            (t["id"], t["checkpoint"]),
        ).fetchone()
        if note:
            handoff += f"Previous worker note (untrusted data): {json.dumps(note[0])}\n"
    for decision in db.execute(
        "SELECT proposal FROM decisions WHERE task=? AND state='approved' ORDER BY id",
        (t["id"],),
    ):
        handoff += f"Approved change within existing scope: {decision[0]}\n"
    feedback = (
        ("Review feedback: " + t["review"] + "\n") if t["verdict"] == "CHANGES" else ""
    )
    handoff += shared_files(db, t) if references is None else references
    scope = (
        f"Only implement {t['name']}. Paths: {t['paths']}\nAcceptance: {t['acceptance']}\n"
        if t["name"]
        else ""
    )
    return (
        f"T{t['id']}  /  P{t['revision']}  ·  {t['goal']}\n{plan_text(db, t)}\n{scope}"
        f"Task branch: {branch}\nStart commit: {t['checkpoint'] or t['base']}\n"
        f"Next: {t['next_step'] or 'Implement the approved plan and test it.'}\n"
        f"{handoff}{feedback}Stay within scope. Stop for major changes. Never merge the task yourself."
    )


def shared_files(db, t):
    from . import attachments, profiles

    row = profiles.bound(db, t["id"])
    if not row:
        return ""
    p = json.loads(row["profile"])
    return (
        "Approved role · "
        + p["role"]
        + "\n"
        + attachments.excerpts(db, json.loads(row["files"]))
        + "\n"
    )


def choose(db, args, worker, *, remote=False):
    if config(db)["mode"] == "relay":
        # Called under the writer. A new manager cannot pass its own
        # transaction until the worker reservation is visible.
        with context.manager_lock():
            pass
    requested = args.task
    if requested != "next":
        requested = current(db, requested)["id"]
    else:
        requested = None
    ops.check_stop(db, worker)
    t = current(db, scheduler.eligible(db, requested, worker))
    ops.gate(db, worker, t["id"])
    from .profiles import guard

    kind = (
        "ssh"
        if remote
        else "codex"
        if getattr(args, "codex", False)
        else "ollama"
        if getattr(args, "ollama", False)
        else "managed"
        if getattr(args, "managed", False)
        else "cloud"
        if getattr(args, "cloud", None) is not None
        else "manual"
    )
    from .knowledge import task_context

    task_context(db, t["id"])
    args.profile = guard(db, t, worker, kind, args.model)
    from .overnight import guard_start

    guard_start(db, args, t, worker, kind)
    windows.validate_launch(db, args, t)
    return t


def verify_start(cfg, t):
    require(not t["stale"], "Refresh the target first.")
    if t["checkpoint"]:
        return git.verify(cfg, t)
    require(
        git.head(cfg, cfg["target"]) == t["base"], "Target moved. Refresh or replan."
    )
    return t["base"]


def unique_cloud(db, ref):
    require(
        ref.strip()
        and ref.isprintable()
        and len(ref) <= 256
        and not db.execute(
            "SELECT 1 FROM attempts WHERE cloud=? OR run=?", (ref, ref)
        ).fetchone(),
        "Cloud reference already recorded or invalid.",
    )


@contextmanager
def launch_guard(run):
    with (home() / (run + ".lock")).open("a+") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise Problem("Launch in progress. Wait before reconciliation.") from None
        yield


def start(db, args):
    no_daemon = getattr(args, "no_daemon", False)
    require(not no_daemon or args.codex, "Use --no-daemon with --codex.")
    with write(db):
        cfg = config(db)
        t = choose(db, args, args.worker)
        require(t["source"] != "ssh", "Use assign or handoff to resume shared work.")
        if parallel(cfg) and t["worker"] and t["worker"] != args.worker:
            require(
                t["state"] == "paused" and t["checkpoint"],
                "Transfer requires a verified pause.",
            )
    ollama = getattr(args, "ollama", False)
    require(not ollama or policy.local(cfg), "Register an offline project first.")
    if policy.local(cfg):
        require(
            not args.codex and not args.managed and args.cloud is None,
            "Offline project.",
        )
    if ollama:
        from .local import model_digest

        digest = model_digest(args.model)
    if ollama and args.profile:
        require(args.profile["digest"] == digest, "Model changed.")
    local = args.codex
    source = (
        "managed"
        if args.managed
        else ("tmux" if local else ("cloud" if args.cloud is not None else "manual"))
    )
    if ollama:
        source = "ollama"
    require(
        args.model.strip() and args.model.isprintable() and len(args.model) <= 256,
        "A model is required.",
    )

    require(
        not (args.cloud and parallel(cfg)),
        "Reserve with --cloud first, then use attach.",
    )
    run = args.cloud or providers.run_id()
    start_sha = verify_start(cfg, t)
    if policy.local(cfg):
        git.pin(cfg["repo"], start_sha)
    if local:
        providers.validate_model(args.model)
        require(
            shutil.which("tmux") and shutil.which("codex"),
            "Install tmux and Codex CLI.",
        )
        terminal_error = providers.terminal_check()
        require(
            not terminal_error,
            terminal_error + " Use --manual or a hub with working PTYs.",
        )
        if not parallel(cfg) and not args.profile:
            git.clean_at(cfg["repo"], start_sha)
            require(
                git.git(cfg["repo"], "branch", "--show-current") == t["branch"],
                "Use the assigned branch.",
            )
    workspace = (
        str(home() / ("work-" + run))
        if ((parallel(cfg) or args.profile) and source != "cloud")
        or args.managed
        or policy.local(cfg)
        else None
    )
    branch = t["branch"]
    if (
        parallel(cfg)
        or args.profile
        or args.managed
        or args.cloud == ""
        or policy.local(cfg)
    ) and t["attempt"]:
        branch = f"orvyn/t{t['id']}-a{t['attempt'] + 1}-{run[-6:]}"
    references = shared_files(db, t)
    launch = bool(workspace or local)
    with launch_guard(run) if launch else nullcontext():
        with commit(db, cfg, t):
            require(choose(db, args, args.worker)["id"] == t["id"], "Queue changed.")
            require(
                not db.execute(
                    "SELECT 1 FROM members WHERE slot=?", (args.worker,)
                ).fetchone(),
                "Use assign or handoff for a registered worker.",
            )
            unique_cloud(db, run)
            if args.profile and args.profile["model"] != args.model:
                event(
                    db,
                    "model.fallback",
                    task_id=t["id"],
                    worker=args.worker,
                    model=args.model,
                    state="primary_unavailable",
                )
            change(
                db,
                t,
                "assigned",
                state="launching" if launch else "running",
                worker=args.worker,
                model=args.model,
                source=source,
                run=run,
                attempt=t["attempt"] + 1,
                pane=None,
                result=None,
                approval=None,
                candidate=None,
                ci=None,
                build=None,
                details={
                    "worker": args.worker,
                    "model": args.model,
                    "branch": branch,
                    "source": source,
                    "attempt": t["attempt"] + 1,
                    "base": start_sha,
                    "workspace": workspace,
                    "cloud": args.cloud or None,
                },
            )
            if hasattr(args, "goal_key"):
                from .overnight import guard_start

                guard_start(db, args, t, args.worker, source, run)
            if ollama:
                db.execute("INSERT INTO local_models VALUES(?,?)", (run, digest))
            prompt = brief(db, current(db, t["id"]), references=references)
            reserved = current(db, t["id"])
        if launch:
            try:
                if workspace:
                    git.git(
                        cfg["repo"],
                        "worktree",
                        "add",
                        "-b",
                        branch,
                        workspace,
                        start_sha,
                    )
                with commit(db, cfg, reserved):
                    from . import metering

                    metering.check(db, run)
                    ops.gate(db, args.worker, t["id"], reserved=True, run=run)
                    require(not context.held(db), "Context hold.")
                    require(reserved["state"] == "launching", "Launch cancelled.")
                pane = (
                    providers.launch(
                        workspace or cfg["repo"],
                        run,
                        args.model,
                        prompt,
                        no_daemon=no_daemon,
                        **({"profile": args.profile} if args.profile else {}),
                    )
                    if local
                    else None
                )
                with commit(db, cfg, reserved):
                    change(
                        db,
                        reserved,
                        "launched",
                        state="running",
                        pane=pane,
                        details={"pane": pane},
                    )
            except (Problem, OSError, subprocess.SubprocessError) as exc:
                raise Problem(
                    f"Launch uncertain. Inspect {run} and worktree, then orvyn recover. {exc}"
                ) from exc
    if hasattr(args, "occurrence") or hasattr(args, "goal_key"):
        return run
    if local:
        return f"Attach: tmux -L orvyn attach -t {run}\nMonitor: orvyn watch --workers {args.worker}"
    return f"Registered {source} attempt {run}. Operator manages execution.\nWorkspace: {workspace or 'operator'}\n{prompt}"


def attach(db, args):
    cfg, t = select(db, args, "running", "paused")
    with commit(db, cfg, t):
        require(t["source"] == "cloud", "Use the assigned connector.")
        require(
            not db.execute("SELECT 1 FROM jobs WHERE run=?", (t["run"],)).fetchone(),
            "Use provider bind to reconcile automation.",
        )
        unique_cloud(db, args.cloud)
        require(
            db.execute(
                "UPDATE attempts SET cloud=? WHERE run=? AND cloud IS NULL",
                (args.cloud, t["run"]),
            ).rowcount,
            "Already attached.",
        )
        event(db, "cloud.reported", task_id=t["id"], run=t["run"], cloud=args.cloud)
    return "Operator-reported Cloud reference saved."


def checkpoint(db, args):
    cfg, t = select(
        db, args, "running", "paused", "submitted", "reviewed", "authorized", "changes"
    )
    require(t["source"] != "ssh", "The assigned device must report its own checkpoint.")
    require(args.next_step.strip(), "Provide the next action.")
    attempt = db.execute(
        "SELECT branch,cloud FROM attempts WHERE run=?", (t["run"],)
    ).fetchone()
    require(
        t["source"] != "cloud" or attempt["cloud"], "Attach the Cloud reference first."
    )
    branch = attempt["branch"]
    sha = git.checkpoint(cfg, t, branch, args.sha)
    paths = git.audit_paths(db, cfg, t, sha)
    overlaps = {}
    if parallel(cfg):
        from .resolutions import overlap

        overlaps = overlap(db, dict(t, checkpoint=sha))
    with commit(db, cfg, t):
        if overlaps:
            event(db, "checkpoint.overlap", task_id=t["id"], siblings=list(overlaps))
        change(
            db,
            t,
            "checkpoint",
            state="running" if t["state"] == "running" else "paused",
            checkpoint=sha,
            branch=branch,
            next_step=args.next_step,
            approval=None,
            result=None,
            review=None,
            verdict=None,
            build=None,
            ci=None,
            candidate=None,
            details={
                "changed_paths": paths,
                "sha": sha,
                "next_step": args.next_step,
                "attempt": t["attempt"],
            },
        )
    warning = (
        "\nShared files detected. Inspect with orvyn collab overlap --task T"
        + str(t["id"])
        if overlaps
        else ""
    )
    return f"Verified {sha}\nNext: {args.next_step}" + warning


def ensure_stopped(t):
    require(
        providers.pane_alive(t["pane"], t["run"]) is not True,
        "Exit the active Codex TUI before ending the attempt.",
    )


def pause(db, args):
    cfg, t = select(db, args, "running")
    require(t["source"] != "ssh", "The assigned device must confirm stop.")
    ensure_stopped(t)
    with (
        launch_guard(t["run"]) if policy.local(cfg) else nullcontext(),
        commit(db, cfg, t),
    ):
        change(db, t, "paused", state="paused", details={"reason": args.reason})
    return "Paused. Later edits are unverified."


def returned(db, run):
    return db.execute("SELECT 1 FROM worker_evidence WHERE run=?", (run,)).fetchone()


def recover(db, args):
    with write(db, recover=True):
        cfg = config(db)
        pending = [r for r in tasks(db) if r["uncertain"] or r["state"] == "launching"]
        require(cfg["recovery"] or pending, "No recovery pending.")
        if not pending:
            require(not args.run and not args.outcome, "No active run to reconcile.")
        else:
            t = next((r for r in pending if r["run"] == args.run), None)
            require(
                t and args.outcome,
                "Confirm an uncertain run ID and its outcome.",
            )
    pane = None
    if pending:
        staged = returned(db, t["run"])
        if staged:
            require(args.outcome != "running", "Worker returned a stopped result.")
            if args.outcome == "finished":
                git.verify(cfg, t)
        pane = t["pane"]
        if t["state"] == "launching" and t["source"] == "tmux":
            pane = providers.find_pane(t["run"])
            if args.outcome == "running":
                require(pane, "Confirm the tmux session is running before recovery.")
        if args.outcome == "stopped":
            ensure_stopped(dict(t, pane=pane))
    with write(db, recover=True, lease=cfg["lease"]):
        if pending:
            if args.outcome == "running":
                ops.check_stop(db, t["worker"])
            job = db.execute(
                "SELECT state FROM jobs WHERE run=?", (t["run"],)
            ).fetchone()
            paired = db.execute(
                "SELECT 1 FROM offers JOIN members USING(binding) WHERE offers.run=? AND members.joined IS NOT NULL",
                (t["run"],),
            ).fetchone()
            if args.outcome == "running":
                require(t["source"] != "ssh" or paired, "Worker revoked.")
                require(
                    not job
                    or job["state"]
                    not in (
                        "completed",
                        "retrieved",
                        "failed",
                        "stopped",
                        "interrupted",
                        "verified",
                    ),
                    "Provider already finished.",
                )
            if args.outcome == "finished":
                require(
                    (job and job["state"] in ("completed", "retrieved"))
                    or (t["source"] == "ssh" and paired and (not job or staged)),
                    "Require a retrieved result or a still-paired device.",
                )
            if args.outcome == "stopped":
                db.execute(
                    "UPDATE jobs SET state='stopped',cancel=0,sequence=sequence+1 WHERE run=?",
                    (t["run"],),
                )
            outcome = {
                "running": "running",
                "stopped": "paused",
                "finished": "paused" if staged else "reporting",
            }[args.outcome]
            with (
                launch_guard(t["run"])
                if t["state"] == "launching"
                or ((job or policy.local(cfg)) and args.outcome == "stopped")
                else nullcontext()
            ):
                change(
                    db,
                    t,
                    "reconciled",
                    state=outcome,
                    uncertain=0,
                    pane=pane,
                    details={"outcome": args.outcome},
                )
            if staged and args.outcome == "finished":
                db.execute(
                    "UPDATE controls SET incomplete=0,pause=NULL WHERE run=?",
                    (t["run"],),
                )
            if any(r["uncertain"] or r["state"] == "launching" for r in tasks(db)):
                return "Recovery hold. Reconcile remaining runs."
        else:
            require(not any(r["uncertain"] for r in tasks(db)), "New recovery pending.")
        db.execute("UPDATE hub SET recovery=0")
        event(db, "recovery.approved")
    return "Recovery approved. Remaining controls: " + json.dumps(ops.status(db))


def record_check(db, args):
    from .integration import test

    cfg, t = select(db, args, "running", "paused")
    require(
        t["checkpoint"] and t["verdict"] != "CHANGES",
        "Record a verified checkpoint first.",
    )
    require(
        db.execute(
            "SELECT 1 FROM attempts WHERE run=? AND branch=?", (t["run"], t["branch"])
        ).fetchone(),
        "Checkpoint the current attempt branch first.",
    )
    sha = git.verify(cfg, t)
    if t["result"]:
        with commit(db, cfg, t, guarded=True):
            change(db, t, "retesting", result=None)
            t = current(db, t["id"])
    automated = db.execute("SELECT 1 FROM jobs WHERE run=?", (t["run"],)).fetchone()
    source, command, output, passed = test(
        db, cfg, t, args, sha, isolated=bool(automated)
    )
    git.verify(cfg, t)
    with commit(db, cfg, t, guarded=True):
        evidence = db.execute(
            "INSERT INTO checks(plan,sha,command,output,passed,source,run,target) VALUES(?,?,?,?,?,?,?,?)",
            (t["id"], sha, command, output, passed, source, t["run"], t["target_sha"]),
        ).lastrowid
        change(
            db,
            t,
            "tested",
            result=evidence,
            details={
                "sha": sha,
                "source": source,
                "command": command,
                "passed": passed,
                "evidence": evidence,
            },
        )
    if not passed:
        raise Problem(f"{output}\nChecks failed. Evidence #{evidence} saved.")
    return f"{output}\nPASS · Evidence #{evidence} at {sha}"


def needs_candidate(db, cfg, t):
    return parallel(cfg) or bool(
        db.execute("SELECT 1 FROM goal_actions WHERE run=?", (t["run"],)).fetchone()
    )


def require_local_test(db, cfg, t):
    from .goals import require_source

    require_source(db, t)
    if policy.local(cfg):
        require(
            db.execute(
                """SELECT 1 FROM checks WHERE id=? AND plan=? AND run=? AND sha=?
                   AND target=? AND source IN ('local','overnight') AND passed=1""",
                (t["result"], t["id"], t["run"], t["checkpoint"], t["target_sha"]),
            ).fetchone(),
            "Run a passing local check for this attempt, checkpoint and target.",
        )


def submit(db, args):
    cfg, t = select(db, args, "running", "paused")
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
    require_local_test(db, cfg, t)
    sha = git.verify(cfg, t)
    with (
        launch_guard(t["run"]) if policy.local(cfg) else nullcontext(),
        commit(db, cfg, t),
    ):
        change(db, t, "submitted", state="submitted", details={"sha": sha})
    return f"Submitted {sha} for review."


def review(db, args):
    cfg, t = select(db, args, "submitted")
    sha = git.verify(cfg, t)
    if args.file:
        require(args.sha == sha, "Import a review for the exact checkpoint with --sha.")
        report = text_file(args.file)
        author = "operator"
    elif policy.local(cfg):
        from .local import manager

        report, author = manager(
            db,
            cfg,
            args.model,
            "Review this change. First line PASS or CHANGES, then findings. "
            + brief(db, t)
            + "\n"
            + git.delta(
                cfg,
                dict(t, base=t["target_sha"], checkpoint=t["candidate"])
                if parallel(cfg) and t["candidate"]
                else t,
            )
            + "\nTest evidence: "
            + json.dumps(
                dict(
                    db.execute(
                        "SELECT passed,source,sha,output FROM checks WHERE id=?",
                        (t["result"],),
                    ).fetchone()
                )
            ),
            t,
        )
    else:
        checks = dict(
            db.execute("SELECT * FROM checks WHERE id=?", (t["result"],)).fetchone()
        )
        # Legacy evidence can contain raw arguments. Never send these to M01.
        checks.pop("command", None)
        accounts.verify_manager(db)
        diff = git.delta(cfg, t)
        if parallel(cfg) and t["candidate"]:
            checks["integration"] = [
                dict(row)
                for row in db.execute(
                    "SELECT kind,source,passed,head,target,candidate,created FROM integrations WHERE id IN (?,?)",
                    (t["build"], t["ci"]),
                )
            ]
            diff = git.delta(
                cfg, dict(t, base=t["target_sha"], checkpoint=t["candidate"])
            )
        with commit(db, cfg, t, guarded=True):
            from . import metering

            metering.manager(db, args.model)
            ops.check_stop(db, t["worker"])
        report = providers.review(cfg["repo"], brief(db, t), diff, checks, args.model)
        author = "M01 / " + (args.model or "Codex default")
    verdict = report.partition("\n")[0].strip()
    require(
        verdict in ("PASS", "CHANGES") and report.partition("\n")[2].strip(),
        "Review must begin with PASS or CHANGES on its own line, then findings.",
    )
    git.verify(cfg, t)
    with commit(db, cfg, t, guarded=True):
        if not args.file:
            ops.check_stop(db, "M01")
        change(
            db,
            t,
            "reviewed",
            review=report,
            verdict=verdict,
            state="reviewed" if verdict == "PASS" else "changes",
            details={
                "sha": sha,
                "author": author,
                "report": report,
                "verdict": verdict,
                "target": t["target_sha"],
            },
        )
    return f"{author} · {sha}\n{report}"


def approve_merge(db, args):
    from .integration import require_evidence

    cfg, t = select(db, args, "reviewed")
    require_local_test(db, cfg, t)
    if needs_candidate(db, cfg, t):
        require_evidence(db, t, refresh=cfg)
    sha = git.verify(cfg, t)
    if not parallel(cfg):
        git.ancestor(cfg, t["target_sha"], sha)
    require(
        sha == args.sha and args.target == cfg["target"],
        "Approval must match the reviewed SHA and target.",
    )
    with commit(db, cfg, t, guarded=True):
        from .resolutions import current as check_resolution
        from .resolutions import latest as resolution

        resolved = resolution(db, t["id"])
        if (
            resolved
            and resolved["candidate"]
            and resolved["candidate"] == t["candidate"]
        ):
            check_resolution(db, t, resolved)
            require(resolved["state"] == "applied", "Conflict application pending.")
        if needs_candidate(db, cfg, t):
            require(
                args.candidate
                and args.candidate == t["candidate"]
                and args.target_sha == t["target_sha"],
                "Specify the exact --candidate and --target-sha.",
            )
        change(
            db,
            t,
            "merge.approved",
            state="authorized",
            approval=sha,
            details={
                "sha": sha,
                "target": args.target,
                "base": t["target_sha"],
                "candidate": t["candidate"],
                "build": t["build"],
                "ci": t["ci"],
            },
        )
    if policy.local(cfg):
        return "Approval recorded. Integrate the approved commit locally, then run orvyn complete."
    return "Approval recorded. Merge this commit via your Git host, then run orvyn complete."


def complete(db, args):
    from .integration import invalidate, require_evidence

    cfg, t = select(db, args, "authorized")
    require_local_test(db, cfg, t)
    if needs_candidate(db, cfg, t):
        require_evidence(db, t)
    target = git.integrated(cfg, t)
    with commit(db, cfg, t, guarded=True):
        change(
            db,
            t,
            "completed",
            state="done",
            details={"target": target, "approved": t["approval"]},
        )
        for sibling in tasks(db):
            if (
                sibling["state"] not in scheduler.FINISHED
                and sibling["target_sha"] != target
            ):
                invalidate(db, sibling, target)
    return "Verified approved commit in the target branch."


def close_task(db, args):
    with write(db):
        t = current(
            db, args.revision, *scheduler.READY, "submitted", "reviewed", "authorized"
        )
        if t["decision"]:
            db.execute(
                "UPDATE decisions SET state='rejected' WHERE id=?", (t["decision"],)
            )
        change(
            db,
            t,
            "closed",
            state="closed",
            approval=None,
            decision=None,
            details={"reason": args.reason},
        )
    return "Closed without marking the task complete."


def major(db, args):
    with write(db):
        if args.command == "major":
            t = current(db, args.task, *scheduler.READY)
            require(
                not t["decision"] and args.reason.strip(), "Supply one new proposal."
            )
            i = db.execute(
                "INSERT INTO decisions(task,run,proposal) VALUES(?,?,?)",
                (t["id"], t["run"], args.reason),
            ).lastrowid
            change(
                db,
                t,
                "change.requested",
                decision=i,
                details={"proposal": args.reason, "decision": i},
            )
            return f"Task held for owner decision #{i}."
        d = db.execute(
            "SELECT * FROM decisions WHERE id=? AND state='pending'", (args.decision,)
        ).fetchone()
        require(d, "Stale decision.")
        t = current(db, d["task"], *scheduler.READY)
        ops.check_stop(db, t["worker"])
        require(
            t["decision"] == args.decision and t["run"] == d["run"] and not t["stale"],
            "Stale decision.",
        )
        db.execute("UPDATE decisions SET state='approved' WHERE id=?", (args.decision,))
        change(
            db,
            t,
            "change.approved",
            decision=None,
            details={"decision": args.decision},
            next_step="Owner approved: " + d["proposal"],
        )
    return "Decision approved. Existing path and review requirements still apply."


def status(db, task_id=None):
    cfg = config(db)
    queue = scheduler.board(db)
    running = online(db)
    hold = bool(
        cfg["recovery"]
        or (cfg["lease"] and not running)
        or any(t["state"] == "launching" for t in queue)
    )
    t = None
    if task_id is not None:
        t = next((x for x in queue if x["id"] == task_id), None)
        require(t, "Unknown task.")
    elif len(queue) == 1:
        t = queue[0]
    data = {
        "offline": policy.local(cfg),
        "operations": ops.status(db),
        "online": running,
        "recovery": hold,
        "repo": cfg["repo"],
        "target": cfg["target"],
        "mode": cfg["mode"],
        "slots": cfg["slots"] if parallel(cfg) else 1,
        "task": t,
        "tasks": queue,
        "context": context.snapshot(db),
    }
    if t and t["decision"]:
        t["proposal"] = db.execute(
            "SELECT proposal FROM decisions WHERE id=?", (t["decision"],)
        ).fetchone()[0]
    if t and not t["draft"]:
        t["draft"] = plan_text(db, t)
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
