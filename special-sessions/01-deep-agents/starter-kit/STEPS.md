# SS01 SafetyMate Starter Kit — 단계 계약서(STEPS)

이 문서는 강의 자료와 Starter Kit이 **같은 단계 번호·파일·명령·통과 기준**을 쓰도록 정한 계약서다.
강의 슬라이드·실습 안내는 이 표의 Step ID와 TODO ID를 그대로 인용한다. Kit을 바꾸면 이 문서도 함께 고친다.

## 공통 규칙

- 작업 위치(이하 `<kit>`): 저장소의 `special-sessions\01-deep-agents\starter-kit` 폴더. 모든 명령은 Windows 10/11의 **Windows PowerShell 5.1**에서 `<kit>`를 현재 폴더로 두고 실행한다.
- 스크립트 실행이 막히면 창마다 한 번: `Set-ExecutionPolicy -Scope Process Bypass`
- 자동 검사: `.\scripts\check-step.ps1 -Step N` (N=1~4). 특정 TODO만: `.\scripts\check-step.ps1 -Step 1 -Todo 1-3`.
  결과는 TODO별 `PASS`/`FAIL`/`TODO`(아직 구현 안 함) 표와 마지막 줄 `STEP N: PASS` 또는 `STEP N: FAIL`로 나온다.
  API 키·외부 네트워크 없이 돈다(시험 DB `<메인 DB 이름>_test`, 합성 시험 코퍼스 사용).
  앞 TODO가 아직 없어 검사를 진행할 수 없으면 `FAIL`이 아니라 `TODO`(`먼저 필요 → [TODO x-y] …`)로 표시한다.
  각 교시의 `통합 검사` 줄은 교시마다 다르다. 4교시 통합 검사는 화면이 쓰는 API 라우트가 **등록돼 있는지만** 보므로
  처음 받은 상태에서도 PASS다(동작은 TODO별 검사가 확인한다).
- Live 검사(실제 임베딩·LLM, 비용 발생): `.\scripts\check-step.ps1 -Step 1 -Live` 처럼 `-Live`를 붙인 경우만.
- 체크포인트 복구: `.\scripts\restore-checkpoint.ps1 -Checkpoint cp0N` 은 **무엇이 바뀌는지만 보여 준다**(변경 없음).
  실제 복구는 `-Apply`를 붙인다. 복구 전 현재 파일을 `<kit>\backups\<시각>-before-cp0N\`에 백업하고 바꾼 파일 목록을 출력한다.
- TODO 표기: 학생 파일 안에 `[TODO 1-1]` 같은 ID가 있다. 각 TODO 블록 주석에 "무엇을, 어떤 코드로" 쓸지 적혀 있다.
  단, **직접 작성 블록 6개**(1-5b `to_evidence`, 2-1 `make_rag_tool`, 2-2 `build_basic_agent`, 3-2 `get_user_profile`,
  4-3a `approve`, 4-3b `reject`)의 주석에는 정답 코드 없이 **힌트(검사가 확인하는 것)만** 있다.
  아직 구현하지 않은 상태에서는 `NotImplementedError("[TODO 1-1] ...")`가 발생한다(단, TODO 4-4는 보고서에 자리표시 문구를 낸다).
- 오프라인(키 없음) 모드와 Live 모드는 DB가 분리된다: Live = `ss01_student`(실제 임베딩), 오프라인 = `ss01_student_offline`(합성 교육용 텍스트 + 키워드 검색 + 대본 모델, **실제 판단 아님**).
- **기본 경로는 Live다.** 아래 표에서 **Live(필수)** 로 표시한 명령이 각 단계의 완료 기준이다. `-Offline` 명령은 대체·반복 경로이며,
  그 결과는 `OFFLINE_PASS`로 적는다. `OFFLINE_PASS`는 Live 완료가 아니다.
- 실습 상태 표기: `LIVE_PASS`(실제 출력으로 PASS 확인) · `OFFLINE_PASS`(Offline으로 흐름만 확인) · `LIVE_PENDING`(키·한도·네트워크 문제로 Live 미완료, 수업 후 재검증) ·
  `FAIL`(기준 미충족) · `BLOCKED`(환경 문제로 실행 불가) · `NOT_RUN`(미실행). 자동 검사(`check-step.ps1`, `-Live` 없이) 결과는 Live도 Offline도 아니므로 "자동 검사 PASS"로 따로 적는다.
  에이전트 판단 `HOLD`는 업무 판단 결과이지 실습 상태가 아니다.
- Live CLI와 Live 백엔드는 같은 메인 DB를 쓴다. 3교시 S3-4의 E01 승인 대기 건을 4교시 S4-5에서 승인하고, S4-6 비교가 그 기록을 읽는다.
  그래서 Live에서는 `replay-event.ps1 -Reset`과 `init-db.ps1 -ResetRuntime`을 `-Offline` 없이 쓰지 않는다(메인 DB 실행 이력 삭제, 색인·프로필은 유지).

## 단계 표

| Period | Step ID | 목표 | 학생 파일 · TODO | 명령(작업 위치 `<kit>`) | 기대 출력 | PASS 기준 | 체크포인트 |
|---|---|---|---|---|---|---|---|
| 0 준비 | S0-1 | 설치 | 없음 | `.\scripts\setup.ps1` | `OK 백엔드 패키지 설치`, `OK pip check`, `OK npm 패키지 설치`, `OK .env 생성` | 마지막 줄 `SETUP: PASS` | — |
| 0 준비 | S0-2 | DB 준비(A 기본, B 대안) | 없음 | A(기본) `.env`의 `SS01_DATABASE_URL`을 내 PC의 PostgreSQL(pgvector 0.8 이상 설치됨)로 수정 후 `.\scripts\init-db.ps1`  B(로컬 PostgreSQL이 없을 때) `.\scripts\start-db-docker.ps1` 후 `.\scripts\init-db.ps1` | (B만) `start-db-docker.ps1`: `OK  DB 준비됨`, `DB-DOCKER: PASS`. `init-db.ps1`(A·B 공통): DB별 JSON(`"migrations": ["001_init.sql", "002_reports_body.sql", "003_chunk_retire.sql"]`, `"seed": {"profiles": 3, "assessments": 7}`)과 `INIT-DB: PASS — DB <이름> (pgvector …), 활성 청크 0개, 프로필 3명`, `INIT-DB: PASS — DB <이름>_offline (pgvector …), 활성 청크 6개, 프로필 3명` | 마지막 줄 `INIT-DB: PASS` | — |
| 0 준비 | S0-3 | 환경 점검 | 없음 | `.\scripts\check-env.ps1` | 항목별 PASS/FAIL/INFO 표(키 값은 set/missing만) | 마지막 줄 `CHECK-ENV: PASS` | — |
| 0 준비 | S0-4 | Live 점검(키·LangSmith) | 없음(`.env`에 `OPENAI_API_KEY`, `LANGSMITH_API_KEY`, `LANGSMITH_TRACING=true`, `SS01_LANGSMITH_PROJECT=<본인 프로젝트>`) | **Live(필수)** `.\scripts\check-env.ps1 -Live` (화면의 단계 표시는 `[S0-3]`으로 나온다) | S0-3 표에 `LLM 호출`, `Embedding 호출`(`dim 1536`), `LangSmith(선택)`(`project <이름>`) 줄이 더해진다 | `CHECK-ENV (Live): PASS`와 `LLM 호출`·`Embedding 호출` 줄 PASS. `LangSmith(선택)` 줄은 FAIL이어도 전체 판정에 들어가지 않으므로 PASS인지 직접 확인. 이 줄은 `LANGSMITH_TRACING=true` 여부는 보지 않는다(S2-2 ask 출력의 LangSmith 줄로 확인) | — |
| 1 Build the Knowledge | S1-1 | 공공 PDF 원문 받기(재배포 대신 공식 출처에서 직접) | 없음 | `.\scripts\fetch-corpus.ps1 -Sample` | 문서별 `DOWNLOADED`/`EXISTS`와 `sha256 OK`(SHA-256이 없는 수동 문서 D18만 `sha256 미등록 — 대조 생략`) | 7개 문서 모두 `sha256 OK`, 마지막 줄 `FETCH: PASS` | — |
| 1 | S1-2 | 문서 로딩(페이지 텍스트 추출·정규화·개인정보 가림) | `backend\app\indexing\loader.py` · TODO 1-1 | `.\scripts\check-step.ps1 -Step 1 -Todo 1-1` 그리고 `.\scripts\knowledge.ps1 -Inspect D05` | 페이지 수, 페이지별 글자 수, 청크 수 | `TODO 1-1 PASS` | — |
| 1 | S1-3 | 청킹과 메타데이터(chunk_id·page·hash) | `backend\app\indexing\chunker.py` · TODO 1-2 | `.\scripts\check-step.ps1 -Step 1 -Todo 1-2` 그리고 `.\scripts\knowledge.ps1 -Inspect D05` | `D05-p001-c00` 형식 청크 ID 목록 | `TODO 1-2 PASS` | — |
| 1 | S1-4 | 임베딩 호출(배치·순서 정렬·사용량) | `backend\app\indexing\embedder.py` · TODO 1-3 | `.\scripts\check-step.ps1 -Step 1 -Todo 1-3` | — | `TODO 1-3 PASS` | — |
| 1 | S1-5 | PostgreSQL+pgvector 저장(색인) | `backend\app\indexing\indexer.py` · TODO 1-4 | `.\scripts\check-step.ps1 -Step 1 -Todo 1-4` 그리고 **Live(필수)** `.\scripts\index-corpus.ps1 -Sample` | 색인 보고서 JSON(`embedded_chunks`, `db.with_embedding`, `db.missing_embedding`)과 `INDEX: PASS — 청크 N개, 임베딩 N개, 이번에 임베딩 N개(토큰 N), X초`(청크 35개는 참고 실측값) | 시험 PASS, Live 색인 후 `INDEX: PASS`(7개 문서, `missing_embedding` 0) | — |
| 1 | S1-6 | 유사도 검색과 검색 확인 | `backend\app\retrieval.py` · TODO 1-5 | `.\scripts\check-step.ps1 -Step 1` 그리고 **Live(필수)** `.\scripts\knowledge.ps1 -Search "비계 작업발판 안전난간 설치 기준"` 그리고 **Live(필수)** `.\scripts\check-step.ps1 -Step 1 -Live` | 상위 5개 근거(`  i. 유사도  chunk_id  문서 제목 p.쪽`)와 `SEARCH: PASS — N개`, `STEP 1 LIVE: PASS — 기대 문서(D05, D06, D12, D13, D15) 결과 N개` | 1교시 완료 = `STEP 1: PASS` + `INDEX: PASS` + `SEARCH: PASS` + `STEP 1 LIVE: PASS` | **cp01** |
| 2 Build the Deep Agent | S2-1 | RAG Tool 만들기(Tool calling) | `backend\app\agents\basic_agent.py` · TODO 2-1 | `.\scripts\check-step.ps1 -Step 2 -Todo 2-1` | — | `TODO 2-1 PASS` | — |
| 2 | S2-2 | `create_deep_agent` + 계획(write_todos) + LangSmith Trace | `backend\app\agents\basic_agent.py` · TODO 2-2 | `.\scripts\check-step.ps1 -Step 2 -Todo 2-2` 그리고 **Live(필수)** `.\scripts\ask.ps1 -Question "비계 작업발판 추락을 막으려면?"` (대체: `.\scripts\ask.ps1 -Offline -Question "비계 작업발판 추락을 막으려면?"` → `OFFLINE_PASS`) | `== 계획(todos)`, `== 도구 호출(순서)`, `== 답변`, `== 실행 정보`(`모드: Live gpt-6-luna, 모델 메시지 N개, 도구 결과 N개, X초`), `LangSmith: project '<본인 프로젝트>' 의 run 'ss01_basic_agent'(run_id <uuid>)를 여세요.` | 시험 PASS, `ASK: PASS — 계획 있음, 검색 호출 N회, 답변 있음`. 그 run_id로 LangSmith에서 `ss01_basic_agent` Trace를 열어 모델 호출 수, `write_todos`·`search_documents` Tool run, 토큰, Latency 확인 | — |
| 2 | S2-3 | SafetyMate 검색 Tool(근거 기록·진행 이벤트) | `backend\app\agents\tools.py` · TODO 2-3 | `.\scripts\check-step.ps1 -Step 2 -Todo 2-3` | — | `TODO 2-3 PASS` | — |
| 2 | S2-4 | SafetyMate Deep Agent 조립 | `backend\app\agents\builder.py` · TODO 2-4 | `.\scripts\check-step.ps1 -Step 2` | — | `STEP 2: PASS` | **cp02** |
| 3 Build the Personal Agent | S3-1 | 이벤트 사전 판단(중복·정정·이전 버전·해결됨) | `backend\app\events.py` · TODO 3-1 | `.\scripts\check-step.ps1 -Step 3 -Todo 3-1` | — | `TODO 3-1 PASS` | — |
| 3 | S3-2 | 사용자 프로필 Tool | `backend\app\agents\tools.py` · TODO 3-2 | `.\scripts\check-step.ps1 -Step 3 -Todo 3-2` | — | `TODO 3-2 PASS` | — |
| 3 | S3-3 | Subagent 위임과 파일시스템 | `backend\app\agents\builder.py` · TODO 3-3 | `.\scripts\check-step.ps1 -Step 3 -Todo 3-3` | — | `TODO 3-3 PASS` | — |
| 3 | S3-4 | ACTION/SILENT/HOLD 서버 확정 규칙 | `backend\app\decisions.py` · TODO 3-4 | `.\scripts\check-step.ps1 -Step 3` 그리고 **Live(필수)** `.\scripts\replay-event.ps1 -Event E01_scaffold_fall_v1.json` (`-Reset`·`-Approve`·`-Reject` 없이, 사용자 기본값 `u-construction`) 그리고 예외 시나리오 반복 `.\scripts\replay-event.ps1 -Offline -Reset -All`(Offline DB만 비움) | 표 열 `이벤트 파일 \| 경로 \| 판단 \| 사유 코드 \| 상태 \| 승인 \| 초`. Live E01은 대개 경로 `agent`, 판단 `ACTION`, 상태 `WAITING_APPROVAL`, 승인 `PENDING_APPROVAL`(실행마다 HOLD 등으로 달라질 수 있음) | `STEP 3: PASS`. Live: `REPLAY: PASS — 1건, 모드 Live LLM, 사용자 u-construction`, 경로 `agent`, 판단이 ACTION/SILENT/HOLD 중 하나, 보고서·근거가 있고 ACTION이면 승인 대기, 판단 사유를 원문 근거로 설명 가능. **승인 대기 건은 4교시까지 그대로 둔다.** Offline: `REPLAY: PASS — 7건, 모드 오프라인 대본(실제 판단 아님), 사용자 u-construction` → `OFFLINE_PASS` | **cp03** |
| 4 Build the Product | S4-1 | HITL 재개 명령(approve/reject) | `backend\app\runs.py` · TODO 4-1 | `.\scripts\check-step.ps1 -Step 4 -Todo 4-1` | — | `TODO 4-1 PASS` | — |
| 4 | S4-2 | SSE 스트리밍 | `backend\app\api.py` · TODO 4-2 | `.\scripts\check-step.ps1 -Step 4 -Todo 4-2` | — | `TODO 4-2 PASS` | — |
| 4 | S4-3 | 승인/거절 API(React 승인 버튼과 연결) | `backend\app\api.py` · TODO 4-3 | `.\scripts\check-step.ps1 -Step 4 -Todo 4-3` | — | `TODO 4-3 PASS` | — |
| 4 | S4-4 | Markdown 보고서 출처 절 | `backend\app\reports.py` · TODO 4-4 | `.\scripts\check-step.ps1 -Step 4 -Todo 4-4` | — | `TODO 4-4 PASS` | — |
| 4 | S4-5 | 통합 서비스 실행(FastAPI + React) | 없음 | **Live(필수)** 창 1 `.\scripts\start-backend.ps1`(초기화 없음, 메인 DB) 창 2 `.\scripts\start-frontend.ps1` → 브라우저 `http://127.0.0.1:5173` → 프로필 `건설현장 안전관리자 (합성)` → `처리 이력` 또는 `승인함`의 `실행 열기`로 **S3-4의 E01 실행**을 연다 → 승인 → 이어서 수신함 `EVT-SCF-001 v2` 행의 `수신`(E08 실질 정정) → 승인 대기 → `거절`. 대체: `.\scripts\init-db.ps1 -ResetRuntime -Offline` 다음 `.\scripts\start-backend.ps1 -Offline` → `OFFLINE_PASS`. 포트 충돌 시 창 1 `.\scripts\start-backend.ps1 -Port 8002`, 창 2 `.\scripts\start-frontend.ps1 -Port 5174 -BackendPort 8002`, 브라우저 `http://127.0.0.1:5174` (수업 후·선택: 서버를 끈 뒤 Offline 자동 점검 `.\scripts\check-ui.ps1`, 처음 실행 때 Chromium 약 150MB 받기) | E01: 모드 배지 `Live LLM` → 보고서·근거 탭 → 승인 탭 `검토 의견(선택, 500자 이내)` → `승인하고 발송(Mock)` → 재개 → `승인함`의 Mock Outbox 1건 → 보고서 `Markdown 다운로드` → 새로고침(F5) 후 유지. E08: SSE 타임라인 실시간 갱신 → 승인 대기 → `거절` → Outbox 변화 없음 | E01 승인 후 상태 메시지 `승인 후 검토 요청을 Mock Outbox에 기록했습니다(실제 발송 없음).`, E08 거절 후 Outbox 증가 0. E01이 ACTION이 아니었으면 E08로 승인 흐름을 확인하고, E08도 ACTION이 아니면 `LIVE_PENDING` + Offline 화면으로 `OFFLINE_PASS`(수업 후 자동 점검을 했다면 `UI-CHECK: PASS`, Offline 전용) | — |
| 4 | S4-6 | Deep Agent vs Single-call 비교 | `backend\app\baseline.py` · TODO 4-5 | `.\scripts\check-step.ps1 -Step 4` 그리고 **Live(필수)** `.\scripts\compare.ps1 -Event E01_scaffold_fall_v1.json` (S3-4·S4-5의 같은 사용자 E01 기록을 읽고 Single-call만 1회 새로 실행) | `== EVT-SCF-001 v1 / 사용자 u-construction` 아래 `판단`, `사유 코드`, `모델 호출`, `도구 호출`, `검색 근거 수`, `총 토큰`, `처리 시간(초, 승인 대기 제외)` 행(Deep Agent 쪽은 최초 실행 + 승인 후 재개 합계) | `STEP 4: PASS`, `COMPARE: PASS`. E01 Live 기록이 없으면 `COMPARE: FAIL — 이 사용자의 Deep Agent 실행 기록이 없습니다…` → `LIVE_PENDING` | **cp04** |

## Live 기본 경로 주의

| 상황 | 규칙 |
|---|---|
| S3-4 Live 실행 중 | Ctrl+C로 끊지 않는다. 끝나기 전에 `start-backend.ps1`을 켜지 않는다(백엔드가 시작하면서 진행 중이던 실행을 `FAILED`로 닫는다) |
| 정상 E01(승인 대기·완료)이 생긴 뒤 | `replay-event.ps1 -Reset`, `init-db.ps1 -ResetRuntime`을 `-Offline` 없이 실행하지 않는다(E01이 `FAILED`뿐일 때의 재실행은 README 문제 해결 표). E01 승인 대기 건과 S4-6 비교용 기록이 지워진다 |
| S4-5 승인 전 | TODO 4-1이 PASS인지 확인한다. 아니면 승인하지 않는다(승인과 실행이 `FAILED`가 되고 되돌릴 수 없다) |
| S4-5 E08 수신 | E01 승인을 끝낸 뒤 수신한다. E01이 승인 대기인 채로 E08이 도착하면 E01 승인 요청은 `SUPERSEDED`(대체됨)가 된다 |
| S4-5 보고서 | S3-4에서 만든 승인 대기 보고서의 9절(출처)은 TODO 4-4 자리표시일 수 있다. 승인 후 완료될 때 다시 작성된다 |
| 학생 화면에 없는 값 | 입력/출력 토큰 분리, Tool 호출별 상세는 LangSmith Trace, API `/api/runs/{id}`의 `usage`, DB `runs.usage`에서 확인한다 |
| 비용 | 토큰으로만 기록한다(금액 미기재). 1인 예상 합계 약 30만~40만 토큰(추정). 개인 키 한도에 따라 `429`가 날 수 있다(README §4) |

## TODO 목록(파일별)

TODO ID는 **18개**다(1교시 5, 2교시 4, 3교시 4, 4교시 5). 1-5(1-5a `search_sql`, 1-5b `to_evidence`)와
4-3(4-3a `approve`, 4-3b `reject`)은 코드 블록이 두 곳이어서, 학생 파일 14개 안의 TODO 코드 블록은 모두 **20개**다.

| TODO | 파일 | 함수 | 한 줄 설명 |
|---|---|---|---|
| 1-1 | `backend\app\indexing\loader.py` | `load_pdf` | 페이지마다 텍스트 추출 → `normalize` → `redact` → 짧은 페이지 제외 → `PageRecord` |
| 1-2 | `backend\app\indexing\chunker.py` | `chunk_page` | 청크 문자열 목록을 `Chunk`(chunk_id·document_id·page·ordinal·text·content_hash)로 만든다 |
| 1-3 | `backend\app\indexing\embedder.py` | `Embedder._call` | `client.embeddings.create` 호출, index 순 정렬, 사용량 기록 |
| 1-4 | `backend\app\indexing\indexer.py` | `store_chunks` | 청크와 벡터를 `chunks` 테이블에 Upsert |
| 1-5 | `backend\app\retrieval.py` | `search_sql`(1-5a), `to_evidence`(1-5b) | `<=>` cosine 거리 Top-K SQL 작성 → 결과 행을 `score = 1 - 거리`인 `Evidence`로 바꾸고 하한 미만 제외 |
| 2-1 | `backend\app\agents\basic_agent.py` | `make_rag_tool` | 검색기를 감싼 `@tool search_documents` |
| 2-2 | `backend\app\agents\basic_agent.py` | `build_basic_agent` | `create_deep_agent(model, tools, system_prompt, middleware=[TodoListMiddleware()])` |
| 2-3 | `backend\app\agents\tools.py` | `search_safety_documents` | 검색 → 근거(evidence) 저장 → `evidence_retrieved` 이벤트 → JSON 반환 |
| 2-4 | `backend\app\agents\builder.py` | `build_agent` | SafetyMate `create_deep_agent` 호출(도구·프롬프트·미들웨어·Subagent·파일시스템·HITL·체크포인터) |
| 3-1 | `backend\app\events.py` | `pre_gate` | 중복·비실질 변경·이전 버전·해결됨을 LLM 없이 판단 |
| 3-2 | `backend\app\agents\tools.py` | `get_user_profile` | 담당자 프로필을 식별자 없이 반환 |
| 3-3 | `backend\app\agents\builder.py` | `make_subagents` | research-analyst, safety-analyst Subagent 정의 |
| 3-4 | `backend\app\decisions.py` | `apply_action_rules` | ACTION 제안을 근거·인용·보고서 규칙으로 검증해 필요하면 HOLD로 강등 |
| 4-1 | `backend\app\runs.py` | `build_resume_payload` | 승인/거절을 `Command(resume=...)`용 결정 목록으로 변환 |
| 4-2 | `backend\app\api.py` | `to_sse`(`stream`의 `for r in rows`에서 호출) | `run_events` 행을 `ServerSentEvent`로 내보내기 |
| 4-3 | `backend\app\api.py` | `approve`, `reject` | 승인·거절 라우트 본문 |
| 4-4 | `backend\app\reports.py` | `sources_section` | 이번 실행 근거로 "9. 출처" 절 줄 목록 만들기 |
| 4-5 | `backend\app\baseline.py` | `call_single_model` | 구조화 출력 단일 호출 `with_structured_output(BaselineOutput, include_raw=True)` |

## 체크포인트

| 체크포인트 | 포함(완성된 TODO) | 이후 합류 지점 | 복구 명령 |
|---|---|---|---|
| cp00 | 없음(처음 받은 상태) | 처음부터 다시 | `.\scripts\restore-checkpoint.ps1 -Checkpoint cp00 -Apply` |
| cp01 | 1-1 ~ 1-5 | 2교시 시작 | `.\scripts\restore-checkpoint.ps1 -Checkpoint cp01 -Apply` |
| cp02 | 1-1 ~ 2-4 | 3교시 시작 | `.\scripts\restore-checkpoint.ps1 -Checkpoint cp02 -Apply` |
| cp03 | 1-1 ~ 3-4 | 4교시 시작 | `.\scripts\restore-checkpoint.ps1 -Checkpoint cp03 -Apply` |
| cp04 | 전체(완성본) | 결과 분석·해커톤 | `.\scripts\restore-checkpoint.ps1 -Checkpoint cp04 -Apply` |

체크포인트를 복구해도 DB·색인·`.env`는 그대로다. 1교시 Live 색인을 못 했다면 cp01 복구 후 `.\scripts\index-corpus.ps1 -Sample`을 한 번 실행한다(키가 없으면 2교시 이후는 `-Offline` 명령으로 흐름만 확인하고 해당 단계를 `LIVE_PENDING`으로 적는다).
cp03을 복구해 4교시에 합류했고 S3-4 Live E01을 실행하지 못했다면, 4교시 시작 전에 `.\scripts\replay-event.ps1 -Event E01_scaffold_fall_v1.json`을 한 번 실행해 끝까지 기다린 뒤 백엔드를 켠다.

## 측정 시간

검증 환경에서 잰 값은 [README.md의 "4. 비용과 시간" 절](README.md#4-비용과-시간검증-환경-측정값)에 있다.
