"""Project defaults, provider capabilities and immutable execution settings."""

import hashlib
import json
import re
from contextlib import closing
from tempfile import TemporaryDirectory

from . import accounts, context, local, policy, providers
from . import operations as ops
from .store import config, event, require, write

SLOTS = ("M01", "W01", "W02", "W03", "W04", "R01")
ROLES = ("Manager", "Implementation", "Frontend", "Backend", "Testing", "Reserve")
EFFORTS = ("default", "minimal", "low", "medium", "high", "xhigh")
PRESETS = {
    "Balanced": ("medium", "default"),
    "Maximum quality": ("xhigh", "default"),
    "Maximum speed": ("low", "fast"),
    "Low usage": ("minimal", "default"),
    "Debugging": ("high", "default"),
    "Security review": ("xhigh", "default"),
    "Frontend": ("medium", "fast"),
    "Backend": ("high", "default"),
    "Documentation": ("low", "default"),
    "Fully offline": ("default", "default"),
}


def discover(db):
    offline = policy.local(config(db))
    result = {}
    if offline:
        result = {
            name: {"efforts": ["default"], "fast": False, "digest": digest}
            for name, digest in local.models().items()
        }
    else:
        accounts.verify_manager(db)
        with (
            TemporaryDirectory() as tmp,
            closing(accounts.AppServer(20, tmp)) as server,
        ):
            server.identify(None)
            cursor = None
            for page in range(20):
                response = server.rpc(3 + page, "model/list", {"cursor": cursor})
                for item in response["data"]:
                    name = item["model"]
                    if item.get("hidden") or not re.fullmatch(
                        r"[a-zA-Z0-9][a-zA-Z0-9._-]{0,99}", name
                    ):
                        continue
                    efforts = [
                        e["reasoningEffort"]
                        for e in item.get("supportedReasoningEfforts", [])
                    ]
                    tiers = (
                        item.get("additionalSpeedTiers")
                        or item.get("serviceTiers")
                        or []
                    )
                    result[name] = {
                        "efforts": [
                            e for e in EFFORTS if e == "default" or e in efforts
                        ],
                        "fast": any(
                            (t.get("id") if isinstance(t, dict) else t)
                            in ("fast", "priority")
                            for t in tiers
                        ),
                        "window": item.get("contextWindow"),
                        "images": "image" in (item.get("inputModalities") or []),
                    }
                cursor = response.get("nextCursor")
                if not cursor:
                    break
    require(result, "No available models.")
    with write(db):
        ops.save(db, "model_catalog", result)
    return result


def catalog(db):
    return ops.setting(db, "model_catalog", {})


def member(db, slot):
    return db.execute("SELECT * FROM members WHERE slot=?", (slot,)).fetchone()


def profile(db, slot):
    require(slot in SLOTS, "Unknown slot.")
    m = member(db, slot)
    kind = (
        "ollama"
        if policy.local(config(db))
        else "ssh"
        if m and slot != "M01"
        else "codex"
    )
    default = {
        "provider": kind,
        "model": "",
        "effort": "default",
        "speed": "default",
        "enabled": True,
        "auto": slot != "R01",
        "role": ROLES[SLOTS.index(slot)],
        "retry": 0,
        "budget": 0,
        "fallback": "",
    }
    defaults = {"locked": True, "alternates": []} if slot != "M01" else {}
    return defaults | ops.setting(db, "model_" + slot, default)


def validate(db, slot, p):
    require(
        isinstance(p, dict) and p.keys() == profile(db, slot).keys(), "Invalid profile."
    )
    m = member(db, slot)
    kind = p["provider"]
    allowed = (
        ["ollama"]
        if policy.local(config(db))
        else ["codex"]
        if slot == "M01"
        else ["ssh"]
        if m
        else ["codex", "manual", "managed"]
        if slot != "R01"
        else ["codex", "manual"]
    )
    require(kind in allowed, "Provider unavailable for " + slot)
    require(
        type(p["enabled"]) is bool
        and type(p["auto"]) is bool
        and p["role"].isprintable()
        and 0 < len(p["role"]) <= 48
        and type(p["retry"]) is int
        and 0 <= p["retry"] <= 10
        and type(p["budget"]) is int
        and 0 <= p["budget"] <= 100,
        "Invalid role, retry or usage limit.",
    )
    if slot != "M01":
        alternatives = p["alternates"]
        require(
            type(p["locked"]) is bool
            and isinstance(alternatives, list)
            and len(alternatives) <= 8
            and all(isinstance(v, str) for v in alternatives)
            and len(set(alternatives)) == len(alternatives)
            and p["model"] not in alternatives,
            "Supply up to eight distinct alternative model IDs.",
        )
        require(
            not alternatives or p["provider"] == "codex",
            "Ordered alternatives require local Codex.",
        )
        for candidate in alternatives:
            require(
                supported(catalog(db).get(candidate), p),
                "Fallback model does not support requested settings.",
            )
    if kind == "managed":
        require(
            p["effort"] == p["speed"] == "default" and not p["fallback"],
            "Managed turns require default speed and effort and a fixed model.",
        )
    model = p["model"]
    if kind == "manual" or (kind == "ssh" and model not in catalog(db)):
        providers.validate_model(model)
        caps = {"efforts": ["default"], "fast": False}
    else:
        caps = catalog(db).get(model)
        require(caps, "Refresh models and select an available model.")
    require(
        p["speed"] in ("default", "fast")
        and (p["speed"] == "default" or caps["fast"])
        and p["effort"] in caps["efforts"],
        "Unsupported speed or reasoning effort for " + slot,
    )
    require(not p["fallback"] or p["fallback"] in catalog(db), "Unknown fallback.")
    return p


def save(db, changes):
    with write(db):
        for slot, p in changes.items():
            validate(db, slot, p)
            ops.save(db, "model_" + slot, p)
            event(
                db,
                "model.updated",
                worker=slot,
                model=p["model"],
                effort=p["effort"],
                speed=p["speed"],
            )


def presets(db):
    return ops.setting(db, "team_presets", {})


def preset(db, name, action):
    custom = presets(db)
    if action in ("save", "delete"):
        require(
            name and len(name) <= 48 and name.isprintable() and name not in PRESETS,
            "Choose a unique preset name.",
        )
        with write(db):
            custom = presets(db)
            if action == "save":
                custom[name] = {
                    s: profile(db, s) for s in SLOTS if profile(db, s)["model"]
                }
                require(custom[name], "Configure a model first.")
            else:
                custom.pop(name, None)
            ops.save(db, "team_presets", custom)
            event(db, "preset." + action)
        return
    if name in custom:
        return save(
            db, {slot: profile(db, slot) | p for slot, p in custom[name].items()}
        )
    require(
        name in PRESETS and (name == "Fully offline") == policy.local(config(db)),
        "Preset incompatible with this project.",
    )
    effort, speed = PRESETS[name]
    changes = {}
    for slot in SLOTS:
        p = profile(db, slot)
        if name in ("Frontend", "Backend") and p["role"] != name:
            continue
        changes[slot] = dict(
            p,
            model=p["model"] or next(iter(catalog(db)), ""),
            effort=effort,
            speed=speed,
        )
    require(changes, "No matching role.")
    save(db, changes)


def snapshot(db, slot, *, display=False):
    p = profile(db, slot)
    m = member(db, slot)
    permission = ops.permission(db, slot)
    from .connect.library import assigned
    from .specialists import get
    from .store import Problem

    try:
        skills = assigned(db, slot)
    except Problem:
        if not display:
            raise
        p = dict(p, skill_error="Detach unavailable skills in Connect → Installed.")
        skills = []
    specialist = get(db, slot)
    return dict(
        p,
        **({"skills": skills} if skills else {}),
        **({"specialist": specialist} if specialist else {}),
        account=m["workspace"] if m else "Local",
        identity=hashlib.sha256(m["binding"].encode()).hexdigest()
        if m and m["binding"]
        else None,
        permission=dict(permission) if permission else {"level": "development"},
        threshold=context.threshold(db, slot),
        digest=catalog(db).get(p["model"], {}).get("digest"),
    )


def check_budget(db, slot, p):
    if p["budget"]:
        import time

        m = member(db, slot)
        readings = json.loads(m["reading"] or "[]") if m else []
        require(
            readings
            and not m["error"]
            and m["observed"]
            and 0 <= time.time() - m["observed"] < 300
            and all(
                r["used"] < p["budget"] and (not r["reset"] or r["reset"] > time.time())
                for r in readings
            ),
            "Usage limit or missing fresh usage for " + slot,
        )


def bound(db, task):
    return db.execute("SELECT * FROM assignments WHERE task=?", (task,)).fetchone()


def supported(caps, p):
    return bool(
        caps
        and p["effort"] in caps["efforts"]
        and (p["speed"] == "default" or caps["fast"])
    )


def effective(db, p):
    if p["provider"] != "codex":
        return p["model"]
    inventory = catalog(db)
    candidates = [p["model"]]
    if not p.get("locked", True):
        candidates.extend(p.get("alternates", []))
    for model in candidates:
        if supported(inventory.get(model), p):
            return model
    return None


def guard(db, t, slot, kind, model):
    row = bound(db, t["id"])
    if not row:
        return
    p = json.loads(row["profile"])
    require(
        row["slot"] == slot and effective(db, p) == model and p["provider"] == kind,
        "Use approved worker and provider.",
    )
    live = snapshot(db, slot)
    require(
        all(
            live[k] == p[k] for k in ("identity", "account", "permission", "threshold")
        ),
        "Account, policy or model changed. Review again.",
    )
    require(
        live.get("skills") == p.get("skills")
        and live.get("specialist") == p.get("specialist"),
        "Specialist changed. Replan.",
    )
    require(live["enabled"], "Worker disabled.")
    if kind == "ollama":
        require(
            catalog(db).get(model, {}).get("digest") == p["digest"],
            "Approved local model changed.",
        )
    if model != p["model"]:
        require(not live.get("locked", True), "Model lock prevents substitution.")

    check_budget(db, slot, p)
    require(t["attempt"] <= p["retry"], "Approved retry limit reached.")
    return p
