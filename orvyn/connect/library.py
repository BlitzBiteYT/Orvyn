"""Data-only skill packages and portable team templates."""

import json
import re
import time

from .. import operations, plugins, profiles
from ..develop import digest, encode
from ..store import Problem, event, require, unique_fields

CATALOG = {
    "Development": ["GitHub", "GitLab", "Bitbucket", "Gitea"],
    "Storage": ["Google Drive", "OneDrive", "Dropbox"],
    "Documents": ["Google Docs", "Google Sheets", "Google Slides", "Notion"],
    "Messaging": [
        "Discord",
        "Telegram",
        "Slack",
        "Microsoft Teams",
        "Gmail",
        "Outlook",
    ],
    "Projects": ["Linear", "Jira", "Trello", "Asana"],
    "Deployment": ["Vercel", "Netlify", "Railway", "Render", "Cloudflare"],
    "Data": ["Supabase", "Firebase", "PostgreSQL", "MongoDB"],
    "Design": ["Figma", "Canva"],
    "Models": ["OpenAI", "Anthropic", "Gemini", "Ollama", "OpenRouter"],
    "Monitoring": ["Sentry", "Grafana", "Datadog"],
    "Automation": ["n8n", "Zapier", "Make", "Webhooks"],
    "Custom": ["MCP", "REST", "Local tools"],
}
GUIDES = {
    "Code Reviewer": "Review only the proposed diff. Rank findings by impact, cite paths and lines, describe reproducible failures and missing tests.",
    "Senior Developer": "Identify the smallest change consistent with existing conventions. Implement only approved paths, run checks and report tradeoffs.",
    "UI/UX Designer": "Sketch empty, loading, error and success states. Verify keyboard navigation, contrast, narrow screens and responsive layouts.",
    "Debugger": "Reproduce the issue, isolate its cause with a failing regression, apply a minimal fix and report before and after results.",
    "Test Engineer": "List acceptance criteria, boundary and failure cases. Run approved regression checks and separate observed results from gaps.",
    "Documentation Writer": "Verify commands against the implementation. Write a quick start, examples, recovery procedure and change summary.",
    "GitHub Manager": "Group selected issues, identify duplicates, propose branches and draft pull requests. Leave all publishing to the owner.",
    "Research Assistant": "Use only authorized sources. Cite revision, date, scope, confidence and conflicting evidence for each conclusion.",
    "DevOps Engineer": "Check the target environment and build requirements. Propose deployment verification and rollback. Never deploy without approval.",
    "Database Engineer": "Design a transactional migration, test on an isolated copy and verify restoration before proposing any production change.",
    "Accessibility Reviewer": "Test keyboard order, focus restoration, labels, contrast and screen reader announcements. Include reproduction steps.",
    "Release Manager": "Compare verified changes with prior release notes. Prepare a version proposal, checklist, known risks and rollback instructions.",
    "GitHub Issue Resolver": "Read the selected issue. Reproduce at the target revision, add a regression test, fix only approved paths and prepare a pull request draft for review.",
}


def key(data):
    return digest(encode(data).encode())


def label(value):
    require(
        isinstance(value, str)
        and re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._-]{0,63}", value),
        "Use a short identifier.",
    )
    return value


def builtin():
    return [
        {
            "id": name.lower().replace("/", "-").replace(" ", "-"),
            "name": name,
            "version": "1.0.0",
            "instructions": body,
            "requires": ["github.issue.read"]
            if name == "GitHub Issue Resolver"
            else [],
        }
        for name, body in GUIDES.items()
    ]


def parse(raw):
    require(
        isinstance(raw, str) and 0 < len(raw.encode()) <= 16384,
        "Use a package up to 16 KiB.",
    )
    if raw.startswith("---\n"):
        header, sep, text = raw[4:].partition("\n---\n")
        require(sep and len(header.splitlines()) <= 10, "Invalid skill header.")
        spec = {"instructions": text.strip()}
        for line in header.splitlines():
            k, colon, v = line.partition(":")
            v = v.strip()
            require(colon and k not in spec, "Invalid or duplicate field.")
            if v.startswith("[") and v.endswith("]"):
                v = [item.strip() for item in v[1:-1].split(",") if item.strip()]
            spec[k] = v
    else:
        spec = json.loads(raw, object_pairs_hook=unique_fields)
    require(isinstance(spec, dict), "Expected a package object.")
    if "api" in spec:
        plugins.validate(spec)
        return "plugin", spec
    require(
        {"name", "id", "version", "instructions"}
        <= spec.keys()
        <= {
            "name",
            "id",
            "version",
            "instructions",
            "requires",
            "dependencies",
            "inputs",
            "outputs",
            "category",
            "author",
        },
        "Unsupported skill fields.",
    )
    label(spec["id"])
    require(
        re.fullmatch(r"\d{1,5}\.\d{1,5}\.\d{1,5}", spec["version"])
        and 0 < len(spec["instructions"].strip()) <= 4000,
        "Use a semantic version and up to 4000 instruction characters.",
    )
    for k in ("name", "category", "author"):
        value = spec.get(k, "local")
        require(
            isinstance(value, str) and value.isprintable() and 0 < len(value) <= 80,
            "Invalid skill metadata.",
        )
    for k in ("requires", "inputs", "outputs"):
        values = spec.get(k, [])
        require(
            isinstance(values, list)
            and len(values) <= 24
            and all(label(v) for v in values),
            "Invalid capability list.",
        )
    deps = spec.get("dependencies", [])
    require(
        type(deps) is list
        and len(deps) <= 8
        and all(isinstance(i, str) and re.fullmatch("[0-9a-f]{64}", i) for i in deps)
        and len(set(deps)) == len(deps),
        "Pin up to eight unique skill dependencies.",
    )
    spec.setdefault("requires", [])
    return "skill", spec


def skills(db):
    from .packages import trusted

    available = {key(x): x for x in builtin()}
    for h, body, name, version in db.execute(
        "SELECT digest,body,name,version FROM cx_packages WHERE kind='skill'"
    ):
        try:
            trusted(db, h)
            spec = json.loads(body, object_pairs_hook=unique_fields)
            if key(spec) == h and spec["id"] == name and spec["version"] == version:
                available[h] = spec
        except (
            ValueError,
            KeyError,
            TypeError,
            RecursionError,
            Problem,
            OSError,
            AttributeError,
        ):
            continue  # Quarantine damaged versions without blocking unrelated workers.
    for _ in range(len(available)):
        bad = [
            h
            for h, s in available.items()
            if not set(s.get("dependencies", [])) <= available.keys()
        ]
        if not bad:
            break
        for h in bad:
            del available[h]
    return available


def dependencies(db, spec):
    available = skills(db)
    pending = list(spec.get("dependencies", []))
    result = {}
    while pending:
        h = pending.pop()
        if h in result:
            continue
        require(
            h in available and len(result) < 3 and available[h]["id"] != spec["id"],
            "Install and review dependencies first. At most three additional skills fit.",
        )
        result[h] = available[h]
        pending.extend(available[h].get("dependencies", []))
    return result


def assigned(db, worker):
    ids = [
        r[0]
        for r in db.execute(
            "SELECT digest FROM cx_assign WHERE worker=? ORDER BY digest", (worker,)
        )
    ]
    if not ids:
        return []
    available = skills(db)
    require(all(i in available for i in ids), "Review unavailable skills.")
    require(
        all(set(available[i].get("dependencies", [])) <= set(ids) for i in ids),
        "Restore required skill assignments.",
    )
    return [available[i] for i in ids]


def install(db, raw):
    kind, spec = parse(raw)
    h = key(spec)
    name = spec.get("id", spec["name"])
    if kind == "skill":
        require(
            name not in {x["id"] for x in builtin()}, "Built-in names are reserved."
        )
    previous = db.execute(
        "SELECT digest FROM cx_packages WHERE kind=? AND name=? AND version=?",
        (kind, name, spec["version"]),
    ).fetchone()
    require(not previous or previous[0] == h, "Version already exists. Increment it.")
    db.execute(
        "INSERT OR IGNORE INTO cx_packages VALUES(?,?,?,?,?,?)",
        (h, kind, name, spec["version"], encode(spec), int(time.time())),
    )
    if kind == "plugin":
        if spec["permissions"]["network"]:
            from . import adapters

            adapters.online(db)
            require(adapters.enabled("WRITES"), "External writes disabled.")
        db.execute(
            "INSERT OR REPLACE INTO plugins VALUES(?,?,?,1,NULL)",
            (name, h, encode(spec)),
        )
        operations.save(
            db,
            "cursor_" + name,
            db.execute("SELECT coalesce(max(seq),0) FROM events").fetchone()[0],
        )
        event(db, "plugin.approved", plugin=name, sha=h)
    return h


def assign(db, worker, h, remove=False):
    require(worker in profiles.SLOTS, "Unknown worker.")
    if remove:
        db.execute("DELETE FROM cx_assign WHERE worker=? AND digest=?", (worker, h))
        remaining = [
            r[0]
            for r in db.execute(
                "SELECT digest FROM cx_assign WHERE worker=?", (worker,)
            )
        ]
        require(
            all(
                h not in s.get("dependencies", [])
                for k, s in skills(db).items()
                if k in remaining
            ),
            "Detach dependent skills first.",
        )
        return
    available = skills(db)
    require(h in available, "Unknown skill.")
    spec = available[h]
    if spec in builtin():
        db.execute(
            "INSERT OR IGNORE INTO cx_packages VALUES(?,?,?,?,?,?)",
            (h, "skill", spec["id"], spec["version"], encode(spec), int(time.time())),
        )
    db.execute(
        "DELETE FROM cx_assign WHERE worker=? AND digest IN (SELECT digest FROM cx_packages WHERE kind='skill' AND name=?)",
        (worker, spec["id"]),
    )
    assigned_now = [
        r[0]
        for r in db.execute("SELECT digest FROM cx_assign WHERE worker=?", (worker,))
    ]
    require(
        len(assigned_now) < 4
        and set(spec.get("dependencies", [])) <= set(assigned_now),
        "Assign reviewed dependencies first. Four skills maximum.",
    )
    db.execute("INSERT INTO cx_assign VALUES(?,?)", (worker, h))
    assigned(db, worker)


def template(db):
    # Portable role settings and dependency pins only. No prompts or account identifiers.
    return {
        "format": 1,
        "workers": [
            {
                "worker": w,
                "effort": profiles.profile(db, w)["effort"],
                "skills": sorted(
                    [key(x) for x in assigned(db, w)],
                    key=lambda h: len(dependencies(db, skills(db)[h])),
                ),
            }
            for w in profiles.SLOTS
        ],
    }


def project_template(db):
    """Export trigger recipes only. Drop all aliases, destinations and counters."""
    from .service import rule

    recipes = []
    for (raw,) in db.execute("SELECT body FROM cx_rules ORDER BY name"):
        try:
            body = rule(json.loads(raw))
        except (Problem, ValueError, TypeError):
            continue
        if body.get("source") or body["trigger"].startswith("github."):
            continue
        recipes.append(
            {k: v for k, v in body.items() if k not in ("notify", "source", "expires")}
        )
    data = template(db)
    available = skills(db)
    return dict(
        data,
        format=2,
        recipes=recipes,
        requested=sorted(
            {
                tool
                for row in data["workers"]
                for h in row["skills"]
                for tool in available[h].get("requires", [])
            }
        ),
    )


def validate_team(db, data):
    if type(data) is dict and data.get("format") == 2:
        from .service import rule

        require(
            type(data["format"]) is int
            and set(data) == {"format", "workers", "recipes", "requested"}
            and type(data["recipes"]) is list
            and len(data["recipes"]) <= 50,
            "Invalid project template.",
        )
        validate_team(db, {"format": 1, "workers": data["workers"]})
        available = skills(db)
        for body in data["recipes"]:
            require(
                type(body) is dict
                and set(body)
                <= {"trigger", "skill", "limit", "cooldown", "every", "otherwise"}
                and body.get("trigger") in ("submitted", "tested", "completed")
                and body.get("skill") in available,
                "Use portable, installed draft recipes.",
            )
            rule(dict(body, expires=int(time.time()) + 86400))
        requested = sorted(
            {
                tool
                for row in data["workers"]
                for h in row["skills"]
                for tool in available[h].get("requires", [])
            }
        )
        require(
            data["requested"] == requested, "Requests must match the installed skills."
        )
        return {
            "current": project_template(db),
            "incoming": data,
            "omitted": [
                "accounts",
                "permissions",
                "notifications",
                "private sources",
                "history",
                "credentials",
                "sessions",
            ],
        }

    require(
        isinstance(data, dict)
        and set(data) == {"format", "workers"}
        and type(data["format"]) is int
        and data["format"] == 1
        and isinstance(data["workers"], list)
        and 0 < len(data["workers"]) <= len(profiles.SLOTS),
        "Unsupported team format.",
    )
    seen = set()
    available = skills(db)
    for row in data["workers"]:
        require(
            set(row) == {"worker", "skills", "effort"}
            and row["worker"] in profiles.SLOTS
            and row["worker"] not in seen
            and row["effort"] in profiles.EFFORTS
            and isinstance(row["skills"], list)
            and len(row["skills"]) <= 4
            and all(h in available for h in row["skills"])
            and len({available[h]["id"] for h in row["skills"]}) == len(row["skills"]),
            "Invalid role or missing skill. Install each reviewed dependency first.",
        )
        prior = set()
        for h in row["skills"]:
            require(
                set(available[h].get("dependencies", [])) <= prior,
                "Include dependencies before their dependants.",
            )
            prior.add(h)
        seen.add(row["worker"])
    return {"current": template(db), "incoming": data}
