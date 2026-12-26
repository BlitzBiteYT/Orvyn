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

    def test_local_month_replay_after_restart(self):
        db = self.db
        t = date("2025-04-01T04:00:00")
        rate = {
            "model": "fixture",
            "source": "managed",
            "currency": "USD",
            "input": 1000000,
            "cached": 0,
            "output": 0,
            "start": 0,
            "end": t,
            "reference": "fixture",
        }
        self.enable("rates", rate)
        for worker in ("W01", "W02"):
            m.reserve(db, worker, worker, "fixture", "managed")
            m.record(db, worker, 1, t - 2, "cumulative", [10, 0, 0])
        self.enable("rates", dict(rate, start=t, end=t + 60, input=2000000))
        for worker in ("W01", "W02"):
            m.record(db, worker, 3, t, "cumulative", [30, 0, 0])
        db.commit()
        db.close()
        db = connect(self.path)
        self.addCleanup(db.close)
        db.execute("BEGIN IMMEDIATE")
        for worker in ("W01", "W02"):
            for n in (2, 1, 3, 2):
                m.record(db, worker, n, t + n - 3, "cumulative", [10 * n, 0, 0])
        for at, total in [(t - 1, 40), (t, 20)]:
            r = insights.summary(db, {"at": at, "zone": "America/New_York"})
            self.assertEqual(r["total"]["tokens"], total)
            self.assertEqual(sum(w["tokens"] for w in r["workers"].values()), total)
            self.assertEqual(r["total"]["estimates"], {"USD": "0.00004"})

    def test_policy_commitment_and_revocation(self):
        db = self.db
        key = m.preview(db, "budget", policy())["digest"]
        db.execute("UPDATE meter_reviews SET body=?", (json.dumps(policy("off")),))
        with self.assertRaises(store.Problem):
            m.approve(db, "budget", key)
        self.enable("budget", policy())
        self.enable("budget", dict(policy(), scope="hub"))
        m.reserve(db, "one", "W01", "fixture", "manual")
        m.check(db, "one")
        self.enable("budget", policy("off"))
        with self.assertRaises(store.Problem):
            m.check(db, "one")
        db.execute("DELETE FROM meter_reviews")
        with self.assertRaises(store.Problem):
            m.reserve(db, "two", "W02", "fixture", "manual")

    def test_cross_scope_and_late_settlement(self):
        db = self.db
        self.enable("budget", policy())
        db.execute("INSERT INTO budgets(scope,cents) VALUES('project',100)")
        db.execute("INSERT INTO spending VALUES('project',30,?)", (m.now(),))
        m.reserve(db, "manager-1", "M01", "m", "codex")
        m.check(db, "manager-1")
        with self.assertRaises(store.Problem):
            m.reserve(db, "w", "W01", "m", "managed")
        db.execute("UPDATE meter_operations SET started=1")
        m.settle(db, "manager-1", 32, m.hash_text("one"))
        with self.assertRaises(store.Problem):
            m.reserve(db, "w", "W01", "m", "managed")
        with self.assertRaises(store.Problem):
            m.adjust(db, "manager-1", 1, " one ", "duplicate")
        self.assertEqual(
            db.execute("SELECT count(*) FROM meter_operations").fetchone()[0], 1
        )

    def test_manager_lock_and_unknown_job(self):
        from orvyn import context

        db = self.db
        with (
            patch("orvyn.context.home", return_value=self.path.parent),
            context.manager_lock(),
            self.assertRaises(store.Problem),
            insights.lock_managers(["manager-1"]),
        ):
            self.fail("live turn released")
        db.execute(
            "INSERT INTO jobs(run,provider,workspace,version,state) VALUES('r','managed','local','fixture','unknown')"
        )
        for run in ("r", "compact-r"):
            with self.assertRaises(store.Problem):
                insights.idle(db, run)

    def test_owner_challenge_and_expiry(self):
        from orvyn import owner

        db = self.db
        s = owner.Session(None)
        with self.assertRaises(store.Problem):
            s.auth({"Authorization": "Bearer viewer"}, "insights")
        s.connected = True
        payload = {
            "op": "budget",
            "digest": m.preview(db, "budget", policy())["digest"],
        }
        data = {"id": "insights", "payload": payload}
        data.update(owner.api(db, s, "challenge", data))
        with patch("time.monotonic", return_value=s.challenge[3] + 3):
            with self.assertRaisesRegex(store.Problem, "Changed action"):
                s.confirm(db, dict(data, payload=dict(payload, op="rates")))
            with self.assertRaises(store.Problem):
                s.confirm(db, data)
        self.assertFalse(m.active(db))
        s.expires = 0
        with self.assertRaises(store.Problem):
            owner.api(db, s, "insights", {"op": "summary"})

    def test_cost_coverage_and_corrections(self):
        from orvyn import goals

        db = self.db
        self.assertFalse(
            forecasts.recommendation(
                [(10, True)] * 18 + [(None, True)] * 2, [(20, True)] * 20
            )
        )
        db.execute(
            "INSERT INTO plans(id,goal,draft,author,base,state) VALUES(1,'test','test','fixture','base','running')"
        )
        db.execute(
            "INSERT INTO attempts(run,worker,model,source,task,number) VALUES('r','W01','fixture','managed',1,1)"
        )
        db.execute(
            "INSERT INTO goal_actions(run,goal,task,worker,cycle,generation,state,reserved,actual,created) VALUES('r',1,1,'W01',0,1,'passed',50,40,1)"
        )
        m.reserve(db, "r", "W01", "fixture", "managed", family="small")
        db.execute("UPDATE meter_operations SET finished=started+10,outcome='passed'")
        m.settle(db, "r", 40, "receipt")
        m.adjust(db, "r", 20, "added", "charge")
        g = {"id": 1, "body": json.dumps({"plan": {"milestones": [{}]}})}
        self.assertEqual(tuple(goals.ledger(db, g)), (1, 60))
        self.assertFalse(insights.summary(db, {})["models"])
        db.execute("UPDATE plans SET state='done'")
        result = insights.summary(db, {"goal": 1})
        self.assertEqual(result["models"][0]["attested_cents_per_success"], 60)
        self.assertEqual(result["total"]["attested_cents"], 60)

    def test_compacted_late_counter_and_replay(self):
        db = self.db
        t = date("2020-01-01T00:00:00")
        m.reserve(db, "r", "W01", "m", "managed")
        for n in (1, 3):
            m.record(db, "r", n, t + n * 60, "cumulative", [n * 10, 0, 0])
        with self.assertRaises(store.Problem):
            m.compact(db, "r", 90)
        m.settle(db, "r", 0, "free")
        self.assertEqual(m.compact(db, "r", 90)["merged"], 2)
        m.record(db, "r", 2, t + 120, "cumulative", [20, 0, 0])
        self.assertFalse(m.record(db, "r", 1, t + 60, "cumulative", [10, 0, 0]))
        self.assertEqual(
            db.execute("SELECT count(*) FROM usage_rollups").fetchone()[0], 1
        )
        result = insights.summary(db, {"at": t})
        self.assertEqual(result["total"]["tokens"], 30)
        self.assertEqual(result["workers"]["W01"]["history"], {"2020-01-01": 30})
        self.assertEqual(result["operations"][0]["event_count"], 3)

    def test_alerts_and_unenforceable_prior_turn(self):
        db = self.db
        m.reserve(db, "old", "W01", "m", "managed")
        with self.assertRaises(store.Problem):
            self.enable("budget", policy("hard"))
        self.enable("budget", policy())
        self.assertEqual(insights.summary(db, {})["budgets"][0]["unquantified"], 1)
        m.settle(db, "old", 520, "bill")
        with self.assertRaises(store.Problem):
            m.reserve(db, "new", "W02", "m", "managed")
        alert = insights.warnings(db)[0]
        args = [alert[k] for k in ("revision", "start", "threshold")]
        first = insights.acknowledge(db, *args)
        self.assertEqual(first, insights.acknowledge(db, *args))
        self.assertEqual(insights.warnings(db)[0]["acknowledged"], first)
        self.assertEqual(len(insights.warnings(db)), 4)

    def test_regressing_counters_and_quota_redaction(self):
        first = {"inputTokens": 20, "cachedInputTokens": 2, "outputTokens": 10}
        self.assertEqual(m.counter(None, first), first)
        invalid = m.counter(first, dict(first, inputTokens=18))
        self.assertFalse(m.counter(invalid, first))
        db = self.db
        stamp = m.now()
        db.execute(
            """INSERT INTO members(slot,role,workspace,enabled,observed,last_seen,reading)
          VALUES('W01','worker','sensitive-workspace',1,?,?,?)""",
            (
                stamp,
                stamp,
                json.dumps(
                    [
                        {
                            "used": 15,
                            "reset": None,
                            "bucket": "sensitive-bucket",
                            "extra": "sensitive-extra",
                        }
                    ]
                ),
            ),
        )
        with (
            patch("socket.socket", side_effect=AssertionError("network")),
            patch("subprocess.Popen", side_effect=AssertionError("process")),
        ):
            for action in (
                "summary",
                "workers",
                "costs",
                "compare",
                "forecast",
                "reconcile",
            ):
                self.assertNotIn(
                    "sensitive", json.dumps(insights.summary(db, {"action": action}))
                )

    def test_interrupted_upgrade_is_atomic(self):
        db = self.db
        db.execute("DROP TABLE budget_alerts")
        db.execute("PRAGMA user_version=12")
        db.commit()
        with (
            patch.object(
                migrations, "SCHEMA13", migrations.SCHEMA13 + "INVALID STATEMENT;"
            ),
            self.assertRaises(sqlite3.OperationalError),
        ):
            migrations.migrate(db, store.SHARED_SCHEMA)
        self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], 12)
        self.assertIsNone(
            db.execute(
                "SELECT 1 FROM sqlite_master WHERE name='budget_alerts'"
            ).fetchone()
        )
        migrations.migrate(db, store.SHARED_SCHEMA)
        self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], 14)

    def test_context_disconnect_and_compaction(self):
        from orvyn import context

        db = self.db
        db.execute(
            "INSERT INTO plans(id,goal,draft,author,base,state,run) VALUES(1,'g','d','f','b','running','r')"
        )
        db.execute(
            "INSERT INTO attempts(run,task,number,worker,source,model) VALUES('r',1,1,'W01','managed','fixture')"
        )
        db.execute(
            "INSERT INTO jobs(run,provider,workspace,version,state,observed) VALUES('r','managed','local','fixture','running',?)",
            (m.now(),),
        )
        context.assigned(db, "W01", "r")
        s = context.session(db, "W01")
        db.execute("UPDATE sessions SET used=150,window=1000,signal='codex-last'")
        for n in range(6):
            context.record_reading(
                db, s, "r", 100 + 10 * n, 1000, "codex-last", m.now() - 150 + 30 * n, 90
            )
        self.assertEqual(forecasts.context_ranges(db)[0]["samples"], 6)
        for state, compact in [("unknown", None), ("running", "completed")]:
            db.execute("UPDATE jobs SET state=?,compact=?", (state, compact))
            self.assertFalse(forecasts.context_ranges(db))

    def test_combined_pricing_by_origin_and_currency(self):
        db = self.db
        for model, currency in [("x", "USD"), ("y", "EUR")]:
            self.enable(
                "rates",
                {
                    "model": model,
                    "source": "managed",
                    "currency": currency,
                    "input": 1000000,
                    "cached": 0,
                    "output": 0,
                    "start": 0,
                    "end": 4102444800,
                    "reference": "fixture",
                },
            )
        for run, worker, model, origin in [
            ("a", "W01", "x", "owner"),
            ("b", "W01", "x", "provider"),
            ("c", "W02", "y", "estimate"),
        ]:
            m.reserve(db, run, worker, model, "managed")
            m.record(db, run, 1, 1, "delta", [1000000, 0, 0], origin)
            m.record(db, run, 2, 120, "delta", [500000, 0, 0], origin)
        result = insights.summary(db, {"period": "all"})
        self.assertEqual(result["total"]["estimates"], {"USD": "3", "EUR": "1.5"})
        self.assertEqual(
            result["workers"]["W01"]["cost_by_origin"],
            {"owner": {"USD": "1.5"}, "provider": {"USD": "1.5"}},
        )
        self.assertEqual(result["total"]["last_bucket"], 120)
        self.assertEqual(result["total"]["tokens"], 4500000)
        self.assertIsNone(result["total"]["attested_cents"])
