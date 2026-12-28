"""Explicit recipient lists and reviewed text-only attachments. No filesystem paths."""

import base64
import re
from email.message import EmailMessage
from email.policy import SMTP
from urllib.parse import quote, urlencode

from ..store import require
from .library import key

MAIL = {"gmail.send", "outlook.send"}
ISSUE = {"github.issue.comment", "github.issue.edit", "github.issue.labels"}


def validate(tool, a):
    if tool == "drive.text.create":
        require(
            set(a) == {"target", "name", "text"}
            and type(a["target"]) is dict
            and isinstance(a["name"], str)
            and re.fullmatch(r"[a-zA-Z0-9_-]{1,80}\.txt", a["name"])
            and isinstance(a["text"], str)
            and a["text"].strip()
            and len(a["text"].encode()) <= 8000,
            "Review the exact folder, .txt filename and inline text.",
        )
        return True
    if tool in MAIL:
        require(
            set(a) == {"to", "cc", "bcc", "subject", "text", "attachments"}
            and isinstance(a["subject"], str)
            and a["subject"].isprintable()
            and 0 < len(a["subject"]) <= 200
            and isinstance(a["text"], str)
            and a["text"].strip(),
            "Review subject and message.",
        )
        seen = set()
        for group in ("to", "cc", "bcc"):
            require(
                type(a[group]) is list and (group != "to" or a[group]),
                "Use explicit recipient lists.",
            )
            for addr in a[group]:
                require(
                    isinstance(addr, str)
                    and re.fullmatch(
                        r"[a-zA-Z0-9_+.%-]+@[a-zA-Z0-9-]+(?:\.[a-zA-Z0-9-]+)+", addr
                    )
                    and addr.lower() not in seen
                    and len(addr) <= 254,
                    "Invalid or duplicate address.",
                )
                seen.add(addr.lower())
        require(
            len(seen) <= 20
            and type(a["attachments"]) is list
            and len(a["attachments"]) <= 3,
            "Limit recipients to 20 and attachments to three.",
        )
        for f in a["attachments"]:
            require(
                set(f) == {"name", "text"}
                and re.fullmatch(r"[a-zA-Z0-9_-]{1,64}\.txt", f["name"])
                and isinstance(f["text"], str),
                "Review each inline text attachment.",
            )
        return True
    if tool in ISSUE:
        fields = {
            "github.issue.comment": {"body"},
            "github.issue.edit": {"title", "body"},
            "github.issue.labels": {"labels"},
        }[tool]
        require(
            set(a) == fields | {"number", "revision"}
            and type(a["number"]) is int
            and a["number"] > 0
            and isinstance(a["revision"], str),
            "Review issue and revision.",
        )
        if "labels" in fields:
            require(
                isinstance(a["labels"], list)
                and 0 < len(a["labels"]) <= 10
                and all(
                    isinstance(x, str) and x.isprintable() and 0 < len(x) <= 50
                    for x in a["labels"]
                ),
                "Choose labels to add.",
            )
        else:
            require(
                all(isinstance(a[k], str) and a[k].strip() for k in fields),
                "Review full outbound text.",
            )
        return True
    return False


def search(provider, t, args):
    from .adapters import request

    require(
        set(args) == {"query"} and re.fullmatch(r"[\w .@+-]{1,120}", args["query"]),
        "Select a short mailbox search.",
    )
    if provider == "gmail":
        data = request(
            "gmail.googleapis.com",
            "/gmail/v1/users/me/messages?"
            + urlencode({"q": args["query"], "maxResults": 20}),
            t,
        )
        return [
            {"id": m["id"], "threadId": m["threadId"]} for m in data.get("messages", [])
        ]
    return request(
        "graph.microsoft.com",
        "/v1.0/me/messages?"
        + urlencode(
            {
                "$search": '"' + args["query"] + '"',
                "$top": 20,
                "$select": "subject,id,receivedDateTime",
            }
        ),
        t,
    )["value"]


def send(row, t, tool, a):
    from .adapters import request

    res = row["resource"]
    if tool in ISSUE:
        path = f"/repos/{res}/issues/" + str(a["number"])
        suffix = {
            "github.issue.comment": "/comments",
            "github.issue.labels": "/labels",
            "github.issue.edit": "",
        }[tool]
        body = {k: v for k, v in a.items() if k not in ("number", "revision")}
        result = request(
            "api.github.com",
            path + suffix,
            t,
            body,
            method="POST" if suffix else "PATCH",
        )
        return key(result) if isinstance(result, list) else str(result["id"])
    if tool == "teams.send":
        return str(
            request(
                "graph.microsoft.com",
                "/v1.0/chats/" + quote(res, safe="") + "/messages",
                t,
                {"body": {"contentType": "text", "content": a["text"]}},
            )["id"]
        )
    require(res == "mailbox" and tool in MAIL, "Select a mailbox connection.")
    if tool == "gmail.send":
        m = EmailMessage(policy=SMTP)
        for group in ("to", "cc", "bcc"):
            if a[group]:
                m[group] = ", ".join(a[group])
        m["Subject"] = a["subject"]
        m.set_content(a["text"])
        for f in a["attachments"]:
            m.add_attachment(f["text"], subtype="plain", filename=f["name"])
        result = request(
            "gmail.googleapis.com",
            "/gmail/v1/users/me/messages/send",
            t,
            {"raw": base64.urlsafe_b64encode(m.as_bytes()).decode()},
        )
        return key(result["id"])
    message = {
        "subject": a["subject"],
        "body": {"contentType": "Text", "content": a["text"]},
    }
    for group in ("to", "cc", "bcc"):
        message[group + "Recipients"] = [
            {"emailAddress": {"address": addr}} for addr in a[group]
        ]
    message["attachments"] = [
        {
            "@odata.type": "#microsoft.graph.fileAttachment",
            "name": f["name"],
            "contentType": "text/plain",
            "contentBytes": base64.b64encode(f["text"].encode()).decode(),
        }
        for f in a["attachments"]
    ]
    request(
        "graph.microsoft.com",
        "/v1.0/me/sendMail",
        t,
        {"message": message, "saveToSentItems": True},
    )
    return "accepted-" + key(message)[:32]
