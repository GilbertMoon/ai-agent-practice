import sqlite3
import tempfile
import unittest
from pathlib import Path
from demo_ledger_query import fixture, run
from ledger_readonly import ReadOnlyLedger
from ledger_query import IntentClassifier


class LedgerReadOnlyTests(unittest.TestCase):
    def test_scenarios_and_isolation(self):
        rows=[run(f'L{i:02}') for i in range(1,11)]
        self.assertTrue(all(r['unchanged'] for r in rows))
        self.assertEqual([r['id'] for r in rows[0]['rows']],['E02','E03','E04','E05'])
        self.assertEqual([r['id'] for r in rows[1]['rows']],['E01'])
        self.assertEqual([r['id'] for r in rows[2]['rows']],['E01','E02'])
        self.assertEqual(rows[3]['rows'][0]['source'],'문서 2쪽')
        self.assertEqual([r['version'] for r in rows[4]['rows']],[1,2])
        self.assertEqual(rows[5]['rows'],rows[6]['rows'])
        self.assertIn('읽기 전용',rows[8]['error'])

    def test_readonly_separate_connection(self):
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'ledger.db'; fixture(path)
            reader=ReadOnlyLedger(path)
            try:
                with self.assertRaises(sqlite3.OperationalError): reader.db.execute('DELETE FROM ledger')
                writer=sqlite3.connect(path)
                try:
                    writer.execute("INSERT INTO outbox VALUES('A','test')"); writer.commit()
                finally: writer.close()
            finally: reader.close()

    def test_mixed_mutation_request_rejected(self):
        with self.assertRaises(ValueError): IntentClassifier().classify('오늘 새로 접수된 사건을 보여주고 승인해 주세요')
