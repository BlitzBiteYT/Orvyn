"""Queue policy shared by the owner CLI, SSH gateway and both monitors."""

import fcntl
import json
import re
from contextlib import contextmanager
from pathlib import PurePosixPath

from .store import Problem, config, event, home, require, tasks, write

FINISHED = ("closed", "rejected", "done")
BUSY = ("running", "launching", "offered", "reporting")
READY = ("approved", "paused", "changes")


def path(value):
    require(
        isinstance(value, str)
        and value.strip()
        and value.isprintable()
        and not re.search(r"[\\:*?\[\]]", value),
        "Declare literal repository paths.",
    )
    p = PurePosixPath(value)
    require(
        p.parts
        and not p.is_absolute()
        and ".." not in p.parts
        and ".git" not in value.lower().split("/"),
        "Path escapes the project or names Git metadata.",
    )
    return str(p)


def parse(data):
    require(
        isinstance(data, list) and 1 <= len(data) <= 100,
        "Supply a JSON array of 1–100 tasks.",
    )
    graph = {}
    for t in data:
        require(
            isinstance(t, dict)
            and not set(t)
            - {"name", "goal", "paths", "depends", "priority", "acceptance", "checks"},
            "Unknown task field.",
        )
        name = t.get("name")
        require(
            isinstance(name, str)
            and re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]{0,39}", name)
            and name not in graph,
            "Use unique task names.",
        )
        for k in ("goal", "acceptance"):
            require(
                isinstance(t.get(k), str) and t[k].strip(), f"Supply {k} for {name}."
            )
        checks = t.get("checks", [])
        require(
            isinstance(checks, list)
            and all(isinstance(c, str) and c.strip() for c in checks),
            "Use a list of required check names.",
        )
        deps = t.setdefault("depends", [])
        paths = t.setdefault("paths", [])
        priority = t.setdefault("priority", 0)
        require(
            isinstance(deps, list)
            and all(isinstance(d, str) for d in deps)
            and len(deps) == len(set(deps))
            and isinstance(paths, list)
            and type(priority) is int
            and abs(priority) <= 1000000,
            "Expected path and dependency lists and integer priorities within ±1000000.",
        )
        t["paths"] = sorted({path(p) for p in paths})
        graph[name] = set(deps)
    require(all(d <= graph.keys() for d in graph.values()), "Unknown dependency.")
    while graph:
        ready = {k for k, v in graph.items() if not v}
        require(ready, "Dependency cycle.")
        graph = {k: v - ready for k, v in graph.items() if k not in ready}
    return data


def contains(root, filename):
    return filename == root or filename.startswith(root + "/")


def overlaps(a, b):
    return not a or not b or any(contains(x, y) or contains(y, x) for x in a for y in b)


def board(db):
    from . import operations as ops
    from . import windows
    from .context import held

    hold = held(db)
    reviewing = active_reviewers()
    cfg = config(db)
    queue = [dict(t) for t in tasks(db)]
    offers = {
        o["plan"]: o for o in db.execute("SELECT * FROM offers WHERE state='pending'")
    }
    for t in queue:
        t["paths"] = json.loads(t["paths"])
        t["required_checks"] = json.loads(t["required_checks"])
        t["deps"] = json.loads(t["deps"])
        if t["id"] in offers:
            o = offers[t["id"]]
            t.update(
                worker=o["worker"],
                branch=o["branch"],
                model=o["model"],
                source="ssh",
                run=None,
                pane=None,
            )
        if t["run"]:
            a = db.execute("SELECT * FROM attempts WHERE run=?", (t["run"],)).fetchone()
            job = db.execute(
                "SELECT provider,state,observed,cancel,compact,actual_model FROM jobs WHERE run=?",
                (t["run"],),
            ).fetchone()
            if job:
                t["provider_job"] = dict(job)
            if a:
                t.update(
                    workspace=a["workspace"],
                    cloud=a["cloud"],
                    branch=a["branch"],
                    start=a["start_sha"],
                )
        for k in ("ci", "build"):
            if t[k]:
                row = db.execute(
                    "SELECT passed,created,source,json_extract(evidence,'$.pr') AS pr FROM integrations WHERE id=?",
                    (t[k],),
                ).fetchone()
                t[k + "_status"] = dict(row)
    busy = [t for t in queue if t["state"] in BUSY]
    # A paused or reviewed task still owns its changes until integrated or closed.
    owners = [t for t in queue if t["state"] not in (*FINISHED, "draft", "approved")]
    done = {t["id"] for t in queue if t["state"] == "done"}
    for t in queue:
        s = t["state"]
        reason = ""
        waiting = [f"T{i}" for i in t["deps"] if i not in done]
        if t["uncertain"] or s == "launching":
            reason = "Confirm run state"
            group = "uncertain"
        elif s in FINISHED:
            group = "completed" if s == "done" else s
        elif t["decision"]:
            reason = f"Major change #{t['decision']} awaits owner"
            group = "blocked"
        elif s in BUSY:
            group = "active" if s == "running" else "reserved"
            if s == "reporting":
                reason = "Finished. Awaiting worker result"
            elif t["source"] == "cloud" and not t.get("cloud"):
                group, reason = "reserved", "Awaiting Cloud reference"
            if hold and s == "offered":
                reason = "Context refresh pending"
            elif cfg["recovery"]:
                reason = "Recovery hold"
            elif t["stale"]:
                reason = "Target moved. Refresh required"
        elif s == "draft":
            group, reason = "blocked", "Plan approval"
        elif t["stale"]:
            group, reason = "blocked", "Target moved. Refresh required"
        elif s not in READY:
            group = s
            if cfg["mode"] == "parallel" and s != "authorized":
                missing = [
                    k
                    for k in ("build", "ci")
                    if not t.get(k + "_status", {}).get("passed")
                ]
                if missing:
                    reason = "Need passing " + " and ".join(missing)
        else:
            if cfg["recovery"]:
                reason = "Recovery hold"
            elif hold:
                reason = "Context refresh pending"
            elif waiting:
                reason = "Depends on " + ", ".join(waiting)
            else:
                for other in owners:
                    if t != other and overlaps(t["paths"], other["paths"]):
                        reason = f"Path conflict with T{other['id']}"
                        break
                if not reason and len(busy) + len(reviewing) >= (
                    cfg["slots"] if cfg["mode"] == "parallel" else 1
                ):
                    reason = "Worker capacity"
            group = "blocked" if reason else ("queued" if s == "approved" else s)
        if s in READY or s in BUSY:
            stop = ops.stopped(db, t["worker"] if s in BUSY else None)
            if stop:
                reason = "Emergency stop · " + stop[0]
            elif s in READY and not reason:
                if ops.exhausted(db, t["id"]):
                    reason = "Repair limit reached"
                elif not windows.allowed(db, t["id"]):
                    reason = "Outside schedule window"
                else:
                    reason = next(ops.limits(db), "")
            elif s in BUSY and t["run"]:
                control = db.execute(
                    "SELECT pause FROM controls WHERE run=?", (t["run"],)
                ).fetchone()
                if control and control[0]:
                    reason = "Pause requested · " + control[0]
            from .threads import blocked

            reason = reason or blocked(db, t["id"])
            if reason and s in READY:
                group = "blocked"
        t.update(group=group, reason=reason)
    return queue


def line(t):
    label = t["name"] or t["goal"]
    if t.get("provider_job"):
        job = t["provider_job"]
        label = (
            job["provider"]
            + " "
            + ("cancel pending" if job["cancel"] else job["state"])
            + " "
            + label
        )
    return f"T{t['id']} {t['group']} {t['worker'] or '-'} a{t['attempt']} p{t['priority']} {label}"


@contextmanager
def reviewer(slot):
    """Serialize worker dispatch with a read-only reviewer turn, including crashes."""
    from .profiles import SLOTS

    if slot not in SLOTS:
        yield
        return
    with (home() / ("review-" + slot + ".lock")).open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise Problem("Worker reserved for independent review.") from None
        yield


def active_reviewers():
    from .profiles import SLOTS

    active = set()
    for slot in SLOTS:
        if (home() / ("review-" + slot + ".lock")).exists():
            try:
                with reviewer(slot):
                    pass
            except Problem:
                active.add(slot)
    return active


def eligible(db, task_id, worker):
    with reviewer(worker):
        pass
    queue = board(db)
    require(
        not any(t["worker"] == worker and t["state"] in BUSY for t in queue),
        f"{worker} already reserved.",
    )
    for t in queue:
        if task_id is None:
            if t["group"] != "queued":
                continue
        elif t["id"] != task_id:
            continue
        require(
            t["state"] in READY and not t["reason"], t["reason"] or "Task unavailable."
        )
        return t["id"]
    raise Problem("No eligible task.")


def configure(db, args):
    with write(db):
        cfg = config(db)
        if cfg["mode"] != args.mode:
            require(
                all(t["state"] in FINISHED for t in tasks(db)),
                "Drain and finish or close the current revision first.",
            )
        slots = args.slots or 2
        require(args.mode == "parallel" or not args.slots, "Relay uses one slot.")
        require(
            sum(t["state"] in BUSY for t in tasks(db)) <= slots,
            "Drain active reservations first.",
        )
        db.execute("UPDATE hub SET mode=?,slots=?", (args.mode, slots))
        event(
            db,
            "mode.changed",
            mode=args.mode,
            slots=slots if args.mode == "parallel" else 1,
        )
    return f"{args.mode.title()} mode selected."
