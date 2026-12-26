"""Terminal-only layout and styling. All provider and task labels are plain text."""

import os
import unicodedata

from .reporting import PRESETS


def fit(text, width):
    """Clip by terminal cells, including wide characters in task titles."""
    result = []
    for char in text:
        if not char.isprintable():
            char = " "
        size = (
            0
            if unicodedata.combining(char)
            else 2
            if unicodedata.east_asian_width(char) in "WF"
            else 1
        )
        if size > width:
            break
        result.append(char)
        width -= size
    return "".join(result) + " " * width


def bar(left, right, width):
    return fit(left, max(0, width - len(right))) + right[:width]


def render(rows, width, theme=None):
    """Render a filled panel. Keep markers and labels in plain terminals."""
    theme = theme or PRESETS["mono"]
    plain = "NO_COLOR" in os.environ or os.getenv("TERM") == "dumb"

    def rgb(key):
        return ";".join(map(str, bytes.fromhex(theme[key][1:])))

    lines = []
    for role, text in rows:
        line = fit(text, width)
        if not plain:
            fg, bg = (
                ("background", "accent")
                if role == "inverse"
                else ("accent" if role == "heading" else "foreground", "background")
            )
            weight = "1" if role != "body" else "22"
            line = f"\033[{weight};38;2;{rgb(fg)};48;2;{rgb(bg)}m{line}\033[0m"
        lines.append(line)
    return "\n".join(lines)


def hub(db, width, height, offset):
    from . import context, operations, reporting, scheduler
    from .store import config

    cfg = config(db)
    queue = scheduler.board(db)
    op = operations.status(db)
    theme = reporting.palette(db, terminal=True)
    state = "RECOVERY HOLD" if cfg["recovery"] else "ONLINE"
    if cfg["remote"].startswith("local:"):
        state = "LOCAL · " + state
    top = [
        (
            "inverse",
            bar(" " + theme["logo"] + " / " + cfg["mode"].upper(), state + " ", width),
        )
    ]
    if op["stops"]:
        top.append(("inverse", " STOP  " + ", ".join(op["stops"])))

    body = []

    def section(title, lines):
        if lines:
            body.append(("heading", (" " + title + " ").ljust(width, "─")))
            body.extend(("body", " " + line) for line in lines)

    controls = [
        f"T{i['task']} {i['worker']} · {i['status']}"
        for i in op["controls"] + op["scheduled_waits"]
    ]
    section("HOLDS", controls + op["limits"])
    from . import metering

    section(
        "SPENDING",
        [
            b.get("error")
            or (
                f"{b['scope']} · {b['mode']} · "
                + (
                    f"{b['unquantified']} charges unknown"
                    if b["unquantified"]
                    else f"{b['available']}¢ available"
                )
                + f" · {b['pending']}¢ reserved"
            )
            for b in metering.status(db)
            if b.get("mode") != "off"
        ],
    )
    sessions = context.snapshot(db)
    readings = list(context.lines(sessions))
    if sessions["hold"]:
        top.append(("heading", " " + readings.pop(0)))
    section("SESSIONS", readings)
    done = sum(t["state"] == "done" for t in queue)
    tasks = []
    for t in queue:
        label = t["name"] or t["goal"]
        status = t["group"].upper()
        worker = t["worker"] or "—"
        tasks.append(f"T{t['id']:<3} {worker:<3}  {status:<10} {label}")
        job = t.get("provider_job")
        if job:
            tasks.append(
                "  "
                + job["provider"]
                + " · "
                + ("cancel pending" if job["cancel"] else job["state"])
            )
        if width >= 60 and t["attempt"]:
            tasks.append(f"  Attempt {t['attempt']} · Priority {t['priority']}")
        if t["checkpoint"] and cfg["mode"] == "relay":
            tasks.append("  Commit " + t["checkpoint"][:12])
        if t["reason"]:
            tasks.append("  ↳ " + t["reason"])
    section(
        f"QUEUE   {done}/{len(queue)} done", tasks or ["Ready for your first plan."]
    )
    section(
        "INBOX",
        [
            f"{m['topic']} · {m['ref']} ×{m['count']}"
            for m in reporting.inbox(db, "terminal")[:5]
        ],
    )
    section(
        "ACTIVITY",
        [
            r["created"][11:19] + "   " + r["action"]
            for r in db.execute(
                "SELECT created,action FROM events ORDER BY seq DESC LIMIT 6"
            )
        ],
    )
    count = max(1, height - len(top) - 3)
    last = max(0, len(body) - count)
    offset = min(max(0, offset), last)
    bottom = [
        ("heading", bar(" ! Stop all", "j/k Scroll " if last else "", width)),
        ("body", " 1–4 W01–W04   r R01   m M01"),
        (
            "body",
            bar(
                " Ctrl+C  End hub",
                f"{offset + 1}–{min(offset + count, len(body))}/{len(body)} "
                if last
                else "",
                width,
            ),
        ),
    ]
    visible = body[offset : offset + count]
    visible.extend([("body", "")] * (count - len(visible)))
    return render((top + visible + bottom)[:height], width, theme), offset
