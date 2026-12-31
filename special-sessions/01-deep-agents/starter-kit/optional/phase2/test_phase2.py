import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock

from phase2 import Event, Lab, route


class TestPhase2(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "ledger.db"
        self.lab = self.open_lab("one")

    def open_lab(self, user):
        lab = Lab(self.path, user)
        self.addCleanup(lab.db.close)
        return lab

    def test_routing(self):
        for mode, result, cost in [("normal", "ACTION", 1), ("conflict", "ACTION", 7),
                                   ("invalid", "HOLD", 7), ("silent", "SILENT", 1)]:
            status, reason, trace = route(Event("A", 1, "D1", mode))
            self.assertEqual((status, reason, sum(x["units"] for x in trace)), (result, mode, cost))
        self.assertEqual(route(Event("B", 1, "")), ("HOLD", "no evidence", []))

    def test_restart_and_duplicate(self):
        item = Event("A", 2, "D1")
        self.assertEqual(len(self.lab.receive(item, 0)), 1)
        self.lab.db.close()
        again = self.open_lab("one")
        model = Mock()
        self.assertEqual(again.tick(5, lambda: [item, Event("A", 1, "old")], model), [])
        model.assert_not_called()
        self.assertEqual(again.digest(10), [("A", 2)])
        self.assertEqual(again.digest(10), [])

    def test_timeout(self):
        fetch = Mock(side_effect=[TimeoutError, [Event("A", 1, "D1")]])
        self.assertEqual(len(self.lab.tick(0, fetch)), 1)
        failed = Mock(side_effect=TimeoutError)
        with self.assertRaises(TimeoutError):
            self.lab.tick(5, failed)
        self.assertEqual(failed.call_count, 2)

    def test_rollback(self):
        event = Event("A", 1, "D1")
        with self.assertRaises(RuntimeError):
            self.lab.receive(event, 0, Mock(side_effect=RuntimeError))
        self.assertEqual(len(self.lab.receive(event, 5)), 1)

    def test_delivery(self):
        self.lab.tick(0, lambda: [
            Event("A", 1, "D1", urgent=True), Event("B", 1, "D2"),
            Event("C", 1, "D3", expires=15), Event("D", 1, "D4", "silent"),
            Event("E", 1, ""), Event("F", 1, "D5")])
        self.lab.receive(Event("B", 2, "D2 corrected"), 4)
        self.lab.receive(Event("F", 2, "D5", "silent"), 5)
        self.assertEqual(self.lab.digest(15), [("B", 2)])
        self.assertEqual(self.lab.db.execute("SELECT id FROM ledger WHERE notice='instant'").fetchone()[0], "A")

    def test_read_only(self):
        other = self.open_lab("two")
        other.receive(Event("A", 3, "private"), 0)
        self.lab.receive(Event("A", 1, "D1"), 0)
        self.lab.receive(Event("A", 2, "D2", expires=3000), 1441)
        self.lab.receive(Event("B", 1, ""), 1442)
        self.lab.db.execute("PRAGMA query_only=ON")
        ask = lambda q: self.lab.ask(q, 1443)
        self.assertEqual(ask("없는사건 판단 이유는?"), [])
        self.assertEqual(ask("A 판단 이유는?")[0]["source"], "D2")
        self.assertEqual(ask("오늘 새로 들어온 사건은?")[0]["id"], "B")
        self.assertEqual(ask("어제 대비 변경된 사건은?"), ask("A 판단 이유는?"))
        self.assertEqual(ask("검토 대기 목록은?"), ask("A 판단 이유는?"))
        with self.assertRaises(ValueError):
            ask("전체 승인")


if __name__ == "__main__":
    unittest.main()
