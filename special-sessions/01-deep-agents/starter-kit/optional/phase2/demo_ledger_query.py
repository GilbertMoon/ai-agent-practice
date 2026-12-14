"""Synthetic read-only ledger examples; no external services."""
import argparse
import json
import sqlite3
import sys
import tempfile
from pathlib import Path
from ledger_readonly import ReadOnlyLedger

SCENARIOS={
 'L01':('오늘 신규 위험','오늘 새로 접수된 사건'), 'L02':('변경 사건','어제 대비 변경된 사건'),
 'L03':('승인 대기','미승인 목록'), 'L04':('판단 이유','E01을 위험으로 판단한 이유'),
 'L05':('정정 이력','E01의 정정 전후 내용을 비교해 주세요'), 'L06':('기록 없음','E99 판단 이유'),
 'L07':('담당자 격리','B99 판단 이유'), 'L08':('승인 상태','아직 승인하지 않은 사건을 보여 주세요'),
 'L09':('변경 요청 차단','E01 사건을 승인해 주세요'), 'L10':('조회 무결성','오늘 새로 접수된 사건')}


def fixture(path):
    db=sqlite3.connect(path)
    db.executescript('''CREATE TABLE ledger(owner TEXT,id TEXT,version INTEGER,received INTEGER,source TEXT,decision TEXT,reason TEXT,evidence_id TEXT,expires INTEGER,PRIMARY KEY(owner,id,version));
    CREATE TABLE approvals(owner TEXT,event_id TEXT,version INTEGER,status TEXT,expires INTEGER);
    CREATE TABLE outbox(owner TEXT,event_id TEXT);''')
    rows=[('A','E01',1,100,'문서 1쪽','ACTION','기존 위험','D1',3000),('A','E01',2,1450,'문서 2쪽','ACTION','정정 위험','D2',3000),
          ('A','E02',1,1451,'문서 3쪽','ACTION','신규 위험','D3',3000),('A','E03',1,1452,'문서 4쪽','ACTION','승인 완료','D4',3000),
          ('A','E04',1,1453,'문서 5쪽','ACTION','거절','D5',3000),('A','E05',1,1454,'문서 6쪽','HOLD','근거 부족','D6',3000),
          ('A','E06',1,120,'문서 7쪽','ACTION','만료','D7',1500),('A','E07',1,121,'문서 8쪽','SILENT','무관','D8',3000),
          ('B','E01',1,1455,'비공개 문서','ACTION','다른 담당자','DB',3000),('B','B99',1,1456,'비공개 문서','ACTION','다른 사건','DB2',3000)]
    db.executemany('INSERT INTO ledger VALUES(?,?,?,?,?,?,?,?,?)',rows)
    db.executemany('INSERT INTO approvals VALUES(?,?,?,?,?)',[('A','E01',2,'PENDING_APPROVAL',3000),('A','E02',1,'PENDING_APPROVAL',3000),('A','E03',1,'APPROVED',3000),('A','E04',1,'REJECTED',3000),('A','E06',1,'PENDING_APPROVAL',1500)])
    db.commit(); db.close()


def run(key,question=None):
    title,default=SCENARIOS[key]; question=question or default
    with tempfile.TemporaryDirectory() as folder:
        path=Path(folder)/'ledger.db'; fixture(path)
        writer=sqlite3.connect(path)
        before=list(writer.iterdump())
        reader=ReadOnlyLedger(path)
        try:
            try:
                rows=reader.ask('A',question,1500); error=None
                if key=='L10' and question==default:
                    for extra in ('미승인 목록','E01 판단 이유','E01 변경 이력'):
                        reader.ask('A',extra,1500)
            except ValueError as exc: rows=[]; error=str(exc)
        finally: reader.close()
        after=list(writer.iterdump()); writer.close()
        return {'id':key,'title':title,'question':question,'owner':'A','rows':rows,'error':error,'unchanged':before==after}


def main(argv=None):
    p=argparse.ArgumentParser(); p.add_argument('--scenario',choices=SCENARIOS); p.add_argument('--list',action='store_true'); p.add_argument('--json',action='store_true'); p.add_argument('--ask')
    args=p.parse_args(argv)
    if args.list:
        for k,(title,_) in SCENARIOS.items(): print(k,title)
        return 0
    keys=[args.scenario or 'L04'] if args.scenario or args.ask else list(SCENARIOS)
    rows=[run(k,args.ask) for k in keys]
    if args.json: print(json.dumps(rows,ensure_ascii=False))
    else:
        print('합성 데이터·읽기 전용 장부 실습 (가상 시계: 서울 기준 분)')
        for r in rows:
            print(f"\n{'='*50}\n{r['id']} {r['title']}\n[1] 질문: {r['question']}\n[2] 담당자: {r['owner']} · 읽기 전용\n[3] 조회 결과: {r['rows'] if r['rows'] else '조회 가능한 기록 없음'}\n[4] 안내: {r['error'] or '읽기 전용 조회'} · 데이터 변경 없음: {r['unchanged']}\n[5] 학습 포인트: 장부에 저장된 담당자별 이력과 근거만 확인합니다.")
        if len(rows)>1:
            print('\nID | 조회 건수 | 데이터 변경 없음')
            for r in rows: print(f"{r['id']} | {len(r['rows'])} | {r['unchanged']}")
    return 0 if all(r['unchanged'] for r in rows) else 1


if __name__=='__main__':
    sys.stdout.reconfigure(encoding='utf-8'); sys.exit(main())
