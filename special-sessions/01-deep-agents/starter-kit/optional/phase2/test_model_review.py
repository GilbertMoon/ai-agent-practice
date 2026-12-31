import json
import threading
import unittest
from unittest.mock import Mock
from model_adapter import build_service_model_router


class Settings:
    chat_model = 'small'
    def role_model(self, role): return 'large' if role == 'safety' else 'small'


class ReviewTests(unittest.TestCase):
    def router(self, factory):
        return build_service_model_router(enabled=True, advanced_role='safety', factory=factory,
                                          price=lambda *_: .5, settings=Settings())

    def test_timeout_attempt_recorded(self):
        result = self.router(lambda _: Mock(invoke=Mock(side_effect=TimeoutError('secret')))).route({'source':'D1'}, ['D1'])
        self.assertEqual(result.decision, 'HOLD')
        self.assertEqual(len(result.calls), 1)
        self.assertEqual(result.calls[0].error_type, 'TimeoutError')
        self.assertIsNone(result.total_cost)

    def test_missing_required_fields_hold(self):
        response = {'decision':'ACTION', 'evidence':['D1']}
        result = self.router(lambda _: Mock(invoke=Mock(return_value=response))).route({'source':'D1'}, ['D1'])
        self.assertEqual(result.decision, 'HOLD')

    def test_concurrent_records_are_isolated(self):
        barrier=threading.Barrier(2)
        class Model:
            model_name='fake'
            def invoke(self, messages):
                from langchain_core.messages import HumanMessage
                selftest = isinstance(messages[1], HumanMessage)
                if not selftest: raise TypeError('message contract')
                event=json.loads(messages[1].content)['event']
                barrier.wait(timeout=3)
                return {'decision':'ACTION','reason':'ok','evidence':[event['source']],'valid':True}
        router=self.router(lambda _:Model())
        results={}
        threads=[threading.Thread(target=lambda key=k: results.update({key:router.route({'source':key},[key])})) for k in ('A','B')]
        for t in threads: t.start()
        for t in threads: t.join(5)
        for key in ('A','B'):
            self.assertEqual(results[key].decision,'ACTION')
            self.assertEqual(results[key].evidence,(key,))
            self.assertEqual(len(results[key].calls),1)

    def test_langchain_base_chat_model_contract(self):
        from langchain_core.language_models.fake_chat_models import FakeListChatModel
        from langchain_core.messages import SystemMessage, HumanMessage
        model=FakeListChatModel(responses=[json.dumps({'decision':'ACTION','reason':'ok','evidence':['D1'],'valid':True})])
        original=model.invoke
        def call(messages):
            self.assertIsInstance(messages[0],SystemMessage)
            self.assertIsInstance(messages[1],HumanMessage)
            self.assertEqual(json.loads(messages[1].content)['retrieved_ids'],['D1'])
            return original(messages)
        wrapper=Mock(); wrapper.invoke.side_effect=call; wrapper.model_name='fake'
        result=self.router(lambda _:wrapper).route({'source':'D1'},['D1'])
        self.assertEqual(result.decision,'ACTION')

    def test_factory_failure_and_advanced_timeout(self):
        def broken(_): raise ValueError('private')
        result=self.router(broken).route({'source':'D1'},['D1'])
        self.assertFalse(result.calls[0].attempted)
        self.assertEqual(result.calls[0].error_type,'ValueError')
        self.assertIsNone(result.total_cost)
        first={'decision':'ACTION','reason':'conflict','evidence':['D1'],'valid':True}
        def factory(role):
            return Mock(invoke=Mock(side_effect=TimeoutError('secret'))) if role else Mock(invoke=Mock(return_value=first))
        result=self.router(factory).route({'source':'D1'},['D1'])
        self.assertEqual((result.decision,len(result.calls)),('HOLD',2))
        self.assertEqual(result.calls[1].error_type,'TimeoutError')
        self.assertIsNone(result.total_cost)


if __name__ == '__main__': unittest.main()
