"""Disposable scenario player using the real queue, Git and context barriers."""

import json
import os
import subprocess
import sys
import tempfile
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace as Args

from . import (
    context,
    git,
    local,
    operations,
    policy,
    sandbox,
    scheduler,
    store,
    workflow,
)
from .store import require, write

DEFAULT = {
    "start": 0,
    "workers": [
        {"seconds": 2, "context": 90, "outcomes": ["pass", "pass"]},
        {"seconds": 5, "context": 40, "outcomes": ["pass"]},
        {"seconds": 1, "limited_until": 6, "outcomes": ["fail", "pass"]},
    ],
}


def parse(spec):
    require(
        isinstance(spec, dict)
        and set(spec) <= {"workers", "start"}
        and isinstance(spec.get("workers"), list)
        and 1 <= len(spec["workers"]) <= 4,
        "SIMULATED · configure 1–4 workers.",
    )
    start = spec.get("start", 0)
    require(
        type(start) == int and 0 <= start <= 10**12, "SIMULATED · invalid start time."
    )
    for w in spec["workers"]:
        require(
            isinstance(w, dict)
            and set(w) <= {"seconds", "context", "limited_until", "outcomes"}
            and isinstance(w.get("outcomes"), list)
            and 1 <= len(w["outcomes"]) <= 10
            and all(x in ("pass", "fail", "offline") for x in w["outcomes"])
            and all(type(w[k]) == int for k in w if k != "outcomes")
            and 1 <= w.get("seconds", 1) <= 86400
            and 0 <= w.get("context", 0) <= 100
            and 0 <= w.get("limited_until", 0) <= 10**12,
            "SIMULATED · invalid worker settings.",
        )
    return start, spec["workers"]


def simulate(path):
    spec = json.loads(workflow.text_file(path)) if path else DEFAULT
    parse(spec)
    if getattr(sys, "frozen", False):
        argv = [sys.executable, "--simulation-child"]
    else:
        root = str(Path(__file__).resolve().parent.parent)
        argv = [
            sys.executable,
            "-I",
            "-S",
            "-c",
            f"import sys; sys.path.insert(0,{root!r}); from orvyn.simulation import child; child()",
        ]
    with tempfile.TemporaryDirectory(prefix="orvyn-sim-") as folder:
        env = policy.environment()
        env.update(ORVYN_HOME=str(Path(folder) / "state"), TMPDIR=folder)
        result = subprocess.run(
            argv,
            check=False,
            input=json.dumps(spec),
            text=True,
            capture_output=True,
            cwd=folder,
            env=env,
            timeout=180,
        )
    require(
        not result.returncode,
        "SIMULATED · isolated scenario failed. Check Git and libseccomp.",
    )
    return result.stdout.strip()


def child():
    sandbox.isolate()
    policy.activate()
    policy.filtered = True
    start, workers = parse(json.load(sys.stdin))
    # Direct invocation of the frozen child must also be disposable.
    with tempfile.TemporaryDirectory(prefix="orvyn-run-") as folder:
        os.environ["ORVYN_HOME"] = str(Path(folder) / "state")
        scenario(Path(folder), start, workers)


def scenario(root, start, workers):
    repo = root / "sandbox"
    repo.mkdir()
    os.chdir(repo)
    git.git(repo, "init", "-q", "-b", "main")
    git.git(
        repo,
        "-c",
        "user.name=Simulated",
        "-c",
        "user.email=sim@example.invalid",
        "commit",
        "--allow-empty",
        "-m",
        "Simulation",
    )
    with closing(store.connect(create=True)) as db, store.lease_lock() as lock:
        workflow.initialize(db, "main")
        lock.write("simulation")
        lock.flush()
        db.execute("UPDATE hub SET lease='simulation'")
        scheduler.configure(db, Args(mode="parallel", slots=max(2, len(workers))))
        manifest = []
        for i, w in enumerate(workers, 1):
            w["queue"] = []
            for _ in w["outcomes"]:
                n = len(manifest) + 1
                w["queue"].append(n)
                manifest.append(
                    {
                        "name": "job" + str(n),
                        "paths": [f"job{n}.txt"],
                        "goal": "SIMULATED",
                        "acceptance": "Scripted outcome",
                    }
                )
        plan = root / "plan"
        plan.write_text("SIMULATED plan")
        tasks = root / "tasks"
        tasks.write_text(json.dumps(manifest))
        workflow.new_plan(
            db,
            Args(
                goal="SIMULATED",
                file=plan,
                tasks=tasks,
                template=None,
                template_file=None,
                reference=[],
            ),
        )
        workflow.decide(db, Args(command="approve", revision=1))
        print(json.dumps(play(db, start, workers), indent=2))


def play(db, now, workers):
    log = []

    def record(worker, state):
        log.append({"at": now, "worker": worker, "event": state})

    for i, w in enumerate(workers, 1):
        w["id"] = f"W0{i}"
        w["until"] = max(now, w.get("limited_until", 0))
        if w["until"] > now:
            record(w["id"], "rate limited")
    while True:
        for w in workers:
            active = w.get("active")
            if not active or now < w["until"]:
                continue
            task, run, outcome = active
            w["active"] = None
            record(w["id"], outcome)
            if outcome == "offline":
                with write(db):
                    store.hold_recovery(db)
                record("hub", "recovery hold")
                return {"mode": "SIMULATED", "events": log, "recovery": True}
            work = store.home() / ("work-" + run)
            file = f"job{task}.txt"
            (work / file).write_text(outcome)
            local.command(
                db,
                Args(action="save", run=run, file=file, next_step="Simulated review"),
            )
            with write(db):
                t = workflow.current(db, task)
                if outcome == "pass":
                    workflow.change(
                        db,
                        t,
                        "worker.result",
                        state="paused",
                        details={"run": run, "evidence": "SIMULATED"},
                    )
                else:
                    operations.failed(db, t)
                    workflow.change(db, t, "paused", state="paused")
            if (
                context.held(db)
                and not context.maybe_advance(db)
                and not context.held(db)
            ):
                record("hub", "team refresh")
        for w in workers:
            if (
                w.get("active")
                or not w["queue"]
                or w["until"] > now
                or context.held(db)
            ):
                continue
            task = w["queue"].pop(0)
            workflow.start(
                db,
                Args(
                    command="start",
                    task=task,
                    worker=w["id"],
                    model="simulated",
                    codex=False,
                    managed=False,
                    cloud=None,
                ),
            )
            run = workflow.current(db, task)["run"]
            record(w["id"], "assigned")
            w["active"] = (task, run, w["outcomes"].pop(0))
            w["until"] = now + w.get("seconds", 1)
        # All simultaneous starts precede any observed occupancy.
        for w in workers:
            if w.get("active") and w.get("sampled") != w["active"][1]:
                w["sampled"] = w["active"][1]
                with write(db):
                    if context.sample(
                        db,
                        w["sampled"],
                        context.session(db, w["id"])["id"],
                        w.get("context", 0),
                        100,
                        "simulated",
                        now,
                    ):
                        record(w["id"], "context flagged")
        future = [w["until"] for w in workers if w["until"] > now]
        if not future:
            break
        now = min(future)
    return {
        "mode": "SIMULATED",
        "events": log,
        "context_hold": context.held(db),
        "waiting": sum(len(w["queue"]) for w in workers),
        "recovery": False,
    }
