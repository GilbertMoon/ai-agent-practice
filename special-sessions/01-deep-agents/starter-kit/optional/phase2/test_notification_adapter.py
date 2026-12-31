import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock
from zoneinfo import ZoneInfo
from notification_adapter import ApprovalReader, NotificationService
from notification_policy import NotificationPolicy


class NotificationAdapterTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.path=Path(self.tmp.name)/'outbox.db'
        self.policy=NotificationPolicy(self.path); self.addCleanup(self.policy.close)
        self.state={'status':'PENDING_APPROVAL','ok':True}
        self.validity=SimpleNamespace(check=lambda owner,aid: self.state)
        self.reader=ApprovalReader(lambda u,e,v:{'user_id':u,'event_id':e,'event_version':v,'approval_id':e}, self.validity)
        self.service=NotificationService(self.policy,self.reader)
        self.at=datetime(2026,1,1,13,tzinfo=ZoneInfo('Asia/Seoul')).timestamp()
        self.policy.clock=lambda:self.at-60
        self.action=SimpleNamespace(final_decision='ACTION',requires_approval=True)

    def test_group_schedule_and_reopen_dedup(self):
        for eid in ('A','B','C'): self.assertTrue(self.service.register('u',eid,1,self.action,urgent=False,expires_at=self.at+60))
        self.assertEqual(self.service.tick(self.at-60),([],[]))
        instant,groups=self.service.tick(self.at)
        self.assertEqual(instant,[]); self.assertEqual(len(groups),1); self.assertEqual(len(groups[0].items),3)
        self.assertEqual(self.service.tick(self.at),([],[]))
        reopened=NotificationPolicy(self.path); self.addCleanup(reopened.close)
        self.assertEqual(NotificationService(reopened,self.reader).tick(self.at),([],[]))

    def test_rejected_expired_correction_and_silent(self):
        self.service.register('u','A',1,self.action,urgent=False,expires_at=self.at+60)
        self.service.register('u','A',2,SimpleNamespace(final_decision='SILENT',requires_approval=False),urgent=False,expires_at=self.at+60)
        self.service.register('u','B',1,self.action,urgent=False,expires_at=self.at)
        self.service.register('u','C',1,self.action,urgent=False,expires_at=self.at+60)
        self.state['status']='REJECTED'
        self.assertEqual(self.service.tick(self.at),([],[]))

    def test_urgent_and_failed_lookup(self):
        self.assertTrue(self.service.register('u','A',1,self.action,urgent=True,expires_at=self.at+60))
        instant,brief=self.service.tick(self.at)
        self.assertEqual((len(instant),brief),(1,[]))
        self.assertEqual(self.service.tick(self.at),([],[]))
        self.service.policy.approval_reader=ApprovalReader(Mock(side_effect=RuntimeError()),self.validity)
        self.assertFalse(self.service.register('u','B',1,self.action,urgent=True,expires_at=self.at+60))


if __name__=='__main__': unittest.main()
