import json
import subprocess
import sys
import unittest
from demo_scheduler import run
from test_factory_concurrency import OfflineTest


class SchedulerDemoTests(OfflineTest):
    def test_scenarios(self):
        for i in range(1,11):
            with self.subTest(scenario=i):
                result=run(f'S{i:02}')
                self.assertTrue(result['matches'],result)

    def test_cli(self):
        for args in (['--json'],['--scenario','S02'],['--list']):
            p=subprocess.run([sys.executable,'demo_scheduler.py',*args],capture_output=True,text=True,encoding='utf-8',timeout=15)
            self.assertEqual(p.returncode,0,p.stderr)
            if args==['--json']: self.assertEqual(len(json.loads(p.stdout)),10)
        p=subprocess.run([sys.executable,'demo_scheduler.py','--scenario','S99'],capture_output=True,timeout=15)
        self.assertNotEqual(p.returncode,0)

    def test_worker_results(self):
        result=run('S09')
        self.assertEqual(set(result['worker_results']),{'Worker A','Worker B'})
        self.assertEqual(len(result['processed_by']),1)
        self.assertEqual(sum(x['processed'] for x in result['worker_results'].values()),1)
        self.assertEqual(result['worker_results'][result['processed_by'][0]]['processed'],1)
        self.assertEqual(result['model_calls'],1)
        self.assertEqual(result['jobs'][0]['state'],'done')
        p=subprocess.run([sys.executable,'demo_scheduler.py','--scenario','S09'],capture_output=True,text=True,encoding='utf-8',timeout=15)
        self.assertEqual(p.returncode,0,p.stderr)
        for label in ('Worker A','Worker B','선점','처리 시도','실제 처리 Worker'):
            self.assertIn(label,p.stdout)
