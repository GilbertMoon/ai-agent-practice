import json
import subprocess
import sys
import unittest
from demo_model_routing import run_scenario
from test_factory_concurrency import OfflineTest


class DemoTests(OfflineTest):
    def test_seven_actual_flows(self):
        expected=['ACTION','HOLD','ACTION','HOLD','HOLD','HOLD','SILENT']
        rows=[run_scenario(f'D{i:02}') for i in range(1,8)]
        self.assertEqual([r['final'] for r in rows],expected)
        self.assertTrue(all(r['matches'] for r in rows))
        self.assertEqual([c['tier'] for c in rows[2]['calls']],['lightweight','advanced'])
        self.assertEqual(rows[5]['calls'][0]['error_type'],'TimeoutError')
        self.assertIsNone(rows[5]['cost'])
        self.assertTrue(rows[4]['overrides'])

    def test_cli_json_and_invalid(self):
        result=subprocess.run([sys.executable,'demo_model_routing.py','--scenario','D03','--json'],capture_output=True,text=True,encoding='utf-8',timeout=10)
        self.assertEqual(result.returncode,0,result.stderr)
        self.assertEqual(json.loads(result.stdout)[0]['final'],'ACTION')
        invalid=subprocess.run([sys.executable,'demo_model_routing.py','--scenario','D99'],capture_output=True,timeout=10)
        self.assertNotEqual(invalid.returncode,0)


if __name__=='__main__': unittest.main()
