"""Owner-side Codex App Server turns. Observe only the thread this process owns."""

import time
from contextlib import closing

from . import accounts, cloud, context, git, workflow
from .automation import accept, current, job, reserve, update, verify_tree
from .store import Problem, config, online, require, write


def obj(value):
    require(
        isinstance(value, dict),
        "Invalid Codex object. Inspect the turn before reconciling.",
    )
    return value


def reading(j, msg):
    """Use last per-request occupancy only with the operator's verified client opt-in."""
    p = msg.get("params")
    if (
        not isinstance(p, dict)
        or p.get("threadId") != j["thread"]
        or p.get("turnId") != j["turn"]
    ):
        return None
    u = p.get("tokenUsage")
    if not isinstance(u, dict) or not isinstance(u.get("last"), dict):
        return None
    used, window = u["last"].get("totalTokens"), u.get("modelContextWindow")
    if not (
        type(used) is int
        and type(window) is int
        and 0 < window <= 2**53
        and 0 <= used <= window
    ):
        return None
    return used, window, int(time.time())


def flush(db, j, samples):
    # During an outage keep draining the provider pipe. Store only the high
    # water mark and the most recent reading, retaining their original times.
    if not samples or not online(db):
        return
    try:
        with write(db, recover=True):
            fresh = job(db, j["run"])
            require(
                fresh["thread"] == j["thread"] and fresh["turn"] == j["turn"],
                "Turn changed.",
            )
            for used, window, observed in samples:
                context.sample(
                    db, j["run"], j["session"], used, window, "codex-last", observed
                )
    except Problem:
        if not online(db):
            return
        raise
    samples.clear()


def reserve_compaction(db, j):
    from . import metering, operations

    # This is a separate optional provider request. Losing the transport
    # must leave a durable obligation without causing an automatic retry.
    try:
        with write(db):
            fresh = job(db, j["run"])
            require(
                fresh["state"] == "running" and not fresh["cancel"], "Turn changed."
            )
            parent = db.execute(
                "SELECT * FROM meter_operations WHERE run=?", (j["run"],)
            ).fetchone()
            metering.check(db, j["run"])
            operations.gate(
                db,
                parent["worker"],
                current(db, j["run"])["id"],
                reserved=True,
                run=j["run"],
            )
            key = "compact-" + j["run"]
            metering.reserve(
                db,
                key,
                parent["worker"],
                parent["model"],
                parent["source"],
                family="compaction",
            )
            db.execute(
                "UPDATE meter_operations SET account=? WHERE run=?",
                (parent["account"], key),
            )
        return True
    except Problem:
        return False


def compact(server, thread):
    # Do not interrupt a running turn. An accepted request is not evidence of completion.
    server.deadline = time.monotonic() + 90
    events = []
    try:
        server.rpc(6, "thread/compact/start", {"threadId": thread}, events.append)
        while time.monotonic() < server.deadline:
            msg = events.pop(0) if events else server.receive(1)
            if not msg:
                continue
            p = msg.get("params", {})
            if (
                isinstance(p, dict)
                and p.get("threadId") == thread
                and msg.get("method") == "item/completed"
                and obj(p.get("item")).get("type") == "contextCompaction"
            ):
                return "completed"
    except (Problem, OSError):
        return "unavailable"
    return "unconfirmed"


def complete_turn(db, j, state, workspace, compaction=None):
    require(state in ("completed", "failed", "interrupted"), "Turn outcome unknown.")
    with write(db, recover=True):
        cfg = config(db)
        t = current(db, j["run"])
        fresh = job(db, j["run"])
        require(
            (fresh["thread"], fresh["turn"]) == (j["thread"], j["turn"]), "Stale turn."
        )
        j = update(
            db,
            fresh,
            state,
            compact=compaction or fresh["compact"],
            cancel=fresh["cancel"] if state == "completed" else 0,
        )
        if state != "completed" or j["cancel"]:
            if not cfg["recovery"] and state != "completed":
                workflow.change(
                    db,
                    t,
                    "provider." + state,
                    state="paused",
                    details={"turn": j["turn"]},
                )
            return f"Turn {state}. Inspect the worktree before resuming."
    require(
        git.git(workspace, "branch", "--show-current") == j["branch"],
        "Worktree branch changed.",
    )
    git.ancestor(cfg, j["start"], git.git(workspace, "rev-parse", "HEAD"))
    tree = cloud.index_tree(workspace, j["start"])
    git.scope(cfg, t, t["base"], tree)
    with write(db, recover=True):
        require(not j["tree"] or j["tree"] == tree, "Result tree changed.")
        j = update(db, j, "retrieved", tree=tree)
        if config(db)["recovery"]:
            return "Result retrieved. Owner recovery approval required."
    return verify(db, cfg, t, j)


def verify(db, cfg, t, j):
    sha = verify_tree(cfg, t, j, j["tree"])
    with workflow.commit(db, cfg, t):
        accept(db, t, j, sha)
    return "Verified remote result " + sha


def run(db, args):
    with workflow.launch_guard(args.run):
        with write(db):
            cfg = config(db)
            t = current(db, args.run)
            require(
                t["source"] == "managed",
                "Use start --managed for an isolated local turn.",
            )
            workspace = db.execute(
                "SELECT workspace FROM attempts WHERE run=?", (args.run,)
            ).fetchone()[0]
            require(
                not db.execute(
                    "SELECT 1 FROM jobs WHERE run=?", (args.run,)
                ).fetchone(),
                "Already dispatched. Use sync.",
            )
        start = workflow.verify_start(cfg, t)
        git.clean_at(workspace, start)
        version = cloud.version()
        with closing(accounts.AppServer(45, cwd=workspace)) as server:
            server.identify(args.workspace)
            branch = git.git(workspace, "branch", "--show-current")
            with workflow.commit(db, cfg, t):
                from .overnight import provider_guard

                provider_guard(db, args)
                j = reserve(db, t, "app-server", args.workspace, None, version)
                require(
                    branch == j["branch"],
                    "Unassigned branch.",
                )
                brief = workflow.brief(db, t)
                previous = db.execute(
                    """SELECT j.thread FROM jobs j JOIN session_runs r USING(run)
                    JOIN attempts a USING(run) WHERE r.session=? AND a.task=? AND j.provider='app-server'
                    AND j.workspace=? AND j.thread IS NOT NULL AND j.state='verified'
                    ORDER BY j.rowid DESC LIMIT 1""",
                    (j["session"], t["id"], args.workspace),
                ).fetchone()
            params = {
                "cwd": workspace,
                "model": t["model"],
                "modelProvider": "openai",
                "sandbox": "workspace-write",
                "approvalPolicy": "never",
            }
            if previous:
                params["threadId"] = previous[0]
            response = server.rpc(
                3, "thread/resume" if previous else "thread/start", params
            )
            thread = cloud.identifier(obj(response.get("thread")).get("id"))
            policy = obj(response.get("sandbox"))
            require(
                response.get("cwd") == workspace
                and policy.get("type") == "workspaceWrite"
                and policy.get("networkAccess", False) is False
                and policy.get("writableRoots", []) in ([], [workspace])
                and response.get("modelProvider") == "openai"
                and response.get("model") == t["model"]
                and response.get("approvalPolicy") == "never"
                and (not previous or previous[0] == thread),
                "Unverified thread, model or sandbox.",
            )
            from .overnight import action

            if action(db, args.run):
                require(
                    workflow.verify_start(cfg, t) == start, "Start changed before turn."
                )
                git.clean_at(workspace, start)
            with workflow.commit(db, cfg, t):
                from .operations import gate

                gate(db, t["worker"], t["id"], reserved=True, run=t["run"])
                require(not job(db, args.run)["cancel"], "Cancellation pending.")
                require(not context.held(db), "Context hold. Confirm no turn started.")
                db.execute(
                    "UPDATE meter_operations SET account=?,model=? WHERE run=?",
                    (
                        getattr(server, "meter_alias", "unknown"),
                        response["model"],
                        args.run,
                    ),
                )
                from . import metering

                metering.check(db, args.run)
                brief += provider_guard(db, args)
                j = update(
                    db, j, "starting", thread=thread, actual_model=response["model"]
                )
            events = []
            response = server.rpc(
                4,
                "turn/start",
                {"threadId": thread, "input": [{"type": "text", "text": brief}]},
                events.append,
            )
            turn = cloud.identifier(obj(response.get("turn")).get("id"))
            with write(db, recover=True):
                j = update(db, job(db, args.run), "running", turn=turn)
            try:
                return monitor(
                    db,
                    server,
                    j,
                    events,
                    args.context_events,
                    workspace,
                    new_thread=not previous,
                )
            except (Problem, OSError, KeyboardInterrupt):
                with write(db, recover=True):
                    last = job(db, args.run)
                    if last["state"] == "running":
                        update(db, last, "unknown")
                raise


def monitor(db, server, j, events, telemetry, workspace, *, new_thread=False):
    from . import metering

    totals = None
    interrupted = False
    samples = []
    next_poll = 0
    while True:
        if time.monotonic() >= next_poll:
            flush(db, j, samples)
            fresh = job(db, j["run"])
            require(
                fresh["state"] == "running",
                "Provider state changed. Reconcile with sync.",
            )
            if fresh["cancel"] and not interrupted:
                server.send(
                    "turn/interrupt", {"threadId": j["thread"], "turnId": j["turn"]}, 5
                )
                interrupted = True
            next_poll = time.monotonic() + 0.5
        msg = events.pop(0) if events else server.receive(0.5)
        if not msg:
            continue
        if msg.get("id") == 5 and "error" in msg:
            raise Problem(
                "Turn interrupt unavailable. Inspect the provider before confirming stop."
            )
        p = msg.get("params", {})
        if not isinstance(p, dict) or p.get("threadId") != j["thread"]:
            continue
        method = msg.get("method")
        if (
            new_thread
            and method == "thread/tokenUsage/updated"
            and p.get("turnId") == j["turn"]
            and isinstance(p.get("tokenUsage"), dict)
        ):
            totals = metering.counter(totals, p["tokenUsage"].get("total"))
        if telemetry and method == "thread/tokenUsage/updated":
            value = reading(j, msg)
            if value:
                if not samples or value[0] * samples[0][1] >= samples[0][0] * value[1]:
                    samples[:] = [value]
                else:
                    samples[1:] = [value]
                flush(db, j, samples)
        if method == "turn/completed" and obj(p.get("turn")).get("id") == j["turn"]:
            state = p["turn"].get("status")
            # No further turn is started while the hub is unavailable. The
            # controller can be interrupted and reconnected with sync.
            while not online(db):
                time.sleep(0.5)
            flush(db, j, samples)
            metering.capture(db, j["run"], totals)
            compacted = None
            if (
                state == "completed"
                and not interrupted
                and not config(db)["recovery"]
                and not job(db, j["run"])["cancel"]
                and not db.execute(
                    "SELECT 1 FROM goal_actions WHERE run=?", (j["run"],)
                ).fetchone()
                and db.execute(
                    "SELECT flagged FROM sessions WHERE id=?", (j["session"],)
                ).fetchone()[0]
            ):
                compacted = (
                    compact(server, j["thread"])
                    if reserve_compaction(db, j)
                    else "unavailable"
                )
            return complete_turn(db, j, state, workspace, compacted)


def reconnect(db, args):
    """Never start or interrupt a different turn after losing the original transport."""
    with workflow.launch_guard(args.run):
        cfg = config(db)
        t = current(db, args.run)
        j = job(db, args.run)
        require(
            t["source"] == "managed"
            and j["workspace"] == args.workspace
            and j["thread"]
            and j["turn"],
            "Uncertain launch or different workspace. Inspect the provider before confirming stop.",
        )
        if j["tree"]:
            accounts.inspect(args.workspace)
            require(not cfg["recovery"], "Approve recovery before accepting results.")
            return verify(db, cfg, t, j)
        workspace = db.execute(
            "SELECT workspace FROM attempts WHERE run=?", (args.run,)
        ).fetchone()[0]
        with closing(accounts.AppServer(30, cwd=workspace)) as server:
            server.identify(args.workspace)
            result = server.rpc(
                3, "thread/read", {"threadId": j["thread"], "includeTurns": True}
            )
            thread = obj(result.get("thread"))
            require(thread.get("id") == j["thread"], "Wrong thread.")
            turns = thread.get("turns") or []
            require(
                isinstance(turns, list)
                and turns
                and obj(turns[-1]).get("id") == j["turn"],
                "Turn missing or superseded.",
            )
            state = turns[-1].get("status")
            if state == "inProgress":
                with write(db, recover=True):
                    update(db, j, "running")
                return "Turn in progress. Recheck with sync."
            return complete_turn(db, j, state, workspace)
