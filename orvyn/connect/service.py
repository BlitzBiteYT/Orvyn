"""Hub authorization, persistent effect journal and owner-only projections."""

import json
import secrets
import time
from pathlib import Path

from .. import access, context, operations, profiles, store
from ..develop import encode
from ..store import config, require, write
from . import adapters as remote
from . import billing, packages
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
    "settle",
    "disconnect-google",
    "discard",
    "propose",
    "share",
    "trial",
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
    db.execute("DELETE FROM settings WHERE name GLOB 'cx_compare_*'")
    db.execute(
        "UPDATE cx_ops SET state='cancelled',reference=NULL WHERE state='queued'"
    )
    log(db, action, subject)


def guard(db, worker="M01", task=None):
    require(store.online(db), "Start the hub before using Connect.")
    require(worker in profiles.SLOTS, "Unknown worker.")
    operations.check_stop(db, worker)
    require(
        not config(db)["recovery"] and not context.held(db),
        "Resolve recovery or context hold.",
    )
    require(profiles.profile(db, worker)["enabled"], "Worker disabled.")
    operations.development(db, worker, task)


def connection(db, alias):
    row = db.execute("SELECT * FROM cx_accounts WHERE alias=?", (alias,)).fetchone()
    require(row, "Unknown or revoked connection.")
    return row


def register(db, alias, provider, resource, secret, revision, *, renew=False):
    lease = config(db)["lease"]
    remote.online(db)
    lib.label(alias)
    guard(db)
    require(team(db)["revision"] == revision, "Project changed. Review setup again.")
    require(
        secret["token"]
        and (
            secret["token"].isprintable()
            or (
                provider == "mcp"
                and resource.startswith("stdio:")
                and secret.get("local") is True
            )
        ),
        "Empty or invalid token.",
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
    if "selected_id" in secret:
        selected = secret["selected_id"]
        if provider == "github":
            require(
                remote.request("api.github.com", "/repos/" + resource, secret["token"])[
                    "id"
                ]
                == selected,
                "Repository changed after selection.",
            )
        else:
            require(selected == resource, "File selection changed.")
    if secret.get("webhook"):
        require(
            provider == "github" and len(secret["webhook"]) >= 20,
            "Use a dedicated GitHub webhook secret of at least 20 characters.",
        )
        secret = dict(
            secret,
            repository_id=remote.request(
                "api.github.com", "/repos/" + resource, secret["token"]
            )["id"],
        )
    blob = remote.seal(db, row, secret)
    try:
        with write(db, lease=lease):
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
                    "UPDATE cx_rules SET enabled=0 WHERE CASE WHEN json_valid(body) THEN ? IN (json_extract(body,'$.notify'),json_extract(body,'$.source')) ELSE 1 END",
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
    except BaseException:
        remote.forget(blob)
        raise
    if renew:
        remote.forget(prior["credential"])
    return {"alias": alias, "identity": identity[:12], "permissions": "disabled"}


def visible_rules(db):
    for row in db.execute("SELECT * FROM cx_rules"):
        try:
            body = json.loads(row["body"])
            require(
                type(body) is dict
                and {"trigger", "skill", "limit", "expires"} <= body.keys(),
                "Incomplete rule.",
            )
            version = operations.setting(db, "cx_rule_version_" + row["name"])
        except (ValueError, TypeError, store.Problem, RecursionError):
            body = {"trigger": "Invalid rule", "skill": "", "limit": 0, "expires": 0}
            version = None
        yield dict(row, body=body, version=version)


def overview(db):
    available = lib.skills(db)
    return {
        "team": team(db),
        "spending": billing.display(db),
        "project": Path(config(db)["repo"]).name,
        "offline": remote.offline(db),
        "catalog": lib.CATALOG,
        "listings": list(packages.listings(db)),
        "tools": remote.TOOLS,
        "writes": sorted(remote.WRITES),
        "workers": profiles.SLOTS,
        "attempts": [
            dict(r)
            for r in db.execute(
                "SELECT id,worker,run FROM plans WHERE state='running' AND NOT uncertain"
            )
        ],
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
        "rules": list(visible_rules(db)),
        "operations": [
            dict(r)
            for r in db.execute(
                "SELECT o.*,m.reserved,m.actual FROM cx_ops o LEFT JOIN meter_operations m ON m.run='connect-'||o.id ORDER BY state IN ('unknown','sending') DESC,created DESC LIMIT 100"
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


def comparison_key(db, row, args):
    refs = {k: args[k] for k in ("base", "head", "base_sha", "head_sha")}
    return lib.key(
        ["review", team(db)["revision"], config(db)["lease"], row["version"], refs]
    )


def spending_review(db, p):
    if "policies" in p:
        require(
            p["policies"] == billing.estimate(db)["policies"],
            "Budget changed. Review spending again.",
        )


def authorize(db, p):
    spending_review(db, p)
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
        if tool in remote.outbound.MAIL or tool in ("gmail.search", "outlook.search"):
            require(row["resource"] == "mailbox", "Select a dedicated mailbox alias.")
        if tool == "drive.text.create":
            require(
                grant(db, p["alias"], w, "drive.folder.inspect")[1] in ("read", "ask"),
                "Grant folder inspection first.",
            )
        if tool == "github.pull.verify":
            require(w == "M01", "Only the manager can reconcile drafts.")
        if tool == "github.pull.create":
            require(
                grant(db, p["alias"], w, "github.compare.read")[1] in ("read", "ask"),
                "Grant comparison access to review changes first.",
            )
        if tool.startswith("mcp.call."):
            from .. import metering

            require(
                not any(p["mode"] in ("estimate", "hard") for p in metering.active(db))
                and not db.execute(
                    "SELECT 1 FROM budgets WHERE cents IS NOT NULL"
                ).fetchone(),
                "MCP has no enforceable spending ceiling.",
            )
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
    lease = config(db)["lease"]
    approval = check

    def check():
        approval()
        require(config(db)["lease"] == lease, "Hub restarted. Review again.")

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
        fields = (
            {"base", "head", "base_sha", "head_sha", "title", "body", "comparison"}
            if tool == "github.pull.create"
            else {"text"}
        )
        require(
            remote.outbound.validate(tool, args)
            or mcp_call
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
        effect = (
            {k: v for k, v in args.items() if k != "comparison"}
            if tool == "github.pull.create"
            else args
        )
        op = lib.key([row["provider"], row["resource"], tool, effect])
        old = db.execute(
            "SELECT state,reference FROM cx_ops WHERE id=?", (op,)
        ).fetchone()
        if old:
            return dict(old, id=op)
        require(
            not db.execute(
                "SELECT 1 FROM cx_ops WHERE state IN ('unknown','sending')"
            ).fetchone(),
            "Reconcile outstanding delivery first.",
        )
    check()
    if mcp_call:
        remote.mcp(
            row["resource"],
            t,
            invocation=(row["identity"], tool[9:], args, None),
            inspect=True,
        )
    elif tool == "rest.read":
        require(lib.key(row["resource"]) == row["identity"], "REST endpoint changed.")
    else:
        require(
            remote.identify(row["provider"], row["resource"], t) == row["identity"],
            "Provider identity or inventory changed. Reconnect.",
        )
    if tool == "github.pull.create":

        def reviewed():
            marker = operations.setting(
                db, "cx_compare_" + comparison_key(db, row, args)
            )
            require(
                marker
                and marker["digest"] == args["comparison"]
                and 0 <= now() - marker["time"] < 600,
                "Review a current comparison of both branch heads.",
            )

        reviewed()
        remote.check_refs(row["resource"], t, args)
    if tool in remote.outbound.ISSUE:
        require(
            grant(db, alias, w, "github.issue.read")[1] in ("read", "ask"),
            "Grant issue reads first.",
        )
        require(
            remote.read(row, t, "github.issue.read", {"number": args["number"]})[
                "revision"
            ]
            == args["revision"],
            "Issue changed. Review the latest revision.",
        )
    if tool == "drive.text.create":
        require(
            lib.key(remote.folder(row["resource"], t)) == lib.key(args["target"]),
            "Folder changed. Review the destination again.",
        )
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
        if tool == "github.pull.create":
            reviewed()
            from .teams import usage

            usage(db, publication=op)
        if writing:
            require(
                not db.execute(
                    "SELECT 1 FROM cx_ops WHERE state IN ('unknown','sending')",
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
            billing.claim(db, op, tool)
        log(db, tool, alias + "/" + w)
    if writing:
        state = "unknown"
        result = None
        reference = None

        def recheck():
            check()
            authorize(db, p)
            billing.check(db, op)

        try:
            recheck()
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
        with write(db, recover=True, lease=lease):
            require(
                db.execute(
                    "UPDATE cx_ops SET state=?,reference=? WHERE id=? AND state='sending'",
                    (state, reference, op),
                ).rowcount,
                "Effect already reconciled. Inspect activity.",
            )
            billing.outcome(db, op, state)
            log(db, state, op)
        if mcp_call and state == "accepted":
            recheck()
            return {"id": op, "state": state, "result": result}
        receipt = {"id": op, "state": state, "reference": reference}
        if tool == "github.pull.create" and state == "accepted":
            receipt["url"] = (
                "https://github.com/" + row["resource"] + "/pull/" + reference
            )
        return receipt
    check()
    authorize(db, p)
    result = remote.read(row, t, tool, args)
    with write(db):
        check()
        authorize(db, p)
        if tool == "github.pull.verify":
            require(
                w == "M01"
                and db.execute(
                    "UPDATE cx_ops SET state='accepted',reference=? WHERE state='unknown' AND alias=? AND id=? AND tool='github.pull.create'",
                    (str(result["number"]), alias, result["id"]),
                ).rowcount,
                "No matching unresolved draft.",
            )
            billing.outcome(db, result["id"], "accepted")
            log(db, "verified-publication", result["id"])
        if tool == "github.compare.read" and w == "M01":
            result["comparison"] = lib.key(result)
            operations.save(
                db,
                "cx_compare_" + comparison_key(db, row, args),
                {"digest": result["comparison"], "time": now()},
            )
        if (
            tool
            in (
                "linear.issue.read",
                "sentry.issue.read",
                "jira.issue.read",
                "asana.task.read",
                "trello.card.read",
            )
            and w == "M01"
        ):
            from ..dashboard import sensitive

            text = encode(result)
            require(
                not sensitive(text),
                "Remove potentially sensitive data before importing.",
            )
            result = {
                "source": str(result["id"]),
                "revision": lib.key(result),
                "text": text,
            }
        if tool in (
            "github.issue.read",
            "gitlab.issue.read",
            "drive.file.read",
            "linear.issue.read",
            "sentry.issue.read",
            "jira.issue.read",
            "asana.task.read",
            "trello.card.read",
        ):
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
            if tool in ("github.issue.read", "linear.issue.read", "sentry.issue.read"):
                trigger(db, tool, ident, alias=alias)
            saved, previous = db.execute(
                "SELECT revision,body FROM cx_drafts WHERE id=?", (ident,)
            ).fetchone()
            changes = {}
            if saved != result["revision"]:
                import difflib

                changes = {
                    "saved_revision": saved,
                    "diff": list(
                        difflib.unified_diff(
                            previous.splitlines()[:500],
                            text.splitlines()[:500],
                            fromfile="saved",
                            tofile="provider",
                            lineterm="",
                        )
                    ),
                    "diff_limited": len(previous.splitlines()) > 500
                    or len(text.splitlines()) > 500,
                }
            return {
                "draft": ident,
                "changed": saved != result["revision"],
                **changes,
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
        and type(body.get("cooldown", 0)) is int
        and 0 <= body.get("cooldown", 0) <= 86400
        and body.get("otherwise", "skip") in ("skip", "draft")
        and type(body.get("every", 1)) is int
        and 1 <= body.get("every", 1) <= 100
        and set(body) - {"notify", "source", "cooldown", "every", "otherwise"}
        == {"trigger", "skill", "limit", "expires"}
        and isinstance(body["skill"], str)
        and isinstance(body.get("notify", ""), str)
        and body["trigger"]
        in (
            "completed",
            "tested",
            "submitted",
            "github.issue.read",
            "github.issue.labeled",
            "linear.issue.read",
            "sentry.issue.read",
        )
        and isinstance(body.get("source", ""), str)
        and (
            body["trigger"]
            not in ("github.issue.labeled", "linear.issue.read", "sentry.issue.read")
            or bool(body.get("source"))
        )
        and type(body["limit"]) is int
        and 1 <= body["limit"] <= 100
        and type(body["expires"]) is int
        and now() < body["expires"] <= now() + 366 * 86400,
        "Choose a supported trigger, 1–100 drafts and expiry within a year.",
    )
    return body


def source_grant(db, b):
    if b["trigger"] in ("linear.issue.read", "sentry.issue.read"):
        require(
            grant(db, b["source"], "M01", b["trigger"])[1] == "read",
            "Select an authorized read source.",
        )
    if b["trigger"] == "github.issue.labeled":
        row, level = grant(db, b["source"], "M01", "github.issue.read")
        require(
            row["provider"] == "github"
            and level == "read"
            and remote.unlock(db, row).get("webhook"),
            "Configure a signed GitHub source first.",
        )


def advance(body, clock, stamp):
    clock["seen"] += 1
    matched = clock["seen"] % body.get("every", 1) == 0 and stamp - clock[
        "last"
    ] >= body.get("cooldown", 0)
    if matched:
        clock["last"] = stamp
    return matched


def simulate(db, body):
    rule(body)
    require(body["skill"] in lib.skills(db), "Missing skill.")
    clock = {"seen": 0, "last": 0}
    trace = []
    stamp = now()
    used = 0
    for i in range(min(200, body.get("every", 1) * 2 + 1)):
        if used >= body["limit"] or stamp + i >= body["expires"]:
            break
        match = advance(body, clock, stamp + i)
        action = "draft" if match else body.get("otherwise", "skip")
        used += int(action == "draft")
        trace.append(
            {
                "second": i,
                "action": action,
                "would_notify": bool(match and body.get("notify")),
            }
        )
    return {
        "output": "local draft" if used else "skip",
        "drafts": used,
        "trace": trace,
        "external_requests": 0,
    }


def trigger(db, action, source, *, alias=None, number=None):
    from .teams import running

    try:
        running(db)
    except store.Problem:
        return
    if (
        not remote.enabled("RULES")
        or config(db)["recovery"]
        or db.execute("SELECT 1 FROM stops").fetchone()
    ):
        return
    for r in db.execute("SELECT * FROM cx_rules WHERE enabled=1").fetchall():
        try:
            b = rule(json.loads(r["body"]))
        except (ValueError, TypeError, store.Problem, RecursionError):
            db.execute("UPDATE cx_rules SET enabled=0 WHERE name=?", (r["name"],))
            log(db, "invalid-or-expired", r["name"])
            continue
        if (
            (b.get("source") and b["source"] != alias)
            or b["trigger"] != action
            or b["expires"] <= now()
            or r["used"] >= b["limit"]
        ):
            continue
        ident = lib.key([r["name"], action, source])
        if not db.execute(
            "INSERT OR IGNORE INTO cx_seen VALUES(?,?)", (ident, now())
        ).rowcount:
            continue
        counter = "cx_rule_counter_" + r["name"]
        clock = operations.setting(db, counter, {"seen": 0, "last": 0})
        matched = advance(b, clock, now())
        operations.save(db, counter, clock)
        if not matched and b.get("otherwise", "skip") == "skip":
            log(db, "condition-skipped", r["name"])
            continue
        skill = lib.skills(db).get(b["skill"])
        if not skill:
            db.execute("UPDATE cx_rules SET enabled=0 WHERE name=?", (r["name"],))
            log(db, "missing-skill", r["name"])
            continue
        body = (
            (
                f"Inspect issue #{number} with the reviewed connection. "
                if number
                else ""
            )
            + f"Review {action} event {source} using {skill['name']}. Prepare a draft for owner review.\n"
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
        if (
            matched
            and b.get("notify")
            and not remote.offline(db)
            and remote.enabled("WRITES")
        ):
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
                        "policies": operations.setting(
                            db, "cx_rule_budget_" + r["name"], []
                        ),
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
        if p.get("reviewer"):
            require(
                p["reviewer"] in profiles.SLOTS[1:] and p["reviewer"] != p["worker"],
                "Choose a different testing worker.",
            )
            body["tasks"].append(
                {
                    "name": "Verify" + src["id"][:10],
                    "worker": p["reviewer"],
                    "paths": p["review_paths"],
                    "checks": p["checks"],
                    "goal": p["review_goal"],
                    "acceptance": p["acceptance"],
                    "depends": [task["name"]],
                }
            )
        number = planning.save_proposal(db, chat, body, base)
        operations.save(db, marker, number)
        log(db, "proposal", str(number))
        return {"proposal": number, "action": "draft plan"}


def run(db, p, check=lambda: None):
    op = p["op"]
    require(op in ACTIONS and len(encode(p)) <= 65536, "Unknown or oversized request.")
    if op == "disconnect-google":
        remote.online(db)
        check()
        row = connection(db, p["name"])
        require(row["provider"] == "drive", "Google OAuth connections only.")
        secret = remote.unlock(db, row)
        require(
            secret.get("scope"), "Remove manually issued credentials at the provider."
        )
        result = run(db, dict(p, op="revoke"), check)
        try:
            check()
            remote.online(db)
            remote.request(
                "oauth2.googleapis.com",
                "/revoke",
                payload={"token": secret.get("refresh_token", secret["token"])},
                form=True,
                raw=True,
            )
        except (store.Problem, OSError):
            return dict(
                result,
                action="Local access removed. Google outcome unknown. Review consent at Google.",
            )
        return dict(
            result, action="Local access removed and Google revocation acknowledged"
        )
    if op == "trial":
        return trial(db, p, check)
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
        if op in ("enable", "save-rule"):
            spending_review(db, p)
        name = lib.label(p.get("name", "project"))
        h = p.get("digest")
        if op == "share":
            share(db, p)
            name = p["worker"]
        elif op == "install":
            h = packages.activate(db, p["raw"], p.get("review"))
            name = h
        elif op in ("assign", "unassign"):
            lib.assign(db, p["worker"], h, op == "unassign")
            name = p["worker"]
        elif op == "activate":
            name = packages.activate(db, packages.version(db, h), p.get("review"))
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
            require(
                not any(
                    h in s.get("dependencies", []) for s in lib.skills(db).values()
                ),
                "Remove dependent packages first.",
            )
            db.execute("DELETE FROM plugins WHERE digest=?", (h,))
            db.execute("DELETE FROM settings WHERE name=?", ("cx_signed_" + h,))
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
                    and tool
                    in ("discord.send", "slack.send", "telegram.send", "teams.send")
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
            if w == "M01" and (
                (tool.endswith(".send") and level != "automate")
                or (
                    tool
                    in ("github.issue.read", "linear.issue.read", "sentry.issue.read")
                    and level != "read"
                )
            ):
                db.execute(
                    "UPDATE cx_rules SET enabled=0 WHERE CASE WHEN json_valid(body) THEN ? IN (json_extract(body,'$.notify'),json_extract(body,'$.source')) ELSE 1 END",
                    (name,),
                )
            if (
                level == "disabled"
                and w == "M01"
                and tool == remote.TOOLS[connection(db, name)["provider"]][0]
            ):
                db.execute("DELETE FROM cx_drafts WHERE alias=?", (name,))
        elif op == "revoke":
            old_ref = connection(db, name)["credential"]
            db.execute(
                "UPDATE cx_rules SET enabled=0 WHERE CASE WHEN json_valid(body) THEN ? IN (json_extract(body,'$.notify'),json_extract(body,'$.source')) ELSE 1 END",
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
            source_grant(db, b)
            require(
                db.execute(
                    "SELECT count(*) FROM cx_rules WHERE name<>?", (name,)
                ).fetchone()[0]
                < 50,
                "Limit of 50 local rules reached.",
            )
            if b.get("notify"):
                destination(db, b)
            require(b["skill"] in lib.skills(db), "Missing skill.")
            operations.save(db, "cx_rule_counter_" + name, {"seen": 0, "last": 0})
            operations.save(
                db,
                "cx_rule_version_" + name,
                lib.key([b, team(db)["identity"], team(db)["revision"]]),
            )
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
                operations.save(
                    db, "cx_rule_budget_" + name, billing.estimate(db)["policies"]
                )
                b = json.loads(saved[0])
                source_grant(db, b)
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
            for i, recipe in enumerate(body.get("recipes", [])):
                alias = "recipe-" + h[:16] + "-" + str(i + 1)
                require(
                    db.execute("SELECT count(*) FROM cx_rules").fetchone()[0] < 50
                    or db.execute(
                        "SELECT 1 FROM cx_rules WHERE name=?", (alias,)
                    ).fetchone(),
                    "Too many automation recipes.",
                )
                draft_rule = rule(dict(recipe, expires=now() + 7 * 86400))
                if db.execute(
                    "INSERT OR IGNORE INTO cx_rules VALUES(?,?,0,0)",
                    (alias, encode(draft_rule)),
                ).rowcount:
                    operations.save(
                        db,
                        "cx_rule_version_" + alias,
                        lib.key(
                            [draft_rule, team(db)["identity"], team(db)["revision"]]
                        ),
                    )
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
        elif op == "settle":
            billing.settle(db, h, p["cents"], lib.label(p["reference"]))
            log(db, "settled", h)
            return {"action": "settled", "digest": h}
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
    if op == "revoke" and not remote.forget(old_ref):
        return {
            "action": "revoked",
            "warning": "Encrypted file cleanup pending. Inspect the private state directory.",
        }
    return {"action": op, "digest": h, "subject": name}


def destination(db, body):
    alias = lib.label(body["notify"])
    remote.online(db)
    row = connection(db, alias)
    tool = row["provider"] + ".send"
    require(
        tool in ("discord.send", "telegram.send", "slack.send", "teams.send")
        and grant(db, alias, "M01", tool)[1] == "automate",
        "Review the destination and authorize automated notifications first.",
    )
    return row, tool


def deliver(db):
    """One bounded, fixed-text notification per approved source transition."""
    item = db.execute(
        """SELECT * FROM cx_ops WHERE state='queued'
        AND CASE WHEN json_valid(reference) THEN coalesce(json_extract(reference,'$.after'),0)<=? ELSE 1 END
        ORDER BY created LIMIT 1""",
        (now(),),
    ).fetchone()
    if not item:
        return
    ident = item["id"]
    lease = config(db)["lease"]

    def validate():
        require(config(db)["lease"] == lease, "Stale notification.")
        require(
            remote.enabled("RULES") and remote.enabled("WRITES"),
            "Notifications disabled.",
        )
        guard(db)
        r = json.loads(item["reference"])
        spending_review(db, r)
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
                "SELECT 1 FROM cx_ops WHERE state IN ('unknown','sending') AND id<>?",
                (ident,),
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
        try:
            verified = remote.identify(account["provider"], account["resource"], token)
        except remote.Transient as error:
            meta = json.loads(item["reference"])
            attempt = meta.get("attempt", 0) + 1
            after = now() + max(2**attempt, error.delay)
            if attempt <= 3 and after < min(meta["expires"], item["created"] + 120):
                with write(db, lease=lease):
                    validate()
                    meta.update(attempt=attempt, after=after)
                    if db.execute(
                        "UPDATE cx_ops SET reference=? WHERE id=? AND state='queued' AND reference=?",
                        (encode(meta), ident, item["reference"]),
                    ).rowcount:
                        log(db, "retry-verification", ident)
                return
            raise
        require(verified == account["identity"], "Destination changed.")
        with write(db):
            validate()
            if not db.execute(
                "UPDATE cx_ops SET state='sending' WHERE id=? AND state='queued'",
                (ident,),
            ).rowcount:
                return
            billing.claim(db, ident, item["tool"])
        status = "unknown"
        validate()
        billing.check(db, ident)
        ref = lib.label(remote.send(account, token, item["tool"], {"text": text}))
        status = "accepted"
    except Exception:  # noqa: BLE001 - retain ambiguous writes and contain plugin failures
        ref = None
    with write(db, recover=True):
        if db.execute(
            "UPDATE cx_ops SET state=?,reference=? WHERE id=? AND state=?",
            (status, ref, ident, "queued" if status == "cancelled" else "sending"),
        ).rowcount:
            billing.outcome(db, ident, status)
            log(db, status, ident)


def verify_assignment(db, t, tool):
    """Only the authenticated live attempt may read an owner-selected snapshot."""
    w = t["worker"]
    guard(db, w, t["id"])
    require(t["state"] == "running" and not t["uncertain"], "Inactive attempt.")
    operations.gate(db, w, t["id"], reserved=True, run=t["run"])
    binding = profiles.bound(db, t["id"])
    require(binding and binding["slot"] == w, "Unbound attempt.")
    frozen = json.loads(binding["profile"])
    current = profiles.snapshot(db, w)
    require(
        current["identity"] == frozen["identity"]
        and current.get("skills") == frozen.get("skills")
        and any(tool in s.get("requires", []) for s in frozen.get("skills", [])),
        "Review the required skill and replan.",
    )


def share(db, p):
    t = db.execute(
        "SELECT * FROM plans WHERE id=? AND run=?", (p["task"], p["run"])
    ).fetchone()
    require(t and t["worker"] == p["worker"], "Attempt changed.")
    src = draft(db, p["digest"])
    require(
        src["alias"]
        and src["revision"] == p["source_revision"]
        and src["body"] == p["text"],
        "Review the exact external content.",
    )
    row, level = grant(db, src["alias"], t["worker"], p["tool"])
    require(
        level == "read" and p["tool"] == remote.TOOLS[row["provider"]][0],
        "Missing scoped read grant.",
    )
    verify_assignment(db, t, p["tool"])
    pin = lib.key([t["run"], t["worker"], p["tool"]])
    operations.save(
        db,
        "cx_share_" + pin,
        {
            "digest": src["id"],
            "snapshot": lib.key(src),
            "revision": team(db)["revision"] + 1,
            "expiry": now() + 900,
        },
    )


def worker_snapshot(db, t, d):
    require(set(d) == {"op", "tool"}, "Only a tool name is accepted.")
    tool = lib.label(d["tool"])
    verify_assignment(db, t, tool)
    pin = lib.key([t["run"], t["worker"], tool])
    offer = operations.setting(db, "cx_share_" + pin)
    require(
        offer and offer["expiry"] > now() and offer["revision"] == team(db)["revision"],
        "Ask the owner to share a current snapshot.",
    )
    src = draft(db, offer["digest"])
    require(
        lib.key(src) == offer["snapshot"]
        and grant(db, src["alias"], t["worker"], tool)[1] == "read",
        "Source changed or revoked.",
    )
    log(db, "snapshot-read", pin)
    return {"untrusted": src["body"], "revision": src["revision"]}


def evidence(db, items):
    require(
        type(items) is list and len(items) <= 6, "Attach at most six Connect sources."
    )
    from ..dashboard import sensitive

    records = []
    for item in items:
        ident = item["id"]
        if item["kind"] == "skill":
            s = lib.skills(db).get(ident)
            require(s, "Review the skill again.")
            name, body, revision = s["name"], s["instructions"], s["version"]
        else:
            require(item["kind"] == "draft", "Unknown source.")
            r = draft(db, ident)
            name, body, revision = r["alias"] or "Local draft", r["body"], r["revision"]
        excerpt = item["excerpt"]
        require(
            item["revision"] == revision
            and isinstance(excerpt, str)
            and 0 < len(excerpt) <= 8000
            and excerpt in body
            and not sensitive(excerpt),
            "Review the source and remove potential credentials.",
        )
        records.append(
            {
                "name": name,
                "kind": item["kind"],
                "revision": revision,
                "digest": lib.key([ident, revision, excerpt]),
                "excerpt": excerpt,
            }
        )
    require(len(encode(records)) <= 24000, "Use smaller excerpts.")
    return records


def trial(db, p, check):
    from .. import local, metering, policy

    require(
        policy.local(config(db)),
        "Use an offline project with a pinned local model for a trial.",
    )
    guide = lib.skills(db).get(p["digest"])
    model = profiles.profile(db, "M01")["model"]
    expected = profiles.catalog(db).get(model, {}).get("digest")
    require(
        guide
        and expected
        and p["model"] == model
        and p["model_digest"] == expected
        and isinstance(p["fixture"], str)
        and 0 < len(p["fixture"]) <= 4000,
        "Review the fixture and pinned model.",
    )

    def verify():
        check()
        guard(db)
        require(
            team(db)["revision"] == p["revision"]
            and policy.local(config(db))
            and profiles.profile(db, "M01")["model"] == model
            and profiles.catalog(db).get(model, {}).get("digest") == expected
            and lib.skills(db).get(p["digest"]) == guide,
            "Skill changed.",
        )

    with write(db):
        verify()
        run = metering.manager(db, model, "ollama")
        log(db, "skill-trial", p["digest"])
    prompt = (
        "Evaluate this synthetic fixture with the supplied guidance. No tools or external actions. Return plain text only.\n"
        + encode({"guide": guide, "fixture": p["fixture"]})
    )
    answer = local.generate(model, expected, prompt, check=verify, meter=(db, run))
    verify()
    return {"action": "trial", "output": answer[:8000], "truncated": len(answer) > 8000}
