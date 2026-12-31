"""Synthetic scheduler exercises using a temporary SQLite database."""
import argparse
import json
import sqlite3
import sys
import tempfile
import threading
from pathlib import Path
from scheduler import Scheduler

NAMES=['신규 이벤트 감지','변경 없음','중복 수신','정정 수신','이벤트 기반 수신',
       '일시 장애 재시도','재시도 한도','재시작 복구','복수 Worker','정상 종료와 재개']
SCENARIOS={f'S{i:02}':name for i,name in enumerate(NAMES,1)}
POINTS=['주기적으로 새 사건을 확인합니다. 사용자의 질문을 기다리지 않아도 됩니다.',
        '변경이 없으면 추가 모델 호출을 생략합니다. 호출 비용을 줄일 수 있습니다.',
        '같은 사건의 재수신은 한 번만 처리합니다. 멱등성으로 중복을 막습니다.',
        '정정은 새 버전으로 구분합니다. 각 버전은 독립적으로 처리됩니다.',
        '이벤트 수신은 주기 수집을 기다리지 않습니다. 두 경로는 같은 중복 방지 장부를 씁니다.',
        '일시 오류는 다음 tick에서 다시 시도합니다. 성공과 시도 횟수를 구분합니다.',
        '재시도에는 상한이 있습니다. 실패 작업이 다른 작업을 계속 막지 않게 합니다.',
        '완료 상태는 SQLite에 저장됩니다. 재시작해도 미완료 작업을 다시 처리할 수 있습니다.',
        'Worker는 lease를 얻은 동안 작업합니다. 동일 작업의 동시 처리를 막습니다.',
        '종료 신호는 반복 실행을 멈춥니다. 저장된 상태로 나중에 다시 시작할 수 있습니다.']


def run(key):
    now=[0.0]; batch=[]; attempts=[]; successes=[]; model_calls=[]; stats=[]
    worker_results={}; processed_by=[]
    with tempfile.TemporaryDirectory() as folder:
        path=Path(folder)/'jobs.db'
        def fake_model(item): model_calls.append(item['event_id'])
        def processor(item):
            attempts.append((item['event_id'],item['version']))
            if item.get('fail')=='always' or (item.get('fail')=='once' and attempts.count((item['event_id'],item['version']))==1):
                raise RuntimeError('synthetic')
            fake_model(item); successes.append((item['event_id'],item['version']))
        def scheduler(): return Scheduler(path,lambda:list(batch),processor,clock=lambda:now[0],max_retries=1)
        s=scheduler()
        def tick():
            stats.append(s.run_once()); now[0]+=300
        item={'event_id':'E01','version':1}
        if key=='S01': batch[:]=[item]; tick()
        elif key=='S02': batch[:]=[item]; tick(); tick(); tick()
        elif key=='S03': batch[:]=[item,item,item]; tick(); tick()
        elif key=='S04': batch[:]=[item]; tick(); batch[:]=[{'event_id':'E01','version':2}]; tick(); tick()
        elif key=='S05':
            batch[:]=[item]; stats.append(s.receive_event(item))
            tick()                 # later poll shares same state
        elif key=='S06': batch[:]=[dict(item,fail='once')]; tick(); tick(); tick()
        elif key=='S07':
            batch[:]=[dict(item,fail='always')]; tick(); tick(); batch.append({'event_id':'E02','version':1}); tick(); tick()
        elif key=='S08':
            batch[:]=[dict(item,fail='once')]; tick(); s=scheduler(); tick(); s=scheduler(); tick()
        elif key=='S09':
            entered=threading.Event(); release=threading.Event(); errors=[]
            def blocking(event):
                processed_by.append('Worker A'); entered.set(); release.wait(3); processor(event)
            def other_processor(event):
                processed_by.append('Worker B'); processor(event)
            first=Scheduler(path,lambda:[item],blocking,clock=lambda:now[0],owner='one')
            second=Scheduler(path,lambda:[item],other_processor,clock=lambda:now[0],owner='two')
            def worker():
                try:
                    result=first.run_once(); worker_results['Worker A']=vars(result); stats.append(result)
                except Exception as exc: errors.append(type(exc).__name__)
            thread=threading.Thread(target=worker,daemon=True); thread.start()
            if not entered.wait(2): raise RuntimeError('worker did not start')
            result=second.run_once(); worker_results['Worker B']=vars(result); stats.append(result); release.set(); thread.join(3)
            if thread.is_alive() or errors: raise RuntimeError('worker failure')
        elif key=='S10':
            batch[:]=[item]; stop=threading.Event()
            s.run(interval=.01,stop_event=stop,on_iteration=lambda result:(stats.append(result),stop.set()))
            s=scheduler(); tick()
        else: raise ValueError(key)
        with sqlite3.connect(path) as db:
            jobs=[dict(zip(('event_id','version','state','attempts'),row)) for row in db.execute('SELECT event_id,version,state,attempts FROM scheduler_jobs ORDER BY event_id,version')]
        db.close()
        expected={'S01':(1,1),'S02':(1,1),'S03':(1,1),'S04':(2,2),'S05':(1,1),'S06':(2,1),
                  'S07':(3,1),'S08':(2,1),'S09':(1,1),'S10':(1,1)}
        ok=(len(attempts),len(successes))==expected[key] and len(model_calls)==len(successes)
        if key=='S07': ok=ok and jobs[0]['state']=='failed' and jobs[1]['state']=='done'
        if key=='S09': ok=ok and len(processed_by)==1 and sum(x['processed'] for x in worker_results.values())==1
        return {'id':key,'name':SCENARIOS[key],'attempts':len(attempts),'successes':len(successes),
                'model_calls':len(model_calls),'jobs':jobs,'tick_results':[vars(x) for x in stats], 'matches':ok,
                'worker_results':worker_results,'processed_by':processed_by}


def main(argv=None):
    p=argparse.ArgumentParser(); p.add_argument('--scenario',choices=SCENARIOS); p.add_argument('--list',action='store_true'); p.add_argument('--json',action='store_true'); a=p.parse_args(argv)
    if a.list:
        for k,v in SCENARIOS.items(): print(k,v)
        return 0
    rows=[run(k) for k in ([a.scenario] if a.scenario else SCENARIOS)]
    if a.json: print(json.dumps(rows,ensure_ascii=False))
    else:
        print('가상 시계·합성 이벤트·임시 SQLite 사용. 외부 업무의 exactly-once 실행을 보장하지 않습니다.')
        for r in rows:
            failed=r['attempts']-r['successes']
            retries=sum(max(j['attempts']-1,0) for j in r['jobs'])
            print(f"\n{'='*50}\n{r['id']}. {r['name']}\n[1] 상황 설명\n합성 이벤트와 가상 시계로 {r['name']}을 확인합니다.\n[2] 입력과 가상 시각\n각 tick 간격: 5분\n[3] 스케줄러 처리 과정\n{r['tick_results']}\n[4] 실행 결과 및 저장 상태\n신규 이벤트 {len(r['jobs'])}건 · 처리 시도 {r['attempts']}회 · 성공 {r['successes']}회 · 실패 시도 {failed}회 · 최종 실패 {sum(j['state']=='failed' for j in r['jobs'])}건 · 재시도 {retries}회 · 모의 모델 {r['model_calls']}회\n저장 상태: {r['jobs']}")
            if r['id']=='S02':
                print(f"최초 처리: {r['tick_results'][0]['processed']}건; 이후 추가 처리: {sum(x['processed'] for x in r['tick_results'][1:])}건")
            if r['id']=='S09':
                for name,result in sorted(r['worker_results'].items()):
                    claimed=name in r['processed_by']
                    print(f"{name}: 선점 {'성공' if claimed else '없음'}, 처리 시도 {r['processed_by'].count(name)}회, 완료 {result['processed']}건, 실패 {result['failed']}건")
                print(f"실제 처리 Worker: {', '.join(r['processed_by']) or '없음'}; 이전 token 검증은 별도 테스트입니다.")
            print(f"[5] 핵심 학습 포인트\n{POINTS[int(r['id'][1:])-1]}\n[6] 기대 결과 {'PASS' if r['matches'] else 'FAIL'}")
        print('\nID | 제목 | 신규 | 시도 | 성공 | 실패 시도 | 재시도 | 모의 모델 | 결과')
        for r in rows:
            print(f"{r['id']} | {r['name']} | {len(r['jobs'])} | {r['attempts']} | {r['successes']} | {r['attempts']-r['successes']} | {sum(max(j['attempts']-1,0) for j in r['jobs'])} | {r['model_calls']} | {'PASS' if r['matches'] else 'FAIL'}")
        print(f"통과 {sum(r['matches'] for r in rows)}건 / 실패 {sum(not r['matches'] for r in rows)}건")
    return 0 if all(r['matches'] for r in rows) else 1


if __name__=='__main__':
    sys.stdout.reconfigure(encoding='utf-8'); sys.exit(main())
