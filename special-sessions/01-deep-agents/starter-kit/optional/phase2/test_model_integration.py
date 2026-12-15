import unittest
from unittest.mock import Mock
from model_adapter import build_service_model_router
from server_decision_adapter import route_and_finalize
from test_server_decision_adapter import cp04


class Settings:
    chat_model='small'
    def role_model(self, role): return 'large' if role=='safety' else 'small'


class IntegrationTests(unittest.TestCase):
    def router(self, reason='ok'):
        factory=Mock(return_value=Mock(invoke=Mock(return_value={
            'decision':'ACTION','reason':reason,'evidence':['D1'],'valid':True})))
        return build_service_model_router(enabled=True, factory=factory, price=lambda *_:None,
                                          settings=Settings()), factory

    def test_route_through_real_cp04(self):
        router, factory=self.router()
        route, final=route_and_finalize(router, {'event_id':'E1','source':'untrusted'},
                                        {'D1':{'text':'document'}}, '보고서 [[D1]]', decisions=cp04)
        self.assertEqual((route.decision,final.final_decision,final.requires_approval,final.model_calls),
                         ('ACTION','ACTION',True,1))
        payload=factory.return_value.invoke.call_args.args[0][1].content
        self.assertIn('document',payload)
        self.assertNotIn('untrusted',payload)

    def test_empty_and_invalid_trusted_evidence_zero_calls(self):
        router, factory=self.router()
        route, final=route_and_finalize(router, {'source':'D1'}, {'D1':{'text':' '}}, None, decisions=cp04)
        self.assertEqual((route.decision,final.final_decision,final.model_calls),('HOLD','HOLD',0))
        factory.assert_not_called()

    def test_server_rejects_hallucinated_report(self):
        router, _=self.router()
        route, final=route_and_finalize(router, {}, {'D1':{'text':'document'}},
                                        '보고서 [[other]]', decisions=cp04)
        self.assertEqual((route.decision, final.final_decision),('ACTION','HOLD'))
        self.assertTrue(final.overrides)


if __name__=='__main__': unittest.main()
