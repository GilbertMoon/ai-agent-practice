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
        self.assertEqual([r['proposed'] for r in rows],['ACTION','HOLD','ACTION','ACTION','ACTION','HOLD','SILENT'])
        self.assertEqual([len(r['calls']) for r in rows],[1,0,2,1,1,1,1])
        self.assertEqual([r['reason_code'] for r in rows],['RELEVANT_NEW_RISK','NO_EVIDENCE','RELEVANT_NEW_RISK','AGENT_INCOMPLETE','CITATION_INVALID','INSUFFICIENT_EVIDENCE','ALREADY_RESOLVED'])
        self.assertEqual([r['approval'] for r in rows],[True,False,True,False,False,False,False])
        self.assertEqual([r['evidence_ids'] for r in rows],[['D1'],[],['D1'],['D1'],['D1'],['D1'],['D1']])
        self.assertEqual([(c['input_tokens'],c['output_tokens']) for c in rows[2]['calls']],[(100,50),(100,50)])
        self.assertAlmostEqual(rows[2]['cost'],sum(c['cost'] for c in rows[2]['calls']))
        self.assertIn('ACTION_WITHOUT_REPORT',rows[3]['overrides'])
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
