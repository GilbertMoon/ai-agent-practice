import json
import unittest
from unittest.mock import Mock
from model_adapter import build_service_model_router
from server_decision_adapter import RunContextEvidenceStore, run_scoped_retrieval
from test_server_decision_adapter import cp04


class Settings:
    chat_model='small'
    def role_model(self, role): return 'large' if role == 'safety' else 'small'


class TrustedReasonTests(unittest.TestCase):
    def test_run_context_evidence_store_enforces_scope(self):
        from types import SimpleNamespace
        store=RunContextEvidenceStore(SimpleNamespace(user_id='u',run_id='r',retrieved={'D1':{'text':'valid'}}))
        self.assertEqual(store.load('u','r')[0]['chunk_id'],'D1')
        with self.assertRaises(PermissionError): store.load('other','r')
        with self.assertRaises(PermissionError): store.load('u','other')

    def run_case(self, rows, response, *, event=None, report='보고서 [[D1]]'):
        invoke=Mock(return_value=response)
        router=build_service_model_router(enabled=True, factory=lambda _: Mock(invoke=invoke),
                                         price=lambda *_:None, settings=Settings())
        store=Mock(); store.load.return_value=rows
        route, final=run_scoped_retrieval(router, event or {'source':'forged'}, owner='u', run_id='r',
                                          evidence_store=store, report_text=report, decisions=cp04)
        return route, final, invoke

    def test_reason_codes_through_real_server(self):
        rows=[{'user_id':'u','run_id':'r','chunk_id':'D1','text':'안전 근거'}]
        for decision, code in [('ACTION','MATERIAL_CORRECTION'),('SILENT','ALREADY_RESOLVED'),
                               ('HOLD','INSUFFICIENT_INFORMATION')]:
            with self.subTest(code=code):
                route, final, _=self.run_case(rows, {'decision':decision,'reason':'ok','reason_code':code,
                                                     'evidence':['D1'],'valid':True})
                self.assertEqual(route.reason_code,code)
                self.assertEqual((final.final_decision,final.reason_code),(decision,code))

    def test_invalid_codes_cannot_authorize_action(self):
        rows=[{'user_id':'u','run_id':'r','chunk_id':'D1','text':'valid'}]
        for code in ('NOPE','ALREADY_RESOLVED','', '  ', 3, None):
            with self.subTest(code=code):
                _, final, _=self.run_case(rows, {'decision':'ACTION','reason':'ok','reason_code':code,
                                                 'evidence':['D1'],'valid':True})
                self.assertEqual(final.final_decision,'HOLD')
                self.assertFalse(final.requires_approval)

    def test_wrong_scope_and_conflicting_rows_are_rejected_before_call(self):
        good={'user_id':'u','run_id':'r','chunk_id':'D1','text':'valid'}
        bad_cases=[[],[dict(good,user_id='other')],[dict(good,run_id='other')],
                   [dict(good,text=' ')],[good,dict(good,text='conflict')]]
        for rows in bad_cases:
            with self.subTest(rows=rows):
                _, final, invoke=self.run_case(rows, {'decision':'ACTION','reason':'ok','evidence':['D1'],'valid':True})
                self.assertEqual(final.final_decision,'HOLD')
                invoke.assert_not_called()

    def test_event_cannot_supply_evidence_and_snapshot_is_copied(self):
        row={'user_id':'u','run_id':'r','chunk_id':'D1','text':'original'}
        event={'source':'fake','retrieved_evidence':{'fake':{'text':'private'}}}
        _, final, invoke=self.run_case([row], {'decision':'ACTION','reason':'ok','reason_code':'ASSESSMENT_GAP',
                                                'evidence':['D1'],'valid':True},event=event)
        row['text']='modified'
        payload=json.loads(invoke.call_args.args[0][1].content)
        self.assertEqual(payload['retrieved_evidence']['D1']['text'],'original')
        self.assertNotIn('private',json.dumps(payload))
        self.assertEqual(final.final_decision,'ACTION')

    def test_server_override_keeps_final_reason(self):
        rows=[{'user_id':'u','run_id':'r','chunk_id':'D1','text':'valid'}]
        route, final, _=self.run_case(rows, {'decision':'ACTION','reason':'ok','reason_code':'ASSESSMENT_GAP',
                                             'evidence':['D1'],'valid':True},report=None)
        self.assertEqual(route.reason_code,'ASSESSMENT_GAP')
        self.assertEqual((final.final_decision,final.reason_code),('HOLD','AGENT_INCOMPLETE'))

    def test_retrieval_failure_and_escalation_snapshot(self):
        store=Mock(); store.load.side_effect=RuntimeError('offline')
        factory=Mock()
        router=build_service_model_router(enabled=True, factory=factory, price=lambda *_:None, settings=Settings())
        _, final=run_scoped_retrieval(router, {}, owner='u', run_id='r', evidence_store=store,
                                     report_text=None, decisions=cp04)
        self.assertEqual(final.final_decision,'HOLD'); factory.assert_not_called()
        row={'user_id':'u','run_id':'r','chunk_id':'D1','text':'original'}
        payloads=[]
        def make(role):
            def invoke(messages):
                payloads.append(json.loads(messages[1].content)['retrieved_evidence'])
                row['text']='changed'
                return {'decision':'ACTION','reason':'ok' if role else 'conflict',
                        'reason_code':'MATERIAL_CORRECTION','evidence':['D1'],'valid':True}
            return Mock(invoke=invoke)
        router=build_service_model_router(enabled=True, advanced_role='safety', factory=make,
                                         price=lambda *_:None, settings=Settings())
        store=Mock(); store.load.return_value=[row]
        route, final=run_scoped_retrieval(router, {}, owner='u', run_id='r', evidence_store=store,
                                          report_text='보고서 [[D1]]', decisions=cp04)
        self.assertEqual(payloads[0],payloads[1])
        self.assertEqual(payloads[1]['D1']['text'],'original')
        self.assertEqual((route.reason_code,final.reason_code),('MATERIAL_CORRECTION','MATERIAL_CORRECTION'))


if __name__=='__main__': unittest.main()
