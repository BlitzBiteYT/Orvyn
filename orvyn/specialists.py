"""Project-specific specialist settings and reproducible proposal advice."""

import json

from . import context, profiles, scheduler
from . import operations as ops
from .store import Problem, config, event, require, write

PRESETS = {
    "Architect": (
        ["interfaces", "dependencies", "architecture"],
        "Define contracts, alternatives and open questions.",
    ),
    "Developer": (
        ["implementation", "integration", "refactoring"],
        "Deliver scoped changes, checks and limitations.",
    ),
    "Designer": (
        ["interaction", "accessibility", "layout"],
        "Describe interaction states and accessibility checks.",
    ),
    "Tester": (
        ["regression", "fixtures", "edge cases"],
        "Reproduce and report expected versus actual behavior.",
    ),
    "Security Reviewer": (
        ["permissions", "privacy", "secrets"],
        "Report evidence, impact and recommendations.",
    ),
}


def tags(values):
    require(
        isinstance(values, list)
        and len(values) <= 32
        and all(
            isinstance(v, str) and v.isprintable() and 0 < len(v.strip()) <= 48
            for v in values
        ),
        "Invalid capability list.",
    )
    return sorted({v.strip().casefold() for v in values})


def get(db, slot):
    row = db.execute("SELECT * FROM specialists WHERE slot=?", (slot,)).fetchone()
    return dict(json.loads(row["body"]), version=row["version"]) if row else None


def save(db, d):
    slot = d["slot"]
    require(slot in profiles.SLOTS[1:], "Choose a worker.")
    preset = d["preset"]
    require(preset in PRESETS, "Unknown specialty.")
    caps, instructions = PRESETS[preset]
    spec = {"preset": preset, "capabilities": tags(d.get("capabilities", caps))}
    for key, default, size in [
        ("instructions", instructions, 4000),
        ("name", slot, 48),
        ("communication", "", 512),
    ]:
        value = d.get(key, default)
        require(
            isinstance(value, str)
            and len(value) <= size
            and all(c.isprintable() or c == "\n" for c in value),
            "Invalid specialist text.",
        )
        spec[key] = value.strip()
    with write(db):
        version = (get(db, slot) or {}).get("version", 0)
        require(d.get("version", 0) == version, "Specialist changed. Refresh first.")
        db.execute(
            "INSERT OR REPLACE INTO specialists VALUES(?,?,?)",
            (slot, version + 1, json.dumps(spec)),
        )
        event(db, "specialist.saved", worker=slot, version=version + 1)
    return dict(spec, version=version + 1)


def recommend(db, item):
    required = set(tags(item.get("required", [])))
    preferred = set(tags(item.get("preferred", [])))
    busy = {t["worker"] for t in scheduler.board(db) if t["state"] in scheduler.BUSY}
    busy.update(scheduler.active_reviewers())
    cfg = config(db)
    options = []
    excluded = {}
    for slot in profiles.SLOTS[1:]:
        p = profiles.profile(db, slot)
        spec = get(db, slot) or {}
        caps = set(spec.get("capabilities", []))
        try:
            require(p["enabled"], "Disabled")
            profiles.validate(db, slot, p)
            member = profiles.member(db, slot)
            if slot == "R01" or p["provider"] == "ssh":
                require(
                    member and member["joined"] and member["enabled"],
                    "Not paired or inactive",
                )
            ops.development(db, slot)
            require(required <= caps, "Missing " + ", ".join(sorted(required - caps)))
            require(profiles.effective(db, p), "Model unavailable")
        except Problem as exc:
            excluded[slot] = str(exc)
            continue
        wait = "Busy" if slot in busy else ""
        try:
            ops.check_stop(db, slot)
            require(not cfg["recovery"], "Recovery hold")
            require(not context.held(db), "Context refresh pending")
            limit = next(ops.limits(db, slot), None)
            require(not limit, limit)
            if p["provider"] == "ssh" and not member["last_seen"]:
                wait = wait or "Availability unknown"
            profiles.check_budget(db, slot, p)
        except Problem as exc:
            wait = str(exc)
        results = []
        history = []
        for row in db.execute(
            """SELECT p.id,p.state,a.profile,pr.body,p.name,EXISTS(SELECT 1 FROM events e WHERE e.plan=p.id AND e.action='reviewed' AND json_extract(e.details,'$.verdict')='CHANGES') reworked FROM assignments a JOIN plans p ON p.id=a.task JOIN proposals pr ON pr.id=a.proposal
             WHERE a.slot=? AND p.state IN ('done','changes') ORDER BY p.id DESC""",
            (slot,),
        ):
            old = json.loads(row["profile"]).get("specialist", {})
            previous = next(
                task
                for task in json.loads(row["body"])["tasks"]
                if task["name"] == row["name"]
            )
            earlier = set(tags(previous.get("preferred", []))) | set(
                tags(previous.get("required", []))
            )
            if (required or preferred) and not (required | preferred) & earlier:
                continue
            if old.get("preset") == spec.get("preset") and required <= set(
                old.get("capabilities", [])
            ):
                results.append(row["state"] == "done" and not row["reworked"])
                history.append(row["id"])
                if len(results) == 20:
                    break
        options.append(
            {
                "slot": slot,
                "wait": wait,
                "matches": sorted(preferred & caps),
                "success": sum(results),
                "samples": len(results),
                "history": history,
                "capabilities": sorted(caps),
            }
        )

    def key(o):
        return bool(o["wait"]), -len(o["matches"])

    for o in options:
        o["use_history"] = all(x["samples"] >= 3 for x in options if key(x) == key(o))
    options.sort(
        key=lambda o: (
            key(o),
            -o["success"] / o["samples"] if o["use_history"] else 0,
            o["slot"],
        )
    )
    return {
        "algorithm": 2,
        "selected": item["worker"],
        "options": options,
        "excluded": excluded,
    }
