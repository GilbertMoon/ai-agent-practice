import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import Mock

from model_router import ModelResult, ModelRouter
from notification_policy import NotificationPolicy
from scheduler import Scheduler


class GuardTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "test.db"

    def test_empty_evidence(self):
        model = Mock()
        for value in ([], [None], [" "], [False], [{}], [""]):
            model.invoke.return_value = ModelResult("ACTION", "ok", tuple(value))
            router = ModelRouter(model, model)
            self.assertEqual(router.route({"source": "x"}).decision, "HOLD")
            self.assertEqual(router.route({"evidence": value}).metrics.calls, 0)
        model.invoke.return_value = dict(decision=" action ", reason="ok", evidence=["", " D1 "])
        result = ModelRouter(model, model).route({"source": "x"})
        self.assertEqual((result.decision, result.evidence), ("ACTION", ("D1",)))

    def test_status_normalization(self):
        model = Mock()
        for reason in (" conflict ", " Invalid ", " OUTPUT_VALIDATION_FAILED "):
            model.invoke.return_value = ModelResult("ACTION", reason, ("x",))
            result = ModelRouter(model, model).route({"source": "x"})
            self.assertEqual((result.decision, result.metrics.calls), ("HOLD", 2))

    def test_correction_during_last_read(self):
        reader = Mock()
        policy = NotificationPolicy(self.path, reader)
        self.addCleanup(policy.close)
        policy.register("u", "E", 1, "ACTION", urgent=True, expires_at=100)

        def status(*args):
            if reader.status.call_count == 2:
                policy.register("u", "E", 2, "SILENT", urgent=True, expires_at=100)
            return "PENDING_APPROVAL"

        reader.status.side_effect = status
        self.assertEqual(policy.immediate(10), [])
        self.assertEqual(reader.status.call_count, 2)
        self.assertEqual(policy.db.execute("SELECT count(*) FROM notification_outbox").fetchone()[0], 0)

    def test_clock_advances_during_approval(self):
        reader = Mock()
        reader.status.return_value = "PENDING_APPROVAL"
        policy = NotificationPolicy(self.path, reader, clock=lambda: 100)
        self.addCleanup(policy.close)
        policy.register("u", "E", 1, "ACTION", urgent=False, expires_at=100)
        self.assertEqual(policy.briefing(10), [])

    def test_expired_first_claim_does_not_expire_second(self):
        now = [0]
        calls = []

        def work(item):
            calls.append(item["event_id"])
            now[0] = 6

        jobs = [{"event_id": key, "version": 1} for key in "AB"]
        worker = Scheduler(self.path, lambda: jobs, work, lease_seconds=5, clock=lambda: now[0])
        self.assertEqual(worker.run_once().processed, 1)
        worker.run_once()
        self.assertEqual(calls.count("B"), 1)

    def test_heartbeat_keeps_claim_during_long_work(self):
        now = [0]
        renewed = threading.Event()
        calls = []

        def work(item):
            calls.append(item["event_id"])
            now[0] = 4
            if not renewed.wait(4):
                return
            now[0] = 6
            other = Scheduler(self.path, lambda: [], lambda _: calls.append("duplicate"),
                              lease_seconds=5, clock=lambda: now[0])
            other.run_once()

        worker = Scheduler(self.path, lambda: [{"event_id": "A", "version": 1}], work,
                           lease_seconds=5, clock=lambda: now[0])
        original = worker._renew

        def observe(*args):
            success = original(*args)
            if success and now[0] == 4:
                renewed.set()
            return success

        worker._renew = observe
        self.assertEqual(worker.run_once().processed, 1)
        self.assertTrue(renewed.is_set())
        self.assertEqual(calls, ["A"])

    def test_renewal_cannot_revive_expired_or_replaced_claim(self):
        import sqlite3
        from contextlib import closing
        worker = Scheduler(self.path, lambda: [], lambda _: None, clock=lambda: 10)
        with closing(sqlite3.connect(self.path)) as db:
            db.execute("""INSERT INTO scheduler_jobs VALUES
                ('A',1,'{}','running',1,'current',11,NULL,0),
                ('B',1,'{}','running',1,'expired',10,NULL,0)""")
            db.commit()
        self.assertFalse(worker._renew("A", 1, "stale"))
        self.assertFalse(worker._renew("B", 1, "expired"))
        self.assertTrue(worker._renew("A", 1, "current"))
