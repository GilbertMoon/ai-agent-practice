import sqlite3
import tempfile
import threading
import time
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import Mock

from ledger_query import LedgerQuery, PostgresLedgerRepository, SQLiteLedgerRepository
from model_router import ModelResult, ModelRouter
from notification_policy import NotificationPolicy
from scheduler import Scheduler
from phase2 import Event, Lab


class FakeModel:
    def __init__(self, *results):
        self.results, self.calls = list(results), 0

    def invoke(self, event):
        self.calls += 1
        result = self.results.pop(0)
        if isinstance(result, Exception):
            raise result
        return result


class ExtensionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "state.db"

    def test_router_escalates_once_and_accounts_usage(self):
        small = FakeModel(ModelResult("ACTION", "conflict", ("doc1",), tokens=4, cost=.01))
        large = FakeModel(ModelResult("ACTION", "verified", ("doc1",), tokens=8, cost=.04))
        result = ModelRouter(small, large, max_escalations=1).route(Event("e", 1, "doc1"))
        self.assertEqual((result.decision, result.metrics.calls, result.metrics.tokens), ("ACTION", 2, 12))
        self.assertEqual(large.calls, 1)

    def test_router_hold_evidence_and_failure(self):
        result = ModelRouter(FakeModel({"decision": "ACTION", "reason": "ok"}), FakeModel()).route(
            Event("e", 1, "doc"))
        self.assertEqual(result.decision, "HOLD")
        no_source = ModelRouter(FakeModel(), FakeModel()).route(Event("e", 1, ""))
        self.assertEqual((no_source.decision, no_source.metrics.calls), ("HOLD", 0))
        error = ModelRouter(FakeModel(RuntimeError("offline")), FakeModel()).route(Event("e", 1, "doc"))
        self.assertEqual((error.decision, error.metrics.calls), ("HOLD", 1))

    def test_scheduler_start_stop_no_change_and_restart(self):
        seen = []
        stop = threading.Event()
        scheduler = Scheduler(self.path, lambda: [{"event_id": "e", "version": 1}], seen.append)
        count = scheduler.run(interval=.01, max_iterations=2, stop_event=stop)
        self.assertEqual(count, 2)
        self.assertEqual(len(seen), 1)
        # Restart with a collector that has no changes; persisted done row prevents repeat work.
        again = Scheduler(self.path, lambda: [{"event_id": "e", "version": 1}], seen.append)
        self.assertEqual(again.run_once().processed, 0)
        self.assertEqual(len(seen), 1)

    def test_scheduler_retries_failure_then_recovers(self):
        processor = Mock(side_effect=[RuntimeError("crash"), None])
        collector = lambda: [{"event_id": "e", "version": 1}]
        scheduler = Scheduler(self.path, collector, processor, max_retries=2)
        self.assertEqual(scheduler.run_once().failed, 1)
        restarted = Scheduler(self.path, collector, processor, owner="restart")
        self.assertEqual(restarted.run_once().processed, 1)
        self.assertEqual(processor.call_count, 2)

    def test_scheduler_concurrent_claim_prevents_duplicate_processing(self):
        entered, release = threading.Event(), threading.Event()
        calls = []
        def process(item):
            calls.append(item)
            entered.set()
            release.wait(2)
        first = Scheduler(self.path, lambda: [{"event_id": "e", "version": 1}], process, owner="one")
        second = Scheduler(self.path, lambda: [{"event_id": "e", "version": 1}], calls.append, owner="two")
        worker = threading.Thread(target=first.run_once)
        worker.start()
        self.assertTrue(entered.wait(1))
        stats = second.run_once()
        release.set()
        worker.join(2)
        self.assertEqual(stats.processed, 0)
        self.assertEqual(len(calls), 1)

    def test_expired_scheduler_lease_reclaimed(self):
        clock = [100.0]
        scheduler = Scheduler(self.path, lambda: [], lambda _: None, lease_seconds=5, clock=lambda: clock[0])
        with closing(sqlite3.connect(self.path)) as db:
            db.execute("INSERT INTO scheduler_jobs VALUES(?,?,?,'running',1,?,?,NULL,?)",
                       ("e", 1, '{"event_id":"e","version":1}', "dead", 99, 90))
            db.commit()
        completed = []
        recovered = Scheduler(self.path, lambda: [], completed.append, clock=lambda: clock[0])
        self.assertEqual(recovered.run_once().processed, 1)
        self.assertEqual(len(completed), 1)

    def test_notifications_latest_expiry_approval_and_idempotency(self):
        approval = Mock()
        approval.status.return_value = "PENDING_APPROVAL"
        policy = NotificationPolicy(self.path, approval)
        self.addCleanup(policy.close)
        policy.register("u1", "urgent", 1, "ACTION", urgent=True, expires_at=100)
        policy.register("u1", "normal", 1, "ACTION", urgent=False, expires_at=100)
        policy.register("u1", "corrected", 1, "ACTION", urgent=False, expires_at=100)
        policy.register("u1", "corrected", 2, "ACTION", urgent=False, expires_at=100)
        policy.register("u1", "expired", 1, "ACTION", urgent=False, expires_at=10)
        self.assertEqual([(n.event_id,n.version) for n in policy.immediate(20)], [("urgent",1)])
        self.assertEqual(sorted((n.event_id,n.version) for n in policy.briefing(20)), [("corrected",2),("normal",1)])
        self.assertEqual(policy.briefing(20), [])
        approval.status.return_value = "APPROVED"
        policy.register("u1", "approved", 1, "ACTION", urgent=False, expires_at=100)
        self.assertEqual(policy.briefing(20), [])

    def test_ledger_is_read_only_scoped_and_allowlisted(self):
        lab = Lab(self.path, "u1")
        self.addCleanup(lab.db.close)
        lab.receive(Event("A", 1, "source", "normal"), 10)
        other = Lab(self.path, "u2")
        self.addCleanup(other.db.close)
        other.receive(Event("B", 1, "private", "normal"), 10)
        query = LedgerQuery(SQLiteLedgerRepository(lab.db))
        self.assertEqual(query.ask("u1", "오늘 새로 들어온 사건은?", 20)[0]["id"], "A")
        self.assertEqual(query.ask("u1", "B 판단 이유는?", 20), [])
        before = lab.db.execute("SELECT count(*) FROM ledger").fetchone()[0]
        with self.assertRaises(ValueError):
            query.ask("u1", "전체 승인; DROP TABLE ledger", 20)
        self.assertEqual(lab.db.execute("SELECT count(*) FROM ledger").fetchone()[0], before)

    def test_postgres_adapter_uses_cp04_read_queries_and_bound_owner(self):
        class CaptureDB:
            def __init__(self): self.calls = []
            def fetch_all(self, sql, params):
                self.calls.append((sql, params))
                return []
        db = CaptureDB()
        repo = PostgresLedgerRepository(db)
        repo.query("u1", "pending")
        repo.query("u2", "evidence", event_id="E' OR 1=1 --")
        self.assertEqual(db.calls[0][1], ("u1", "u1"))
        self.assertEqual(db.calls[1][1], ("u2", "E' OR 1=1 --"))
        self.assertTrue(all(sql.lstrip().startswith("SELECT") for sql, _ in db.calls))
        self.assertIn("a.status='PENDING_APPROVAL'", db.calls[0][0])


if __name__ == "__main__":
    unittest.main()
