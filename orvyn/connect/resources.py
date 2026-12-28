"""Read-only projections. Destination hosts and identity routes are fixed in code."""

import re
from urllib.parse import quote

from ..store import require

TOOLS = {
    "bitbucket": ["bitbucket.repository.read"],
    "gitea": ["gitea.repository.read"],
    "onedrive": ["onedrive.item.read"],
    "jira": ["jira.issue.read"],
    "asana": ["asana.task.read"],
    "netlify": ["netlify.site.read"],
    "cloudflare": ["cloudflare.zone.read"],
    "render": ["render.service.read"],
    "canva": ["canva.design.read"],
    "trello": ["trello.card.read"],
}


def inspect(request, provider, res, t):
    if provider in ("bitbucket", "gitea", "jira"):
        require(
            re.fullmatch(r"[a-zA-Z0-9_-]+/[a-zA-Z0-9_][a-zA-Z0-9_.-]*", res),
            "Choose an owner and repository or Jira cloud ID and issue.",
        )
    else:
        require(
            re.fullmatch(r"[a-zA-Z0-9_!-]{1,200}", res), "Use a resource identifier."
        )
    if provider == "jira":
        cloud, issue = res.split("/")
        base = "/ex/jira/" + cloud + "/rest/api/3/"
        account = request("api.atlassian.com", base + "myself", t)["accountId"]
        item = request(
            "api.atlassian.com", base + "issue/" + issue + "?fields=summary,updated", t
        )
        require(issue in (item["key"], item["id"]), "Issue changed.")
        data = {
            "id": item["id"],
            "key": item["key"],
            "summary": item["fields"]["summary"],
            "updated": item["fields"]["updated"],
        }
    elif provider == "trello":
        # Trello OAuth 1.0 user tokens use the application key in the header.
        require(
            re.fullmatch(r"[a-zA-Z0-9]+:[a-zA-Z0-9_-]+", t),
            "Enter app key and user token separated by a colon.",
        )
        app, token = t.split(":")
        header = {
            "Authorization": f'OAuth oauth_consumer_key="{app}", oauth_token="{token}"'
        }
        account = request("api.trello.com", "/1/members/me?fields=id", headers=header)[
            "id"
        ]
        item = request(
            "api.trello.com",
            "/1/cards/" + res + "?fields=id,name,closed,dateLastActivity",
            headers=header,
        )
        data = {k: item[k] for k in ("id", "name", "closed", "dateLastActivity")}
    else:
        host, who, route, account_path, item_path, identity, fields = {
            "bitbucket": (
                "api.bitbucket.org",
                "/2.0/user",
                "/2.0/repositories/",
                ("uuid",),
                (),
                "uuid",
                ("name", "is_private"),
            ),
            "gitea": (
                "gitea.com",
                "/api/v1/user",
                "/api/v1/repos/",
                ("id",),
                (),
                "id",
                ("name", "private"),
            ),
            "onedrive": (
                "graph.microsoft.com",
                "/v1.0/me?$select=id",
                "/v1.0/me/drive/items/",
                ("id",),
                (),
                "id",
                ("name", "size", "lastModifiedDateTime"),
            ),
            "asana": (
                "app.asana.com",
                "/api/1.0/users/me",
                "/api/1.0/tasks/",
                ("data", "gid"),
                ("data",),
                "gid",
                ("name", "completed", "modified_at"),
            ),
            "netlify": (
                "api.netlify.com",
                "/api/v1/user",
                "/api/v1/sites/",
                ("id",),
                (),
                "id",
                ("name", "updated_at"),
            ),
            "cloudflare": (
                "api.cloudflare.com",
                "/client/v4/user/tokens/verify",
                "/client/v4/zones/",
                ("result", "id"),
                ("result",),
                "id",
                ("name", "status"),
            ),
            "render": (
                "api.render.com",
                "/v1/owners",
                "/v1/services/",
                (),
                (),
                "id",
                ("name", "type", "updatedAt"),
            ),
            "canva": (
                "api.canva.com",
                "/rest/v1/users/me",
                "/rest/v1/designs/",
                ("team_user", "user_id"),
                ("design",),
                "id",
                ("title", "updated_at"),
            ),
        }[provider]
        account = request(host, who, t)
        for part in account_path:
            account = account[part]
        path = route + quote(res, safe="/!")
        if provider == "onedrive":
            path += "?$select=id,name,size,lastModifiedDateTime"
        item = request(host, path, t)
        for part in item_path:
            item = item[part]
        if provider == "render":
            require(
                any(r["owner"]["id"] == item["ownerId"] for r in account),
                "Review service owner.",
            )
            account = item["ownerId"]
        data = {k: item[k] for k in fields}
        data["id"] = item[identity]
    require(
        account
        and data["id"]
        and (provider in ("bitbucket", "gitea", "jira") or data["id"] == res),
        "Account or resource mismatch.",
    )
    return account, data
