"""Safe audit projection, project inbox, outbound delivery, metrics and palettes."""

import http.client
import json
import os
import re
import subprocess
import time

from .access import actor
from .operations import save, setting
from .store import Problem, event, require, tasks, write

TOPICS = ("approval", "blocked", "failure", "exhausted", "refresh", "completion")
CHANNELS = ("terminal", "dashboard", "android", "discord", "telegram")
ROUTING = {
    "meter.warning": "blocked",
    "goal.draft": "approval",
    "goal.complete": "completion",
    "goal.paused": "blocked",
    "goal.expired": "blocked",
    "goal.blocked": "blocked",
    "goal.checked": "approval",
    "draft": "approval",
    "proposal.created": "approval",
    "model.unavailable": "blocked",
    "change.requested": "approval",
    "submitted": "approval",
    "reviewed": "approval",
    "revoked": "blocked",
    "provider.interrupted": "blocked",
    "stop.requested": "blocked",
    "pause.requested": "blocked",
    "repairs.exhausted": "exhausted",
    "context.warning": "refresh",
    "context.flagged": "refresh",
    "context.resumed": "refresh",
    "completed": "completion",
    "schedule.inspect": "blocked",
    "backup.failed": "failure",
    "provider.failed": "failure",
    "schedule.blocked": "blocked",
}
PRESETS = {
    "mono": {
        "background": "#000000",
        "foreground": "#ffffff",
        "accent": "#ffffff",
        "logo": "ORVYN",
    },
    "night": {
        "background": "#0b0e13",
        "foreground": "#e6ebf2",
        "accent": "#73dfbe",
        "logo": "ORVYN",
    },
    "paper": {
        "background": "#fffaf1",
        "foreground": "#202736",
        "accent": "#00564f",
        "logo": "[O]",
    },
    "contrast": {
        "background": "#000000",
        "foreground": "#ffffff",
        "accent": "#ffff00",
        "logo": ">>>",
    },
}
SIGNALS = ("tests", "builds", "delivery", "defects", "docs")
DEFAULT = {
    "weights": {"tests": 50, "delivery": 50},
    "required": ["tests"],
    "threshold": 75,
}


def palette(db, *, terminal=False):
    return setting(db, "theme", PRESETS["mono" if terminal else "night"])


def paint(theme, text):
    if "NO_COLOR" in os.environ or os.getenv("TERM") == "dumb":
        return text

    def rgb(k):
        return ";".join(map(str, bytes.fromhex(theme[k][1:])))

    first, _, body = text.partition("\n")
    return f"\033[48;2;{rgb('background')}m\033[38;2;{rgb('accent')}m{first}\n\033[38;2;{rgb('foreground')}m{body}\033[0m"


def theme(db, a):
    data = palette(db, terminal=True)
    if a.action == "export":
        with a.file.open("x") as f:
            json.dump(data, f, indent=2)
        return "Theme exported."
    if a.action == "import":
        from .workflow import text_file

        try:
            data = json.loads(text_file(a.file))
        except (ValueError, RecursionError) as exc:
            raise Problem("Invalid theme JSON.") from exc
    elif a.action in ("edit", "preview", "use"):
        if a.preset:
            data = PRESETS[a.preset].copy()
        data.update({k: vars(a)[k] for k in data if vars(a).get(k)})
    require(
        isinstance(data, dict)
        and data.keys() == PRESETS["night"].keys()
        and all(type(v) == str for v in data.values())
        and re.fullmatch("[ -~]{1,16}", data["logo"])
        and all(
            re.fullmatch("#[a-fA-F0-9]{6}", data[k])
            for k in ("background", "foreground", "accent")
        ),
        "Use #RRGGBB colors and a short ASCII logo.",
    )

    def luminance(k):
        components = [x / 255 for x in bytes.fromhex(data[k][1:])]
        return sum(
            w * (c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4)
            for c, w in zip(components, (0.2126, 0.7152, 0.0722))
        )

    for k in ("foreground", "accent"):
        low, high = sorted((luminance("background"), luminance(k)))
        require((high + 0.05) / (low + 0.05) >= 4.5, "Choose higher contrast (4.5:1).")
    if a.action == "preview":
        print(
            paint(data, data["logo"] + "   /   HUB\nReady · Running · Blocked · Done")
        )
    else:
        with write(db):
            save(db, "theme", data)
            event(db, "theme.updated")
    return json.dumps(data)


def enabled(db, channel, topic):
    from . import policy

    if policy.isolated and channel not in ("terminal", "dashboard"):
        return False
    r = db.execute(
        "SELECT enabled FROM routes WHERE channel=? AND topic=?", (channel, topic)
    ).fetchone()
    return bool(r[0]) if r else channel in ("terminal", "dashboard")


def log(db, seq, action, task, details):
    level = setting(db, "audit", "standard")
    critical = (
        action.startswith(
            (
                "stop.",
                "approval.",
                "proposal.",
                "model.",
                "permission.",
                "plugin.",
                "update.",
                "recovery.",
                "device.",
                "reserve.",
                "lock.",
                "unlock.",
                "backup.",
                "handoff.",
                "audit.",
                "budget.",
                "meter.",
                "schedule.",
                "goal.",
            )
        )
        or action.endswith(".approved")
        or action
        in (
            "paired",
            "revoked",
            "reconciled",
            "rejected",
            "hub.started",
            "closed",
            "invited",
        )
    )
    safe = {}
    if critical or level != "summary":
        for k in (
            "worker",
            "recipient",
            "plugin",
            "attempt",
            "revision",
            "number",
            "digest",
            "effort",
            "speed",
            "schedule",
            "priority",
            "decision",
            "passed",
            "threshold",
            "expires",
            "device",
            "level",
            "outcome",
            "state",
            "sha",
            "base",
            "approved",
            "recovery",
            "candidate",
            "target",
            "count",
            "scope",
            "cents",
            "seconds",
            "workers",
            "usage",
        ):
            v = details.get(k)
            if (
                type(v) in (int, bool)
                or isinstance(v, str)
                and re.fullmatch(r"[\w./-]{1,128}", v)
            ):
                safe[k] = v
        if level == "detailed":
            if action in ("tested", "build.recorded"):
                safe["command"] = (
                    details.get("command") or "local [arguments omitted]"
                    if details["source"] == "local"
                    else "import"
                )
            if details.get("changed_paths") is not None:
                safe["paths"] = details["changed_paths"]
    db.execute("INSERT INTO audit VALUES(?,?,?)", (seq, actor.get(), json.dumps(safe)))
    if action == "completed":
        db.execute("INSERT OR IGNORE INTO triggers VALUES('report','completion')")
        if setting(db, "backup_completion", False):
            db.execute("INSERT OR IGNORE INTO triggers VALUES('backup','completion')")
    topic = ROUTING.get(action)
    if details.get("passed") is False or details.get("state") in (
        "unknown",
        "error",
        "failed",
    ):
        topic = "failure"
    if action == "hub.started" and details.get("recovery"):
        topic = "blocked"
    if not topic:
        return
    ref = f"T{task}" if task else "hub"
    if action != "draft":
        # Keep distinct approvals and stop scopes visible within the grouping interval.
        ref += " · " + action
        for key in ("worker", "schedule", "decision", "number"):
            value = details.get(key)
            if type(value) == int or (
                isinstance(value, str) and re.fullmatch(r"(?:all|[WRM][0-9]{2})", value)
            ):
                ref += " · " + str(value)
    now = int(time.time())
    for channel in CHANNELS:
        if action.startswith("meter.") and channel != "terminal":
            continue
        # Extension errors must not implicitly opt into an external route.
        if action.startswith("plugin.") and channel not in ("terminal", "dashboard"):
            continue
        if not enabled(db, channel, topic):
            continue
        if not db.execute(
            """UPDATE notices SET count=count+1 WHERE channel=? AND topic=? AND ref=?
            AND created>? AND state IN ('visible','pending','sent')""",
            (channel, topic, ref, now - 60),
        ).rowcount:
            db.execute(
                "INSERT INTO notices(channel,topic,ref,created,count,state) VALUES(?,?,?,?,1,?)",
                (
                    channel,
                    topic,
                    ref,
                    now,
                    "visible" if channel in ("terminal", "dashboard") else "pending",
                ),
            )


def inbox(db, channel):
    return [
        dict(r)
        for r in db.execute(
            """SELECT n.id,n.topic,n.ref,n.created,n.count,n.state FROM notices n
        LEFT JOIN routes r USING(channel,topic) WHERE channel=? AND coalesce(r.enabled,1)
        ORDER BY n.id DESC LIMIT 20""",
            (channel,),
        )
    ]


# Prevent provider, Git, SSH and test subprocesses inheriting notification secrets.
DESTINATION_KEYS = (
    "ORVYN_DISCORD_WEBHOOK",
    "ORVYN_TELEGRAM_TOKEN",
    "ORVYN_TELEGRAM_CHAT",
)
_credentials = {}


def take_credentials():
    for key in DESTINATION_KEYS:
        if key in os.environ:
            _credentials[key] = os.environ.pop(key)


def send(channel, summary):
    if channel == "android":
        subprocess.run(
            ["termux-notification", "--title", "Orvyn", "--content", summary],
            check=True,
            capture_output=True,
            timeout=10,
        )
        return
    if channel == "discord":
        hook = _credentials["ORVYN_DISCORD_WEBHOOK"]
        require(
            re.fullmatch(r"https://discord.com/api/webhooks/[0-9]+/[\w.-]+", hook),
            "Invalid webhook.",
        )
        host, path, body = (
            "discord.com",
            hook[len("https://discord.com") :],
            {"content": summary},
        )
    else:
        token = _credentials["ORVYN_TELEGRAM_TOKEN"]
        require(re.fullmatch(r"[0-9]+:[\w-]+", token), "Invalid bot token.")
        host, path, body = (
            "api.telegram.org",
            "/bot" + token + "/sendMessage",
            {"chat_id": _credentials["ORVYN_TELEGRAM_CHAT"], "text": summary},
        )
    conn = http.client.HTTPSConnection(host, timeout=10)
    try:
        conn.request(
            "POST", path, json.dumps(body), {"Content-Type": "application/json"}
        )
        require(200 <= conn.getresponse().status < 300, "Delivery failed.")
    finally:
        conn.close()


def score(metrics, policy):
    weights = policy["weights"]
    missing = [k for k in set(weights) | set(policy["required"]) if metrics[k] is None]
    total = sum(w for k, w in weights.items() if metrics[k] is not None)
    contributions = {
        k: round(w * metrics[k] / total, 2)
        for k, w in weights.items()
        if metrics[k] is not None and total
    }
    value = (
        None
        if not total or set(missing) & set(policy["required"])
        else round(
            sum(w * metrics[k] for k, w in weights.items() if metrics[k] is not None)
            / total,
            2,
        )
    )
    return {
        "policy": policy,
        "metrics": metrics,
        "contributions": contributions,
        "unavailable": sorted(missing),
        "score": value,
        "rating": "insufficient data"
        if value is None
        else "attention"
        if value < policy["threshold"]
        else "healthy",
    }


def health(db, days=30):
    now = int(time.time())
    start = now - days * 86400
    rows = tasks(db)
    approved = [t for t in rows if t["state"] not in ("draft", "rejected")]
    checks = [
        dict(r)
        for r in db.execute(
            """SELECT e.plan,e.created,e.action,json_extract(e.details,'$.passed') passed,
        json_extract(e.details,'$.evidence') evidence FROM events e WHERE action IN ('tested','build.recorded','ci.recorded')
        AND CAST(strftime('%s',created) AS INTEGER)>=? ORDER BY seq""",
            (start,),
        )
    ]
    metrics = {}
    age = {}
    evidence = {}
    for name, action in (("tests", "tested"), ("builds", "build.recorded")):
        sample = [c for c in checks if c["action"] == action]
        metrics[name] = (
            round(100 * sum(bool(c["passed"]) for c in sample) / len(sample), 2)
            if sample
            else None
        )
        age[name] = sample[-1]["created"] if sample else None
        evidence[name] = {
            "latest": sample[-1] if sample else None,
            "passed": sum(bool(c["passed"]) for c in sample),
            "failed": [c for c in sample if not c["passed"]],
        }
    metrics["delivery"] = (
        100 * sum(t["state"] == "done" for t in approved) / len(approved)
        if approved
        else None
    )
    age["delivery"] = now
    signals = setting(db, "quality", {})
    for k in ("docs", "defects"):
        metrics[k] = signals.get(k)
        age[k] = signals.get("observed")
    revision = approved[0]["revision"] if approved else None
    if not revision or signals.get("revision") != revision:
        metrics["docs"] = None
    from .scheduler import board

    result = {
        "period": [start, now],
        "evidence": evidence,
        "documents": [
            {
                "path": path,
                "revision": rev,
                "status": "missing"
                if rev is None
                else "current"
                if rev == revision
                else "outdated",
            }
            for path, rev in signals.get("documents", {}).items()
        ],
        "approvals": [
            {"task": t["id"], "kind": "plan" if t["state"] == "draft" else "merge"}
            for t in rows
            if t["state"] in ("draft", "reviewed")
        ],
        "scope": [
            {"id": t["id"], "goal": t["goal"], "revision": t["revision"]}
            for t in approved
        ],
        "merged": [
            dict(r)
            for r in db.execute(
                """SELECT plan,created,json_extract(details,'$.approved') sha FROM events
            WHERE action='completed' AND CAST(strftime('%s',created) AS INTEGER)>=?""",
                (start,),
            )
        ],
        "reviews": [
            t["id"]
            for t in approved
            if t["state"] in ("submitted", "reviewed", "authorized")
        ],
        "decisions": [
            dict(r)
            for r in db.execute("SELECT id,task FROM decisions WHERE state='pending'")
        ],
        "risks": [
            {"task": t["id"], "reason": t["reason"]} for t in board(db) if t["reason"]
        ],
        "queued": [t["id"] for t in approved if t["state"] == "approved"],
        "repairs": [dict(r) for r in db.execute("SELECT * FROM repairs")],
        "period_failures": [
            dict(r)
            for r in db.execute(
                """SELECT plan AS task, count(*) AS failures FROM events
            WHERE action IN ('tested','build.recorded') AND json_extract(details,'$.passed')=0
            AND CAST(strftime('%s',created) AS INTEGER)>=? GROUP BY plan""",
                (start,),
            )
        ],
        "checks": checks,
        "observations": age,
        "age_seconds": {
            k: None
            if v is None
            else now
            - (
                v
                if type(v) == int
                else int(db.execute("SELECT strftime('%s',?)", (v,)).fetchone()[0])
            )
            for k, v in age.items()
        },
        "quality": signals,
    }
    result.update(score(metrics, setting(db, "score", DEFAULT)))
    return result


def deliver(db):
    if db.execute("SELECT 1 FROM triggers WHERE kind='report'").fetchone():
        with write(db, recover=True):
            db.execute("DELETE FROM triggers WHERE kind='report'")
            db.execute(
                "INSERT INTO reports(created,body) VALUES(?,?)",
                (int(time.time()), json.dumps(health(db))),
            )
            event(db, "report.created")

    for row in db.execute(
        "SELECT * FROM notices WHERE state='pending' LIMIT 8"
    ).fetchall():
        with write(db, recover=True):
            if not enabled(db, row["channel"], row["topic"]):
                continue
            if not db.execute(
                "UPDATE notices SET state='sending' WHERE id=? AND state='pending'",
                (row["id"],),
            ).rowcount:
                continue
        try:
            send(row["channel"], f"Orvyn · {row['topic']} · {row['ref']}")
            state = "sent"
        except (
            OSError,
            KeyError,
            Problem,
            ValueError,
            http.client.HTTPException,
            subprocess.SubprocessError,
        ):
            state = "failed"
        with write(db, recover=True):
            db.execute("UPDATE notices SET state=? WHERE id=?", (state, row["id"]))
