import sqlite3
import tempfile
import threading
import subprocess
import sys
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

    def test_router_invalid_after_escalation_and_bad_valid_type_holds(self):
        invalid = ModelResult("ACTION", "invalid", ("x",), False)
        for final in (invalid, ModelResult("ACTION", "conflict", ("x",), True),
                      ModelResult("ACTION", "output_validation_failed", ("x",), True)):
            result = ModelRouter(FakeModel(invalid), FakeModel(final)).route(Event("e", 1, "doc"))
            self.assertEqual((result.decision, result.metrics.calls), ("HOLD", 2))
        malformed = ModelRouter(FakeModel({"decision":"ACTION", "reason":"ok", "evidence":["x"], "valid":"false"}),
                                FakeModel(invalid)).route(Event("e", 1, "doc"))
        self.assertEqual((malformed.decision, malformed.metrics.calls), ("HOLD", 2))

    def test_router_mapping_and_scheduler_payload_evidence(self):
        self.assertEqual(ModelRouter(FakeModel(ModelResult("ACTION", "ok", ("D1",))), FakeModel())
                         .route({"source": "D1"}).decision, "ACTION")
        router = ModelRouter(FakeModel(ModelResult("ACTION", "ok", ("D1",))), FakeModel())
        scheduler = Scheduler(self.path, lambda: [{"event_id":"e", "version":1, "source":"D1"}],
                              lambda payload: self.assertEqual(router.route(payload).decision, "ACTION"))
        self.assertEqual(scheduler.run_once().processed, 1)
        blank = ModelRouter(FakeModel(), FakeModel()).route({"evidence": [" ", ""]})
        self.assertEqual((blank.decision, blank.metrics.calls), ("HOLD", 0))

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

    def test_retry_exhaustion_terminates_preserves_state_and_processes_other_job(self):
        code = r'''import sqlite3,sys
from scheduler import Scheduler
p=sys.argv[1]; items=[{"event_id":"a-fail","version":1},{"event_id":"b-ok","version":1}]
def process(item):
 if item["event_id"]=="a-fail": raise RuntimeError("boom")
s=Scheduler(p,lambda:items,process,max_retries=0)
print(s.run_once(),flush=True); print(s.run_once(),flush=True)
with sqlite3.connect(p) as c: print(c.execute("select event_id,state,attempts from scheduler_jobs order by event_id").fetchall(),flush=True)
'''
        proc = subprocess.run([sys.executable, "-c", code, str(self.path)], capture_output=True,
                              text=True, timeout=3)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        with closing(sqlite3.connect(self.path)) as db:
            rows = {eid:(state,attempts) for eid,state,attempts in
                    db.execute("SELECT event_id,state,attempts FROM scheduler_jobs")}
        self.assertEqual(rows["a-fail"], ("failed", 1))
        self.assertEqual(rows["b-ok"][0], "done")

    def test_old_worker_cannot_overwrite_reclaimed_lease(self):
        clock=[100.0]; started=threading.Event(); release=threading.Event()
        def stale(_):
            started.set(); release.wait(2); raise RuntimeError("late failure")
        first=Scheduler(self.path,lambda:[{"event_id":"e","version":1}],stale,
                        owner="same",lease_seconds=5,clock=lambda:clock[0])
        thread=threading.Thread(target=first.run_once); thread.start()
        self.assertTrue(started.wait(1)); clock[0]=106
        second=Scheduler(self.path,lambda:[],lambda _:None,owner="same",lease_seconds=5,clock=lambda:clock[0])
        self.assertEqual(second.run_once().processed,1)
        release.set(); thread.join(2)
        with closing(sqlite3.connect(self.path)) as db:
            self.assertEqual(db.execute("SELECT state,lease_owner FROM scheduler_jobs").fetchone(),("done",None))

    def test_expired_worker_success_is_not_committed_without_reclaim(self):
        clock=[100.0]; started=threading.Event(); release=threading.Event(); stats=[]
        def slow(_):
            started.set(); release.wait(2)
        worker=Scheduler(self.path,lambda:[{"event_id":"e","version":1}],slow,
                         lease_seconds=5,clock=lambda:clock[0])
        thread=threading.Thread(target=lambda:stats.append(worker.run_once())); thread.start()
        self.assertTrue(started.wait(1)); clock[0]=106; release.set(); thread.join(2)
        self.assertEqual(stats[0].processed,0)
        with closing(sqlite3.connect(self.path)) as db:
            self.assertEqual(db.execute("SELECT state FROM scheduler_jobs").fetchone()[0],"running")
        replacement=Scheduler(self.path,lambda:[],lambda _:None,lease_seconds=5,clock=lambda:clock[0])
        self.assertEqual(replacement.run_once().processed,1)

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

    def test_notification_rechecks_latest_approval_and_expiry_before_outbox(self):
        policy=NotificationPolicy(self.path); self.addCleanup(policy.close)
        policy.register("u","e",1,"ACTION",urgent=False,expires_at=100)
        class RejectingCorrection:
            calls=0
            def status(inner, owner, event_id, version):
                inner.calls+=1
                if inner.calls==1:
                    policy.register("u","e",2,"ACTION",urgent=False,expires_at=100)
                    return "PENDING_APPROVAL"
                return "REJECTED"
        policy.approval_reader=RejectingCorrection()
        self.assertEqual(policy.briefing(20),[])
        self.assertEqual(policy.db.execute("SELECT count(*) FROM notification_outbox").fetchone()[0],0)
        policy.approval_reader=None
        self.assertEqual(policy.briefing(100),[])
        policy.register("u","expiring",1,"ACTION",urgent=False,expires_at=100)
        class ExpiringApproval:
            changed=False
            def status(inner, owner, event_id, version):
                if event_id == "expiring" and not inner.changed:
                    inner.changed=True
                    policy.db.execute("UPDATE notification_events SET expires_at=10 WHERE owner=? AND event_id=?",
                                      (owner,event_id))
                return "PENDING_APPROVAL" if event_id == "expiring" else "REJECTED"
        policy.approval_reader=ExpiringApproval()
        self.assertEqual(policy.briefing(20),[])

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
