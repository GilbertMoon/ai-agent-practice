import json
import subprocess
import sys
from demo_notifications import run_scenario
from test_factory_concurrency import OfflineTest


class NotificationDemoTests(OfflineTest):
    def test_all_scenarios(self):
        rows=[run_scenario(f'N{i:02}') for i in range(1,11)]
        self.assertTrue(all(r['matches'] and r['approval_unchanged'] for r in rows))
        self.assertEqual([(r['instant'],r['briefings'],r['items']) for r in rows],
                         [(1,0,1),(0,1,3),(0,0,0),(0,1,1),(0,0,0),
                          (0,1,1),(0,0,0),(0,2,2),(0,0,0),(0,1,1)])
        self.assertEqual(rows[5]['outbox'][0]['version'],2)
        self.assertEqual([x['owner'] for x in rows[7]['outbox']],['A','B'])
        self.assertEqual(rows[9]['outbox'][0]['event_id'],'retry')
        self.assertEqual((rows[6]['decisions'],rows[6]['approval_count']),(['HOLD','SILENT'],0))
        self.assertEqual(rows[8]['approval_count'],0)

    def test_cli_modes(self):
        for args in ([],['--scenario','N02'],['--list'],['--json']):
            p=subprocess.run([sys.executable,'demo_notifications.py',*args],capture_output=True,text=True,encoding='utf-8',timeout=15)
            self.assertEqual(p.returncode,0,p.stderr)
            if args==['--json']: self.assertEqual(len(json.loads(p.stdout)),10)
            if args==['--list']: self.assertIn('N10',p.stdout)
            if not args: self.assertEqual(p.stdout.count('[5] 핵심 학습 포인트'),10)
        p=subprocess.run([sys.executable,'demo_notifications.py','--scenario','N99'],capture_output=True,timeout=15)
        self.assertNotEqual(p.returncode,0)
