"""Seven offline examples using the cp04 server rules and synthetic models."""
import argparse
import importlib.util
import json
import sys
from pathlib import Path
from types import SimpleNamespace

KIT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(KIT / 'backend'))
from app.pricing import call_cost
from langchain_core.messages import AIMessage
from model_adapter import build_service_model_router
from server_decision_adapter import RunContextEvidenceStore, run_scoped_retrieval

spec=importlib.util.spec_from_file_location('ss01_demo_cp04', KIT/'checkpoints/cp04/backend/app/decisions.py')
decisions=importlib.util.module_from_spec(spec)
sys.modules[spec.name]=decisions
spec.loader.exec_module(decisions)

SCENARIOS={
    'D01':('정상 위험 정보','normal','ACTION',1),
    'D02':('검색 근거 없음','empty','HOLD',0),
    'D03':('판단 충돌과 승격','conflict','ACTION',2),
    'D04':('보고서 누락','no_report','HOLD',1),
    'D05':('허위 인용','bad_citation','HOLD',1),
    'D06':('모델 시간 초과','timeout','HOLD',1),
    'D07':('이미 해결된 사건','silent','SILENT',1),
}


class Settings:
    chat_model='gpt-6-luna'
    def role_model(self, role): return 'gpt-6.2-sol' if role=='safety' else self.chat_model


class FakeProvider:
    def __init__(self, role): self.model_name='gpt-6.2-sol' if role=='safety' else 'gpt-6-luna'
    def invoke(self, messages):
        data=json.loads(messages[1].content); mode=data['event']['mode']
        if mode=='timeout': raise TimeoutError('synthetic')
        reason='conflict' if mode=='conflict' and self.model_name=='gpt-6-luna' else 'ok'
        decision='SILENT' if mode=='silent' else 'ACTION'
        code='ALREADY_RESOLVED' if decision=='SILENT' else 'RELEVANT_NEW_RISK'
        return AIMessage(content=json.dumps({'decision':decision,'reason':reason,'reason_code':code,
            'evidence':['D1'],'valid':True}),response_metadata={'model_name':self.model_name},
            usage_metadata={'input_tokens':100,'output_tokens':50,'total_tokens':150})


def run_scenario(scenario):
    name,mode,expected,calls=SCENARIOS[scenario]
    evidence={} if mode=='empty' else {'D1':{'text':'합성 안전 지침','title':'교육용 문서','page':1}}
    ctx=SimpleNamespace(user_id='demo',run_id=scenario,retrieved=evidence)
    router=build_service_model_router(enabled=True,advanced_role='safety',factory=FakeProvider,price=call_cost,settings=Settings())
    report=None if mode=='no_report' else '보고서 [[missing]]' if mode=='bad_citation' else '보고서 [[D1]]'
    route,final=run_scoped_retrieval(router,{'event_id':scenario,'mode':mode},owner='demo',run_id=scenario,
        evidence_store=RunContextEvidenceStore(ctx),report_text=report,decisions=decisions)
    return {'id':scenario,'name':name,'evidence_ids':list(evidence),'proposed':route.decision,
        'final':final.final_decision,'reason_code':final.reason_code,'overrides':list(final.overrides),
        'approval':final.requires_approval,'calls':[vars(c) for c in route.calls],
        'cost':route.total_cost,'matches':final.final_decision==expected and final.model_calls==calls and final.requires_approval==(expected=='ACTION')}


def main(argv=None):
    parser=argparse.ArgumentParser(description='합성 모델과 cp04 서버 규칙으로 실행하는 오프라인 실습')
    parser.add_argument('--scenario',choices=SCENARIOS)
    parser.add_argument('--list',action='store_true')
    parser.add_argument('--json',action='store_true')
    args=parser.parse_args(argv)
    if args.list:
        for key,(name,*_) in SCENARIOS.items(): print(key,name)
        return 0
    results=[run_scenario(key) for key in ([args.scenario] if args.scenario else SCENARIOS)]
    if args.json:
        print(json.dumps(results,ensure_ascii=False))
    else:
        print('합성 데이터·모의 모델 사용; 비용은 추정치이며 실제 청구 금액이 아닙니다.')
        for row in results:
            small=sum(c['tier']=='lightweight' and c['attempted'] for c in row['calls'])
            large=sum(c['tier']=='advanced' and c['attempted'] for c in row['calls'])
            print(f"{row['id']} {row['name']} | 근거 {row['evidence_ids']} | 모델 {[c['model'] for c in row['calls']]} | 경량 {small} 상위 {large} | 토큰 {[(c['input_tokens'],c['output_tokens']) for c in row['calls']]} | 제안 {row['proposed']} → 서버 {row['final']} | 승인 {row['approval']} | 사유 {row['reason_code']} | 변경 {row['overrides']} | 비용 {row['cost'] if row['cost'] is not None else 'N/A'} | 일치 {row['matches']}")
        calls=[c for row in results for c in row['calls'] if c['attempted']]
        print(f"사건 {len(results)}건, 호출 {len(calls)}회 (경량 {sum(c['tier']=='lightweight' for c in calls)}, 상위 {sum(c['tier']=='advanced' for c in calls)}), 호출 생략 {sum(not r['calls'] for r in results)}건")
        print(f"ACTION {sum(r['final']=='ACTION' for r in results)}, HOLD {sum(r['final']=='HOLD' for r in results)}, SILENT {sum(r['final']=='SILENT' for r in results)}, 측정 가능한 추정 비용 {sum(c['cost'] for c in calls if c['cost'] is not None):.6f}, 미측정 사건 {sum(r['cost'] is None for r in results)}건")
    return 0 if all(row['matches'] for row in results) else 1


if __name__=='__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    sys.exit(main())
