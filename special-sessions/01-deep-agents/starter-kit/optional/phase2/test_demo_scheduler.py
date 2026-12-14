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
