import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from scheduler import Scheduler
from test_factory_concurrency import OfflineTest


class EventRecoveryTests(OfflineTest):
    def test_event_and_poll_share_dedup(self):
        from unittest.mock import Mock
        with tempfile.TemporaryDirectory() as d:
            collector=Mock(return_value=[{'event_id':'E1','version':1}]); handled=[]
            s=Scheduler(Path(d)/'db',collector,handled.append)
            s.receive_event({'event_id':'E1','version':1}); s.receive_event({'event_id':'E1','version':1})
            collector.assert_not_called(); s.run_once()
            s.receive_event({'event_id':'E1','version':2}); s.receive_event({'event_id':'E1','version':2})
            self.assertEqual([(x['event_id'],x['version']) for x in handled],[('E1',1),('E1',2)])
            self.assertEqual(collector.call_count,1)
            collector.return_value=[{'event_id':'E2','version':1}]
            s.run_once()
            s.receive_event({'event_id':'E2','version':1})
            self.assertEqual([(x['event_id'],x['version']) for x in handled],[('E1',1),('E1',2),('E2',1)])
            self.assertEqual(collector.call_count,2)

    def test_subprocess_crash_and_restart(self):
        with tempfile.TemporaryDirectory() as d:
            db=Path(d)/'db'; marker=Path(d)/'started'
            Scheduler(db,lambda:[{'event_id':'E1','version':1}],lambda _:None,clock=lambda:0).run_once()
            code='''import sys,threading\nfrom pathlib import Path\nfrom scheduler import Scheduler\ndef process(x):\n Path(sys.argv[2]).write_text("started")\n threading.Event().wait()\ns=Scheduler(sys.argv[1],lambda:[{"event_id":"E2","version":1}],process,clock=lambda:0,lease_seconds=5)\ns.run_once()\n'''
            child=subprocess.Popen([sys.executable,'-c',code,str(db),str(marker)],stdout=subprocess.DEVNULL,stderr=subprocess.PIPE)
            try:
                deadline=time.monotonic()+8
                while not marker.exists() and child.poll() is None and time.monotonic()<deadline: time.sleep(.02)
                self.assertTrue(marker.exists(),'child did not start processing')
                with sqlite3.connect(db) as c:
                    self.assertEqual(c.execute("SELECT state FROM scheduler_jobs WHERE event_id='E2'").fetchone()[0],'running')
                c.close()
                child.terminate(); child.wait(timeout=5)
            finally:
                if child.poll() is None: child.kill(); child.wait(timeout=5)
                child.stderr.close()
            seen=[]
            recovered=Scheduler(db,lambda:[{'event_id':'E1','version':1},{'event_id':'E3','version':1}],seen.append,clock=lambda:10,lease_seconds=5)
            recovered.run_once()
            self.assertEqual(sorted(x['event_id'] for x in seen),['E2','E3'])
            with sqlite3.connect(db) as c:
                self.assertEqual(c.execute("SELECT count(*) FROM scheduler_jobs WHERE state='done'").fetchone()[0],3)
            c.close()
