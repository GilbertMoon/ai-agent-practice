"""가상 시계와 임시 SQLite를 사용하는 알림 선택 실습."""
import argparse
import copy
import json
import sys
import tempfile
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from zoneinfo import ZoneInfo

from notification_adapter import ApprovalReader, NotificationService
from notification_policy import NotificationPolicy
from server_decision_adapter import ServerDecision

NAMES=['긴급 위험 즉시 알림','일반 승인 요청 묶음','빈 브리핑','중복 전달 방지','승인 만료',
       '정정 이벤트','HOLD 및 SILENT','사용자별 격리','서버 판단 변경','승인 상태 변경과 장애 복구']
SCENARIOS={f'N{i:02}':name for i,name in enumerate(NAMES,1)}
POINTS=[
 '긴급 사건은 담당자에게 바로 알립니다. 알림을 받아도 승인은 사람이 결정합니다.',
 '일반 요청은 예약 시간에 묶어 전달합니다. 여러 건을 한 번에 검토해 업무 중단을 줄입니다.',
 '새 전달 대상이 없으면 브리핑을 만들지 않습니다. 빈 메시지로 담당자를 방해하지 않습니다.',
 '같은 사건을 반복 처리해도 한 번만 기록합니다. 이를 멱등성이라고 합니다.',
 '승인 요청에는 유효기간이 있습니다. 만료된 요청은 전달하지 않습니다.',
 '정정이 오면 최신 버전만 검토합니다. 이전 버전의 알림은 제외합니다.',
 'HOLD는 근거가 부족해 판단을 보류한 상태입니다. SILENT는 전달이 불필요한 상태입니다.',
 '담당자별 사건과 승인 참조를 나누어 보관합니다. 다른 담당자의 기록이 섞이면 안 됩니다.',
 '모델의 제안은 서버의 최종 판단이 아닙니다. 서버가 보고서와 근거를 검증해 보류할 수 있습니다.',
 '전달 직전에 승인 상태를 다시 확인합니다. 일시적 조회 장애는 복구 후 재시도합니다.'
]


def run_scenario(key):
    at=datetime(2026,1,1,13,tzinfo=ZoneInfo('Asia/Seoul')).timestamp()
    with tempfile.TemporaryDirectory() as folder:
        policy=NotificationPolicy(Path(folder)/'demo.sqlite')
        approvals={}; fail=[False]
        def lookup(owner,event,version):
            if fail[0]: raise TimeoutError('synthetic')
            return approvals.get((owner,event,version))
        def validity(owner,aid):
            row=next((v for v in approvals.values() if v['user_id']==owner and v['approval_id']==aid),None)
            return {'ok':bool(row and row['status']=='PENDING_APPROVAL'), 'status':row['status'] if row else 'MISSING'}
        service=NotificationService(policy,ApprovalReader(lookup,SimpleNamespace(check=validity)))
        action=ServerDecision('ACTION','ACTION','RELEVANT_NEW_RISK',(),True,('D1',),1,0)
        decisions_seen=[]
        def add(owner,event,version=1,urgent=False,expires=None,decision=action):
            decisions_seen.append(decision.final_decision)
            if decision.final_decision=='ACTION' and decision.requires_approval:
                approvals[(owner,event,version)]={'user_id':owner,'event_id':event,'event_version':version,
                                                 'approval_id':f'{owner}-{event}-{version}','status':'PENDING_APPROVAL'}
            return service.register(owner,event,version,decision,urgent=urgent,expires_at=expires or at+3600,registered_at=at-10800)
        immediate=[]; briefings=[]; steps=[]
        def tick(t):
            instant,groups=service.tick(t); immediate.extend(instant); briefings.extend(groups)
            steps.append({'time':datetime.fromtimestamp(t,ZoneInfo('Asia/Seoul')).strftime('%H:%M'),
                          'immediate':len(instant),'briefings':len(groups)})
        try:
            if key=='N01': add('A','E1',urgent=True); before=copy.deepcopy(approvals); tick(at-60); tick(at)
            elif key=='N02':
                for event in ('E1','E2','E3'): add('A',event)
                before=copy.deepcopy(approvals); tick(at-10800); tick(at-60); tick(at)
            elif key=='N03': before=copy.deepcopy(approvals); tick(at)
            elif key=='N04':
                add('A','E1'); service.register('A','E1',1,action,urgent=False,expires_at=at+3600,registered_at=at-60)
                before=copy.deepcopy(approvals); tick(at); tick(at)
            elif key=='N05': add('A','E1',expires=at); before=copy.deepcopy(approvals); tick(at)
            elif key=='N06': add('A','E1',1); add('A','E1',2); before=copy.deepcopy(approvals); tick(at)
            elif key=='N07':
                add('A','E1',decision=ServerDecision('HOLD','HOLD','NO_EVIDENCE',(),False,(),0,0))
                add('A','E2',decision=ServerDecision('SILENT','SILENT','NOT_RELEVANT',(),False,(),0,0))
                before=copy.deepcopy(approvals); tick(at)
            elif key=='N08': add('A','E1'); add('B','E2'); before=copy.deepcopy(approvals); tick(at)
            elif key=='N09':
                from demo_model_routing import run_scenario as run_model
                model=run_model('D04'); before=copy.deepcopy(approvals)
                result=ServerDecision(model['proposed'],model['final'],model['reason_code'],tuple(model['overrides']),
                                      model['approval'],(),1,model['cost'])
                decisions_seen.append(result.final_decision)
                service.register('A','E1',1,result,urgent=False,expires_at=at+3600,registered_at=at-60); tick(at)
            elif key=='N10':
                add('A','rejected'); add('A','retry'); approvals[('A','rejected',1)]['status']='REJECTED'
                before=copy.deepcopy(approvals); fail[0]=True; tick(at); fail[0]=False; tick(at); tick(at)
            else: raise ValueError(key)
            outbox=[dict(row) for row in policy.db.execute('SELECT * FROM notification_outbox ORDER BY owner,event_id')]
            counts={'N01':(1,0,1),'N02':(0,1,3),'N03':(0,0,0),'N04':(0,1,1),'N05':(0,0,0),
                    'N06':(0,1,1),'N07':(0,0,0),'N08':(0,2,2),'N09':(0,0,0),'N10':(0,1,1)}
            count=(len(immediate),len(briefings),len(outbox))
            match=count==counts[key] and approvals==before
            if key=='N06': match=match and outbox[0]['version']==2
            if key=='N07': match=match and not approvals and decisions_seen==['HOLD','SILENT']
            if key=='N08': match=match and [(x['owner'],x['approval_id']) for x in outbox]==[('A','A-E1-1'),('B','B-E2-1')]
            if key=='N09': match=match and model['proposed']=='ACTION' and model['final']=='HOLD' and not approvals
            if key=='N10': match=match and outbox[0]['event_id']=='retry' and steps[0]['briefings']==0
            return {'id':key,'name':SCENARIOS[key],'steps':steps,'instant':len(immediate),
                    'briefings':len(briefings),'items':len(outbox),'outbox':outbox,
                    'approval_unchanged':approvals==before,'matches':match,
                    'decisions':decisions_seen,'approval_count':len(approvals),
                    'approval_statuses':sorted({a['status'] for a in approvals.values()})}
        finally: policy.close()


def main(argv=None):
    p=argparse.ArgumentParser(description='모의 알림함과 가상 시계 실습')
    p.add_argument('--scenario',choices=SCENARIOS); p.add_argument('--list',action='store_true'); p.add_argument('--json',action='store_true')
    a=p.parse_args(argv)
    if a.list:
        for k,v in SCENARIOS.items(): print(k,v)
        return 0
    rows=[run_scenario(k) for k in ([a.scenario] if a.scenario else SCENARIOS)]
    if a.json: print(json.dumps(rows,ensure_ascii=False))
    else:
        print('합성 승인과 가상 시계 사용. Mock Outbox 기록이며 실제 외부 발송이 아닙니다.')
        for r in rows:
            print('\n'+'='*50)
            print(f"{r['id']}. {r['name']}\n[1] 상황 설명\n{r['name']} 사례를 합성 데이터로 처리합니다.")
            print(f"[2] 서버 판단\n최종 판단: {', '.join(r['decisions']) if r['decisions'] else '대상 없음'}\n승인 상태: {', '.join(r['approval_statuses']) if r['approval_statuses'] else '승인 요청 없음'}")
            print('[3] 시간에 따른 처리')
            for step in r['steps']: print(f"{step['time']}  즉시 {step['immediate']}건, 브리핑 {step['briefings']}건")
            print(f"[4] 실행 결과\n즉시 알림 {r['instant']}건, 정기 브리핑 {r['briefings']}건, 포함 이벤트 {r['items']}건\n승인 상태 변경: {'없음' if r['approval_unchanged'] else '있음'}\n기대 결과: {'PASS' if r['matches'] else 'FAIL'}")
            print('[5] 핵심 학습 포인트\n'+POINTS[int(r['id'][1:])-1])
        if not a.scenario:
            print('\nID | 시나리오 | 즉시 | 브리핑 | 이벤트 | 승인 변경 | 결과')
            for r in rows: print(f"{r['id']} | {r['name']} | {r['instant']} | {r['briefings']} | {r['items']} | {'없음' if r['approval_unchanged'] else '있음'} | {'PASS' if r['matches'] else 'FAIL'}")
            print(f"통과 {sum(r['matches'] for r in rows)}건 / 실패 {sum(not r['matches'] for r in rows)}건")
    return 0 if all(r['matches'] for r in rows) else 1


if __name__=='__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    sys.exit(main())
