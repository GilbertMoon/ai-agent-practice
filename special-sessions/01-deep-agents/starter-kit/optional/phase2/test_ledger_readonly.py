import sqlite3
import subprocess
import sys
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
        self.assertTrue(all(r['matches'] for r in rows))
        self.assertEqual([r['id'] for r in rows[0]['rows']],['E02','E03','E04','E05'])
        self.assertEqual([r['id'] for r in rows[1]['rows']],['E01'])
        self.assertEqual((rows[1]['rows'][0]['previous_version'],rows[1]['rows'][0]['previous_evidence_id']),(1,'D1'))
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

    def test_required_question_forms(self):
        forms={'new':['오늘 새로 접수된 사건','오늘 새로 들어온 위험은 무엇인가요?','오늘 발생한 신규 위험을 보여 주세요.'],
               'changed':['어제 대비 변경된 사건','어제 이후 정정된 사건을 알려 주세요.'],
               'pending':['승인 대기 목록','미승인 목록','아직 승인하지 않은 사건을 보여 주세요.'],
               'evidence':['E01 판단 이유','E01의 판단 근거는 무엇인가요?','E01을 위험으로 판단한 이유를 알려 주세요.'],
               'history':['E01 변경 이력','E01의 정정 전후 내용을 비교해 주세요.']}
        for kind,questions in forms.items():
            for q in questions:
                with self.subTest(question=q): self.assertEqual(IntentClassifier().classify(q).kind,kind)

    def test_cli_json_list_and_invalid(self):
        for args in (['--json'],['--scenario','L04'],['--ask','E01 판단 이유'],['--list']):
            p=subprocess.run([sys.executable,'demo_ledger_query.py',*args],capture_output=True,text=True,encoding='utf-8',timeout=15)
            self.assertEqual(p.returncode,0,p.stderr)
            if args==['--json']:
                import json
                self.assertEqual(len(json.loads(p.stdout)),10)
        p=subprocess.run([sys.executable,'demo_ledger_query.py','--scenario','L99'],capture_output=True,timeout=15)
        self.assertNotEqual(p.returncode,0)

    def test_l05_comparison_output(self):
        p=subprocess.run([sys.executable,'demo_ledger_query.py','--scenario','L05'],capture_output=True,text=True,encoding='utf-8',timeout=15)
        self.assertEqual(p.returncode,0,p.stderr)
        for value in ('정정 전후 사건 비교','변경 이력 조회','V1','V2','기존 위험','정정 위험','D1','D2','문서 1쪽','문서 2쪽','기대 결과       PASS'):
            self.assertIn(value,p.stdout)

    def test_same_id_isolation_and_approval_expiry_boundary(self):
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'ledger.db'; fixture(path)
            reader=ReadOnlyLedger(path)
            try:
                a=reader.ask('A','E01 변경 이력',1500)
                b=reader.ask('B','E01 변경 이력',1500)
                self.assertEqual([(x['version'],x['evidence_id']) for x in a],[(1,'D1'),(2,'D2')])
                self.assertEqual([(x['version'],x['evidence_id']) for x in b],[(1,'DB')])
                self.assertIn('E06',[x['id'] for x in reader.ask('A','미승인 목록',1499)])
                self.assertNotIn('E06',[x['id'] for x in reader.ask('A','미승인 목록',1500)])
                self.assertEqual(reader.ask('A','B99 판단 이유',1500),reader.ask('A','E99 판단 이유',1500))
            finally: reader.close()
