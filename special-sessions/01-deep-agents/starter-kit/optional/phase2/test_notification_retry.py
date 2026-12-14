import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from zoneinfo import ZoneInfo
from notification_adapter import ApprovalReader, NotificationService
from notification_policy import NotificationPolicy


class RetryTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.path=Path(self.tmp.name)/'test.db'
        self.policy=NotificationPolicy(self.path); self.addCleanup(self.policy.close)
        self.lookup_fails=False
        def lookup(u,e,v):
            if v==2 and self.lookup_fails: raise TimeoutError()
            return {'user_id':u,'event_id':e,'event_version':v,'approval_id':f'{e}-{v}'}
        self.reader=ApprovalReader(lookup,SimpleNamespace(check=lambda *_:{'ok':True,'status':'PENDING_APPROVAL'}))
        self.service=NotificationService(self.policy,self.reader)
        self.at=datetime(2026,1,1,13,tzinfo=ZoneInfo('Asia/Seoul')).timestamp()
        self.action=SimpleNamespace(final_decision='ACTION',requires_approval=True)

    def test_newer_version_survives_temporary_failure(self):
        from copy import deepcopy
        before=deepcopy(vars(self.reader.validity))
        self.policy.clock=lambda:self.at-60
        self.service.register('u','e',1,self.action,urgent=False,expires_at=self.at+3600)
        self.lookup_fails=True
        self.service.register('u','e',2,self.action,urgent=False,expires_at=self.at+3600)
        self.assertEqual(self.service.tick(self.at),([],[]))
        self.lookup_fails=False
        _,groups=self.service.tick(self.at)
        self.assertEqual([(n.event_id,n.version) for n in groups[0].items],[('e',2)])
        self.assertEqual(vars(self.reader.validity),before)

    def test_late_tick_and_approval_reference(self):
        self.policy.clock=lambda:self.at-60
        self.service.tick(self.at-60)
        self.service.register('u','e',1,self.action,urgent=False,expires_at=self.at+3600)
        _,groups=self.service.tick(self.at+180)
        self.assertEqual(len(groups),1)
        self.assertEqual(self.policy.db.execute('SELECT approval_id FROM notification_outbox').fetchone()[0],'e-1')

    def test_implicit_registration_after_missed_slot(self):
        self.service.tick(self.at-60)
        with patch('time.time',return_value=self.at+60):
            self.service.register('u','late',1,self.action,urgent=False,expires_at=self.at+86400)
        self.assertEqual(self.service.tick(self.at+180),([],[]))
        _, groups=self.service.tick(self.at+5*3600)
        self.assertEqual([n.event_id for n in groups[0].items],['late'])

    def test_reference_changes_and_approval_state_unchanged(self):
        import copy
        for change in ('id','rejected','expired','error'):
            with self.subTest(change=change):
                path=Path(self.tmp.name)/(change+'.db')
                policy=NotificationPolicy(path); self.addCleanup(policy.close)
                state={'status':'PENDING_APPROVAL','ok':True}; before=copy.deepcopy(state)
                calls=[]
                def lookup(u,e,v):
                    calls.append(1)
                    if len(calls)>=3 and change=='error': raise TimeoutError()
                    aid='B' if len(calls)>=3 and change=='id' else 'A'
                    return {'user_id':u,'event_id':e,'event_version':v,'approval_id':aid}
                def check(owner,aid):
                    if len(calls)>=3 and change in ('rejected','expired'):
                        return {'ok':False,'status':'REJECTED' if change=='rejected' else 'EXPIRED'}
                    return state
                svc=NotificationService(policy,ApprovalReader(lookup,SimpleNamespace(check=check)))
                svc.register('u','e',1,self.action,urgent=True,expires_at=self.at+100,registered_at=self.at-60)
                self.assertEqual(svc.tick(self.at),([],[]))
                self.assertEqual(state,before)
                self.assertEqual(policy.db.execute('SELECT count(*) FROM notification_outbox').fetchone()[0],0)

    def test_exact_slot_expired_empty_and_state_immutable(self):
        from copy import deepcopy
        state={'ok':True,'status':'PENDING_APPROVAL'}; initial=deepcopy(state)
        reader=ApprovalReader(lambda u,e,v:{'user_id':u,'event_id':e,'event_version':v,'approval_id':e},
                              SimpleNamespace(check=lambda *_:state))
        service=NotificationService(self.policy,reader)
        self.assertEqual(service.tick(self.at-60),([],[]))
        service.register('u','active',1,self.action,urgent=False,expires_at=self.at+60,registered_at=self.at-60)
        service.register('u','expired',1,self.action,urgent=False,expires_at=self.at,registered_at=self.at-60)
        _,groups=service.tick(self.at)
        self.assertEqual([x.event_id for x in groups[0].items],['active'])
        self.assertEqual(state,initial)
        self.assertEqual(service.tick(self.at),([],[]))
        self.assertEqual(state,initial)

    def test_schedule_boundaries_and_restart(self):
        self.service.tick(self.at-60)
        self.service.register('u','early',1,self.action,urgent=False,expires_at=self.at+86400,registered_at=self.at-60)
        self.service.register('u','late',1,self.action,urgent=False,expires_at=self.at+86400,registered_at=self.at+60)
        _, first=self.service.tick(self.at+180)
        self.assertEqual([n.event_id for n in first[0].items],['early'])
        self.assertEqual(self.service.tick(self.at+240),([],[]))
        other=NotificationPolicy(self.path); self.addCleanup(other.close)
        resumed=NotificationService(other,self.reader)
        self.assertEqual(resumed.tick(self.at+300),([],[]))
        _, next_slot=resumed.tick(self.at+5*3600)
        self.assertEqual([n.event_id for n in next_slot[0].items],['late'])
        self.service.register('v','tomorrow',1,self.action,urgent=False,expires_at=self.at+86400,registered_at=self.at+6*3600)
        _, tomorrow=resumed.tick(self.at+20*3600)
        self.assertEqual([n.event_id for n in tomorrow[0].items],['tomorrow'])

    def test_failed_outbox_write_does_not_advance_clock(self):
        from copy import deepcopy
        import sqlite3
        approvals={('u','e',1):{'user_id':'u','event_id':'e','event_version':1,'approval_id':'e-1','status':'PENDING_APPROVAL'}}
        def lookup(u,e,v): return approvals.get((u,e,v))
        def validity(u,aid):
            row=approvals[('u','e',1)]
            return {'ok':row['user_id']==u and row['approval_id']==aid and row['status']=='PENDING_APPROVAL', 'status':row['status']}
        self.service.policy.approval_reader=ApprovalReader(lookup,SimpleNamespace(check=validity))
        before=deepcopy(approvals)
        self.service.tick(self.at-60)
        self.service.register('u','e',1,self.action,urgent=False,expires_at=self.at+3600,registered_at=self.at-60)
        self.assertEqual(approvals,before)
        self.policy.db.execute("CREATE TRIGGER fail_outbox BEFORE INSERT ON notification_outbox BEGIN SELECT RAISE(FAIL,'forced'); END")
        with self.assertRaisesRegex(sqlite3.IntegrityError,'forced'): self.service.tick(self.at)
        self.assertEqual(self.policy.db.execute('SELECT count(*) FROM notification_outbox').fetchone()[0],0)
        self.assertEqual(approvals,before)
        self.policy.db.execute('DROP TRIGGER fail_outbox')
        _, groups=self.service.tick(self.at)
        self.assertEqual(len(groups),1)
        self.assertEqual(self.policy.db.execute('SELECT count(*) FROM notification_outbox').fetchone()[0],1)
        self.assertEqual(approvals,before)
        self.assertEqual(self.service.tick(self.at),([],[]))
        self.assertEqual(self.policy.db.execute('SELECT count(*) FROM notification_outbox').fetchone()[0],1)
        self.assertEqual(approvals,before)

    def test_reference_scope_and_reopen(self):
        for key,bad in [('user_id','other'),('event_id','other'),('event_version',2)]:
            with self.subTest(key=key):
                ref={'user_id':'u','event_id':'e','event_version':1,'approval_id':'real'}
                ref[key]=bad
                reader=ApprovalReader(lambda *_:ref,self.reader.validity)
                self.assertEqual(reader.status('u','e',1),'INVALID')
        self.service.register('u','e',1,self.action,urgent=True,expires_at=self.at+3600)
        self.service.tick(self.at)
        reopened=NotificationPolicy(self.path); self.addCleanup(reopened.close)
        self.assertEqual(reopened.db.execute('SELECT approval_id FROM notification_outbox').fetchone()[0],'e-1')

    def test_legacy_outbox_migration_preserves_rows(self):
        import sqlite3
        path=Path(self.tmp.name)/'legacy.db'
        with sqlite3.connect(path) as db:
            db.execute('CREATE TABLE notification_outbox(owner TEXT,event_id TEXT,version INTEGER,kind TEXT,created_at REAL,PRIMARY KEY(owner,event_id,version,kind))')
            db.execute("INSERT INTO notification_outbox VALUES('u','old',1,'instant',1)")
        db.close()
        migrated=NotificationPolicy(path); self.addCleanup(migrated.close)
        self.assertEqual(tuple(migrated.db.execute('SELECT event_id,approval_id FROM notification_outbox').fetchone()),('old',None))


if __name__=='__main__': unittest.main()
