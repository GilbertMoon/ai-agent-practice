import json
import socket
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


class OfflineTest(unittest.TestCase):
    def setUp(self):
        self.network = patch.object(socket.socket, 'connect', side_effect=AssertionError('network blocked'))
        self.network.start()
        self.addCleanup(self.network.stop)

    def test_network_block(self):
        with socket.socket() as sock:
            with self.assertRaisesRegex(AssertionError, 'network blocked'):
                sock.connect(('example.invalid', 443))


class FactoryIntegrationTests(OfflineTest):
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

    def test_factory_failure_boundaries(self):
        values={'CHAT_MODEL':'gpt-6-luna','OPENAI_API_KEY':'test-only', 'SS01_RESEARCH_MODEL':'gpt-6.2-sol'}
        for mode in ('normal','same','factory','timeout','advanced_timeout','no_usage','escalate'):
            with self.subTest(mode=mode):
                made=[]
                class Provider:
                    def __init__(self, **kwargs):
                        self.model_name=kwargs['model']; made.append(self.model_name)
                        if mode=='factory': raise RuntimeError('synthetic')
                    def invoke(self, messages):
                        if mode=='timeout' or (mode=='advanced_timeout' and self.model_name=='gpt-6.2-sol'):
                            raise TimeoutError('synthetic')
                        reason='conflict' if mode in ('same','advanced_timeout','escalate') and self.model_name=='gpt-6-luna' else 'ok'
                        content=json.dumps({'decision':'ACTION','reason':reason,'evidence':['D1'],'valid':True})
                        usage=None if mode=='no_usage' else {'input_tokens':100,'output_tokens':50,'total_tokens':150}
                        return AIMessage(content=content,response_metadata={'model_name':self.model_name},usage_metadata=usage)
                with patch.object(config,'_load_env',return_value=values), patch.object(runs,'_sequential_tools_chat_cls',return_value=Provider):
                    config.get_settings.cache_clear()
                    try:
                        self.assertIsNone(build_service_model_router())
                        self.assertEqual(made,[])
                        router=build_service_model_router(enabled=True,advanced_role='coordinator' if mode=='same' else 'research')
                        route=router.route({'source':'D1'},['D1'])
                        if mode=='factory':
                            self.assertEqual((route.decision,len(route.calls),route.calls[0].attempted,route.calls[0].status),('HOLD',1,False,'factory_error'))
                            self.assertIsNone(route.total_cost)
                        elif mode in ('timeout','advanced_timeout'):
                            self.assertEqual(route.decision,'HOLD')
                            self.assertEqual(len(route.calls),2 if mode=='advanced_timeout' else 1)
                            self.assertEqual(route.calls[-1].error_type,'TimeoutError')
                            self.assertTrue(route.calls[-1].attempted)
                            self.assertGreaterEqual(route.calls[-1].latency_ms,0)
                            self.assertIsNone(route.total_cost)
                            if mode=='advanced_timeout': self.assertEqual(route.calls[0].cost,pricing.call_cost('gpt-6-luna',100,50))
                        elif mode=='no_usage':
                            self.assertIsNone(route.calls[0].input_tokens); self.assertIsNone(route.total_cost)
                        elif mode=='same': self.assertEqual((len(made),route.decision),(1,'HOLD'))
                        elif mode=='normal': self.assertEqual((len(made),route.decision),(1,'ACTION'))
                        else:
                            self.assertEqual(made,['gpt-6-luna','gpt-6.2-sol'])
                            self.assertEqual([(c.input_tokens,c.output_tokens) for c in route.calls],[(100,50),(100,50)])
                            self.assertEqual(route.total_cost,sum(pricing.call_cost(n,100,50) for n in made))
                    finally: config.get_settings.cache_clear()


class ConcurrentIntegrationTests(OfflineTest):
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
                start_barrier=threading.Barrier(2,timeout=3)
                payloads={0:[],1:[]}
                payload_lock=threading.Lock()
                local=threading.local()
                class Provider:
                    def __init__(self, role): self.role=role; self.model_name='large' if role else 'small'
                    def invoke(self, messages):
                        data=json.loads(messages[1].content); event=data['event']; mode=event['mode']
                        with payload_lock: payloads[event['index']].append(data)
                        if self.role is None and not event.get('reuse'): barrier.wait()
                        if mode=='timeout' or (mode=='highfail' and self.role): raise TimeoutError('synthetic')
                        reason='conflict' if mode in ('escalate','highfail') and self.role is None else 'ok'
                        eid=next(iter(data['retrieved_evidence']))
                        code='ASSESSMENT_GAP' if event['index']==0 else 'MATERIAL_CORRECTION'
                        return AIMessage(content=json.dumps({'decision':'ACTION','reason':reason,'reason_code':code,
                            'evidence':[eid],'valid':True}),response_metadata={'model_name':self.model_name},
                            usage_metadata={'input_tokens':event['tokens'],'output_tokens':event['output'],'total_tokens':event['tokens']+event['output']})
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
                    event={'mode':mode,'index':index,'tokens':101 if index==0 else 202,'output':11 if index==0 else 22,'user_profile':{'owner':user}}
                    if mode=='empty': context.retrieved={}
                    store=RunContextEvidenceStore(context)
                    start_barrier.wait()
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
                        self.assertEqual(route.calls[0].input_tokens,101 if index==0 else 202)
                        self.assertEqual(route.calls[0].output_tokens,11 if index==0 else 22)
                        self.assertEqual(route.calls[0].cost,(101 if index==0 else 202)/1000)
                        self.assertEqual(route.reason_code,('ASSESSMENT_GAP' if index==0 else 'MATERIAL_CORRECTION') if expected=='ACTION' else None)
                    self.assertEqual(final.requires_approval,expected=='ACTION')
                    self.assertEqual(final.model_calls,sum(c.attempted for c in route.calls))
                    for data in payloads[index]:
                        eid='shared' if mode in ('sameid','samerun') else f'D{index}'
                        self.assertEqual(data['retrieved_ids'],[eid])
                        self.assertEqual(data['retrieved_evidence'][eid]['text'],f'private{index}')
                        self.assertNotIn(f'private{1-index}',json.dumps(data))
                        self.assertEqual(data['user_profile']['owner'],'same' if mode=='samerun' else f'user{index}')
                    if expected=='ACTION':
                        self.assertEqual(final.reason_code,'ASSESSMENT_GAP' if index==0 else 'MATERIAL_CORRECTION')
                        self.assertEqual(route.total_cost,sum(c.cost for c in route.calls))
                    for n, call in enumerate(route.calls):
                        self.assertEqual(call.tier, 'lightweight' if n == 0 else 'advanced')
                        self.assertEqual(call.model, 'unknown' if mode == 'factory' else 'small' if n == 0 else 'large')
                        self.assertEqual(call.attempted, mode != 'factory')
                        self.assertEqual(call.status, 'factory_error' if mode == 'factory' else 'error' if mode == 'timeout' or (mode == 'highfail' and n == 1) else 'success')
                local.mode='normal'
                ctx=SimpleNamespace(user_id='reuse',run_id='fresh',retrieved={'fresh':{'text':'fresh body'}})
                route,final=run_scoped_retrieval(router,{'mode':'normal','index':0,'tokens':101,'output':11,'reuse':True,'user_profile':{'owner':'reuse'}},
                    owner='reuse',run_id='fresh',evidence_store=RunContextEvidenceStore(ctx),report_text='보고서 [[fresh]]',decisions=cp04)
                self.assertEqual((final.final_decision,final.requires_approval,len(route.calls)),('ACTION',True,1))
                self.assertEqual((route.calls[0].model,route.calls[0].input_tokens,route.total_cost),('small',101,.101))
                self.assertEqual((route.evidence,route.reason_code),(('fresh',),'ASSESSMENT_GAP'))
                self.assertEqual(payloads[0][-1]['user_profile'],{'owner':'reuse'})
                self.assertEqual(payloads[0][-1]['retrieved_evidence']['fresh']['text'],'fresh body')


if __name__=='__main__': unittest.main()
