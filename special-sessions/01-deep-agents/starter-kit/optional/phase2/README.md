# SafetyMate 선택 실습 — 변경 감지부터 후속 질문까지

Python 3.12 표준 라이브러리만 사용한다. 이 폴더에서 실행한다.

```powershell
python phase2.py
python -m unittest -v test_phase2
python -m unittest -v test_phase2 test_phase2_extensions
python scheduler.py --db phase2-scheduler.sqlite3 --interval 30 --iterations 3
python scheduler.py --db phase2-scheduler.sqlite3 --interval 30 --iterations 0
```

가상 시계로 3회 조회한 뒤 자동 종료한다. 중간에 멈추려면 Ctrl+C를 누른다. 실행마다 임시 SQLite 파일을 생성하고 종료 시 삭제한다. 재시작 실험은 테스트 안에서 같은 파일을 다시 연다.

- 0분에 모의 호출 5회, 5분과 10분에 각각 0회가 예상된다. 6분에 직접 받은 B의 정정은 별도 호출이다.
- 즉시 알림은 A, 15분 브리핑은 B의 2번 버전만 표시한다. 같은 시각에 다시 요청하면 빈 목록이 나온다.
- 토큰·시간·비용 단위는 계산용 가상 값이다. 모델, Slack, 실제 승인, 기존 서비스 DB에 연결하지 않는다.
- 질문은 정해진 한국어 표현만 지원한다. 예시로 lab.ask("A 판단 이유는?", 15)를 demo 함수의 DB 종료 직전에 출력해 본다.

## 선택형 서비스 확장 모듈

`scheduler.py`, `model_router.py`, `notification_policy.py`, `ledger_query.py`는 표준 라이브러리만 사용하며 저장소 루트의 `starter-kit/backend/app`을 직접 수정하지 않는다.

- 스케줄러 CLI는 안전한 빈 수집기/처리기로 실행한다. 서비스에서는 `Scheduler(db_path, collector, processor)`에 수집기와 `runs.submit_event`를 감싼 처리기를 주입한다. `--iterations 0`은 계속 실행하며 Ctrl+C로 정상 종료한다. SQLite 작업 원장은 재시작 후 완료 건을 건너뛰고, 만료 lease는 다시 처리한다. 처리 함수는 event_id/version 키에 대해 멱등이어야 한다(처리 후 완료 표시 전 프로세스가 종료되는 경우의 재실행 방지).
- `ModelRouter(small, advanced)`에는 서비스 모델 어댑터의 `invoke(event)`를 주입한다. 승인·서버 검증은 라우터 바깥에 두며 근거가 없는 ACTION은 HOLD 처리한다. 테스트는 FakeModel만 사용한다.
- `NotificationPolicy`는 Mock Outbox만 기록한다. 실제 승인 상태 reader를 주입할 수 있지만 Slack 등 외부 발송은 하지 않는다.
- `LedgerQuery`는 허용된 네 가지 질문 유형만 저장소 호출로 바꾼다. SQLite 저장소는 읽기 전용 전환 후 owner를 항상 바인딩한다. `PostgresLedgerRepository(db)`는 cp04의 `runs`, `events`, `approvals`, `evidence`, `chunks`, `documents` 테이블과 `app.db.fetch_all` 계약을 대상으로 한 어댑터다.
- backend 의존성을 검증하려면 `starter-kit`에서 `scripts/setup.ps1 -SkipFrontend`를 실행한다. 설치는 `backend/requirements.txt`와 `backend/constraints.txt`를 사용하며 `pip check`를 수행한다.

교육용 가정은 동일 ID와 버전의 본문이 불변이고, 매 조회마다 현재 사건 전체를 받는다는 것이다. 실제 수집에서는 변경 해시와 수집 위치, 인증된 담당자와 승인 상태를 별도로 확인해야 한다.
