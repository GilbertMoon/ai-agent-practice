import json
import sys
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'backend'))
from langchain_core.messages import AIMessage
from app import config, pricing, runs
from model_adapter import build_service_model_router
from server_decision_adapter import RunContextEvidenceStore, run_scoped_retrieval
from test_server_decision_adapter import cp04


class FactoryIntegrationTests(unittest.TestCase):
    def test_actual_factory_role_selection_and_cost(self):
        values={'CHAT_MODEL':'gpt-6-luna','OPENAI_API_KEY':'test-only',
                'SS01_COORDINATOR_MODEL':'gpt-6-luna','SS01_RESEARCH_MODEL':'gpt-6.2-sol',
                'SS01_SAFETY_MODEL':'gpt-6.3-astra'}
        created=[]
        class Provider:
            def __init__(self, **kwargs): self.model_name=kwargs['model']; created.append(self.model_name)
            def invoke(self, messages):
                reason='conflict' if self.model_name=='gpt-6-luna' else 'ok'
                return AIMessage(content=json.dumps({'decision':'ACTION','reason':reason,'reason_code':'ASSESSMENT_GAP',
                    'evidence':['D1'],'valid':True}), response_metadata={'model_name':self.model_name},
                    usage_metadata={'input_tokens':100,'output_tokens':50,'total_tokens':150})
        with patch.object(config, '_load_env', return_value=values), patch.object(runs, '_sequential_tools_chat_cls', return_value=Provider):
            config.get_settings.cache_clear()
            try:
                settings=config.get_settings()
                self.assertEqual([runs.default_model(role).model_name for role in (None,'coordinator','research','safety')],
                                 ['gpt-6-luna','gpt-6-luna','gpt-6.2-sol','gpt-6.3-astra'])
                created.clear()
                router=build_service_model_router(enabled=True, advanced_role='research')
                route=router.route({'source':'D1'},['D1'])
                self.assertEqual(created,['gpt-6-luna','gpt-6.2-sol'])
                self.assertEqual(route.decision,'ACTION')
                self.assertEqual(route.total_cost, sum(pricing.call_cost(m,100,50) for m in created))
            finally: config.get_settings.cache_clear()


class ConcurrentIntegrationTests(unittest.TestCase):
    def test_scenarios(self):
        class Settings:
            chat_model='small'
            def role_model(self, role): return 'large' if role=='safety' else 'small'
        scenarios=[('normal','normal'),('normal','escalate'),('normal','timeout'),('escalate','timeout'),
                   ('escalate','escalate'),('empty','normal'),('factory','normal'),('highfail','escalate'),
                   ('sameid','sameid'),('samerun','samerun')]
        for left,right in scenarios:
            with self.subTest(left=left,right=right):
                barrier=threading.Barrier(2,timeout=3)
                local=threading.local()
                class Provider:
                    def __init__(self, role): self.role=role; self.model_name='large' if role else 'small'
                    def invoke(self, messages):
                        data=json.loads(messages[1].content); event=data['event']; mode=event['mode']
                        if self.role is None: barrier.wait()
                        if mode=='timeout' or (mode=='highfail' and self.role): raise TimeoutError('synthetic')
                        reason='conflict' if mode in ('escalate','highfail') and self.role is None else 'ok'
                        eid=next(iter(data['retrieved_evidence']))
                        return AIMessage(content=json.dumps({'decision':'ACTION','reason':reason,'reason_code':'ASSESSMENT_GAP',
                            'evidence':[eid],'valid':True}),response_metadata={'model_name':self.model_name},
                            usage_metadata={'input_tokens':event['tokens'],'output_tokens':1,'total_tokens':event['tokens']+1})
                def factory(role):
                    if getattr(local, 'mode', None)=='factory': raise RuntimeError('factory failure')
                    return Provider(role)
                router=build_service_model_router(enabled=True,advanced_role='safety',factory=factory,
                    price=lambda model,i,o: i/1000,settings=Settings())
                # The peer still runs when one request fails before invoke.
                if left in ('empty','factory'):
                    barrier=threading.Barrier(1,timeout=3)
                def task(mode,index):
                    local.mode=mode
                    user='same' if mode=='samerun' else f'user{index}'
                    eid='shared' if mode in ('sameid','samerun') else f'D{index}'
                    context=SimpleNamespace(user_id=user,run_id=f'run{index}',retrieved={eid:{'text':f'private{index}'}})
                    event={'mode':mode,'tokens':10+index,'user_profile':{'owner':user}}
                    if mode=='empty': context.retrieved={}
                    store=RunContextEvidenceStore(context)
                    return run_scoped_retrieval(router,event,owner=user,run_id=context.run_id,evidence_store=store,
                                                report_text=f'보고서 [[{eid}]]',decisions=cp04)
                with ThreadPoolExecutor(max_workers=2) as pool:
                    futures=[pool.submit(task,left,0),pool.submit(task,right,1)]
                    results=[f.result(timeout=6) for f in futures]
                for index,(mode,(route,final)) in enumerate(zip((left,right),results)):
                    expected='HOLD' if mode in ('empty','factory','timeout','highfail') else 'ACTION'
                    self.assertEqual(final.final_decision,expected)
                    self.assertEqual(len(route.calls), 0 if mode=='empty' else 2 if mode in ('escalate','highfail') else 1)
                    if mode=='factory': self.assertFalse(route.calls[0].attempted)
                    if route.calls and route.calls[0].status=='success':
                        self.assertEqual(route.calls[0].input_tokens,10+index)
                        self.assertEqual(route.reason_code,'ASSESSMENT_GAP' if expected=='ACTION' else None)


if __name__=='__main__': unittest.main()
