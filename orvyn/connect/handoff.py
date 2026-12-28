"""Rotate authority between two authenticated local owner workspaces."""

import secrets
import time

from .. import operations
from ..store import config, require, write
from .library import label
from .service import changed, team


def quiet(db):
    require(
        not db.execute("""SELECT 1 FROM plans WHERE state IN ('running','launching','reporting','offered')
 UNION ALL SELECT 1 FROM cx_ops WHERE state IN ('sending','unknown')
 UNION ALL SELECT 1 FROM goals WHERE state IN ('running','armed','paused','approved')
 UNION ALL SELECT 1 FROM dev_runs WHERE state='running'
 UNION ALL SELECT 1 FROM schedules WHERE enabled""").fetchone(),
        "Pause schedules, disarm goals, drain work and resolve uncertain effects first.",
    )


def transfer(db, s, p, check):
    from ..context import manager_lock

    with manager_lock(), write(db):
        check()
        current = team(db)
        require(
            current["revision"] == p["revision"]
            and current["generation"] == s.generation,
            "Stale transfer.",
        )
        quiet(db)
        if p["op"] == "offer-control":
            target = label(p["target"])
            require(
                len(target) == 32 and target != s.control,
                "Enter the other owner's session code.",
            )
            operations.save(
                db,
                "cx_transfer",
                {
                    "target": target,
                    "lease": config(db)["lease"],
                    "until": time.time() + 120,
                    "revision": p["revision"] + 1,
                },
            )
        else:
            offer = operations.setting(db, "cx_transfer")
            require(
                offer
                and offer["until"] > time.time()
                and offer["lease"] == config(db)["lease"]
                and offer["revision"] == p["revision"]
                and secrets.compare_digest(offer["target"], s.control),
                "No current offer for this session.",
            )
            db.execute(
                "DELETE FROM settings WHERE name='cx_transfer' OR name GLOB 'cx_inventory_*' OR name GLOB 'cx_share_*'"
            )
            db.execute("DELETE FROM cx_grants")
            refs = db.execute("SELECT credential FROM cx_accounts").fetchall()
            db.execute("DELETE FROM cx_accounts")
            db.execute("DELETE FROM cx_drafts")
            db.execute("UPDATE cx_rules SET enabled=0")
            db.execute("UPDATE plugins SET enabled=0")
            db.execute("UPDATE proposals SET state='superseded' WHERE state='pending'")
            db.execute("UPDATE cx_team SET generation=generation+1")
        changed(db, p["op"], "workspace")
    if p["op"] == "accept-control":
        s.generation += 1
        from .adapters import forget

        for ref in refs:
            forget(ref[0])
    return {"action": p["op"]}
