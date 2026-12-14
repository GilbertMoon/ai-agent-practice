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


def run(key):
    now=[0.0]; batch=[]; attempts=[]; successes=[]; model_calls=[]; stats=[]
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
            batch[:]=[item]; tick()  # synthetic event ingress
            tick()                 # later poll shares same state
        elif key=='S06': batch[:]=[dict(item,fail='once')]; tick(); tick(); tick()
        elif key=='S07':
            batch[:]=[dict(item,fail='always')]; tick(); tick(); batch.append({'event_id':'E02','version':1}); tick(); tick()
        elif key=='S08':
            batch[:]=[dict(item,fail='once')]; tick(); s=scheduler(); tick(); s=scheduler(); tick()
        elif key=='S09':
            entered=threading.Event(); release=threading.Event(); errors=[]
            def blocking(event):
                entered.set(); release.wait(3); processor(event)
            first=Scheduler(path,lambda:[item],blocking,clock=lambda:now[0],owner='one')
            second=Scheduler(path,lambda:[item],processor,clock=lambda:now[0],owner='two')
            def worker():
                try: stats.append(first.run_once())
                except Exception as exc: errors.append(type(exc).__name__)
            thread=threading.Thread(target=worker,daemon=True); thread.start()
            if not entered.wait(2): raise RuntimeError('worker did not start')
            stats.append(second.run_once()); release.set(); thread.join(3)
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
        return {'id':key,'name':SCENARIOS[key],'attempts':len(attempts),'successes':len(successes),
                'model_calls':len(model_calls),'jobs':jobs,'tick_results':[vars(x) for x in stats], 'matches':ok}


def main(argv=None):
    p=argparse.ArgumentParser(); p.add_argument('--scenario',choices=SCENARIOS); p.add_argument('--list',action='store_true'); p.add_argument('--json',action='store_true'); a=p.parse_args(argv)
    if a.list:
        for k,v in SCENARIOS.items(): print(k,v)
        return 0
    rows=[run(k) for k in ([a.scenario] if a.scenario else SCENARIOS)]
    if a.json: print(json.dumps(rows,ensure_ascii=False))
    else:
        print('가상 시계·합성 이벤트·임시 SQLite 사용. 외부 업무의 exactly-once 실행을 보장하지 않습니다.')
        for r in rows: print(f"{r['id']} {r['name']} | 시도 {r['attempts']} | 성공 {r['successes']} | 모의 모델 {r['model_calls']} | 상태 {r['jobs']} | {'PASS' if r['matches'] else 'FAIL'}")
    return 0 if all(r['matches'] for r in rows) else 1


if __name__=='__main__':
    sys.stdout.reconfigure(encoding='utf-8'); sys.exit(main())
