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

이벤트 입력은 `Scheduler.receive_event(event)`로 수집기를 호출하지 않고 즉시 처리한다. Polling과 이벤트 입력은 동일 SQLite 작업 키를 사용한다. 데모 S08은 객체 재생성을 보여 주며 별도 테스트는 처리 중 자식 프로세스를 종료해 lease 만료 후 복구한다. S09는 두 Worker의 선점을 보여 주고 이전 token의 늦은 갱신 차단은 자동 테스트에서 검사한다. `CollectorRunner`를 쓸 때 이벤트 전달은 Phase 1 Collector가 담당한다.

### 스케줄러 실습

스케줄러는 tick마다 변경을 확인하는 Polling과 이벤트를 받은 즉시 처리하는 경로에 사용할 수 있다. 중복 키를 저장해 같은 버전 재처리를 막는다. 재시도는 실패한 작업을 다시 실행하며, lease는 제한된 기간 동안 한 Worker에게 처리권을 부여한다. 재시작 시 SQLite 기록으로 복구한다. 아래 데모는 합성 수집기와 가상 시계를 사용하며 실제 Phase 1 수집기나 외부 업무를 실행하지 않는다. 외부 부작용의 exactly-once는 보장하지 않는다.

```powershell
python demo_scheduler.py
python demo_scheduler.py --scenario S02
python demo_scheduler.py --list
python demo_scheduler.py --json
python scheduler.py --interval 5 --iterations 3
```

S01~S10은 신규·변경 없음·중복·정정·이벤트 입력·일시 장애·재시도 한도·재시작·복수 Worker·정상 종료를 살펴본다. `python scheduler.py --interval 60 --iterations 0`은 명시적으로 계속 실행하며 Ctrl+C로 종료한다. Phase 1 Collector는 자체 저장과 dispatch를 담당하며 `CollectorRunner`는 수집 주기만 제어한다.

### 담당자별 장부 조회

장부는 문서의 일반 지식 검색과 달리 사건별 판단·처리 이력과 버전을 기록한다. 질문은 허용된 조회 유형으로 분류되며, 읽기 전용 Tool이 인증된 담당자의 기록만 조회한다. 근거와 과거 버전은 저장된 내용만 표시한다. 다음 명령은 가상 시계와 합성 SQLite를 사용한다.

```powershell
python demo_ledger_query.py
python demo_ledger_query.py --scenario L04
python demo_ledger_query.py --list
python demo_ledger_query.py --json
python demo_ledger_query.py --ask "E01 판단 이유"
```

L01~L05는 신규·변경·승인 대기·판단 이유·이력을 조회하고, L06~L10은 기록 없음·담당자 격리·승인 상태·상태 변경 요청 차단·조회 전후 무결성을 살펴본다. 실제 적용 전 인증된 사용자 연결과 PostgreSQL 스키마·시간대·읽기 권한을 별도 검증해야 한다.

### 즉시 알림과 정기 브리핑

긴급 승인 요청은 즉시 기록하고 일반 우선순위 승인 요청은 예약 시각에 모은다. 판단과 전달 시점을 분리하면 업무 중단을 줄일 수 있다. 알림은 HITL 승인 요청을 알려 줄 뿐 승인하거나 업무를 실행하지 않는다. Mock Outbox는 외부 발송을 흉내 내는 SQLite 기록이다. 이벤트·버전·전달 유형을 키로 삼아 재시도 시 중복을 막는다. 가상 시계는 실제 대기 없이 예약과 만료를 실습한다.

Python 3.12와 backend 의존성 설치 후 이 폴더에서 실행한다.

```powershell
python demo_notifications.py
python demo_notifications.py --scenario N02
python demo_notifications.py --list
python demo_notifications.py --json
```

N01 긴급, N02 일반 우선순위 요청 3건 묶음, N03 빈 브리핑, N04 중복, N05 만료, N06 정정, N07 HOLD·SILENT, N08 사용자 격리, N09 서버 HOLD, N10 거절·장애 복구를 확인한다. 각 결과의 즉시 알림·브리핑·이벤트 건수와 승인 상태 유지 여부를 비교한다. HOLD는 판단 보류, SILENT는 알림이 불필요한 판단이다. 실제 서비스 연결에는 PostgreSQL 승인 상태와 Outbox의 트랜잭션 경계 및 발송 직전 재검증이 필요하다.

브리핑 등록 시각은 `registered_at` 또는 주입된 `NotificationPolicy.clock`을 사용하고, 둘 다 없으면 시스템 현재 시각을 사용한다. 가상 시계 실습은 등록과 tick에 같은 시간 기준을 사용해야 한다. 과거 DB에서 등록 시각이 NULL인 행은 호환을 위해 예약 이전에 등록된 것으로 간주한다. 승인 확인 저장소와 SQLite Outbox는 별도 트랜잭션이므로 실제 발송 시 Phase 1에서 다시 검사해야 한다.

`notification_adapter.py`는 서버 최종 ACTION과 승인 대기 유효성 확인을 기존 모의 알림함에 연결하는 오프라인 경계다. 교육용 브리핑은 서울 시각 09:00·13:00·18:00 정각에 사용자별로 묶고, 긴급 요청은 즉시 기록한다. 승인 확인은 읽기 전용이며 실제 승인이나 외부 발송을 하지 않는다. SQLite 알림함과 외부 승인 저장소 사이에는 단일 트랜잭션이 없으므로 실제 전달 시 Phase 1에서 다시 검증해야 한다. 실행 중 프로세스가 예약 시각을 놓친 경우 복구 정책 및 실제 Phase 1 DB 연결은 후속 작업이다. `python -m unittest -v test_notification_adapter`로 합성 대역 테스트를 실행한다.

### 모델 승격과 서버 판단 실습

경량 모델은 일반 사건을 먼저 판단하고, 근거가 충돌하면 더 큰 상위 모델에 재검토를 요청한다. 라우팅은 모델 선택이고 승격은 실행 도중 상위 모델로 바꾸는 것이다. ACTION은 조치 제안, HOLD는 판단 보류, SILENT는 알림이 필요 없는 판단이다. 모델의 제안은 서버가 근거·보고서·인용을 확인한 뒤 최종 확정하며, ACTION은 사람의 승인이 필요하다.

Python 3.12와 starter-kit backend 의존성을 준비하고 이 폴더에서 실행한다.

```powershell
python demo_model_routing.py
python demo_model_routing.py --scenario D03
python demo_model_routing.py --list
python demo_model_routing.py --json
```

D01은 정상 위험, D02는 근거 부족, D03은 승격, D04는 보고서 누락, D05는 허위 인용, D06은 모델 시간 초과, D07은 이미 해결된 사건이다. D01과 D03은 서버 ACTION이며 D04와 D05는 모델 ACTION이 서버 HOLD로 바뀐다. 출력의 변경 사유와 호출 수를 비교해 본다. 데이터와 모델 응답은 합성이며 cp04 서버 규칙을 실제 실행한다. 가격표를 사용한 비용은 예상치로 실제 청구 금액이 아니다. 실서비스 적용에는 인증된 사용자·실행의 검색 결과와 실제 모델 연결 및 별도 검증이 필요하다. 실제 API 호출과 외부 발송은 이 데모에서 일어나지 않는다.

서버 통합 시 `RunContextEvidenceStore(ctx)`와 `run_scoped_retrieval`을 사용한다. `owner`와 `run_id`, `ctx`는 인증 및 서버 실행 경로에서 제공해야 하며 클라이언트가 선택할 수 없도록 해야 한다. 검색 결과는 범위와 본문을 확인해 복사한다. `route_and_finalize`는 호출자가 이미 신뢰성을 확보한 근거를 넘기는 저수준 함수다. `reason_code`가 생략된 기존 예제는 호환 기본값을 사용하며, 명시한 코드가 잘못되었거나 판단과 맞지 않으면 HOLD다. 서버가 판단을 변경하면 서버의 최종 코드와 overrides를 사용한다. 실제 운영 검색기 연결은 별도 통합 검증 대상이다.

모델 라우팅 모의 실행: `python model_adapter.py --demo`. 일반·충돌·근거 부족·상위 모델 실패 네 사례를 출력한다. 출력의 fixture 모델과 미측정 토큰은 실제 호출 결과가 아니다. 서비스에서는 backend를 Python 경로에 추가한 뒤 `build_service_model_router(enabled=True, role=..., advanced_role=...)`를 사용한다. 기본값은 비활성화이며 결과는 서버의 `finalize` 및 승인 정책을 통과해야 하는 제안이다. 모델별 사용량이 없거나 단가가 없으면 비용은 `None`(N/A)이다. 실제 API 호출은 이 데모에서 수행하지 않는다.

`service_adapters.py`의 `CollectorRunner.fixture(user, snapshot)`은 Phase 1의 `build_collector`와 `collect_once`를 사용한다. 수집과 이벤트 전달은 Phase 1 Collector가 담당하며, 이 래퍼는 반복 주기만 관리한다. 실제 호출에는 Phase 1 backend와 PostgreSQL 설정이 필요하다. `ApprovalValidity.check`는 Phase 1 `approvals.validity`를 호출하며 `group_briefings`는 사용자별 미리보기 텍스트만 만든다. 발송과 업무 실행 기능은 제공하지 않는다. 세 경계의 대역 테스트는 `python -m unittest -v test_service_adapters`로 실행한다.

`scheduler.py`, `model_router.py`, `notification_policy.py`, `ledger_query.py`는 표준 라이브러리만 사용하며 저장소 루트의 `starter-kit/backend/app`을 직접 수정하지 않는다.

- 스케줄러 CLI는 안전한 빈 수집기/처리기로 실행한다. 서비스에서는 `Scheduler(db_path, collector, processor)`에 수집기와 `runs.submit_event`를 감싼 처리기를 주입한다. `--iterations 0`은 계속 실행하며 Ctrl+C로 정상 종료한다. SQLite 작업 원장은 재시작 후 완료 건을 건너뛰고, 만료 lease는 다시 처리한다. 처리 함수는 event_id/version 키에 대해 멱등이어야 한다(처리 후 완료 표시 전 프로세스가 종료되는 경우의 재실행 방지).
- `ModelRouter(small, advanced)`에는 서비스 모델 어댑터의 `invoke(event)`를 주입한다. 승인·서버 검증은 라우터 바깥에 두며 근거가 없는 ACTION은 HOLD 처리한다. 테스트는 FakeModel만 사용한다.
- `NotificationPolicy`는 Mock Outbox만 기록한다. 실제 승인 상태 reader를 주입할 수 있지만 Slack 등 외부 발송은 하지 않는다.
- `LedgerQuery`는 허용된 네 가지 질문 유형만 저장소 호출로 바꾼다. SQLite 저장소는 읽기 전용 전환 후 owner를 항상 바인딩한다. `PostgresLedgerRepository(db)`는 cp04의 `runs`, `events`, `approvals`, `evidence`, `chunks`, `documents` 테이블과 `app.db.fetch_all` 계약을 대상으로 한 어댑터다.
- backend 의존성을 검증하려면 `starter-kit`에서 `scripts/setup.ps1 -SkipFrontend`를 실행한다. 설치는 `backend/requirements.txt`와 `backend/constraints.txt`를 사용하며 `pip check`를 수행한다.

교육용 가정은 동일 ID와 버전의 본문이 불변이고, 매 조회마다 현재 사건 전체를 받는다는 것이다. 실제 수집에서는 변경 해시와 수집 위치, 인증된 담당자와 승인 상태를 별도로 확인해야 한다.

### 동시 실행과 검증 범위

- 스케줄러는 작업별로 처리 권한(lease)을 얻고 유효기간의 1/3마다 갱신한다. 만료되거나 교체된 권한은 갱신할 수 없다. 주기 중 만료된 작업은 다음 주기부터 복구한다. 장애나 갱신 실패 후 같은 작업이 다시 실행될 수 있으므로 외부 작업에는 사용자·사건·버전·행동을 구분하는 멱등성 키를 사용한다.
- 라우터는 공백과 잘못된 자료형을 근거에서 제외한다. 인용이 이번 검색에 포함됐는지는 서버에서 별도로 검사한다.
- NotificationPolicy는 SQLite의 최신 버전, 승인 대기, 만료 및 긴급 여부를 조건부 INSERT로 확인한다. now는 재생용 고정 시각이다. 실시간 실행에서는 같은 시간 단위의 clock 함수를 주입해 기록 직전 시각을 읽는다. 외부 승인 서비스와 SQLite는 트랜잭션을 공유하지 않으므로 실제 실행 직전 서버에서 다시 검증한다.
- 이 디렉터리에서 `python -m unittest discover -v`로 회귀 테스트를 실행한다. PostgreSQL과 실제 전송은 별도 검증 대상이다.
