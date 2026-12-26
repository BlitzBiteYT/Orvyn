"""Source, test environment and documentation evidence for goal attempts."""

import json
import re
from functools import lru_cache
from pathlib import Path

from . import access, devrunner, git, operations, workflow
from .dashboard import sensitive
from .develop import digest, encode
from .store import config, event, require


@lru_cache(maxsize=128)
def _binary(path, identity):
    return digest(path.read_bytes())


def binary(path):
    st = path.stat()
    return _binary(
        path, (st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns)
    )


def environment(plan):
    # Match the runner's private PATH, not the owner's login environment.
    paths = [Path(devrunner.__file__), devrunner.HERE / "devchild.py"]
    tools = {"python3", "prlimit", "bwrap"} | {
        gate["argv"][0] for gate in plan["gates"]
    }
    for name in sorted(tools):
        file = Path("/usr/bin") / name
        if file.is_file():
            paths.append(file)
    return digest(encode([(p.name, binary(p)) for p in paths]).encode())


def evidence(db, t):
    return db.execute(
        """SELECT a.*,g.body,g.digest FROM goal_actions a
        JOIN goals g ON g.id=a.goal WHERE a.run=?""",
        (t["run"],),
    ).fetchone()


def require_current(db, t, a):
    body = json.loads(a["body"])
    snapshot = body["snapshot"]
    required = {
        gate["name"]: digest(encode(gate).encode()) for gate in body["plan"]["gates"]
    }
    actual = {
        r["gate"]: r["profile"]
        for r in db.execute(
            "SELECT * FROM goal_checks WHERE run=? AND tree=? AND status='passed'",
            (a["run"], a["tree"]),
        )
    }
    require(
        a["task"] == t["id"]
        and not t["stale"]
        and not t["decision"]
        and not t["uncertain"]
        and t["worker"] == a["worker"]
        and a["digest"] == digest(encode(body).encode())
        and required == actual
        and environment(body["plan"]) == snapshot["runner"]
        and all(
            t[k] == snapshot["tasks"][str(t["id"])][k]
            for k in (
                "base",
                "target_sha",
                "paths",
                "revision",
                "goal",
                "acceptance",
                "required_checks",
            )
        ),
        "Source, policy or test environment changed. Verify the revised assignment.",
    )


def proposal(db, t, a):
    info = operations.setting(db, "goal_diff_" + a["run"], {})
    paths = info.get("paths", [])
    gates = [
        r[0]
        for r in db.execute(
            "SELECT gate FROM goal_checks WHERE run=? AND status='passed' ORDER BY gate",
            (a["run"],),
        )
    ]
    # Free-form instructions, task text, raw provider logs and output never go in a patch.
    safe = [name for name in gates if not sensitive(name)]
    lines = [
        f"### T{t['id']} · {a['sha']}",
        "",
        f"Verified {len(gates)} source checks"
        + (" including " + ", ".join(safe) if safe else "")
        + ".",
        "Changed files include " + ", ".join(paths) + "."
        if paths
        else "Review the verified source diff for affected files.",
        "Review configuration and migration steps before deployment."
        if any(re.search(r"config|migration|schema", p, re.IGNORECASE) for p in paths)
        else "Review user-facing changes before release.",
        f"Rollback reference · {t['base']}",
    ]
    return "\n".join(lines)


def identity(db, t, a):
    return digest(
        encode(
            [
                a["digest"],
                a["run"],
                a["tree"],
                t["checkpoint"],
                t["target_sha"],
                t["candidate"],
                proposal(db, t, a),
            ]
        ).encode()
    )


def decision(db, t, a):
    entry = operations.setting(db, "goal_documentation_" + a["run"], {})
    return entry if t["candidate"] and entry.get("key") == identity(db, t, a) else None


def decide(db, run, candidate, reason, authorize=lambda: None):
    from .goals import now, plain, report, require_source

    t = db.execute("SELECT * FROM plans WHERE run=?", (run,)).fetchone()
    require(
        t
        and t["state"] in ("submitted", "reviewed")
        and candidate
        and t["candidate"] == candidate,
        "Prepare and inspect the exact current candidate.",
    )
    a = evidence(db, t)
    require(
        a and plain(reason),
        "Specify reviewed or a reason documentation is unnecessary.",
    )
    cfg = config(db)
    git.verify(cfg, t)
    with workflow.commit(db, cfg, t, guarded=True):
        authorize()
        require_source(db, t)
        operations.save(
            db,
            "goal_documentation_" + run,
            {
                "key": identity(db, t, a),
                "actor": access.actor.get(),
                "decision": reason,
                "at": now(),
            },
        )
        event(db, "goal.documentation", task_id=t["id"], run=run, candidate=candidate)
    return report(db, a["goal"])


def require_review(db, t):
    a = evidence(db, t)
    if not a:
        return
    require(
        decision(db, t, a),
        "Review the documentation proposal for this candidate with orvyn goal document.",
    )
    require(
        not t["decision"] and not t["uncertain"] and t["verdict"] == "PASS",
        "Outstanding task decision or review.",
    )
    require(
        not db.execute(
            "SELECT 1 FROM goals WHERE id=? AND state='paused'", (a["goal"],)
        ).fetchone(),
        "Resolve the paused goal before merging.",
    )


def matrix(db, t, a, body):
    current = (
        t["checkpoint"] == a["sha"]
        and t["run"] == a["run"]
        and not t["stale"]
        and t["target_sha"] == body["snapshot"]["tasks"][str(t["id"])]["target_sha"]
    )
    gates = {"Scope and source": current and a["state"] == "passed"}
    results = {
        row["gate"]: row
        for row in db.execute(
            "SELECT * FROM goal_checks WHERE run=? AND tree=?", (a["run"], a["tree"])
        )
    }
    for gate in body["plan"]["gates"]:
        row = results.get(gate["name"])
        gates["Test · " + gate["name"]] = bool(
            current
            and row
            and row["status"] == "passed"
            and row["profile"] == digest(encode(gate).encode())
        )
    for kind in ("build", "ci"):
        gates[kind.upper()] = current and bool(
            db.execute(
                """SELECT 1 FROM integrations WHERE id=? AND kind=? AND task=?
            AND run=? AND head=? AND target=? AND candidate=? AND passed=1""",
                (
                    t[kind],
                    kind,
                    t["id"],
                    a["run"],
                    a["sha"],
                    t["target_sha"],
                    t["candidate"],
                ),
            ).fetchone()
        )
    gates["Review"] = current and t["verdict"] == "PASS" and not t["decision"]
    gates["Documentation"] = current and bool(decision(db, t, a))
    gates["Owner merge approval"] = current and bool(
        t["approval"] and t["approval"] == a["sha"]
    )
    return gates


def changed(cfg, t, tree, start):
    paths = git.git(
        cfg["repo"],
        "diff",
        "--no-renames",
        "--no-ext-diff",
        "--name-only",
        "-z",
        start,
        tree,
        "--",
        raw=True,
    )
    names = [v.decode(errors="replace") for v in paths.split(b"\0") if v]
    return {
        "from": start,
        "tree": tree,
        "count": len(names),
        "paths": [
            name
            for name in names[:50]
            if re.fullmatch(r"[A-Za-z0-9_./-]{1,180}", name)
            and not sensitive(name)
            and not re.search(
                r"secret|token|credential|password|\.env|\.pem|\.key|id_rsa",
                name,
                re.IGNORECASE,
            )
        ],
    }
