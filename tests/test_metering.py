"""Phase 12 calendar, pricing, offline, authorization and recovery drills."""

import json
import sqlite3
import tempfile
import threading
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

from orvyn import forecasts, insights, migrations, store
from orvyn import metering as m


def connect(path):
    db = sqlite3.connect(path, isolation_level=None)
    db.row_factory = sqlite3.Row
    return db


def policy(mode="estimate"):
    return {
        "scope": "project",
        "mode": mode,
        "period": "month",
        "currency": "USD",
        "zone": "UTC",
        "warnings": [50, 80, 95],
        "cents": 500,
        "reserve": 50,
    }


def date(s):
    return int(datetime.fromisoformat(s + "+00:00").timestamp())


class Meter(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "db"
        self.db = db = connect(self.path)
        self.addCleanup(db.close)
        db.executescript(store.SCHEMA)
        migrations.migrate(db, store.SHARED_SCHEMA)
        db.execute(
            "INSERT INTO hub(id,repo,target,remote) VALUES(1,'/test','main','local:fixture')"
        )
        db.execute("BEGIN IMMEDIATE")

    def enable(self, kind, p):
        r = m.preview(self.db, kind, p)
        return m.approve(self.db, kind, r["digest"])

    def test_month_boundary(self):
        db = self.db
        t = date("2025-02-01T00:00:00")
        rate = {
            "model": "test",
            "source": "managed",
            "currency": "USD",
            "input": 2000000,
            "cached": 500000,
            "output": 8000000,
            "start": 0,
            "end": t,
            "reference": "fixture",
        }
        self.enable("rates", rate)
        for worker in ("W01", "W02"):
            m.reserve(db, worker, worker, "test", "managed")
            m.record(db, worker, 1, t - 1, "delta", [10000, 2000, 1000])
        self.enable("rates", dict(rate, start=t, end=t + 100, input=4000000))
        for worker in ("W01", "W02"):
            m.record(db, worker, 2, t, "delta", [10000, 2000, 1000])
            self.assertFalse(
                m.record(db, worker, 1, t - 1, "delta", [10000, 2000, 1000])
            )
        db.commit()
        for at, cost in [(t - 1, "0.05"), (t, "0.082")]:
            r = insights.summary(db, {"at": at})
            self.assertEqual(r["total"]["tokens"], 22000)
            self.assertEqual(sum(w["tokens"] for w in r["workers"].values()), 22000)
            self.assertEqual(r["total"]["estimates"], {"USD": cost})
        self.assertEqual(
            insights.summary(db, {"at": t, "worker": "W02"})["total"]["tokens"], 11000
        )
        with self.assertRaises(store.Problem):
            self.enable("rates", rate)

    def test_cumulative_and_unknown(self):
        db = self.db
        m.reserve(db, "r", "W01", "test", "managed")
        for n in (1, 3, 2):
            m.record(db, "r", n, n, "cumulative", [10 * n, n, 2 * n])
        with self.assertRaises(store.Problem):
            m.record(db, "r", 2, 2, "cumulative", [21, 2, 4])
        with (
            patch("socket.socket", side_effect=AssertionError("network")),
            patch("subprocess.run", side_effect=AssertionError("process")),
        ):
            r = insights.summary(db, {"period": "all"})
        self.assertEqual(r["total"]["tokens"], 36)
        self.assertEqual(r["total"]["unpriced"], 1)
        self.assertIsNone(r["total"]["attested_cents"])
        self.assertEqual(r["total"]["estimates"], {})
        self.assertEqual(r["context"], [])
        self.assertEqual(
            [e["units"] for e in r["operations"][0]["events"]], [(9, 1, 2)] * 3
        )

    def test_race(self):
        db = self.db
        self.enable("budget", policy("hard"))
        with self.assertRaises(store.Problem):
            m.reserve(db, "unbounded", "W03", "test", "managed")
        m.reserve(db, "paid", "W03", "test", "fixture", maximum=340)
        m.settle(db, "paid", 340, "receipt")
        m.reserve(db, "existing", "W04", "test", "fixture", maximum=100)
        db.commit()
        barrier = threading.Barrier(2)
        winners = []

        def run(worker):
            local = connect(self.path)
            try:
                barrier.wait()
                with local:
                    local.execute("BEGIN IMMEDIATE")
                    m.reserve(local, worker, worker, "test", "fixture", maximum=50)
                winners.append(worker)
            except store.Problem:
                pass
            finally:
                local.close()

        threads = [threading.Thread(target=run, args=(w,)) for w in ("W01", "W02")]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual(len(winners), 1)
        db.close()
        reopened = connect(self.path)
        self.addCleanup(reopened.close)
        b = m.active(reopened)[0]
        self.assertEqual(m.balance(reopened, b)["available"], 10)
        reopened.execute("BEGIN IMMEDIATE")
        m.settle(reopened, winners[0], 32, "final")
        with self.assertRaises(store.Problem):
            m.settle(reopened, winners[0], 32, "again")
        self.assertEqual(m.balance(reopened, b)["available"], 28)
        self.assertEqual(
            reopened.execute("SELECT count(*) FROM budget_alerts").fetchone()[0], 3
        )

    def test_dst_forecast(self):
        for day, hours in [("2025-03-09", 23), ("2025-11-02", 25)]:
            start, end = m.bounds("day", "America/New_York", date(day + "T12:00:00"))
            self.assertEqual(end - start, 3600 * hours)
        self.assertIsNone(forecasts.timing([1] * 19))
        self.assertEqual(forecasts.timing([10] * 70)["coverage"], 1)
        self.assertTrue(forecasts.recommendation([(10, True)] * 20, [(20, True)] * 20))
        self.assertFalse(forecasts.recommendation([(10, True)] * 19, [(20, True)] * 20))

    def test_stale_policy(self):
        a, b = [m.preview(self.db, "budget", policy()) for _ in range(2)]
        m.approve(self.db, "budget", a["digest"])
        with self.assertRaises(store.Problem):
            m.approve(self.db, "budget", b["digest"])
        self.assertNotIn("receipt", json.dumps(insights.summary(self.db, {})))

    def test_upgrade_and_restore(self):
        from orvyn import backup

        db = self.db
        db.execute(
            "INSERT INTO plans(id,goal,draft,author,base,state) VALUES(1,'test','test','fixture','base','paused')"
        )
        db.execute(
            "INSERT INTO attempts(run,worker,model,source,task,number) VALUES('old','W01','fixture','managed',1,1)"
        )
        db.execute(
            "INSERT INTO goals(id,digest,body,state) VALUES(1,'digest','{}','paused')"
        )
        db.execute(
            "INSERT INTO goal_actions(run,goal,task,worker,cycle,generation,state,reserved,created) VALUES('old',1,1,'W01',0,1,'unknown',50,1)"
        )
        for table in (
            "budget_alerts",
            "meter_reviews",
            "rate_versions",
            "usage_rollups",
            "usage_events",
            "meter_operations",
        ):
            db.execute("DROP TABLE " + table)
        db.execute("PRAGMA user_version=12")
        db.commit()
        for _ in range(2):
            migrations.migrate(db, store.SHARED_SCHEMA)
        self.assertEqual(
            db.execute("SELECT sum(reserved) FROM meter_operations").fetchone()[0], 50
        )
        m.preview(db, "budget", policy())
        backup.export(db, self.path.parent / "snapshot")
        copy = connect(self.path.parent / "snapshot")
        self.addCleanup(copy.close)
        self.assertEqual(
            copy.execute("SELECT sum(reserved) FROM meter_operations").fetchone()[0], 50
        )
        self.assertFalse(copy.execute("SELECT 1 FROM meter_reviews").fetchone())
        self.assertEqual(
            copy.execute("SELECT state FROM goals").fetchone()[0], "disarmed"
        )

    def test_quota_expiry_and_disconnect(self):
        db = self.db
        stamp = m.now()
        db.execute(
            """INSERT INTO members(slot,role,workspace,enabled,observed,last_seen,reading)
            VALUES('W01','worker','fixture',1,?,?,?)""",
            (stamp, stamp, json.dumps([{"used": 75, "reset": stamp + 60}])),
        )
        self.assertTrue(insights.quotas(db)[0]["windows"])
        db.execute("UPDATE members SET last_seen=NULL")
        self.assertIsNone(insights.quotas(db)[0]["windows"])
        db.execute("UPDATE members SET last_seen=?,observed=?", (stamp, stamp - 300))
        self.assertIsNone(insights.quotas(db)[0]["windows"])

    def test_unpriced_and_private(self):
        from types import SimpleNamespace

        from orvyn.dashboard import Dashboard

        db = self.db
        db.execute("INSERT INTO spending VALUES('project',777,0)")
        m.reserve(db, "x", "W02", "m", "manual")
        r = insights.summary(db, {})
        self.assertIsNone(r["total"]["tokens"])
        dashboard = Dashboard(
            db, SimpleNamespace(files=[], playback=[], share_audit=False)
        )
        self.assertNotIn("777", json.dumps(dashboard.read(db, "/operations", {})))
        with self.assertRaises(KeyError):
            dashboard.read(db, "/insights", {})

    def test_receipt_correction(self):
        db = self.db
        self.enable("budget", policy())
        m.reserve(db, "op", "W01", "fixture", "managed")
        m.settle(db, "op", 33, "receipt-id")
        m.adjust(db, "op", -10, "credit", "refund")
        with self.assertRaises(store.Problem):
            m.adjust(db, "op", -30, "duplicate", "refund")
        r = insights.summary(db, {})
        self.assertEqual(r["total"]["attested_cents"], 23)
        self.assertEqual(r["budgets"][0]["available"], 477)
        self.assertNotIn("receipt-id", json.dumps(r))

    def test_goal_forecast_and_barrier(self):
        db = self.db
        now = m.now()
        plan = {
            "milestones": [
                {"task": 1, "worker": "W01", "model": "fixture", "depends": []}
            ],
            "test_slots": 1,
            "concurrency": 1,
            "calls": 1,
            "repairs": 0,
        }
        body = {
            "plan": plan,
            "start": now,
            "end": now + 100,
            "snapshot": {"tasks": {"1": {"deps": "[]", "paths": "[]"}}},
        }
        db.execute(
            "INSERT INTO goals(id,digest,body,state) VALUES(1,'digest',?,'running')",
            (json.dumps(body),),
        )
        db.execute("INSERT INTO settings VALUES('cohort_1',?)", (json.dumps("small"),))
        groups = {
            ("small", "managed", "fixture"): [[{"started": 1, "finished": 21}]] * 24
        }
        self.assertEqual(forecasts.completion(db, groups)["seconds"], [20, 20, 20])
        db.execute("INSERT INTO stops VALUES('all',?)", (now,))
        self.assertNotIn("seconds", forecasts.completion(db, groups))

    def test_cumulative_rate_reordering(self):
        db = self.db
        self.enable(
            "rates",
            {
                "model": "test",
                "source": "managed",
                "currency": "USD",
                "input": 1000000,
                "cached": 0,
                "output": 0,
                "start": 0,
                "end": 4102444800,
                "reference": "fixture",
            },
        )
        m.reserve(db, "run", "W01", "test", "managed")
        for n in (3, 1, 2):
            m.record(db, "run", n, n, "cumulative", [n * 100, 0, 0])
        r = insights.summary(db, {"period": "all"})
        self.assertEqual(r["total"]["estimates"], {"USD": "0.0003"})
        self.assertEqual(r["operations"][0]["event_count"], 3)
        self.assertEqual(
            r["total"]["categories"], {"uncached": 300, "cached": 0, "output": 0}
        )
