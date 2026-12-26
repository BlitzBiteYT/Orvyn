"""Hub authorization, persistent effect journal and owner-only projections."""

import json
import secrets
import time

from .. import access, context, operations, policy, profiles, store
from ..develop import encode
from ..store import config, require, write
from . import adapters as remote
from . import library as lib

ACTIONS = (
    "install",
    "assign",
    "unassign",
    "remove",
    "disable",
    "activate",
    "grant",
    "revoke",
    "invoke",
    "test",
    "save-rule",
    "pause",
    "enable",
    "team-import",
    "team-apply",
    "rename",
    "resolve",
    "discard",
    "propose",
)


def now():
    return int(time.time())


def team(db):
    return dict(db.execute("SELECT * FROM cx_team").fetchone())


def log(db, action, subject):
    db.execute(
        "INSERT INTO cx_log(created,actor,action,subject) VALUES(?,?,?,?)",
        (now(), access.actor.get(), action, subject),
    )


def changed(db, action, subject):
    db.execute("UPDATE cx_team SET revision=revision+1")
    db.execute(
        "UPDATE cx_ops SET state='cancelled',reference=NULL WHERE state='queued'"
    )
    log(db, action, subject)


def guard(db, worker="M01"):
    require(store.online(db), "Start the hub before using Connect.")
    require(worker in profiles.SLOTS, "Unknown worker.")
    operations.check_stop(db, worker)
    require(
        not config(db)["recovery"] and not context.held(db),
        "Resolve recovery or context hold.",
    )
    require(profiles.profile(db, worker)["enabled"], "Worker disabled.")
    operations.development(db, worker)


def connection(db, alias):
    row = db.execute("SELECT * FROM cx_accounts WHERE alias=?", (alias,)).fetchone()
    require(row, "Unknown or revoked connection.")
    return row


def register(db, alias, provider, resource, secret, revision, *, renew=False):
    remote.online(db)
    lib.label(alias)
    guard(db)
    require(team(db)["revision"] == revision, "Project changed. Review setup again.")
    require(
        secret["token"] and secret["token"].isprintable(), "Empty or invalid token."
    )
    inventory = remote.mcp(resource, secret["token"]) if provider == "mcp" else None
    identity = (
        lib.key(inventory)
        if inventory is not None
        else remote.identify(provider, resource, secret["token"])
    )
    row = {
        "alias": alias,
        "provider": provider,
        "resource": resource,
        "identity": identity,
        "version": secrets.token_hex(16),
    }
    blob = remote.seal(db, row, secret)
    with write(db):
        guard(db)
        if renew:
            prior = connection(db, alias)
            require(
                prior["provider"] == provider
                and prior["resource"] == resource
                and prior["identity"] == identity,
                "Identity changed. Review a new connection.",
            )
            db.execute("DELETE FROM cx_accounts WHERE alias=?", (alias,))
            db.execute(
                "UPDATE cx_rules SET enabled=0 WHERE CASE WHEN json_valid(body) THEN json_extract(body,'$.notify')=? ELSE 1 END",
                (alias,),
            )
        require(
            team(db)["revision"] == revision
            and not db.execute(
                "SELECT 1 FROM cx_accounts WHERE alias=?", (alias,)
            ).fetchone(),
            "Alias exists or setup changed. Revoke before replacement.",
        )
        db.execute(
            "INSERT INTO cx_accounts VALUES(?,?,?,?,?,?,?)",
            (alias, provider, resource, identity, blob, row["version"], now()),
        )
        if inventory is not None:
            operations.save(db, "cx_inventory_" + alias, inventory)
        changed(db, "connected", alias)
    return {"alias": alias, "identity": identity[:12], "permissions": "disabled"}


def overview(db):
    available = lib.skills(db)
    return {
        "team": team(db),
        "offline": remote.offline(db),
        "catalog": lib.CATALOG,
        "tools": remote.TOOLS,
        "writes": sorted(remote.WRITES),
        "workers": profiles.SLOTS,
        "skills": [
            dict(s, digest=h, builtin=s in lib.builtin()) for h, s in available.items()
        ],
        "assignments": [dict(r) for r in db.execute("SELECT * FROM cx_assign")],
        "plugins": [
            dict(r)
            for r in db.execute("SELECT name,digest,enabled,failure FROM plugins")
        ],
        "versions": [
            dict(r)
            for r in db.execute(
                "SELECT digest,name,kind,version,created FROM cx_packages ORDER BY created DESC"
            )
        ],
        "inventory": {
            r[0]: operations.setting(db, "cx_inventory_" + r[0], {})
            for r in db.execute("SELECT alias FROM cx_accounts WHERE provider='mcp'")
        },
        "accounts": [
            dict(r)
            for r in db.execute(
                "SELECT alias,provider,resource,verified,substr(identity,1,12) AS fingerprint FROM cx_accounts"
            )
        ],
        "grants": [dict(r) for r in db.execute("SELECT * FROM cx_grants")],
        "drafts": [
            dict(r)
            for r in db.execute(
                "SELECT id,alias,revision,updated FROM cx_drafts ORDER BY updated DESC LIMIT 100"
            )
        ],
        "rules": [
            dict(r, body=json.loads(r["body"]))
            for r in db.execute("SELECT * FROM cx_rules")
        ],
        "operations": [
            dict(r)
            for r in db.execute(
                "SELECT * FROM cx_ops ORDER BY state IN ('unknown','sending') DESC,created DESC LIMIT 100"
            )
        ],
        "history": [
            dict(r)
            for r in db.execute("SELECT * FROM cx_log ORDER BY id DESC LIMIT 100")
        ],
    }


def grant(db, alias, w, tool):
    require(w in profiles.SLOTS, "Unknown worker.")
    row = connection(db, alias)
    require(
        tool in remote.TOOLS[row["provider"]]
        or (
            row["provider"] == "mcp"
            and tool.startswith("mcp.call.")
            and lib.label(tool[9:])
            in operations.setting(db, "cx_inventory_" + alias, {})
        ),
        "Unsupported tool.",
    )
    level = db.execute(
        "SELECT level FROM cx_grants WHERE alias=? AND worker=? AND tool=?",
        (alias, w, tool),
    ).fetchone()
    return row, level[0] if level else "disabled"


def authorize(db, p):
    remote.online(db)
    w = p["worker"]
    guard(db, w)
    require(
        team(db)["revision"] == p["revision"], "Configuration changed. Review again."
    )
    row = connection(db, p["alias"])
    if p["op"] != "test":
        tool = p["tool"]
        _, level = grant(db, p["alias"], w, tool)
        require(
            level == "ask"
            or (
                level == "read"
                and (tool not in remote.WRITES and not tool.startswith("mcp.call."))
            ),
            "Missing grant. Review worker access.",
        )
    return row


def invoke(db, p, check):
    tool = "test" if p["op"] == "test" else p["tool"]
    args = p.get("args", {})
    require(isinstance(args, dict) and len(encode(args)) <= 16384, "Invalid input.")
    row = authorize(db, p)
    t = remote.token(db, row)
    alias = row["alias"]
    w = p["worker"]
    mcp_call = tool.startswith("mcp.call.")
    writing = tool in remote.WRITES or mcp_call
    if writing:
        require(remote.enabled("WRITES"), "External writes disabled.")
        require(w == "M01", "Only the manager can publish with owner approval.")
        if mcp_call:
            from .. import metering

            require(
                not any(p["mode"] in ("estimate", "hard") for p in metering.active(db))
                and not db.execute(
                    "SELECT 1 FROM budgets WHERE cents IS NOT NULL"
                ).fetchone(),
                "MCP has no enforceable spending ceiling.",
            )
        fields = (
            {"base", "head", "base_sha", "head_sha", "title", "body"}
            if tool == "github.pull.create"
            else {"text"}
        )
        require(
            mcp_call
            or tool == "drive.document.append"
            and set(args) == {"target", "text"}
            and isinstance(args["target"], dict)
            and isinstance(args["text"], str)
            and args["text"].strip()
            and len(args["text"]) <= 8000
            or tool != "drive.document.append"
            and set(args) == fields
            and all(
                isinstance(v, str) and v.strip() and len(v) <= 8000
                for v in args.values()
            ),
            "Review complete outbound content.",
        )
        op = lib.key([row["provider"], row["resource"], tool, args])
        old = db.execute(
            "SELECT state,reference FROM cx_ops WHERE id=?", (op,)
        ).fetchone()
        if old:
            return dict(old, id=op)
    check()
    require(
        remote.identify(row["provider"], row["resource"], t) == row["identity"],
        "Provider identity or inventory changed. Reconnect.",
    )
    if tool == "github.pull.create":
        remote.check_refs(row["resource"], t, args)
    if tool == "drive.document.append":
        require(
            lib.key(remote.document(row["resource"], t)) == lib.key(args["target"]),
            "Document changed. Inspect the file and review the append again.",
        )
    with write(db):
        check()
        authorize(db, p)
        db.execute("UPDATE cx_accounts SET verified=? WHERE alias=?", (now(), alias))
        if tool == "test":
            log(db, "verified", alias)
            return {"verified": alias}
        if writing:
            require(
                not db.execute(
                    "SELECT 1 FROM cx_ops WHERE alias=? AND state IN ('unknown','sending')",
                    (alias,),
                ).fetchone(),
                "Reconcile outstanding delivery first.",
            )
            require(
                db.execute(
                    "INSERT OR IGNORE INTO cx_ops VALUES(?,?,?,?,'sending',?,NULL)",
                    (op, alias, w, tool, now()),
                ).rowcount,
                "Request already recorded.",
            )
        log(db, tool, alias + "/" + w)
    if writing:
        state = "unknown"
        result = None
        reference = None

        def recheck():
            check()
            authorize(db, p)

        try:
            check()
            authorize(db, p)
            if mcp_call:
                result = remote.mcp(
                    row["resource"],
                    t,
                    invocation=(row["identity"], tool[9:], args, recheck),
                )
                reference = lib.key(result)
            else:
                reference = lib.label(remote.send(row, t, tool, args))
            state = "accepted"
        except Exception:  # noqa: BLE001 - never replay an ambiguous delivery
            state = "unknown"
        with write(db, recover=True):
            db.execute(
                "UPDATE cx_ops SET state=?,reference=? WHERE id=?",
                (state, reference, op),
            )
            log(db, state, op)
        if mcp_call and state == "accepted":
            recheck()
            return {"id": op, "state": state, "result": result}
        return {"id": op, "state": state, "reference": reference}
    result = remote.read(row, t, tool, args)
    with write(db):
        check()
        authorize(db, p)
        if tool in ("github.issue.read", "gitlab.issue.read", "drive.file.read"):
            if w != "M01":
                return result
            ident = lib.key([row["identity"], tool, result["source"]])
            text = result["text"]
            require(
                len(text.encode()) <= 65536, "Select a smaller excerpt at the source."
            )
            db.execute(
                "INSERT OR IGNORE INTO cx_drafts VALUES(?,?,?,?,?)",
                (ident, alias, result["revision"], text, now()),
            )
            if tool == "github.issue.read":
                trigger(db, tool, ident)
            saved = db.execute(
                "SELECT revision FROM cx_drafts WHERE id=?", (ident,)
            ).fetchone()[0]
            return {
                "draft": ident,
                "changed": saved != result["revision"],
                "revision": result["revision"],
                "text": text,
            }
    return result


def draft(db, ident):
    r = db.execute("SELECT * FROM cx_drafts WHERE id=?", (ident,)).fetchone()
    require(r, "Draft unavailable.")
    if r["alias"]:
        remote.online(db)
        row = connection(db, r["alias"])
        _, level = grant(db, r["alias"], "M01", remote.TOOLS[row["provider"]][0])
        require(level != "disabled", "Source access revoked.")
    return dict(r)


def rule(body):
    require(
        isinstance(body, dict)
        and set(body) - {"notify"} == {"trigger", "skill", "limit", "expires"}
        and isinstance(body["skill"], str)
        and isinstance(body.get("notify", ""), str)
        and body["trigger"] in ("completed", "tested", "submitted", "github.issue.read")
        and type(body["limit"]) is int
        and 1 <= body["limit"] <= 100
        and type(body["expires"]) is int
        and now() < body["expires"] <= now() + 366 * 86400,
        "Choose a supported trigger, 1–100 drafts and expiry within a year.",
    )
    return body


def trigger(db, action, source):
    if not remote.enabled("RULES"):
        return
    for r in db.execute("SELECT * FROM cx_rules WHERE enabled=1").fetchall():
        try:
            b = rule(json.loads(r["body"]))
        except (ValueError, TypeError, store.Problem, RecursionError):
            db.execute("UPDATE cx_rules SET enabled=0 WHERE name=?", (r["name"],))
            log(db, "invalid-or-expired", r["name"])
            continue
        if b["trigger"] != action or b["expires"] <= now() or r["used"] >= b["limit"]:
            continue
        ident = lib.key([r["name"], action, source])
        if not db.execute(
            "INSERT OR IGNORE INTO cx_seen VALUES(?,?)", (ident, now())
        ).rowcount:
            continue
        skill = lib.skills(db).get(b["skill"])
        if not skill:
            continue
        body = (
            f"Review {action} event {source} using {skill['name']}. Prepare a draft for owner review.\n"
            + skill["instructions"]
        )
        db.execute(
            "INSERT OR IGNORE INTO cx_drafts VALUES(?,NULL,?,?,?)",
            (ident, b["skill"], body, now()),
        )
        db.execute(
            "UPDATE cx_rules SET used=used+1,enabled=(used+1<?) WHERE name=?",
            (b["limit"], r["name"]),
        )
        if b.get("notify") and not policy.isolated and not policy.local(config(db)):
            row = db.execute(
                "SELECT provider FROM cx_accounts WHERE alias=?", (b["notify"],)
            ).fetchone()
            if (
                row
                and db.execute(
                    "SELECT count(*) FROM cx_ops WHERE state='queued'"
                ).fetchone()[0]
                < 100
            ):
                meta = encode(
                    {
                        "revision": team(db)["revision"],
                        "trigger": action,
                        "expires": b["expires"],
                    }
                )
                db.execute(
                    "INSERT OR IGNORE INTO cx_ops VALUES(?,?,'M01',?,'queued',?,?)",
                    (ident, b["notify"], row[0] + ".send", now(), meta),
                )
        log(db, "draft", r["name"])


def propose(db, p, check):
    from .. import git, planning

    guard(db)
    check()
    cfg = config(db)
    base = git.head(cfg, cfg["target"])
    with write(db, lease=cfg["lease"]):
        check()
        guard(db)
        require(
            team(db)["revision"] == p["revision"], "Project changed. Review the draft."
        )
        src = draft(db, p["digest"])
        require(src["revision"] == p["source_revision"], "Source changed.")
        sources = [src]
        if p.get("attachment"):
            extra = p["attachment"]
            ref = draft(db, extra["id"])
            require(
                ref["revision"] == extra["revision"] and ref["id"] != src["id"],
                "Review the attached draft again.",
            )
            sources.append(ref)
        marker = "cx_proposal_" + src["id"]
        prior = operations.setting(db, marker)
        if prior:
            return {"proposal": prior, "action": "existing proposal"}
        require(
            p["worker"] in profiles.SLOTS[1:]
            and type(p["paths"]) is list
            and p["paths"],
            "Select a worker and file scope.",
        )
        task = {
            "name": "Import" + src["id"][:10],
            "goal": p["goal"],
            "acceptance": p["acceptance"],
            "worker": p["worker"],
            "paths": p["paths"],
            "checks": p["checks"],
        }
        title = "Connect · " + task["name"]
        chat = db.execute(
            "INSERT INTO conversations(title) VALUES(?)", (title,)
        ).lastrowid
        body = {
            "objective": title,
            "tasks": [task],
            "risks": "Review external source "
            + ", ".join(s["id"][:12] for s in sources)
            + " and verify all proposed instructions before approving.",
            "rollback": "Discard the isolated branch before integration.",
        }
        number = planning.save_proposal(db, chat, body, base)
        operations.save(db, marker, number)
        log(db, "proposal", str(number))
        return {"proposal": number, "action": "draft plan"}


def run(db, p, check=lambda: None):
    op = p["op"]
    require(op in ACTIONS and len(encode(p)) <= 65536, "Unknown or oversized request.")
    if op == "propose":
        return propose(db, p, check)
    if op in ("invoke", "test"):
        return invoke(db, p, check)
    revoke = op in ("revoke", "pause", "disable", "unassign", "discard")
    with write(db, recover=revoke):
        check()
        require(
            p["revision"] == team(db)["revision"],
            "Configuration changed. Review again.",
        )
        if not revoke:
            guard(db)
        name = lib.label(p.get("name", "project"))
        h = p.get("digest")
        if op == "install":
            h = lib.install(db, p["raw"])
            name = h
        elif op in ("assign", "unassign"):
            lib.assign(db, p["worker"], h, op == "unassign")
            name = p["worker"]
        elif op == "activate":
            pkg = db.execute(
                "SELECT body FROM cx_packages WHERE digest=? AND kind='plugin'", (h,)
            ).fetchone()
            require(
                pkg and lib.key(json.loads(pkg[0])) == h, "Missing or changed package."
            )
            name = lib.install(db, pkg[0])
        elif op == "disable":
            require(
                db.execute(
                    "UPDATE plugins SET enabled=0 WHERE name=?", (name,)
                ).rowcount,
                "Unknown plugin.",
            )
        elif op == "remove":
            require(
                not db.execute(
                    "SELECT 1 FROM plugins WHERE digest=? AND enabled", (h,)
                ).fetchone()
                and not db.execute(
                    "SELECT 1 FROM cx_assign WHERE digest=?", (h,)
                ).fetchone()
                and not any(
                    json.loads(r[0])["skill"] == h
                    for r in db.execute("SELECT body FROM cx_rules")
                ),
                "Disable and detach dependencies first.",
            )
            db.execute("DELETE FROM plugins WHERE digest=?", (h,))
            require(
                db.execute("DELETE FROM cx_packages WHERE digest=?", (h,)).rowcount,
                "Missing package.",
            )
        elif op == "grant":
            w, tool, level = p["worker"], p["tool"], p["level"]
            grant(db, name, w, tool)
            require(
                (
                    level == "automate"
                    and w == "M01"
                    and tool in ("discord.send", "slack.send", "telegram.send")
                )
                or level in ("disabled", "read", "ask")
                and (
                    (tool not in remote.WRITES and not tool.startswith("mcp.call."))
                    or level == "disabled"
                    or (level == "ask" and w == "M01")
                ),
                "Writes require manager and owner review.",
            )
            db.execute(
                "INSERT OR REPLACE INTO cx_grants VALUES(?,?,?,?)",
                (name, w, tool, level),
            )
            if level != "automate" and w == "M01" and tool.endswith(".send"):
                db.execute(
                    "UPDATE cx_rules SET enabled=0 WHERE CASE WHEN json_valid(body) THEN json_extract(body,'$.notify')=? ELSE 1 END",
                    (name,),
                )
            if level == "disabled" and w == "M01":
                db.execute("DELETE FROM cx_drafts WHERE alias=?", (name,))
        elif op == "revoke":
            db.execute(
                "UPDATE cx_rules SET enabled=0 WHERE CASE WHEN json_valid(body) THEN json_extract(body,'$.notify')=? ELSE 1 END",
                (name,),
            )
            db.execute("DELETE FROM settings WHERE name=?", ("cx_inventory_" + name,))
            db.execute("DELETE FROM cx_drafts WHERE alias=?", (name,))
            require(
                db.execute("DELETE FROM cx_accounts WHERE alias=?", (name,)).rowcount,
                "Missing account.",
            )
        elif op == "discard":
            db.execute("DELETE FROM cx_drafts WHERE id=?", (h,))
        elif op == "save-rule":
            b = rule(p["body"])
            if b.get("notify"):
                destination(db, b)
            require(b["skill"] in lib.skills(db), "Missing skill.")
            db.execute(
                "INSERT OR REPLACE INTO cx_rules VALUES(?,?,0,0)", (name, encode(b))
            )
        elif op in ("pause", "enable"):
            if op == "enable":
                saved = db.execute(
                    "SELECT body,used FROM cx_rules WHERE name=?", (name,)
                ).fetchone()
                require(
                    saved and rule(json.loads(saved[0]))["limit"] > saved[1],
                    "Rule exhausted.",
                )
                b = json.loads(saved[0])
                if b.get("notify"):
                    destination(db, b)
            require(
                db.execute(
                    "UPDATE cx_rules SET enabled=? WHERE name=?", (op == "enable", name)
                ).rowcount,
                "Unknown rule.",
            )
        elif op == "rename":
            db.execute("UPDATE cx_team SET name=?", (name,))
        elif op == "team-import":
            lib.validate_team(db, p["body"])
            h = lib.key(p["body"])
            db.execute(
                "INSERT OR IGNORE INTO cx_packages VALUES(?,?,?,?,?,?)",
                (h, "team", name, h, encode(p["body"]), now()),
            )
        elif op == "team-apply":
            row = db.execute(
                "SELECT body FROM cx_packages WHERE digest=? AND kind='team'", (h,)
            ).fetchone()
            require(row and lib.key(json.loads(row[0])) == h, "Missing team draft.")
            body = json.loads(row[0])
            lib.validate_team(db, body)
            for worker in body["workers"]:
                w = worker["worker"]
                profile = profiles.profile(db, w)
                if profile["effort"] != worker["effort"]:
                    profile["effort"] = worker["effort"]
                    profiles.validate(db, w, profile)
                    operations.save(db, "model_" + w, profile)
                db.execute("DELETE FROM cx_assign WHERE worker=?", (w,))
                for pin in worker["skills"]:
                    lib.assign(db, w, pin)
        elif op == "resolve":
            ref = lib.label(p["reference"])
            require(
                db.execute(
                    "UPDATE cx_ops SET state='reviewed',reference=? WHERE id=? AND state='unknown'",
                    (ref, h),
                ).rowcount,
                "Only unknown operations require resolution.",
            )
        changed(db, op, name)
    return {"action": op, "digest": h, "subject": name}


def destination(db, body):
    alias = lib.label(body["notify"])
    remote.online(db)
    row = connection(db, alias)
    tool = row["provider"] + ".send"
    require(
        tool in ("discord.send", "telegram.send", "slack.send")
        and grant(db, alias, "M01", tool)[1] == "automate",
        "Review the destination and authorize automated notifications first.",
    )
    return row, tool


def deliver(db):
    """One bounded, fixed-text notification per approved source transition."""
    item = db.execute(
        "SELECT * FROM cx_ops WHERE state='queued' ORDER BY created LIMIT 1"
    ).fetchone()
    if not item:
        return
    ident = item["id"]

    def validate():
        require(
            remote.enabled("RULES") and remote.enabled("WRITES"),
            "Notifications disabled.",
        )
        guard(db)
        r = json.loads(item["reference"])
        require(
            now() - item["created"] <= 120
            and now() < r["expires"]
            and team(db)["revision"] == r["revision"],
            "Expired delivery.",
        )
        account, tool = destination(db, {"notify": item["alias"]})
        require(
            tool == item["tool"]
            and not db.execute(
                "SELECT 1 FROM cx_ops WHERE alias=? AND state IN ('unknown','sending') AND id<>?",
                (item["alias"], ident),
            ).fetchone(),
            "Reconcile earlier activity.",
        )
        return account, "Orvyn · " + r[
            "trigger"
        ] + " · A private draft is ready for review."

    status = "cancelled"
    ref = None
    try:
        account, text = validate()
        token = remote.token(db, account)
        require(
            remote.identify(account["provider"], account["resource"], token)
            == account["identity"],
            "Destination changed.",
        )
        with write(db):
            validate()
            if not db.execute(
                "UPDATE cx_ops SET state='sending' WHERE id=? AND state='queued'",
                (ident,),
            ).rowcount:
                return
        status = "unknown"
        validate()
        ref = lib.label(remote.send(account, token, item["tool"], {"text": text}))
        status = "accepted"
    except Exception:  # noqa: BLE001 - retain ambiguous writes and contain plugin failures
        ref = None
    with write(db, recover=True):
        if db.execute(
            "UPDATE cx_ops SET state=?,reference=? WHERE id=? AND state=?",
            (status, ref, ident, "queued" if status == "cancelled" else "sending"),
        ).rowcount:
            log(db, status, ident)
