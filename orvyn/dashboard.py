"""Read-only dashboard projections. Git objects are pinned by the owner at launch."""

import difflib
import re
import secrets
import shutil
from pathlib import Path

from . import git, metrics, reporting
from .store import config, home, require

SENSITIVE = re.compile(
    r"(?i)password|passphrase|secret|credential|private.key|api[_-]?key|access.token|authorization:|bearer\s+|gh[pousr]_|github_pat_|sk-[a-z0-9_-]{14}|AKIA[A-Z0-9]{16}|sign[ -]?in|log[ -]?in|device[ _-]?code|auth.openai.com|oauth|(?:token|pin)\s*[:=]|https?://[^ /\n]+:[^ /\n]+@|[a-z0-9_-]{42,}"
)
SOURCE = {
    ".py",
    ".js",
    ".css",
    ".html",
    ".md",
    ".txt",
    ".rs",
    ".go",
    ".ts",
    ".jsx",
    ".tsx",
    ".c",
    ".cpp",
    ".h",
    ".java",
    ".sh",
    ".toml",
    ".json",
    ".yml",
    ".yaml",
}


def sensitive(text):
    return bool(SENSITIVE.search(re.sub(r"\x1b\[[0-9:;]*m", "", text)))


def tree(repo, sha):
    require(re.fullmatch("[0-9a-f]{40}|[0-9a-f]{64}", sha), "Use a full commit ID.")

    def run(*args):
        return git.git(repo, *args, local_only=True, raw=True)

    require(run("cat-file", "-t", sha) == b"commit\n", "Select a commit.")
    result = {}
    for line in run("ls-tree", "-rlz", sha).split(b"\0"):
        if not line:
            continue
        header, raw = line.split(b"\t", 1)
        mode, _kind, oid, size = header.split()
        path = raw.decode("utf8", "replace")
        if (
            mode not in (b"100644", b"100755")
            or int(size) > 131072
            or not path.isprintable()
            or path.encode() != raw
            or any(p.startswith(".") for p in path.split("/"))
            or Path(path).suffix.lower() not in SOURCE
            or re.search(
                r"(?i)token|auth|\.env|id_rsa|key|config|session|cookie|vault|\\", path
            )
            or sensitive(path)
        ):
            continue
        result[path] = oid.decode()
        require(len(result) <= 10000, "Snapshot too large.")
    return result


def blob(repo, oid):
    if not oid:
        return ""
    data = git.git(repo, "cat-file", "blob", oid, raw=True, local_only=True)
    require(len(data) <= 131072 and b"\0" not in data, "Binary or large file")
    text = data.decode()
    require(not sensitive(text), "Sensitive content")
    return text


class Dashboard:
    def __init__(self, db, args):
        self.repo = config(db)["repo"]
        self.trees = {sha: tree(self.repo, sha) for sha in args.files}
        self.playback = set(args.playback)
        self.audit = args.share_audit
        self.timeline_prefix = secrets.token_hex(12)
        self.timeline = getattr(args, "share_timeline", False)
        self.warnings = {}

    def read(self, db, route, q):
        def rows(sql):
            return [dict(r) for r in db.execute(sql)]

        if route.startswith("/timeline/"):
            from . import timeline

            require(self.timeline, "Private timeline")
            return timeline.read(db, route, q, self.timeline_prefix)
        if route == "/history":
            return metrics.history(db, int(q["days"]))
        if route == "/activity":
            require(self.audit, "Private history")
            return rows(
                "SELECT seq,created,plan,action FROM events ORDER BY seq DESC LIMIT 250"
            )
        if route == "/operations":
            return {
                "schedules": rows(
                    "SELECT id,kind,task,worker,start,end,zone,repeat,enabled FROM schedules"
                ),
                "backups": rows(
                    "SELECT destination,state,count(*) total FROM deliveries GROUP BY destination,state"
                ),
                "budgets": rows("SELECT * FROM budgets"),
                "spending": rows("SELECT * FROM spending"),
            }
        if route == "/health":
            report = reporting.health(db)
            return {
                "free": shutil.disk_usage(home()).free,
                "database": db.execute("PRAGMA page_count").fetchone()[0]
                * db.execute("PRAGMA page_size").fetchone()[0],
                "schema": db.execute("PRAGMA user_version").fetchone()[0],
                "rating": report["rating"],
                "score": report["score"],
                "metrics": report["metrics"],
            }
        if route == "/commits":
            return {
                "refs": list(self.trees),
                "sessions": rows(
                    """SELECT worker,substr(id,1,10) AS label,created,archived
                    FROM sessions ORDER BY rowid DESC LIMIT 200"""
                ),
                "checkpoints": rows(
                    "SELECT worker,checkpoint,updated,state FROM session_runs JOIN sessions ON session=sessions.id WHERE checkpoint IS NOT NULL ORDER BY updated DESC LIMIT 200"
                ),
            }
        if route in ("/tree", "/blob", "/changes", "/diff"):
            files = self.trees[q["ref"]]
            if route == "/tree":
                return sorted(files)
            if route == "/blob":
                return blob(self.repo, files[q["path"]])
            old = self.trees[q["base"]]
            if route == "/changes":
                return [
                    {
                        "path": k,
                        "change": "Added"
                        if k not in old
                        else "Deleted"
                        if k not in files
                        else "Modified",
                    }
                    for k in sorted(old.keys() | files.keys())
                    if old.get(k) != files.get(k)
                ]
            path = q["path"]
            require(path in old or path in files, "Unknown file")
            a, b = [blob(self.repo, t.get(path)).splitlines(True) for t in (old, files)]
            require(len(a) + len(b) < 5000, "Diff too large")
            return "".join(
                line
                if line.endswith("\n")
                else line + "\n\\ No newline at end of file\n"
                for line in difflib.unified_diff(a, b, "before", "after")
            )
        if route == "/playback":
            from .recording import listing, read

            if "id" not in q:
                return [r for r in listing(db) if r["id"] in self.playback]
            require(q["id"] in self.playback, "Private recording")
            return read(db, q["id"], int(q["frame"]))
        raise KeyError()
