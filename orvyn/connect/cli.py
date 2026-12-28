"""Owner CLI shares the workspace's validation and execution service."""

import json
import os
import secrets
import time
from pathlib import Path

from .. import access, profiles
from ..store import Problem, require, unique_fields
from . import adapters, packages
from . import library as lib
from . import service as cx


def options(add):
    for ns, description in (
        ("connect", "Manage private integrations and review effects"),
        ("skill", "Inspect and assign versioned skills"),
        ("team", "Export or import portable team drafts"),
        ("mcp", "Check scoped remote tool inventories"),
        ("automation", "Simulate local draft rules"),
    ):
        sub = add(ns, description).add_subparsers(dest="action", required=True)
        sub.add_parser("list")
        if ns == "connect":
            sub.add_parser("keygen")
            feed = sub.add_parser("catalog")
            feed.add_argument("source")
            feed.add_argument("--approve")
            p = sub.add_parser("renew")
            p.add_argument("alias")
            p.add_argument("--webhook-secret", action="store_true")
            p.add_argument("--client-id")
            p.add_argument("--port", type=int, default=8674)
            p = sub.add_parser("add")
            p.add_argument("provider", choices=adapters.TOOLS)
            p.add_argument("--alias", required=True)
            choose = p.add_mutually_exclusive_group(required=True)
            choose.add_argument("--resource")
            choose.add_argument(
                "--browser-pick",
                action="store_true",
                help="Display choices on a temporary loopback page",
            )
            choose.add_argument(
                "--pick",
                action="store_true",
                help="List provider-visible GitHub repositories or Drive file names in this terminal",
            )
            p.add_argument("--webhook-secret", action="store_true")
            p.add_argument("--client-id")
            p.add_argument("--port", type=int, default=8674)
            for action in ("test", "permissions", "revoke", "grant", "invoke"):
                p = sub.add_parser(action)
                p.add_argument("alias")
                p.add_argument("--worker", choices=profiles.SLOTS, default="M01")
                if action in ("grant", "invoke"):
                    p.add_argument("tool")
                    p.add_argument("--approve")
                    if action == "grant":
                        p.add_argument(
                            "level", choices=["disabled", "ask", "read", "automate"]
                        )
                    else:
                        p.add_argument("--file", type=Path)
            sub.add_parser("activity").add_argument("--status")
            p = sub.add_parser("review")
            p.add_argument("file", type=Path)
            p.add_argument("--approve")
        if ns == "skill":
            for action in ("preview", "install"):
                p = sub.add_parser(action)
                p.add_argument("file", type=Path)
                p.add_argument("--approve")
            for action in ("test", "assign", "unassign", "export"):
                p = sub.add_parser(action)
                p.add_argument("skill")
                p.add_argument("--worker", default="M01", choices=profiles.SLOTS)
                p.add_argument("--fixture")
                p.add_argument("--preview", action="store_true")
                p.add_argument("--approve")
        if ns == "team":
            sub.add_parser("index")
            p = sub.add_parser("export")
            p.add_argument("team", nargs="?")
            p.add_argument("--output", type=Path)
            p.add_argument("--project", action="store_true")
            p = sub.add_parser("import")
            p.add_argument("--name", default="imported")
            p.add_argument(
                "--skip", choices=profiles.SLOTS, action="append", default=[]
            )
            p.add_argument("file", type=Path)
            p.add_argument("--preview", action="store_true")
            p.add_argument("--approve")
        if ns == "mcp":
            local = sub.add_parser("local")
            local.add_argument("alias")
            local.add_argument("file", type=Path)
            local.add_argument("--approve")
            p = sub.add_parser("inspect")
            p.add_argument("alias")
            p.add_argument("--project", choices=["current"], default="current")
            p.add_argument("--approve")
        if ns == "automation":
            p = sub.add_parser("listen")
            p.add_argument("alias")
            p.add_argument("--port", type=int, default=8675)
            p = sub.add_parser("ingest")
            p.add_argument("alias")
            p.add_argument("file", type=Path)
            p.add_argument("--delivery", required=True)
            p.add_argument("--signature", required=True)
            p = sub.add_parser("simulate")
            p.add_argument("name")
            p.add_argument("--fixture", default="sample")


def read(path):
    require(path.is_file() and path.stat().st_size <= 65536, "Use a file up to 64 KiB.")
    return path.read_text(encoding="utf8")


def data(path):
    return json.loads(read(path), object_pairs_hook=unique_fields)


def execute(db, a):
    require(access.device.get() is None, "Local owner access required.")
    ns, action = a.command, a.action
    project = cx.team(db)
    rev = project["revision"]
    if action == "index":
        from .teams import usage

        return usage(db) or {"teams": {project["identity"]: project["name"]}}
    if action == "catalog":
        from .. import operations
        from ..store import write

        cx.guard(db)
        lease = cx.config(db)["lease"]
        items = packages.catalog(db, a.source)
        review = {
            "source": a.source,
            "packages": items,
            "team": project,
            "lease": lib.key(lease),
        }
        window = int(time.time() // 120)
        if not a.approve:
            return dict(review, approval=lib.key([review, window]))
        require(
            a.approve in [lib.key([review, i]) for i in (window, window - 1)],
            "Catalog changed or expired.",
        )
        with write(db, lease=lease):
            cx.guard(db)
            require(cx.team(db) == project, "Stale catalog review.")
            operations.save(db, "cx_catalog", items)
            cx.changed(db, "catalog", str(len(items)))
        return {"listed": len(items), "installed": 0}
    if action == "local":
        from .stdio import pin

        require(not a.file.is_symlink(), "Review a regular source file.")
        source = read(a.file)
        resource = pin(source)
        record = {
            "alias": lib.label(a.alias),
            "source": source,
            "resource": resource,
            "team": project,
            "lease": lib.key(cx.config(db)["lease"]),
            "limits": "Linux isolation, no network, 8s, 256 MiB, 512 KiB output",
        }
        window = int(time.time() // 120)
        if not a.approve:
            return dict(record, approval=lib.key([record, window]))
        require(
            a.approve in [lib.key([record, i]) for i in (window, window - 1)],
            "Expired or changed source.",
        )
        adapters.cipher(db)
        return cx.register(
            db, a.alias, "mcp", resource, {"token": source, "local": True}, rev
        )
    if action == "list":
        state = cx.overview(db)
        if ns == "connect":
            return state
        if ns == "mcp":
            return [r for r in state["accounts"] if r["provider"] == "mcp"]
        return state[{"skill": "skills", "team": "team", "automation": "rules"}[ns]]
    if action == "activity":
        return [
            r
            for r in cx.overview(db)["operations"]
            if not a.status or r["state"] == a.status
        ]
    if action == "permissions":
        return [
            r
            for r in cx.overview(db)["grants"]
            if r["alias"] == a.alias and r["worker"] == a.worker
        ]
    if action == "keygen":
        from ..store import home

        path = Path(os.getenv("ORVYN_CONNECT_KEY", ""))
        require(
            path.is_absolute()
            and not path.resolve().is_relative_to(home())
            and not path.resolve().is_relative_to(Path(cx.config(db)["repo"]).resolve())
            and not any((d / ".git").exists() for d in path.resolve().parents),
            "Set ORVYN_CONNECT_KEY to a new absolute file outside the state directory and Git checkouts.",
        )
        with os.fdopen(
            os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600),
            "wb",
        ) as stream:
            stream.write(secrets.token_bytes(32))
        return {"created": True}
    if action in ("add", "renew"):
        if action == "renew":
            row = cx.connection(db, a.alias)
            a.provider = row["provider"]
            a.resource = row["resource"]
        from .oauth import authorize

        lease = cx.config(db)["lease"]

        adapters.online(db)
        cx.guard(db)
        adapters.cipher(db)
        if getattr(a, "pick", False) or getattr(a, "browser_pick", False):
            require(
                a.provider in ("github", "drive"),
                "Select an exact resource for this connector.",
            )
        if a.provider in ("mcp", "rest"):
            adapters.endpoint(a.resource)
        secret = (
            authorize(a.provider, a.client_id, a.port)
            if a.client_id
            else {
                "token": access.private_prompt(
                    "App key:user token (hidden): "
                    if a.provider == "trello"
                    else "Access token (hidden): "
                )
            }
        )
        if getattr(a, "pick", False) or getattr(a, "browser_pick", False):
            a.resource, secret["selected_id"] = adapters.pick(
                a.provider,
                secret["token"],
                browser=getattr(a, "browser_pick", False),
                check=lambda: cx.guard(db),
            )
        if a.webhook_secret:
            require(a.provider == "github", "Only GitHub issue webhooks are supported.")
            secret["webhook"] = access.private_prompt(
                "Dedicated webhook secret (hidden): "
            )
            require(len(secret["webhook"]) >= 20, "Use at least 20 characters.")
        require(cx.config(db)["lease"] == lease, "Hub restarted. Sign in again.")
        return cx.register(
            db, a.alias, a.provider, a.resource, secret, rev, renew=action == "renew"
        )
    if action == "listen":
        from .webhook import receiver

        require(1024 <= a.port <= 65535, "Use a nonprivileged port.")
        with receiver(db, a.alias, a.port) as server:
            server.serve_forever()
        return {"stopped": True}
    if action == "ingest":
        from .webhook import ingest

        require(
            a.file.is_file() and a.file.stat().st_size <= 65536,
            "Use a small raw GitHub event.",
        )
        return ingest(db, a.alias, a.delivery, a.signature, a.file.read_bytes())
    if action == "simulate":
        r = db.execute("SELECT body FROM cx_rules WHERE name=?", (a.name,)).fetchone()
        require(r, "Unknown automation.")
        return {
            "trigger": json.loads(r[0]),
            "fixture": a.fixture,
            **cx.simulate(db, json.loads(r[0])),
        }
    payload = {"op": action}
    preview = {}
    if ns == "skill":
        if action in ("install", "preview"):
            raw = read(a.file)
            payload = {"op": "install", "raw": raw}
        else:
            matches = [
                (k, v) for k, v in lib.skills(db).items() if a.skill in (k, v["id"])
            ]
            require(len(matches) == 1, "Use an exact skill digest.")
            h, spec = matches[0]
            if action == "export":
                return spec
            if action == "test":
                grants = {
                    r[0]
                    for r in db.execute(
                        "SELECT tool FROM cx_grants WHERE worker=? AND level!='disabled'",
                        (a.worker,),
                    )
                }
                return {
                    "skill": spec,
                    "fixture": a.fixture,
                    "missing": sorted(set(spec["requires"]) - grants),
                    "execution": "dry run only",
                }
            payload.update(digest=h, worker=a.worker)
            preview = spec
    elif ns == "team":
        if action == "export":
            require(a.team in (None, project["name"]), "Select the active team.")
            value = lib.project_template(db) if a.project else lib.template(db)
            lib.validate_team(db, value)
            if a.output:
                with a.output.open("x") as f:
                    json.dump(value, f, indent=2)
                return {"saved": str(a.output)}
            return value
        body = data(a.file)
        preview = lib.validate_team(db, body)
        if a.skip:
            body["workers"] = [w for w in body["workers"] if w["worker"] not in a.skip]
            if body["format"] == 2:
                available = lib.skills(db)
                body["requested"] = sorted(
                    {
                        t
                        for w in body["workers"]
                        for h in w["skills"]
                        for t in available[h].get("requires", [])
                    }
                )
            preview = lib.validate_team(db, body)
        payload = {"op": "team-import", "name": lib.label(a.name), "body": body}
    elif action == "review":
        payload = data(a.file)
    elif action in ("invoke", "inspect", "test"):
        payload = {
            "op": "test" if action == "test" else "invoke",
            "alias": a.alias,
            "worker": getattr(a, "worker", "M01"),
            "tool": getattr(a, "tool", "mcp.inspect"),
            "args": data(a.file) if getattr(a, "file", None) else {},
        }
        row = cx.connection(db, a.alias)
        preview = {
            "provider": row["provider"],
            "resource": row["resource"],
            "identity": row["identity"][:12],
        }
    elif action == "grant":
        payload.update(name=a.alias, worker=a.worker, tool=a.tool, level=a.level)
    elif action == "revoke":
        payload["name"] = a.alias
    if payload["op"] == "enable":
        saved = db.execute(
            "SELECT body,used FROM cx_rules WHERE name=?", (payload["name"],)
        ).fetchone()
        require(saved, "Unknown automation.")
        preview = {"rule": json.loads(saved[0]), "used": saved[1]}
    if payload["op"] in ("install", "activate"):
        raw = (
            payload["raw"]
            if payload["op"] == "install"
            else packages.version(db, payload["digest"])
        )
        preview = packages.stage(db, raw)
        payload["review"] = lib.key(preview)
    alias = payload.get("alias") or (
        payload.get("name") if payload["op"] in ("grant", "disconnect-google") else None
    )
    if payload["op"] in ("enable", "save-rule"):
        alias = preview.get("rule", payload.get("body", {})).get("notify")
    if alias:
        row = cx.connection(db, alias)
        preview.update(
            provider=row["provider"],
            resource=row["resource"],
            identity=row["identity"][:12],
        )
    if payload["op"] in ("invoke", "enable", "save-rule"):
        preview["spending"] = cx.billing.estimate(db)
        payload["policies"] = preview["spending"]["policies"]
    payload["revision"] = rev
    record = {
        "request": payload,
        "review": preview,
        "team": project["identity"],
        "lease": lib.key(cx.config(db)["lease"]),
    }
    window = int(time.time() // 120)
    h = lib.key([record, window])
    if action not in ("revoke", "test"):
        if (
            not getattr(a, "approve", None)
            or getattr(a, "preview", False)
            or action == "preview"
        ):
            return dict(record, approval=h, valid_until=(window + 2) * 120)
        require(
            a.approve in (h, lib.key([record, window - 1])),
            "Changed or expired request. Review again.",
        )
    return cx.run(db, payload)


def command(db, a):
    try:
        return json.dumps(execute(db, a), indent=2)
    except (TypeError, KeyError, ValueError, AttributeError, RecursionError) as e:
        raise Problem("Check connection settings and input format.") from e
