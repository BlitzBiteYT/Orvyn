"""Single-use provider requests. Only the controller of an attempt runs its CLI."""

import json
import re
import subprocess
import time
from contextlib import nullcontext

from . import accounts, cloud, context, git, workflow
from .store import Problem, config, event, require, write


def worker_options(sub):
    for action in ("cloud", "bind", "sync"):
        p = sub.add_parser(action)
        p.add_argument("run")
        p.add_argument("--workspace", required=True)
        if action == "cloud":
            p.add_argument("--env", required=True)
            p.add_argument(
                "--confirm-environment",
                required=True,
                action="store_true",
                help="Confirm the Cloud environment is isolated and bound to this project",
            )
        if action == "bind":
            p.add_argument("--cloud", required=True)
        else:
            p.add_argument(
                "--watch",
                action="store_true",
                help="Keep monitoring until a result or manual intervention",
            )


def options(add):
    sub = add("provider", "Operate an authorized Codex assignment").add_subparsers(
        dest="action", required=True
    )
    worker_options(sub)
    p = sub.add_parser("probe")
    p.add_argument("--workspace", required=True)
    p.add_argument("--env")
    p = sub.add_parser("local")
    p.add_argument("run")
    p.add_argument("--workspace", required=True)
    p.add_argument(
        "--context-events",
        action="store_true",
        help="Enable validated per-turn context events",
    )
    for action in ("cancel", "stop"):
        p = sub.add_parser(action)
        p.add_argument("run")
        if action == "stop":
            p.add_argument("--stopped", action="store_true", required=True)
            p.add_argument("--reason", required=True)
    sub = add("context", "Session history and team context refresh").add_subparsers(
        dest="action", required=True
    )
    sub.add_parser("status")
    sub.add_parser("sync")
    slots = (*accounts.SLOTS, "M01")
    for action in ("set", "history"):
        p = sub.add_parser(action)
        p.add_argument("--worker", choices=slots)
        if action == "set":
            p.add_argument("--threshold", type=int, required=True)
            p.add_argument(
                "--warning-offset",
                type=int,
                help="Early warning in percentage points before refresh",
            )
        else:
            from .shared_cli import task_number

            p.add_argument("--task", type=task_number)
            p.add_argument("--session")
            p.add_argument("--commit")
            p.add_argument("--date", help="UTC date YYYY-MM-DD")
            p.add_argument("--search")
    for action in ("refresh", "sample"):
        p = sub.add_parser(action)
        p.add_argument("worker", choices=slots)
        p.add_argument("--session", required=True)
        if action == "sample":
            p.add_argument("--run", required=True)
            p.add_argument("--used", type=int, required=True)
            p.add_argument("--window", type=int, required=True)


def current(db, run):
    t = db.execute(
        "SELECT * FROM plans WHERE run=? AND state IN ('running','reporting')", (run,)
    ).fetchone()
    require(t, "Stale or inactive provider assignment.")
    return t


def job(db, run):
    row = db.execute(
        """SELECT j.*,a.branch,a.start_sha AS start,a.cloud,r.session,p.paths
                         FROM jobs j JOIN attempts a USING(run) JOIN session_runs r USING(run)
                         JOIN plans p ON p.id=a.task WHERE j.run=?""",
        (run,),
    ).fetchone()
    require(row, "No provider job for this attempt.")
    return dict(row)


def update(db, j, state, **fields):
    fields.update(state=state, observed=int(time.time()))
    keys = ",".join(f"{key}=?" for key in fields)
    require(
        db.execute(
            f"UPDATE jobs SET {keys},sequence=sequence+1 WHERE run=? AND sequence=?",
            (*fields.values(), j["run"], j["sequence"]),
        ).rowcount,
        "Stale provider observation. Sync again.",
    )
    t = current(db, j["run"])
    if state != j["state"] or "cancel" in fields:
        event(
            db,
            "provider.observed",
            task_id=t["id"],
            run=j["run"],
            state=state,
            cancel=fields.get("cancel", j["cancel"]),
        )
    return job(db, j["run"])


def reserve(db, t, provider, workspace, env, version):
    from . import metering
    from .operations import gate

    metering.check(db, t["run"])
    gate(db, t["worker"], t["id"], reserved=True, run=t["run"])
    require(
        not context.held(db)
        and not t["stale"]
        and not t["decision"]
        and t["state"] == "running",
        "Dispatch on hold.",
    )
    require(
        not db.execute("SELECT 1 FROM jobs WHERE run=?", (t["run"],)).fetchone(),
        "Launch already reserved. Reconcile with bind or sync. Never relaunch.",
    )
    require(
        isinstance(version, str)
        and re.fullmatch(r"codex-cli [0-9A-Za-z.+-]{1,80}", version),
        "Unknown client version.",
    )
    db.execute(
        """INSERT INTO jobs(run,provider,workspace,environment,version,state,observed)
                  VALUES(?,?,?,?,?,'launching',?)""",
        (t["run"], provider, workspace, env, version, int(time.time())),
    )
    event(db, "provider.reserved", task_id=t["id"], run=t["run"], provider=provider)
    return job(db, t["run"])


def authorize(db, binding, run, workspace):
    t = current(db, run)
    if binding is not None:
        require(
            t["source"] == "ssh"
            and db.execute(
                """SELECT 1 FROM offers o JOIN members m USING(binding)
            WHERE o.binding=? AND o.run=? AND m.slot=? AND m.role IN ('worker','reserve') AND m.joined IS NOT NULL AND m.workspace=?""",
                (binding, run, t["worker"], workspace),
            ).fetchone(),
            "Unauthorized provider request.",
        )
    else:
        require(t["source"] == "cloud", "Use the assigned device.")
    return t


def verify_tree(cfg, t, j, tree):
    """Evidence from a connector is only a proposal until origin independently matches."""
    try:
        sha = git.head(cfg, j["branch"])
    except Problem as exc:
        raise Problem(
            "Result retrieved. Check origin and publish the assigned branch before sync. "
            + str(exc)
        ) from exc
    require(
        sha != j["start"],
        "Publish the retrieved result on the assigned branch, then sync.",
    )
    git.ancestor(cfg, j["start"], sha)
    git.scope(cfg, t, t["base"], sha)
    require(
        git.git(cfg["repo"], "rev-parse", sha + "^{tree}") == tree,
        "Published tree differs from provider result.",
    )
    require(
        not t["stale"] and git.head(cfg, cfg["target"]) == t["target_sha"],
        "Target moved. Refresh before sync.",
    )
    return sha


def accept(db, t, j, sha):
    require(not j["cancel"], "Cancellation pending. Confirm the stop.")
    update(db, j, "verified")
    workflow.change(
        db,
        t,
        "provider.verified",
        state="paused",
        checkpoint=sha,
        branch=j["branch"],
        result=None,
        review=None,
        verdict=None,
        approval=None,
        build=None,
        ci=None,
        candidate=None,
        next_step="Run approved checks and request review.",
        details={"sha": sha, "tree": j["tree"]},
    )


def request(db, binding, msg):
    """Fixed SSH verbs, no executable, path, environment variables or slot from a worker."""
    from .relay import field

    action = field(msg, "action")
    run = field(msg, "run")
    workspace = field(msg, "workspace")
    require(
        action
        in ("provider-prepare", "provider-read", "provider-bind", "provider-update"),
        "Unsupported request.",
    )
    with write(db, recover=action != "provider-prepare"):
        cfg = config(db)
        t = authorize(db, binding, run, workspace)
        a = db.execute("SELECT * FROM attempts WHERE run=?", (run,)).fetchone()
        if action == "provider-prepare":
            require(
                not a["cloud"] and a["model"] == "cloud-default",
                "Cloud automation requires an unlaunched cloud-default assignment.",
            )
            env = cloud.identifier(field(msg, "env"))
        else:
            j = job(db, run)
            require(
                j["provider"] == "cloud" and j["workspace"] == workspace,
                "Provider profile mismatch.",
            )
            if action == "provider-read":
                return j
            require(
                type(msg.get("sequence")) is int and msg["sequence"] == j["sequence"],
                "Stale provider request.",
            )
            if action == "provider-bind":
                ref = cloud.identifier(field(msg, "cloud"))
                require(not a["cloud"] and j["state"] == "launching", "Already bound.")
                workflow.unique_cloud(db, ref)
                db.execute("UPDATE attempts SET cloud=? WHERE run=?", (ref, run))
                db.execute("UPDATE offers SET cloud=? WHERE run=?", (ref, run))
                return update(db, j, "submitted")
            require(j["cloud"] and j["cloud"] == field(msg, "cloud"), "Stale Cloud ID.")
            state = field(msg, "state")
            require(
                state in ("pending", "retrieved", "error", "unknown"),
                "Unknown Cloud state.",
            )
            tree = msg.get("tree")
            if state != "retrieved":
                return update(db, j, state)
            require(
                isinstance(tree, str)
                and re.fullmatch(r"[a-f0-9]{40}|[a-f0-9]{64}", tree)
                and (not j["tree"] or j["tree"] == tree),
                "Invalid or changed result tree.",
            )
            j = update(db, j, "retrieved", tree=tree)
            if cfg["recovery"] or j["cancel"]:
                return j
    if action == "provider-prepare":
        start = workflow.verify_start(cfg, t)
        require(
            start == a["start_sha"] and git.head(cfg, a["branch"]) == start,
            "Publish the assigned branch at its verified start commit before dispatch.",
        )
        with workflow.commit(db, cfg, t):
            authorize(db, binding, run, workspace)
            require(
                not db.execute(
                    "SELECT cloud FROM attempts WHERE run=?", (run,)
                ).fetchone()[0],
                "Already attached.",
            )
            j = reserve(db, t, "cloud", workspace, env, field(msg, "version"))
            j["brief"] = workflow.brief(db, t)
            return j
    sha = verify_tree(cfg, t, j, tree)
    with workflow.commit(db, cfg, t):
        authorize(db, binding, run, workspace)
        accept(db, t, j, sha)
        return job(db, run)


def connector(args, send, repo, *, owner_device=False):
    """Run on the assigned device only. All writes use a bound run and sequence."""

    def call(verb, **fields):
        return send(
            "provider-" + verb, run=args.run, workspace=args.workspace, **fields
        )

    accounts.inspect(args.workspace)
    version = cloud.version()
    if args.action == "cloud":
        cloud.probe(args.env)
        with workflow.launch_guard(args.run) if owner_device else nullcontext():
            j = call("prepare", env=args.env, version=version)
            try:
                ref = cloud.launch(args.env, j["branch"], j["brief"])
            except (OSError, Problem, UnicodeError, subprocess.SubprocessError):
                raise Problem(
                    "Launch uncertain. Inspect Cloud and bind the existing ID. Do not retry."
                ) from None
            try:
                j = call("bind", sequence=j["sequence"], cloud=ref)
            except (OSError, Problem, subprocess.SubprocessError):
                raise Problem(
                    f"Check sync before binding the existing task {ref}. Do not relaunch."
                ) from None
        if not args.watch:
            return f"Submitted {ref}. Monitor with sync."
    else:
        j = call("read")
        if args.action == "bind":
            require(
                j["version"] == version, "Client version changed. Reconcile manually."
            )
            cloud.status(args.cloud)
            call("bind", sequence=j["sequence"], cloud=args.cloud)
            return "Existing provider task linked by operator."
    require(
        j["cloud"],
        "Uncertain launch. Confirm the existing ID with bind or confirm stop.",
    )
    path = None
    while True:
        require(j["version"] == version, "Client version changed. Reconcile manually.")
        if j["cancel"]:
            return "Cancellation pending. Check the provider and confirm stop."
        # A Cloud task can change after retrieval. Never accept a cached
        # tree without re-reading the provider and checking it against the first.
        tree = None
        try:
            state = cloud.status(j["cloud"])
            if state in ("ready", "applied"):
                tree, path = cloud.retrieve(j, repo)
                state = "retrieved"
        except (Problem, OSError, subprocess.SubprocessError, UnicodeError):
            call("update", sequence=j["sequence"], cloud=j["cloud"], state="unknown")
            raise Problem(
                "Cloud observation or diff unavailable. Inspect manually or sync again."
            ) from None
        try:
            j = call(
                "update",
                sequence=j["sequence"],
                cloud=j["cloud"],
                state=state,
                tree=tree,
            )
        except Problem as exc:
            if path:
                raise Problem(f"Retrieved private patch {path}. {exc}") from exc
            raise
        if not args.watch or j["state"] != "pending":
            return f"Cloud {j['cloud']} · {j['state']}"
        time.sleep(15)
        accounts.inspect(args.workspace)
        j = call("read")


def probe(args):
    accounts.inspect(args.workspace)
    version = cloud.version()
    if args.env:
        cloud.probe(args.env)
    return json.dumps(
        {
            "version": version,
            "workspace": args.workspace,
            "cloud_discovery": "available" if args.env else "untested",
            "launch": "requires confirmed environment and assignment",
            "cloud_cancel": "manual",
        }
    )


def owner(db, args):
    from . import native

    cloud.identifier(args.run)
    if args.action in ("stop", "cancel"):
        guard = (
            workflow.launch_guard(args.run) if args.action == "stop" else nullcontext()
        )
        with guard, write(db, recover=args.action == "cancel"):
            t = current(db, args.run)
            j = job(db, args.run)
            if args.action == "cancel":
                update(db, j, j["state"], cancel=1)
                return "Cancellation requested. Wait for confirmation. Cloud cancellation requires the provider UI."
            require(args.reason.strip(), "Describe how stop was confirmed.")
            update(db, j, "stopped", cancel=0)
            workflow.change(
                db,
                t,
                "provider.stopped",
                state="paused",
                details={"reason": args.reason},
            )
            return "Owner confirmed stop. No replacement launched."
    if args.action == "local":
        return native.run(db, args)
    if args.action == "sync" and job(db, args.run)["provider"] == "app-server":
        return native.reconnect(db, args)

    def send(action, **fields):
        return request(db, None, dict(fields, action=action))

    return connector(args, send, config(db)["repo"], owner_device=True)
