"""Owner project snapshots. Never write to a checkout or trust a client root."""

import difflib
import hashlib
import json
import os
import re
import stat
import subprocess
import tempfile
import unicodedata

from . import git, operations, policy
from .scheduler import contains
from .store import Problem, config, event, home, require, write

MIB = 1 << 20
SENSITIVE = {
    "revert",
    "delete",
    "restore",
    "publish",
    "profile",
    "terminal",
    "import",
    "revoke",
}
FLAGS = {"inspect", "edit", "run", "preview", "terminal", "restore"}


def enabled(flag):
    return flag in FLAGS and flag not in os.getenv("ORVYN_DEV_DISABLE", "").split(",")


def digest(data):
    return hashlib.sha256(data).hexdigest()


def encode(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"))


def path_ok(name):
    require(
        isinstance(name, str)
        and name.isprintable()
        and len(name.encode()) <= 1024
        and not set(name).intersection("\\:")
        and all(
            p
            and p == p.rstrip(" .")
            and p.casefold() not in {".git", "git~1", ".orvyn"}
            and len(p.encode()) <= 255
            for p in name.split("/")
        ),
        "Use a project-relative path without traversal or Git metadata.",
    )
    return name


def validate(tree):
    require(len(tree) <= 10000, "Project exceeds 10,000 files.")
    seen = {}
    for path in tree:
        root = ""
        for part in path_ok(path).split("/"):
            require(root not in tree, "A file blocks this directory.")
            root = (root + "/" + part).lstrip("/")
            require(
                seen.setdefault(unicodedata.normalize("NFKC", root).casefold(), root)
                == root,
                "Ambiguous filename.",
            )


def local(repo, *args):
    return git.git(repo, *args, local_only=True)


def refs(repo):
    return dict(
        line.split(" ", 1)
        for line in local(
            repo,
            "for-each-ref",
            "--format=%(refname) %(objectname)",
            "refs/heads",
            "refs/remotes",
            "refs/orvyn/verified",
        ).splitlines()
    )


def graph(db, offset):
    repo = config(db)["repo"]
    require(type(offset) is int and 0 <= offset <= 100000, "Invalid history offset.")
    tasks = {
        r["checkpoint"]: dict(r)
        for r in db.execute(
            "SELECT id,worker,attempt,checkpoint,base,branch FROM plans WHERE checkpoint IS NOT NULL"
        )
    }
    # A paired project can report a remote SHA that has not been fetched here.
    tasks = {
        sha: t
        for sha, t in tasks.items()
        if sha and re.fullmatch("[a-f0-9]{40}|[a-f0-9]{64}", sha)
    }
    if tasks:
        available = plumbing(
            repo,
            ["cat-file", "--batch-check"],
            "".join(sha + "\n" for sha in tasks).encode(),
        ).decode()
        tasks = {
            r.split()[0]: tasks[r.split()[0]]
            for r in available.splitlines()
            if " commit " in r
        }
    tips = refs(repo)
    roots = list(dict.fromkeys([*tips.values(), *tasks]))
    require(0 < len(roots) <= 1000, "Select a project with 1–1000 local tips.")
    out = local(
        repo,
        "log",
        "--topo-order",
        "--max-count=60",
        f"--skip={offset}",
        "--format=%H%x00%P%x00%an%x00%aI%x00%s%x00",
        *roots,
        "--",
    )
    parts = out.split("\0")
    rows = []
    for i in range(0, len(parts) - 4, 5):
        sha, parents, author, date, subject = parts[i : i + 5]
        sha = sha.strip()
        rows.append(
            {
                "sha": sha,
                "parents": parents.split(),
                "author": author,
                "date": date,
                "subject": subject[:240],
                "task": tasks.get(sha),
                "refs": [r for r, h in tips.items() if h == sha],
            }
        )
    return rows


def snapshot(repo, sha):
    raw = git.git(repo, "ls-tree", "-rlz", sha, raw=True, local_only=True)
    entries = []
    size = 0
    for line in raw.split(b"\0"):
        if not line:
            continue
        meta, path = line.split(b"\t", 1)
        mode, kind, oid, n = meta.split()
        require(
            mode in (b"100644", b"100755") and kind == b"blob",
            "Symlinks, Git links and special entries cannot be opened.",
        )
        size += int(n)
        require(
            size <= 32 * MIB and len(entries) < 10000,
            "Snapshot exceeds 32 MiB or 10,000 files.",
        )
        entries.append((path.decode(), mode.decode(), oid, int(n)))
    validate(dict.fromkeys(x[0] for x in entries))
    data = plumbing(
        repo, ["cat-file", "--batch"], b"".join(x[2] + b"\n" for x in entries)
    )
    tree, blobs = {}, {}
    pos = 0
    for path, mode, oid, n in entries:
        end = data.index(b"\n", pos)
        require(
            data[pos:end].split() == [oid, b"blob", str(n).encode()], "Source changed."
        )
        body = data[end + 1 : end + 1 + n]
        pos = end + 2 + n
        require(len(body) == n, "Incomplete source.")
        blobs[digest(body)] = body
        tree[path] = [mode, digest(body)]
    return tree, blobs


def plumbing(repo, args, data, **env):
    cmd = [
        "git",
        "-C",
        repo,
        "-c",
        "core.hooksPath=/dev/null",
        "-c",
        "core.fsmonitor=false",
        "-c",
        "commit.gpgSign=false",
        *args,
    ]
    if policy.isolated and not policy.filtered:
        cmd = policy.runner(cmd)
    p = subprocess.run(
        cmd,
        check=False,
        input=data,
        capture_output=True,
        timeout=60,
        env=policy.environment() | env,
    )
    require(p.returncode == 0, "Local Git operation failed. Check source and branch.")
    return p.stdout


def current(db):
    return db.execute("SELECT coalesce(max(id),0) FROM dev_revisions").fetchone()[0]


def revision(db, n):
    r = db.execute("SELECT * FROM dev_revisions WHERE id=?", (n,)).fetchone()
    require(
        r and digest(r["tree"].encode()) == r["digest"], "Missing or damaged revision."
    )
    tree = json.loads(r["tree"])
    validate(tree)
    return json.loads(r["source"]), tree


def blob(db, key):
    r = db.execute("SELECT body FROM dev_blobs WHERE hash=?", (key,)).fetchone()
    require(r and digest(r[0]) == key, "Missing or damaged file.")
    return r[0]


def verify(db, tree):
    size = 0
    for mode, key in tree.values():
        require(mode in ("100644", "100755"), "Unsupported mode.")
        size += len(blob(db, key))
        require(size <= 32 * MIB, "Snapshot exceeds 32 MiB.")


def changed(a, b):
    return sorted(k for k in a.keys() | b.keys() if a.get(k) != b.get(k))


def compare(db, a, b, extra=None):
    result = []
    remaining = 200000
    for p in changed(a, b):
        line = f"{a.get(p, ['–'])[0]} → {b.get(p, ['–'])[0]}  {p}"
        patch = ""
        if remaining > 0:
            data = [
                (extra[t[p][1]] if extra and t[p][1] in extra else blob(db, t[p][1]))
                if p in t
                else b""
                for t in (a, b)
            ]
            if any(len(x) > 65536 or b"\0" in x or x.count(b"\n") > 2000 for x in data):
                patch = "Binary or large change"
            else:
                patch = "".join(
                    difflib.unified_diff(
                        *(x.decode(errors="replace").splitlines(True) for x in data),
                        fromfile="a/" + p,
                        tofile="b/" + p,
                    )
                )[:remaining]
            remaining -= len(patch) + 1
        else:
            patch = "Diff limit reached"
        result.append({"path": p, "label": line, "patch": patch})
    return result


def check_live(repo, source, paths, base):
    # Only inspect a worktree checked out at this exact branch. Never follow links.
    for record in local(repo, "worktree", "list", "--porcelain").split("\n\n"):
        fields = dict(line.partition(" ")[::2] for line in record.splitlines())
        if not fields.get("branch") or fields["branch"] != source["ref"]:
            continue
        require(fields.get("HEAD") == source["sha"], "Checkout moved.")
        for path in paths:
            check_file(fields["worktree"], path, base)


def check_file(root, path, base):
    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_DIRECTORY
    require(os.path.isabs(root), "Unrecognized checkout.")
    fd = os.open("/", flags)
    try:
        # Walk the registered root as well as the relative file, using descriptors.
        parts = [p for p in root.split("/") if p] + path_ok(path).split("/")
        for part in parts[:-1]:
            more = os.open(part, flags, dir_fd=fd)
            os.close(fd)
            fd = more
        with os.fdopen(
            os.open(parts[-1], os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=fd),
            "rb",
        ) as f:
            s = os.fstat(f.fileno())
            require(
                stat.S_ISREG(s.st_mode)
                and s.st_nlink == 1
                and path in base
                and bool(s.st_mode & 0o100) == (base[path][0] == "100755")
                and digest(f.read(32 * MIB + 1)) == base[path][1],
                "Checkout changed. Review newer work.",
            )
    except FileNotFoundError:
        require(path not in base, "Source file removed.")
    except OSError:
        raise Problem("Unsafe or inaccessible checkout path.") from None
    finally:
        os.close(fd)


def fresh(db, source):
    cfg = config(db)
    if source["ref"]:
        require(
            refs(cfg["repo"]).get(source["ref"]) == source["sha"],
            "Branch advanced. Open the newer source.",
        )
    if source["task"]:
        t = db.execute("SELECT * FROM plans WHERE id=?", (source["task"],)).fetchone()
        require(
            t
            and t["state"] not in operations.ACTIVE
            and [t["checkpoint"], t["attempt"], t["version"]]
            == [source["sha"], source["attempt"], source["version"]],
            "Worker changed. Reopen its checkpoint.",
        )
    operations.check_stop(db, source.get("worker"))


def guard(db, n):
    operations.check_stop(db)
    require(current(db) == n, "Draft advanced. Refresh before saving.")


def insert(db, parent, source, tree, kind):
    text = encode(tree)
    return db.execute(
        "INSERT INTO dev_revisions(parent,source,tree,digest,kind) VALUES(?,?,?,?,?)",
        (parent, encode(source), text, digest(text.encode()), kind),
    ).lastrowid


def mutate(db, d, authorize):
    op, n = d["op"], d["revision"]
    cfg = config(db)
    repo = cfg["repo"]
    guard(db, n)
    blobs = {}
    baseline = None
    if op == "open":
        row = next(
            (x for x in graph(db, d.get("offset", 0)) if x["sha"] == d["sha"]), None
        )
        require(row, "Select a locally verified history entry.")
        ref = d.get("ref", "")
        require(ref in (row["refs"] or [""]), "Branch changed.")
        source = {"sha": row["sha"], "ref": ref, "task": None}
        if row["task"]:
            t = db.execute(
                "SELECT * FROM plans WHERE id=?", (row["task"]["id"],)
            ).fetchone()
            source.update(
                task=t["id"],
                attempt=t["attempt"],
                version=t["version"],
                worker=t["worker"],
                base=t["base"],
                paths=json.loads(t["paths"]),
            )
        tree, blobs = snapshot(repo, row["sha"])
        source["root"] = n + 1
        if source.get("base") and source["base"] != source["sha"]:
            require(
                re.fullmatch("[a-f0-9]{40}|[a-f0-9]{64}", source["base"]),
                "Missing verified worker base.",
            )
            baseline, baseblobs = snapshot(repo, source["base"])
            blobs.update(baseblobs)
            source["baseline"] = n + 1
            source["root"] = n + 2
    elif op == "restore":
        source, tree = revision(db, d["target"])
        verify(db, tree)
        verify(db, revision(db, n)[1])
    else:
        source, old = revision(db, n)
        tree = old.copy()
        fresh(db, source)
        if op == "revert":
            require(
                source["ref"] or source["task"],
                "Open the current destination branch first.",
            )
            _, tree = revision(db, d["target"])
            verify(db, tree)
            verify(db, old)
        elif op == "import":
            for path, item in d["changes"].items():
                path_ok(path)
                if item is None:
                    tree.pop(path)
                else:
                    mode, body = item
                    key = digest(body)
                    blobs[key] = body
                    tree[path] = [mode, key]
        elif op != "checkpoint":
            path = path_ok(d["path"])
            if op == "create":
                require(path not in tree, "File already exists.")
                tree[path] = ["100644", digest(b"")]
            else:
                require(path in tree and tree[path][1] == d["hash"], "File changed.")
            if op in ("save", "create"):
                body = d["text"].encode()
                require(
                    len(body) <= MIB and b"\0" not in body,
                    "Use UTF-8 text up to 1 MiB.",
                )
                if op == "save":
                    previous = blob(db, tree[path][1])
                    require(
                        len(previous) <= MIB and b"\x00" not in previous,
                        "Read-only file.",
                    )
                    previous.decode()
                tree[path] = [tree[path][0], digest(body)]
                blobs[digest(body)] = body
            elif op == "rename":
                dest = path_ok(d["dest"])
                require(dest not in tree, "Destination already exists.")
                tree[dest] = tree.pop(path)
            elif op == "delete":
                del tree[path]
            else:
                raise Problem("Unknown edit.")
        validate(tree)
        base = revision(db, source["root"])[1]
        touched = changed(old, tree)
        for path in touched:
            require(
                not source.get("paths")
                or any(contains(p, path) for p in source["paths"]),
                "Outside task scope.",
            )
        if touched:
            check_live(repo, source, touched, base)
    with write(db, lease=cfg["lease"]):
        authorize()
        guard(db, n)
        if op not in ("restore", "open"):
            fresh(db, source)
        if op == "open" and source["ref"]:
            require(refs(repo).get(source["ref"]) == source["sha"], "Branch advanced.")
        for key, body in blobs.items():
            db.execute("INSERT OR IGNORE INTO dev_blobs VALUES(?,?)", (key, body))
        require(
            (db.execute("SELECT sum(length(body)) FROM dev_blobs").fetchone()[0] or 0)
            <= 96 * MIB,
            "Draft storage full.",
        )
        if baseline is not None:
            base_source = {
                "sha": source["base"],
                "ref": "",
                "task": None,
                "root": n + 1,
            }
            insert(db, None, base_source, baseline, "worker base")
            verify(db, baseline)
        if op in ("restore", "revert"):
            require(
                not db.execute(
                    "SELECT 1 FROM dev_runs WHERE state IN ('running','revoked')"
                ).fetchone(),
                "A new job started.",
            )
            oldsource, prior = revision(db, n)
            recovery = insert(db, n, oldsource, prior, "recovery")
            verify(db, revision(db, recovery)[1])
        result = insert(
            db, d.get("target") if op == "restore" else n or None, source, tree, op
        )
        verify(db, revision(db, result)[1])
        event(db, "develop." + op, number=result)
    return {
        "revision": result,
        "recovery": recovery if op in ("restore", "revert") else None,
    }


def publish(db, n, authorize):
    cfg = config(db)
    repo = cfg["repo"]
    source, tree = revision(db, n)
    require(
        source["ref"] or source["task"],
        "Detached snapshot. Reopen a current branch to publish.",
    )
    guard(db, n)
    fresh(db, source)
    base = revision(db, source["root"])[1]
    names = changed(base, tree)
    require(names, "No changes.")
    check_live(repo, source, names, base)
    branch = f"refs/heads/owner/draft-{n}"
    record = db.execute(
        "SELECT * FROM dev_publications WHERE revision=?", (n,)
    ).fetchone()
    if record:
        sha = record["sha"]
        require(
            record["branch"] == branch
            and snapshot(repo, sha)[0] == tree
            and local(repo, "rev-parse", sha + "^") == source["sha"],
            "Pending publication changed.",
        )
    else:
        with tempfile.TemporaryDirectory(dir=home()) as tmp:

            def run(*args, data=b""):
                return (
                    plumbing(
                        repo,
                        args,
                        data,
                        GIT_INDEX_FILE=tmp + "/index",
                        GIT_AUTHOR_NAME="Orvyn owner",
                        GIT_AUTHOR_EMAIL="owner@localhost",
                        GIT_COMMITTER_NAME="Orvyn owner",
                        GIT_COMMITTER_EMAIL="owner@localhost",
                    )
                    .decode()
                    .strip()
                )

            run("read-tree", source["sha"])
            lines = []
            for p in names:
                if p in tree:
                    mode, key = tree[p]
                    oid = run("hash-object", "-w", "--stdin", data=blob(db, key))
                else:
                    mode, oid = "0", "0" * len(source["sha"])
                lines.append(f"{mode} {oid}\t{p}\0")
            run("update-index", "-z", "--index-info", data="".join(lines).encode())
            sha = run(
                "commit-tree",
                run("write-tree"),
                "-p",
                source["sha"],
                "-m",
                f"Owner draft {n} for review",
            )
        require(snapshot(repo, sha)[0] == tree, "Published tree mismatch.")
        with write(db, lease=cfg["lease"]):
            authorize()
            guard(db, n)
            db.execute(
                "INSERT INTO dev_publications VALUES(?,?,?,'pending')", (n, branch, sha)
            )
    with write(db, lease=cfg["lease"]):
        authorize()
        guard(db, n)
        fresh(db, source)
        if refs(repo).get(branch) != sha:
            require(not record or record["state"] == "pending", "Published ref moved.")
            require(branch not in refs(repo), "Owner branch already exists.")
            commands = []
            if source["ref"]:
                commands.append(f"verify {source['ref']} {source['sha']}")
            commands.append(f"create {branch} {sha}")
            plumbing(
                repo,
                ["update-ref", "--stdin", "--no-deref"],
                ("\n".join(commands) + "\n").encode(),
            )
        db.execute("UPDATE dev_publications SET state='created' WHERE revision=?", (n,))
        event(db, "develop.publish", number=n)
    return {"branch": branch, "sha": sha}


def overview(db):
    from . import devrunner, goals

    n = current(db)
    source, tree = revision(db, n) if n else ({}, {})
    stale = False
    if n:
        try:
            fresh(db, source)
        except Problem:
            stale = True

    def rows(query):
        return [dict(x) for x in db.execute(query)]

    return {
        "revision": n,
        "source": source,
        "stale": stale,
        "files": sorted(tree),
        "history": rows(
            "SELECT id,parent,kind,digest,created,json_extract(source,'$.sha') sha FROM dev_revisions ORDER BY id DESC"
        ),
        "profiles": rows("SELECT * FROM dev_profiles ORDER BY id DESC"),
        "runs": rows(
            "SELECT id,revision,profile,kind,state,code,elapsed,created FROM dev_runs ORDER BY id DESC LIMIT 60"
        ),
        "publications": rows("SELECT * FROM dev_publications"),
        "flags": sorted(f for f in FLAGS if enabled(f)),
        "runner": devrunner.capabilities(),
        "goal_docs": goals.report(db)["documentation"] if goals.latest(db) else None,
    }


def service(db, s, d, authorize, confirmed=False):
    cfg = config(db)
    require(
        enabled("inspect")
        and cfg["lease"] != "simulation"
        and git.remote_id(cfg["repo"]) == cfg["remote"],
        "Development disabled or project identity changed.",
    )
    op = d["op"]
    if "revision" in d:
        require(type(d["revision"]) is int and d["revision"] >= 0, "Invalid revision.")
    require(op not in SENSITIVE or confirmed, "Review and confirm this action.")
    if op == "overview":
        return overview(db)
    if op == "lanes":
        offset = d.get("offset", 0)
        require(type(offset) is int and 0 <= offset <= 100000, "Invalid offset.")
        return local(
            cfg["repo"],
            "log",
            "--graph",
            "--no-color",
            "--decorate=short",
            "--branches",
            "--remotes",
            "--format=%h%d %s",
            "--max-count=60",
            f"--skip={offset}",
            "--",
        )[:32000]
    if op == "graph":
        return graph(db, d.get("offset", 0))
    n = d["revision"]
    if op == "read":
        _, tree = revision(db, n)
        path = path_ok(d["path"])
        require(path in tree, "File not found.")
        mode, key = tree[path]
        body = blob(db, key)
        try:
            text = body.decode() if len(body) <= MIB and b"\0" not in body else None
        except UnicodeDecodeError:
            text = None
        return {"text": text, "mode": mode, "hash": key, "size": len(body)}
    if op == "diff":
        return compare(db, revision(db, d["before"])[1], revision(db, n)[1])
    if op == "review":
        from .devrunner import reviewed

        before = revision(db, n)[1]
        after = before.copy()
        extra = {}
        for path, item in reviewed(s, d).items():
            if item is None:
                after.pop(path)
            else:
                key = digest(item[1])
                extra[key] = item[1]
                after[path] = [item[0], key]
        return compare(db, before, after, extra)
    if op == "output":
        r = db.execute(
            "SELECT * FROM dev_runs WHERE id=? AND revision=?", (d["run"], n)
        ).fetchone()
        require(r, "Unknown run.")
        result = dict(r)
        if r["kind"] == "test" and r["output"]:
            tree = revision(db, n)[1]
            links = []
            for m in re.finditer(
                r'(?:File "|^|\s)(?:/work/)?([a-zA-Z0-9_./-]+)(?:", line |:)([0-9]{1,7})',
                r["output"],
            ):
                if m[1] in tree and len(links) < 24:
                    links.append([m[1], int(m[2])])
            result["links"] = links
        return result
    if op in (
        "open",
        "save",
        "create",
        "delete",
        "rename",
        "restore",
        "revert",
        "checkpoint",
        "publish",
        "import",
    ):
        require(
            enabled("edit") and (op not in ("restore", "revert") or enabled("restore")),
            "Editing or restore disabled.",
        )
        if op == "publish":
            return publish(db, n, authorize)
        if op in ("restore", "revert"):
            require(
                not db.execute(
                    "SELECT 1 FROM dev_runs WHERE state IN ('running','revoked')"
                ).fetchone(),
                "Wait for active jobs to stop.",
            )
            require(not s.jobs, "Close active runners before restoring.")
        if op == "import":
            from .devrunner import reviewed

            d = dict(d, changes=reviewed(s, d))
        return mutate(db, d, authorize)
    from .devrunner import action

    return action(db, s, d, authorize)
