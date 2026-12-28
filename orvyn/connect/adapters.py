"""Fixed provider routes. The hub never forwards credentials on redirects."""

import json
import os
import re
import secrets
import stat
import time
from pathlib import Path
from urllib.parse import quote, urlencode, urlsplit

from .. import plugins, policy
from ..store import Problem, config, home, require, unique_fields
from . import outbound, resources
from .library import key, label

DRIVE_TYPES = {
    "text/plain",
    "text/markdown",
    "text/csv",
    "application/json",
    "application/vnd.google-apps.document",
    "application/vnd.google-apps.presentation",
    "application/vnd.google-apps.spreadsheet",
}
TOOLS = {
    **resources.TOOLS,
    "github": [
        "github.issue.read",
        "github.issues.list",
        "github.branches.list",
        "github.pulls.list",
        "github.pull.verify",
        "github.checks.list",
        "github.package.read",
        "github.compare.read",
        "github.pull.create",
        *sorted(outbound.ISSUE),
    ],
    "gitlab": ["gitlab.issue.read"],
    "vercel": ["vercel.project.read"],
    "notion": ["notion.page.read"],
    "sentry": ["sentry.issue.read"],
    "linear": ["linear.issue.read"],
    "figma": ["figma.file.read"],
    "gmail": ["gmail.message.read", "gmail.search", "gmail.send"],
    "teams": ["teams.send"],
    "outlook": ["outlook.message.read", "outlook.search", "outlook.send"],
    "dropbox": ["dropbox.metadata.read"],
    "supabase": ["supabase.project.read"],
    "drive": [
        "drive.file.read",
        "drive.document.inspect",
        "drive.document.append",
        "drive.folder.inspect",
        "drive.text.create",
    ],
    "discord": ["discord.send"],
    "telegram": ["telegram.send"],
    "slack": ["slack.send"],
    "mcp": ["mcp.inspect"],
    "rest": ["rest.read"],
}
WRITES = {
    *outbound.MAIL,
    *outbound.ISSUE,
    "teams.send",
    "drive.document.append",
    "drive.text.create",
    "github.pull.create",
    "discord.send",
    "telegram.send",
    "slack.send",
}


def offline(db):
    return (
        policy.isolated
        or policy.local(config(db))
        or os.getenv("ORVYN_CONNECT_OFFLINE") == "1"
    )


def enabled(feature):
    return os.getenv("ORVYN_CONNECT_DISABLE_" + feature) != "1"


def online(db):
    require(
        not offline(db),
        "External connections disabled.",
    )


def cipher(db):
    try:
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    except ImportError as exc:
        raise Problem("Install orvyn[connect] for encrypted accounts.") from exc
    path = Path(os.environ.get("ORVYN_CONNECT_KEY", ""))
    require(
        path.is_absolute()
        and not path.is_symlink()
        and all(
            not path.resolve().is_relative_to(Path(root).resolve())
            for root in (home(), config(db)["repo"])
        ),
        "Set ORVYN_CONNECT_KEY to a private key outside project and state.",
    )
    with os.fdopen(
        os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb"
    ) as f:
        info = os.fstat(f.fileno())
        require(
            stat.S_ISREG(info.st_mode)
            and info.st_uid == os.getuid()
            and info.st_nlink == 1
            and info.st_size == 32
            and not info.st_mode & 0o077,
            "Use a private 32-byte key.",
        )
        return AESGCM(f.read())


def aad(db, row):
    return key(
        [
            db.execute("SELECT identity FROM cx_team").fetchone()[0],
            *[row[k] for k in ("alias", "provider", "resource", "identity", "version")],
        ]
    ).encode()


def vault_path(reference):
    require(
        isinstance(reference, bytes) and re.fullmatch(rb"cx1:[0-9a-f]{64}", reference),
        "Reconnect legacy or invalid vault entry.",
    )
    return home() / ("credential-" + reference[4:].decode())


def forget(reference):
    if isinstance(reference, bytes) and re.fullmatch(rb"cx1:[0-9a-f]{64}", reference):
        try:
            vault_path(reference).unlink(missing_ok=True)
        except OSError:
            return False
    return True


def seal(db, row, secret):
    nonce = secrets.token_bytes(12)
    data = nonce + cipher(db).encrypt(nonce, json.dumps(secret).encode(), aad(db, row))
    require(len(data) <= 65536, "Credential too large.")
    reference = b"cx1:" + secrets.token_hex(32).encode()
    fd = os.open(
        vault_path(reference),
        os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_NOFOLLOW,
        0o600,
    )
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
    except OSError:
        forget(reference)
        raise
    return reference


def unlock(db, row):
    ref = row["credential"]
    box = cipher(db)
    with os.fdopen(
        os.open(vault_path(ref), os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb"
    ) as stream:
        info = os.fstat(stream.fileno())
        require(
            stat.S_ISREG(info.st_mode)
            and info.st_uid == os.getuid()
            and info.st_nlink == 1
            and not info.st_mode & 0o077
            and info.st_size <= 65536,
            "Unsafe vault entry.",
        )
        data = stream.read(65537)
    try:
        return json.loads(box.decrypt(data[:12], data[12:], aad(db, row)))
    except Exception as exc:
        raise Problem("Cannot unlock connection. Check vault key.") from exc


class Transient(Problem):
    def __init__(self, message, delay=0):
        self.delay = delay
        super().__init__(message)


def request(
    host,
    path,
    token="",
    payload=None,
    *,
    raw=False,
    form=False,
    post=False,
    bot=False,
    headers=None,
    method=None,
):
    require(not policy.isolated, "Offline.")
    conn = plugins.PluginConnection(host, timeout=10)
    h = {"User-Agent": "Orvyn-Connect", "Accept": "application/json", **(headers or {})}
    if token:
        h["Authorization"] = ("Bot " if bot else "Bearer ") + token
    body = None
    if isinstance(payload, bytes):
        body = payload
    elif payload is not None:
        body = (urlencode(payload) if form else json.dumps(payload)).encode()
        h["Content-Type"] = (
            "application/x-www-form-urlencoded" if form else "application/json"
        )
    try:
        conn.request(
            method or ("GET" if body is None and not post else "POST"), path, body, h
        )
        response = conn.getresponse()
        if response.status == 429 or (
            response.status == 403
            and response.getheader("X-RateLimit-Remaining") == "0"
        ):
            wait = response.getheader("Retry-After", "")
            raise Transient(
                "Provider rate limit reached. "
                + (
                    f"Retry after {int(wait)} seconds."
                    if wait.isdecimal() and len(wait) < 8
                    else "Wait for quota reset."
                ),
                int(wait) if wait.isdecimal() and len(wait) < 8 else 120,
            )
        if response.status in (502, 503, 504):
            raise Transient("Provider unavailable.")
        require(
            200 <= response.status < 300,
            "Provider denied the request. Check access, limits and connection.",
        )
        if (
            headers
            and "MCP-Protocol-Version" in headers
            and response.getheader("Content-Type", "").split(";")[0].strip()
            == "text/event-stream"
        ):
            return stream_result(response, payload.get("id"))
        data = response.read(524289)
        require(len(data) <= 524288, "Provider response exceeds 512 KiB.")
        if raw:
            return data.decode()
        return json.loads(data, object_pairs_hook=unique_fields) if data else {}
    except Problem:
        raise
    except TimeoutError as exc:
        raise Transient("Provider timed out.") from exc
    except Exception as exc:
        raise Problem("Provider unavailable or response invalid.") from exc
    finally:
        conn.close()


def stream_result(response, ident):
    if ident is None:
        return {}
    deadline = time.monotonic() + 10
    remaining = 524288
    fragments = []
    while remaining > 0 and time.monotonic() < deadline:
        line = response.readline(remaining + 1)
        remaining -= len(line)
        require(line and remaining >= 0, "Incomplete or oversized MCP stream.")
        line = line.rstrip(b"\r\n")
        if line.startswith(b"data:"):
            fragments.append(line[5:].lstrip())
        if not line and fragments:
            item = json.loads(b"\n".join(fragments), object_pairs_hook=unique_fields)
            fragments.clear()
            if item.get("id") == ident:
                return item
            require(
                "id" not in item
                and item.get("method", "").startswith("notifications/"),
                "Unexpected MCP event.",
            )
    raise Problem("MCP stream limit reached.")


def endpoint(resource):
    require(
        re.fullmatch(r"https://[a-z0-9.-]+\.[a-z]{2,}/[a-zA-Z0-9/_-]{0,120}", resource),
        "Use a public HTTPS resource without query or credentials.",
    )
    u = urlsplit(resource)
    return u.hostname, u.path


def mcp(resource, token, *, invocation=None, inspect=False):
    require(enabled("MCP"), "MCP disabled.")
    if resource.startswith("stdio:"):
        from .stdio import session

        with session(
            resource, token, invocation[3] if invocation else None
        ) as exchange:
            return protocol(exchange, invocation, inspect)
    host, path = endpoint(resource)

    def exchange(body):
        return request(
            host,
            path,
            token,
            body,
            headers={
                "Accept": "application/json, text/event-stream",
                "MCP-Protocol-Version": "2025-06-18",
            },
        )

    return protocol(exchange, invocation, inspect)


def protocol(exchange, invocation, inspect):
    def rpc(verb, params, n=None):
        body = {"jsonrpc": "2.0", "method": verb, "params": params}
        if n:
            body["id"] = n
        data = exchange(body)
        if n:
            require(data.get("id") == n and "result" in data, "MCP response mismatch.")
            return data["result"]

    info = rpc(
        "initialize",
        {
            "protocolVersion": "2025-06-18",
            "capabilities": {},
            "clientInfo": {"name": "Orvyn", "version": "1"},
        },
        1,
    )
    require(info.get("protocolVersion") == "2025-06-18", "Incompatible server.")
    rpc("notifications/initialized", {})
    tools = rpc("tools/list", {}, 2)
    require(
        not tools.get("nextCursor") and len(tools["tools"]) <= 100,
        "Tool inventory incomplete.",
    )
    inventory = {label(t["name"]): key(t) for t in tools["tools"]}
    require(len(inventory) == len(tools["tools"]), "Ambiguous tool names.")
    if invocation is None:
        return (inventory, tools["tools"]) if inspect else inventory
    expected, name, args, check = invocation
    require(
        name in inventory and key(inventory) == expected,
        "Tool inventory changed. Reconnect.",
    )
    spec = next(t for t in tools["tools"] if t["name"] == name)
    require(
        spec.get("annotations", {}).get("readOnlyHint") is True
        and spec.get("inputSchema", {}).get("type") == "object",
        "Only reviewed read tools with object inputs are supported.",
    )
    from .validation import validate

    validate(spec["inputSchema"], args)
    if inspect:
        return inventory
    check()
    result = rpc("tools/call", {"name": name, "arguments": args}, 3)
    require(not result.get("isError"), "MCP tool failed.")
    return result


def metadata(provider, res, t):
    """Pick fixed routes and return only the fields needed to review a single resource."""
    if provider in resources.TOOLS:
        return resources.inspect(request, provider, res, t)
    if provider in ("gmail", "outlook"):
        require(re.fullmatch(r"[A-Za-z0-9_+=-]{1,256}", res), "Use a message ID.")
        res = quote(res, safe="")
    else:
        label(res)
    if provider == "linear":
        q = "query Issue($id:String!){viewer{id} issue(id:$id){id identifier title updatedAt}}"
        data = request(
            "api.linear.app", "/graphql", t, {"query": q, "variables": {"id": res}}
        )["data"]
        return data["viewer"]["id"], data["issue"]
    if provider == "dropbox":
        account = request(
            "api.dropboxapi.com", "/2/users/get_current_account", t, raw=True, post=True
        )
        result = request(
            "api.dropboxapi.com", "/2/files/get_metadata", t, {"path": "id:" + res}
        )
        return json.loads(account)["account_id"], {
            k: result.get(k) for k in ("id", "name", "rev", "size")
        }
    host, who, path, user_field, keys = {
        "gitlab": (
            "gitlab.com",
            "/api/v4/user",
            "/api/v4/projects/" + res,
            "id",
            ["id", "name"],
        ),
        "vercel": (
            "api.vercel.com",
            "/v2/user",
            "/v9/projects/" + res,
            "user",
            ["id", "name", "framework", "updatedAt"],
        ),
        "notion": (
            "api.notion.com",
            "/v1/users/me",
            "/v1/pages/" + res,
            "id",
            ["id", "created_time", "last_edited_time", "archived"],
        ),
        "sentry": (
            "sentry.io",
            "/api/0/",
            "/api/0/issues/" + res + "/",
            "user",
            ["id", "title", "status", "count", "lastSeen"],
        ),
        "figma": (
            "api.figma.com",
            "/v1/me",
            "/v1/files/" + res + "?depth=1",
            "id",
            ["name", "version", "lastModified"],
        ),
        "gmail": (
            "gmail.googleapis.com",
            "/gmail/v1/users/me/profile",
            "/gmail/v1/users/me/messages/"
            + res
            + "?format=metadata&metadataHeaders=Subject",
            "emailAddress",
            ["id", "threadId", "internalDate", "payload"],
        ),
        "outlook": (
            "graph.microsoft.com",
            "/v1.0/me?$select=id",
            "/v1.0/me/messages/" + res + "?$select=id,subject,receivedDateTime",
            "id",
            ["id", "subject", "receivedDateTime"],
        ),
        "supabase": (
            "api.supabase.com",
            "/v1/profile",
            "/v1/projects/" + res,
            "id",
            ["id", "name", "region", "status"],
        ),
    }[provider]
    headers = {"Notion-Version": "2022-06-28"} if provider == "notion" else {}
    user = request(host, who, t, headers=headers)[user_field]
    if isinstance(user, dict):
        user = user["id"]
    data = request(host, path, t, headers=headers)
    return user, {k: data[k] for k in keys}


def identify(provider, res, t):
    require(
        isinstance(res, str) and len(res) <= 256 and provider in TOOLS,
        "Unsupported connector.",
    )
    if provider == "teams":
        require(re.fullmatch(r"[A-Za-z0-9._:@-]{1,200}", res), "Use a Teams chat ID.")
        user = request("graph.microsoft.com", "/v1.0/me?$select=id", t)
        chat = request("graph.microsoft.com", "/v1.0/chats/" + quote(res, safe=""), t)
        require(chat["id"] == res, "Teams chat changed.")
        return key([user["id"], res])
    if provider in ("gmail", "outlook") and res == "mailbox":
        ident = (
            request("gmail.googleapis.com", "/gmail/v1/users/me/profile", t)[
                "emailAddress"
            ]
            if provider == "gmail"
            else request("graph.microsoft.com", "/v1.0/me?$select=id", t)["id"]
        )
        return key([provider, res, ident])
    if provider == "github":
        require(
            re.fullmatch(r"[\w.-]+/[\w.-]+", res)
            and all(s not in (".", "..") for s in res.split("/")),
            "Use owner/repository.",
        )
        user = request("api.github.com", "/user", t)
        repo = request("api.github.com", "/repos/" + res, t)
        return key([user["id"], repo["id"]])
    if provider == "drive":
        require(re.fullmatch("[A-Za-z0-9_-]+", res), "Choose a Drive file ID.")
        user = request(
            "www.googleapis.com", "/drive/v3/about?fields=user(permissionId)", t
        )
        info = drive_info(res, t)
        return key(
            [
                user["user"]["permissionId"],
                info["id"],
                info.get("driveId"),
                sorted(info.get("parents", [])),
                sorted(x["permissionId"] for x in info.get("owners", [])),
            ]
        )
    if provider == "mcp":
        return key(mcp(res, t))
    if provider == "rest":
        request(*endpoint(res), t)
        return key(res)
    if provider == "discord":
        require(res.isdigit(), "Use a channel ID.")
        user = request("discord.com", "/api/v10/users/@me", t, bot=True)
        channel = request("discord.com", "/api/v10/channels/" + res, t, bot=True)
        require(
            user.get("bot") is True
            and channel["id"] == res
            and channel["type"] in (0, 5),
            "Select a verified text or announcement channel.",
        )
        return key([user["id"], channel["guild_id"], res])
    if provider == "telegram":
        require(
            re.fullmatch("-?[0-9]+", res) and re.fullmatch("[0-9]+:[A-Za-z0-9_-]+", t),
            "Use a chat ID and bot token.",
        )
        bot = request("api.telegram.org", "/bot" + t + "/getMe")["result"]
        chat = request(
            "api.telegram.org", "/bot" + t + "/getChat", payload={"chat_id": res}
        )["result"]
        require(
            bot["is_bot"] is True and str(chat["id"]) == res, "Bot or chat changed."
        )
        return key([bot["id"], res])
    if provider != "slack":
        account, data = metadata(provider, res, t)
        return key([account, data.get("id", res)])
    require(re.fullmatch("[A-Z0-9]+", res), "Use a Slack channel ID.")
    user = request("slack.com", "/api/auth.test", t, {})
    channel = request("slack.com", "/api/conversations.info?channel=" + res, t)
    require(
        user.get("ok") is True
        and channel.get("ok") is True
        and channel["channel"]["id"] == res
        and not channel["channel"].get("is_archived"),
        "Select an accessible Slack conversation.",
    )
    return key([user["team_id"], user["user_id"], res])


def drive_info(res, t):
    info = request(
        "www.googleapis.com",
        "/drive/v3/files/"
        + res
        + "?fields=id,name,mimeType,version,trashed,driveId,parents,owners(permissionId),shared,ownedByMe,capabilities(canEdit,canAddChildren)&supportsAllDrives=true",
        t,
    )
    require(info["id"] == res and not info.get("trashed"), "File unavailable.")
    return info


def folder(res, t):
    info = drive_info(res, t)
    require(
        info["mimeType"] == "application/vnd.google-apps.folder"
        and info.get("ownedByMe") is True
        and info.get("shared") is False
        and not info.get("driveId")
        and info["capabilities"]["canAddChildren"],
        "Select an unshared folder you own.",
    )
    return {k: info[k] for k in ("id", "name", "version", "shared", "ownedByMe")}


def document(res, t):
    info = drive_info(res, t)
    require(
        info["mimeType"] == "application/vnd.google-apps.document"
        and info["capabilities"]["canEdit"],
        "Choose an editable Google Doc.",
    )
    doc = request(
        "docs.googleapis.com",
        "/v1/documents/" + res + "?fields=documentId,title,revisionId",
        t,
    )
    require(
        doc["documentId"] == res and doc["revisionId"] and doc["title"] == info["name"],
        "Review the document again.",
    )
    return {
        "document": res,
        "title": info["name"],
        "parents": info.get("parents", []),
        "shared": info.get("shared"),
        "version": info["version"],
        "revision": doc["revisionId"],
    }


def read(row, t, tool, args):
    res = row["resource"]
    if tool == "drive.folder.inspect":
        require(not args, "Folder aliases take no arguments.")
        return folder(res, t)
    if tool == "drive.document.inspect":
        return document(res, t)
    if tool == "github.pull.verify":
        require(
            set(args) == {"number"}
            and type(args["number"]) is int
            and args["number"] > 0,
            "Supply a draft number.",
        )
        number = args["number"]
        data = request("api.github.com", f"/repos/{res}/pulls/{number}", t)
        require(
            data["number"] == number
            and data["draft"] is True
            and all(
                data[k]["repo"]["full_name"].casefold() == res.casefold()
                for k in ("head", "base")
            ),
            "Check the repository and draft.",
        )
        effect = {"title": data["title"], "body": data["body"]}
        for k in ("base", "head"):
            effect[k] = data[k]["ref"]
            effect[k + "_sha"] = data[k]["sha"]
        return {
            "id": key(["github", res, "github.pull.create", effect]),
            "number": number,
        }
    if tool == "github.compare.read":
        require(
            set(args) == {"base", "head", "base_sha", "head_sha"},
            "Review both exact branch heads.",
        )
        check_refs(res, t, args)
        base, head = args["base_sha"], args["head_sha"]
        result = request("api.github.com", f"/repos/{res}/compare/{base}...{head}", t)
        files = result["files"]
        require(
            0 < len(files) < 300
            and result["base_commit"]["sha"] == base
            and result["ahead_by"] > 0,
            "Select a bounded comparison with changes.",
        )
        review = []
        for file in files:
            patch = file.get("patch")
            require(
                isinstance(patch, str)
                and sum(line.startswith("+") for line in patch.splitlines())
                == file["additions"]
                and sum(line.startswith("-") for line in patch.splitlines())
                == file["deletions"],
                "Incomplete or binary diff. Review directly on GitHub.",
            )
            review.append(
                {
                    k: file.get(k)
                    for k in ("filename", "previous_filename", "status", "sha", "patch")
                }
            )
        return {"files": review, "refs": args, "repository": res}
    if tool == "github.package.read":
        import base64

        from .library import parse

        sha, path = args["commit"], args["path"]
        require(
            re.fullmatch("[a-f0-9]{40}", sha)
            and re.fullmatch(r"[A-Za-z0-9._/-]{1,256}", path)
            and all(x not in (".", "..", "") for x in path.split("/")),
            "Choose an exact commit and relative package path.",
        )
        item = request("api.github.com", f"/repos/{res}/contents/{path}?ref={sha}", t)
        require(
            item["type"] == "file"
            and item["encoding"] == "base64"
            and item["size"] <= 16384,
            "Select a small data-only package.",
        )
        raw = base64.b64decode(item["content"]).decode()
        kind, spec = parse(raw)
        return {
            "source": res,
            "path": path,
            "commit": sha,
            "digest": key(spec),
            "kind": kind,
            "raw": raw,
        }
    if tool in ("github.branches.list", "github.pulls.list", "github.checks.list"):
        page = args.get("page", 1)
        require(
            type(page) is int
            and 1 <= page <= 10000
            and set(args)
            <= ({"page", "commit"} if tool == "github.checks.list" else {"page"}),
            "Invalid page or filter.",
        )
        route = tool.split(".")[1]
        if route == "checks":
            require(
                re.fullmatch("[a-f0-9]{40}", args["commit"]), "Select an exact commit."
            )
            route = "commits/" + args["commit"] + "/check-runs"
        data = request(
            "api.github.com", f"/repos/{res}/{route}?page={page}&per_page=30", t
        )
        if tool == "github.branches.list":
            return [
                {
                    "branch": r["name"],
                    "sha": r["commit"]["sha"],
                    "protected": r["protected"],
                }
                for r in data
            ]
        if tool == "github.pulls.list":
            return [
                {
                    "number": r["number"],
                    "title": r["title"],
                    "head": r["head"]["sha"],
                    "base": r["base"]["sha"],
                    "draft": r["draft"],
                }
                for r in data
            ]
        return [
            {k: r[k] for k in ("name", "status", "conclusion", "head_sha")}
            for r in data["check_runs"]
        ]
    if tool == "github.issues.list":
        require(
            set(args) <= {"state", "labels", "assignee", "page"}
            and args.get("state", "open") in ("all", "open", "closed")
            and type(args.get("page", 1)) is int
            and 0 < args.get("page", 1) <= 10000
            and all(
                isinstance(args.get(k, ""), str) and len(args.get(k, "")) < 128
                for k in ("labels", "assignee")
            ),
            "Invalid issue filter.",
        )
        result = request(
            "api.github.com",
            f"/repos/{res}/issues?" + urlencode(dict(args, per_page=30)),
            t,
        )
        return [
            {k: i[k] for k in ("number", "title", "updated_at", "state")}
            for i in result
            if "pull_request" not in i
        ]
    if tool == "gitlab.issue.read":
        require(
            type(args.get("number")) is int and args["number"] > 0,
            "Select an issue number.",
        )
        item = request(
            "gitlab.com",
            "/api/v4/projects/" + res + "/issues/" + str(args["number"]),
            t,
        )
        return {
            "source": str(item["id"]),
            "revision": item["updated_at"],
            "text": item["title"] + "\n" + (item["description"] or ""),
        }
    if tool == "github.issue.read":
        n = args["number"]
        require(type(n) is int and n > 0, "Use an issue number.")
        r = request("api.github.com", f"/repos/{res}/issues/{n}", t)
        require("pull_request" not in r and r["number"] == n, "Select an issue.")
        return {
            "source": str(r["id"]),
            "revision": r["updated_at"],
            "text": r["title"] + "\n" + (r["body"] or ""),
        }
    if tool in ("gmail.search", "outlook.search"):
        require(res == "mailbox", "Select a mailbox connection.")
        return outbound.search(row["provider"], t, args)
    if tool == "drive.file.read":
        info = drive_info(res, t)
        mime = info["mimeType"]
        if args:
            if (
                set(args) == {"range"}
                and mime == "application/vnd.google-apps.spreadsheet"
            ):
                area = args["range"]
                require(
                    re.fullmatch(
                        r"(?:[A-Za-z0-9 _-]{1,60}!)?[A-Z]{1,3}[1-9][0-9]{0,5}:[A-Z]{1,3}[1-9][0-9]{0,5}",
                        area,
                    ),
                    "Use an explicit A1 range.",
                )
                data = request(
                    "sheets.googleapis.com",
                    f"/v4/spreadsheets/{res}/values/"
                    + quote(area, safe="")
                    + "?valueRenderOption=FORMATTED_VALUE",
                    t,
                )
                text = json.dumps(data.get("values", []), ensure_ascii=False)
            else:
                require(
                    set(args) == {"slides"}
                    and mime == "application/vnd.google-apps.presentation"
                    and type(args["slides"]) is list
                    and 1 <= len(args["slides"]) <= 10,
                    "Select up to ten slide numbers.",
                )
                slides = request(
                    "slides.googleapis.com",
                    "/v1/presentations/"
                    + res
                    + "?fields=slides(pageElements(shape(text(textElements(textRun(content))))))",
                    t,
                )["slides"]
                require(
                    all(
                        type(i) is int and 1 <= i <= len(slides) for i in args["slides"]
                    ),
                    "Slide unavailable.",
                )
                text = "\n".join(
                    "Slide "
                    + str(i)
                    + "\n"
                    + "".join(
                        x.get("textRun", {}).get("content", "")
                        for e in slides[i - 1].get("pageElements", [])
                        for x in e.get("shape", {})
                        .get("text", {})
                        .get("textElements", [])
                    )
                    for i in args["slides"]
                )
            require(info == drive_info(res, t), "Document changed during extraction.")
            return {
                "source": res + "-" + key(args),
                "text": text,
                "revision": info["version"],
                "selection": args,
            }
        exports = {
            "application/vnd.google-apps.document": "text/plain",
            "application/vnd.google-apps.presentation": "text/plain",
            "application/vnd.google-apps.spreadsheet": "text/csv",
        }
        require(
            mime in exports
            or mime in ("text/plain", "text/markdown", "text/csv", "application/json"),
            "Select a text file, Doc, Slides or Sheet. Shortcuts are blocked.",
        )
        suffix = (
            "/export?mimeType=" + quote(exports[mime], safe="")
            if mime in exports
            else "?alt=media&supportsAllDrives=true"
        )
        text = request(
            "www.googleapis.com", "/drive/v3/files/" + res + suffix, t, raw=True
        )
        require(info == drive_info(res, t), "Source changed during export.")
        return {"source": res, "revision": info["version"], "text": text}
    if tool == "mcp.inspect":
        tools, specs = mcp(res, t, inspect=True)
        require(key(tools) == row["identity"], "Tool schemas changed. Reconnect.")
        return {"digests": tools, "untrusted_schemas": specs}
    if tool != "rest.read":
        account, data = metadata(row["provider"], res, t)
        require(
            key([account, data.get("id", res)]) == row["identity"], "Account changed."
        )
        return data
    require(tool == "rest.read", "Unsupported read.")
    return request(*endpoint(res), t)


def check_refs(res, t, args):
    for field in ("base", "head"):
        branch = args[field]
        require(
            re.fullmatch("[0-9a-f]{40}", args[field + "_sha"]),
            "Select full commit hashes.",
        )
        require(
            re.fullmatch("[a-zA-Z0-9_/-][a-zA-Z0-9_./-]{0,150}", branch)
            and ".." not in branch
            and not branch.startswith("/"),
            "Invalid branch.",
        )
        remote = request(
            "api.github.com",
            f"/repos/{res}/git/ref/heads/" + quote(branch, safe="/"),
            t,
        )
        require(
            remote["object"]["sha"] == args[field + "_sha"]
            and remote["ref"] == "refs/heads/" + branch,
            "Branch changed. Review again.",
        )


def send(row, t, tool, args):
    require(enabled("WRITES"), "External writes disabled.")
    res = row["resource"]
    if tool in outbound.ISSUE | outbound.MAIL | {"teams.send"}:
        return outbound.send(row, t, tool, args)
    if tool == "github.pull.create":
        payload = {k: args[k] for k in ("base", "head", "title", "body")}
        response = request(
            "api.github.com", "/repos/" + res + "/pulls", t, dict(payload, draft=True)
        )
        require(
            response.get("draft") is True
            and all(
                response[k]["sha"] == args[k + "_sha"] and response[k]["ref"] == args[k]
                for k in ("base", "head")
            )
            and type(response["number"]) is int,
            "Verify the returned draft on GitHub.",
        )
        return str(response["number"])
    if tool == "drive.text.create":
        boundary = "orvyn_" + secrets.token_hex(24)
        metadata = json.dumps(
            {"name": args["name"], "parents": [res], "mimeType": "text/plain"}
        )
        body = (
            f"--{boundary}\r\nContent-Type: application/json; charset=UTF-8\r\n\r\n{metadata}\r\n"
            f"--{boundary}\r\nContent-Type: text/plain; charset=UTF-8\r\n\r\n{args['text']}\r\n--{boundary}--\r\n"
        ).encode()
        result = request(
            "www.googleapis.com",
            "/upload/drive/v3/files?uploadType=multipart&fields=id,name,parents,shared",
            t,
            body,
            headers={"Content-Type": "multipart/related; boundary=" + boundary},
        )
        require(
            result["parents"] == [res]
            and result["name"] == args["name"]
            and result["shared"] is False,
            "Verify uploaded file.",
        )
        return result["id"]
    if tool == "drive.document.append":
        reply = request(
            "docs.googleapis.com",
            "/v1/documents/" + res + ":batchUpdate",
            t,
            {
                "writeControl": {"requiredRevisionId": args["target"]["revision"]},
                "requests": [
                    {"insertText": {"endOfSegmentLocation": {}, "text": args["text"]}}
                ],
            },
        )
        require(
            reply["documentId"] == res and len(reply["replies"]) == 1,
            "Check the document history.",
        )
        return key(reply)
    text = args["text"]
    if tool == "discord.send":
        receipt = request(
            "discord.com",
            "/api/v10/channels/" + res + "/messages",
            t,
            {"content": text, "allowed_mentions": {"parse": []}},
            bot=True,
        )
        require(receipt["channel_id"] == res, "Unexpected Discord destination.")
        return str(receipt["id"])
    if tool == "telegram.send":
        receipt = request(
            "api.telegram.org",
            "/bot" + t + "/sendMessage",
            payload={
                "chat_id": res,
                "text": text,
                "link_preview_options": {"is_disabled": True},
            },
        )["result"]
        require(str(receipt["chat"]["id"]) == res, "Unexpected Telegram destination.")
        return str(receipt["message_id"])
    require(tool == "slack.send", "Unsupported delivery tool.")
    receipt = request(
        "slack.com",
        "/api/chat.postMessage",
        t,
        {
            "channel": res,
            "text": text,
            "mrkdwn": False,
            "unfurl_links": False,
            "unfurl_media": False,
        },
    )
    require(
        receipt.get("ok") is True and receipt["channel"] == res,
        "Unexpected Slack destination.",
    )
    return str(receipt["ts"])


def token(db, row):
    data = unlock(db, row)
    if (
        data.get("refresh_token")
        and data.get("expires", float("inf")) <= time.time() + 60
    ):
        from .oauth import refresh

        return refresh(db, row)
    require(
        data.get("expires", time.time() + 3600) > time.time(),
        "Connection expired. Renew access.",
    )
    return data["token"]


def pick(provider, token, *, prompt=input, browser=False, check=lambda: None):
    """Explicit owner enumeration before issuing any scoped connection."""
    require(provider in ("github", "drive"), "Only GitHub and Drive support selection.")
    query = prompt("Filter names (optional): ").strip().casefold()
    cursor = None
    for page in range(1, 101):
        check()
        if provider == "github":
            records = request(
                "api.github.com", f"/user/repos?per_page=30&page={page}", token
            )
            choices = [(r["full_name"], r["full_name"], r["id"]) for r in records]
            more = len(records) == 30
        else:
            params = {
                "pageSize": 30,
                "fields": "nextPageToken,files(id,name,mimeType)",
                "q": "trashed=false",
                "supportsAllDrives": "true",
                "includeItemsFromAllDrives": "true",
            }
            if cursor:
                params["pageToken"] = cursor
            result = request(
                "www.googleapis.com", "/drive/v3/files?" + urlencode(params), token
            )
            cursor = result.get("nextPageToken")
            more = bool(cursor)
            choices = [
                (r["name"], r["id"], r["id"])
                for r in result["files"]
                if r["mimeType"] in DRIVE_TYPES | {"application/vnd.google-apps.folder"}
            ]
        choices = [x for x in choices if query in x[0].casefold()]
        if browser:
            from .picker import select

            answer = select(choices, more)
        else:
            for i, (name, res, _) in enumerate(choices, 1):
                print(i, ascii(name), ascii(res))
            answer = prompt(
                "Select number, n for next page or Enter to cancel: "
            ).strip()
        if answer == "n" and more:
            continue
        require(
            answer.isdecimal() and 1 <= int(answer) <= len(choices),
            "Selection cancelled or unavailable.",
        )
        return choices[int(answer) - 1][1:]
    raise Problem("Page limit reached. Enter the exact resource instead.")
