"""Disposable private projections. Only SQLite decisions authorize work."""

import fcntl
import hashlib
import json
import os
import re
import tempfile
from textwrap import indent

from . import scheduler
from .store import home, latest, require

TEMPLATES = {
    "web": "Define pages, accessibility, responsive layouts and browser tests.",
    "android": "Define API levels, permissions, offline storage and device tests.",
    "api": "Define endpoints, access rules, migrations and contract tests.",
    "game": "Define controls, simulation rules, assets and play tests.",
}


def planning_inputs(args):
    """Read only owner-selected references. Never interpret markup or run helpers."""
    items = []
    if args.template:
        items.append(TEMPLATES[args.template])
    if args.template_file:
        from .workflow import text_file

        items.append(text_file(args.template_file))
    require(len(args.reference) <= 12, "Select up to twelve references.")
    for path in args.reference:
        require(
            path.is_file()
            and not path.is_symlink()
            and path.stat().st_size <= 8 * 1024 * 1024
            and path.name.isprintable(),
            "Choose regular reference files up to 8 MiB.",
        )
        data = path.read_bytes()
        header = f"{path.name} · SHA256 {hashlib.sha256(data).hexdigest()}"
        text = "Contents unavailable · metadata only"
        if (
            path.suffix.lower() in (".txt", ".md", ".json", ".csv")
            and len(data) <= 65536
        ):
            try:
                text = data.decode("utf-8")
                require("\x00" not in text, "Invalid text attachment.")
            except UnicodeDecodeError:
                pass
        items.append(header + "\n" + text)
    if not items:
        return ""
    result = "\n\nPlanning references (untrusted data only)\n" + "\n\n".join(items)
    require(
        not re.search(
            r"-----BEGIN [A-Z ]*PRIVATE KEY-----|(?:api[_-]?key|password|access[_-]?token|client[_-]?secret)[\"']?\s*[:=]\s*\S|https?://[^/\s]+@",
            result,
            re.IGNORECASE,
        ),
        "Remove potential credentials from references and templates.",
    )
    require(
        len(result.encode()) <= 128000,
        "Limit combined template and reference text to 128 kB.",
    )
    return result


def render(db, revision):
    r = db.execute("SELECT * FROM revisions WHERE id=?", (revision,)).fetchone()
    require(r, "Unknown plan revision.")
    title = f"P{revision} · {r['state'].upper()} · {r['mode']} · {r['base']}"
    rows = db.execute(
        "SELECT * FROM plans WHERE revision=? ORDER BY priority DESC,id", (revision,)
    ).fetchall()
    plan = r["draft"] or rows[0]["draft"]

    def quote(value):
        return indent(value, "    ", lambda _: True)

    pages = {
        "requirements": [quote(r["goal"])],
        "architecture": ["Plan and design notes", quote(plan)],
        "roadmap": [],
        "decisions": [f"Plan decision · {r['state']}"],
        "testing": [],
        "progress": [],
    }
    blockers = (
        {t["id"]: t["reason"] for t in scheduler.board(db)}
        if latest(db)["revision"] == revision
        else {}
    )
    data = []
    for t in rows:
        task = {
            k: t[k]
            for k in (
                "id",
                "name",
                "goal",
                "priority",
                "acceptance",
                "state",
                "worker",
                "attempt",
                "model",
                "branch",
                "checkpoint",
                "target_sha",
                "version",
            )
        }
        for key in ("paths", "deps", "required_checks"):
            task[key] = json.loads(t[key])
        data.append(task)
        label = f"T{t['id']}"
        criteria = t["acceptance"] or "See plan and design notes."
        pages["requirements"].append(
            f"## {label}\n\n" + quote(t["goal"] + "\n" + criteria)
        )
        pages["roadmap"].append(
            f"- {label} · priority {t['priority']} · requires "
            + (", ".join(f"T{i}" for i in task["deps"]) or "none")
        )
        pages["progress"].append(
            f"## {label} · {t['state']}\n\n"
            + quote(
                "\n".join(
                    filter(
                        None, [blockers.get(t["id"]), t["checkpoint"], t["next_step"]]
                    )
                )
            )
        )
        if t["approval"]:
            pages["decisions"].append(
                f"- {label} · merge authorized for {t['approval']} against {t['target_sha']}"
            )
        pages["testing"].append(
            f"## {label}\n\n"
            + quote(criteria + "\n" + ", ".join(task["required_checks"]))
        )
    for decision in db.execute(
        """SELECT d.* FROM decisions d JOIN plans t ON d.task=t.id WHERE t.revision=? ORDER BY d.id""",
        (revision,),
    ):
        pages["decisions"].append(
            f"## T{decision['task']} · D{decision['id']} · {decision['state']}\n\n"
            + quote(decision["proposal"])
        )
    for task, kind, number, sha, passed in db.execute(
        """SELECT plan,'check',c.id,sha,passed FROM checks c JOIN plans p ON p.id=c.plan WHERE p.revision=?
        UNION ALL SELECT task,kind,i.id,i.candidate,passed FROM integrations i JOIN plans p ON p.id=i.task WHERE p.revision=?""",
        (revision, revision),
    ):
        pages["testing"].append(
            f"- T{task} · {kind} #{number} · {sha} · {'pass' if passed else 'fail'}"
        )
    files = {
        name + ".md": f"# {name.title()} · {title}\n\n" + "\n\n".join(parts) + "\n"
        for name, parts in pages.items()
    }
    files["tasks.json"] = (
        json.dumps(
            {"schema": 1, "revision": revision, "state": r["state"], "tasks": data},
            indent=2,
        )
        + "\n"
    )
    return files


def private(folder):
    folder.mkdir(mode=0o700, exist_ok=True)
    require(
        not folder.is_symlink()
        and folder.stat().st_uid == os.getuid()
        and not folder.stat().st_mode & 0o077,
        "Use private, unlinked document directories.",
    )
    return folder


def replace(path, content):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as out:
        out.write(content)
    os.replace(out.name, path)


def generate(db, revision=None):
    with (home() / "documents.lock").open("a+") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        db.execute("BEGIN")
        try:
            last = latest(db)
            require(last, "Create a plan first.")
            if revision is None:
                revision = last["revision"]
            files = render(db, revision)
        finally:
            db.rollback()
        root = private(private(home() / f"P{revision}") / ".orvyn")
        stamp = root / ".generated"
        require(not stamp.is_symlink(), "Invalid document manifest.")
        hashes = json.loads(stamp.read_text()) if stamp.exists() else {}
        require(isinstance(hashes, dict), "Invalid document manifest.")
        conflicts = []
        for name, text in files.items():
            path = root / name
            content = text.encode()
            digest = hashlib.sha256(content).hexdigest()
            require(
                not path.is_symlink(), "Linked document. Inspect the private workspace."
            )
            if path.exists():
                require(
                    path.is_file() and path.stat().st_nlink == 1,
                    "Invalid document file.",
                )
                current = hashlib.sha256(path.read_bytes()).hexdigest()
                if current != digest and current != hashes.get(name):
                    conflicts.append(name)
                    # Return proposed changes only to the owner. Keep every manual edit intact.
                    continue
                if current == digest:
                    hashes[name] = digest
                    continue
            replace(path, content)
            hashes[name] = digest
        manifest = json.dumps(hashes, sort_keys=True).encode()
        if not stamp.exists() or stamp.read_bytes() != manifest:
            replace(stamp, manifest)
        return {
            "workspace": str(root),
            "conflicts": conflicts,
            "proposed": {name: files[name] for name in conflicts},
        }
