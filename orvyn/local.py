"""Local-only Ollama, owner-inspected file proposals and durable Git handoffs."""

import http.client
import json
import re
import secrets
import select
import time
from pathlib import Path
from types import SimpleNamespace

from . import git, policy, scheduler, workflow
from . import operations as ops
from .store import Problem, config, event, home, require, unique_fields, write


def options(add):
    sub = add("local", "Offline project tools").add_subparsers(
        dest="action", required=True
    )
    sub.add_parser("models")
    sub.add_parser("history").add_argument(
        "--sha", help="Show one checkpoint diff and checks"
    )
    p = sub.add_parser("restore")
    p.add_argument("sha")
    p.add_argument("--approve", action="store_true")
    for action in ("generate", "save"):
        p = sub.add_parser(action)
        p.add_argument("run")
        p.add_argument("--file", required=True)
        if action == "generate":
            p.add_argument("--instruction", required=True)
        else:
            p.add_argument("--next", dest="next_step", required=True)


def api(endpoint, body=None, *, check=None):
    # No DNS, proxy, redirect, tool callbacks, model pull or cloud authentication.
    conn = http.client.HTTPConnection(
        "127.0.0.1", 11434, timeout=180 if endpoint == "generate" else 5
    )
    try:
        conn.request(
            "GET" if body is None else "POST",
            "/api/" + endpoint,
            None if body is None else json.dumps(body),
            {"Content-Type": "application/json"},
        )
        if check:
            deadline = time.monotonic() + 180
            while not select.select([conn.sock], [], [], 0.25)[0]:
                check()
                require(time.monotonic() < deadline, "Ollama timed out.")
        response = conn.getresponse()
        require(
            response.status == 200,
            "Ollama request rejected. Check local server and model.",
        )
        raw = response.read(4 * 1024 * 1024 + 1)
        require(len(raw) <= 4 * 1024 * 1024, "Ollama response too large.")
        data = json.loads(raw, object_pairs_hook=unique_fields)
        require(
            isinstance(data, dict) and not data.get("error"), "Invalid Ollama response."
        )
        return data
    except (OSError, http.client.HTTPException, ValueError) as exc:
        raise Problem("Local Ollama unavailable or invalid response.") from exc
    finally:
        conn.close()


def models():
    cloud = api("status").get("cloud")
    require(
        isinstance(cloud, dict) and cloud.get("disabled") is True,
        "Require Ollama reporting cloud disabled. Start with OLLAMA_NO_CLOUD=1.",
    )
    rows = api("tags").get("models")
    require(isinstance(rows, list), "Invalid local inventory.")
    return {
        m["name"]: m["digest"]
        for m in rows
        if isinstance(m, dict)
        and isinstance(m.get("name"), str)
        and re.fullmatch(r"[\w.-]+:[\w.-]+", m["name"])
        and "cloud" not in m["name"].lower()
        and not m.get("remote_model")
        and not m.get("remote_host")
        and isinstance(m.get("digest"), str)
        and re.fullmatch("[0-9a-f]{64}", m["digest"])
    }


def model_digest(model):
    require(model, "Supply an installed --model NAME:TAG or import --file.")
    digest = models().get(model)
    require(
        digest, "Use an installed local NAME:TAG. Pulling and fallback are disabled."
    )
    info = api("show", {"model": model})
    require(
        info.get("model_info")
        and not info.get("remote_model")
        and not info.get("remote_host"),
        "Unverified or remote model.",
    )
    return digest


def generate(model, digest, prompt, *, file=False, schema=None, check=None, meter=None):
    require(len(prompt.encode()) <= 96000, "Prompt too large. Narrow the assignment.")
    payload = {
        "model": model,
        "stream": False,
        "prompt": prompt,
        "options": {"temperature": 0, "num_predict": 2048},
    }
    if file:
        payload["format"] = {
            "type": "object",
            "properties": {"content": {"type": "string"}},
            "required": ["content"],
        }
    if schema:
        payload["format"] = schema
    if check:
        check()
    result = (
        api("generate", payload, check=check) if check else api("generate", payload)
    )
    if check:
        check()
    require(
        result.get("model") == model
        and result.get("done") is True
        and result.get("done_reason") in (None, "stop")
        and not result.get("remote_host")
        and not result.get("remote_model")
        and model_digest(model) == digest,
        "Incomplete result or model changed. Inspect the assignment.",
    )
    if meter:
        from . import metering

        db, run = meter
        counts = [result.get("prompt_eval_count"), 0, result.get("eval_count")]
        if metering.enabled("capture") and all(map(metering.number, counts)):
            with write(db, recover=True):
                seq = db.execute(
                    "SELECT coalesce(max(seq),0)+1 FROM usage_events WHERE run=?",
                    (run,),
                ).fetchone()[0]
                metering.record(db, run, seq, metering.now(), "delta", counts)
    value = result.get("response")
    require(isinstance(value, str) and value.strip(), "Empty model response.")
    if file:
        data = json.loads(value, object_pairs_hook=unique_fields)
        require(
            isinstance(data, dict)
            and set(data) == {"content"}
            and isinstance(data.get("content"), str)
            and data["content"].strip()
            and "\0" not in data["content"],
            "Invalid file proposal.",
        )
        return data["content"]
    return value.strip()


def manager(db, cfg, model, prompt, t=None):
    digest = model_digest(model)
    with write(db, lease=cfg["lease"]):
        from . import metering

        run = metering.manager(db, model, "ollama")
        if t:
            ops.check_stop(db, t["worker"])
            require(
                workflow.current(db, t["id"])["version"] == t["version"],
                "Task changed.",
            )
        event(db, "local.manager", worker="M01", model=model, digest=digest)
    return generate(
        model, digest, prompt, meter=(db, run)
    ), "M01 / Ollama " + model + " " + digest


def verify_pin(cfg, a):
    require(
        re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", a.sha), "Supply the full checkpoint."
    )
    repo = cfg["repo"]
    require(
        git.git(
            repo,
            "rev-parse",
            "--verify",
            "refs/orvyn/checkpoints/" + a.sha + "^{commit}",
        )
        == a.sha,
        "Unverified checkpoint.",
    )


def history(db, cfg, a):
    repo = cfg["repo"]
    if a.sha is not None:
        verify_pin(cfg, a)
        checks = [
            dict(row)
            for row in db.execute(
                """SELECT id,plan,run,target,source,passed FROM checks WHERE sha=? ORDER BY id""",
                (a.sha,),
            )
        ]
        diff = git.git(
            repo, "show", "--no-ext-diff", "--no-textconv", "--stat", "--patch", a.sha
        )
        return json.dumps({"checks": checks}, indent=2) + "\n" + diff
    refs = git.git(
        repo,
        "for-each-ref",
        "--sort=-committerdate",
        "--format=%(objectname) %(committerdate:iso) %(authorname) %(subject)",
        "refs/orvyn/checkpoints/",
    )
    results = {
        row["sha"]: row
        for row in db.execute(
            "SELECT sha,passed,source FROM checks WHERE id IN (SELECT max(id) FROM checks GROUP BY sha)"
        )
    }
    lines = []
    for line in refs.splitlines():
        test = results.get(line.partition(" ")[0])
        label = (
            "untested"
            if not test
            else ("PASS" if test["passed"] else "FAIL")
            + " · "
            + (test["source"] or "unknown")
        )
        lines.append(f"{line}  [{label}]")
    return "\n".join(lines)


def recover(db, cfg, a):
    verify_pin(cfg, a)
    repo = cfg["repo"]
    if not a.approve:
        return git.git(repo, "show", "--no-ext-diff", "--no-textconv", "--stat", a.sha)
    suffix = secrets.token_hex(6)
    path = home() / ("rescue-" + suffix)
    with write(db, recover=True):
        event(db, "local.restore.approved", sha=a.sha)
    git.git(repo, "worktree", "add", "-b", "orvyn/recovery-" + suffix, str(path), a.sha)
    git.clean_at(path, a.sha)
    return f"Recovered into {path}. Original worktrees and holds preserved."


def verify_workspace(cfg, t, attempt, work):
    require(
        work.resolve() == work
        and git.git(work, "rev-parse", "--show-toplevel") == str(work)
        and git.git(work, "rev-parse", "--path-format=absolute", "--git-common-dir")
        == git.git(
            cfg["repo"], "rev-parse", "--path-format=absolute", "--git-common-dir"
        ),
        "Worktree does not belong to this project.",
    )
    require(
        git.git(work, "branch", "--show-current") == attempt["branch"]
        and git.git(work, "rev-parse", "HEAD")
        == (t["checkpoint"] or attempt["start_sha"]),
        "Branch changed. Verify the worktree and checkpoint any manual commits first.",
    )
    require(
        git.head(cfg, cfg["target"]) == t["target_sha"],
        "Target moved. Review the new base.",
    )


def command(db, a):
    cfg = config(db)
    require(policy.local(cfg), "Use init --offline for local execution.")
    if a.action == "models":
        return json.dumps(models(), indent=2)
    if a.action in ("history", "restore"):
        require(git.remote_id(cfg["repo"]) == cfg["remote"], "Local project changed.")
    if a.action == "history":
        return history(db, cfg, a)
    if a.action == "restore":
        return recover(db, cfg, a)
    path = scheduler.path(a.file)
    require(re.fullmatch(r"orvyn-[0-9a-f]{12}", a.run), "Invalid run ID.")
    with workflow.launch_guard(a.run):
        with write(db):
            attempt = db.execute(
                "SELECT * FROM attempts WHERE run=?", (a.run,)
            ).fetchone()
            require(attempt and attempt["workspace"], "Unknown isolated run.")
            t = workflow.current(db, attempt["task"], "running")
            require(
                t["run"] == a.run and not t["stale"] and not t["decision"],
                "Stale or blocked task.",
            )
            roots = json.loads(t["paths"])
            require(
                not roots or any(scheduler.contains(root, path) for root in roots),
                "Outside approved paths.",
            )
        work = Path(attempt["workspace"])
        dest = work / path
        require(
            dest.resolve() == dest and dest.parent.is_dir(),
            "Use a regular path within the worktree.",
        )
        verify_workspace(cfg, t, attempt, work)
        if a.action == "save":
            require(
                a.next_step.strip() and dest.is_file(),
                "Provide a file and next action.",
            )
            with workflow.commit(db, cfg, t):
                ops.development(db, t["worker"], t["id"])
            git.git(work, "add", "--", path)
            git.git(
                work,
                "-c",
                "user.name=Orvyn",
                "-c",
                "user.email=local@orvyn.invalid",
                "commit",
                "--only",
                "-m",
                "Local handoff " + a.run,
                "--",
                path,
            )
            sha = git.git(work, "rev-parse", "HEAD")
            return workflow.checkpoint(
                db,
                SimpleNamespace(
                    command="checkpoint",
                    task=t["id"],
                    run=a.run,
                    sha=sha,
                    next_step=a.next_step,
                ),
            )
        binding = db.execute(
            "SELECT digest FROM local_models WHERE run=?", (a.run,)
        ).fetchone()
        require(
            t["source"] == "ollama" and binding and not dest.exists(),
            "Use a new file on an Ollama assignment.",
        )
        model = t["model"]
        require(model_digest(model) == binding[0], "Assigned model changed.")
        with workflow.commit(db, cfg, t, guarded=True):
            ops.gate(db, t["worker"], t["id"], reserved=True, run=a.run)
            event(
                db,
                "local.started",
                task_id=t["id"],
                run=a.run,
                model=model,
                digest=binding[0],
            )
        prompt = (
            workflow.brief(db, t)
            + "\nWrite "
            + path
            + " as JSON with a single content string, no markdown. "
            + a.instruction
        )
        value = generate(model, binding[0], prompt, file=True, meter=(db, a.run))
        verify_workspace(cfg, t, attempt, work)
        with workflow.commit(db, cfg, t, guarded=True):
            ops.gate(db, t["worker"], t["id"], reserved=True, run=a.run)
            require(dest.resolve() == dest, "Worktree changed.")
            with dest.open("x", encoding="utf8") as stream:
                stream.write(value)
            event(
                db,
                "local.generated",
                task_id=t["id"],
                run=a.run,
                model=model,
                digest=binding[0],
            )
        return f"Inspect {dest} before local save. No code executed."
