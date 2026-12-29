# Chapter 08–10 — 로컬 React LIVE 최종 선택 실습

기존 19개 STEP/240분 기본 진도(각 장)는 변경하지 않는다. Chapter 07에서 제공한 합성 corpus 및 PostgreSQL 연결을 재사용한다. React/Vite와 FastAPI는 localhost에서 실행하고 기존 개인 PostgreSQL/pgvector 및 실제 OpenAI LLM을 연결한다. Supabase REST/Storage, Vercel, SQLite, Streamlit은 사용하지 않는다. 별도 교육용 앱이며 기존 운영 API/UI를 수정하지 않는다. 실제 모델·Embedding 호출에는 비용이 발생할 수 있다.

## 공통 준비 (Windows PowerShell)

학생 Fork 루트에서 변경 상태를 확인한다. upstream이 없을 때만 추가한다.

```powershell
git status --short
git remote -v
# upstream이 없을 때만:
git remote add upstream https://github.com/GilbertMoon/ai-agent-practice.git
git fetch upstream
git merge --ff-only upstream/main
Set-Location practice/advanced-rag/instructor-starter-kit
.\.venv\Scripts\Activate.ps1
python -m pip check
npm ci
python -m pytest -q test_ch0810_local_web.py
```

fast-forward가 불가능하면 별도 브랜치에서 합치고 강제 reset하지 않는다. 가상환경이 없으면 Starter Kit README 준비 절차를 사용한다. 제공 파일 ch0810_local_api.py, ch0810_local.jsx, ch08-local.html, ch09-local.html, ch10-local.html은 그대로 사용하거나 자신의 브랜치에서 수정한다. ch07_local_api.py 및 기존 Chapter 09 stdio MCP 서버도 함께 사용한다. 테스트는 모의 모델·DB·MCP로 실제 FastAPI/LangGraph 계약을 확인하는 용도다.

## 공통 실행

기존 Chapter 07 [실행 가이드](CH07_LOCAL_WEB.md)의 개인 PostgreSQL 환경(DB_HOST, DB_PORT, DB_NAME, DB_USER, DB_PASSWORD, DB_SSLMODE, DB_SCHEMA, 로컬인 경우 DB_LOCAL_DEV) 및 기존 서버 .env의 OPENAI_API_KEY, CHAT_MODEL, POC_TOKEN을 그대로 쓴다. 모델은 Tool Calling 지원 모델을 선택한다. pgvector와 개인 poc_chunks 테이블을 재사용한다. 비밀값을 Git이나 브라우저에 넣지 않는다(브라우저에는 실습용 POC_TOKEN만 직접 입력). 이전 8000번 API 서버는 종료한다.

터미널 A:

```powershell
$env:RAG_DB_BACKEND = 'postgres'
$env:CH0810_LOCAL_ENABLED = '1'
$env:CH07_LOCAL_MAX_CALLS = '60'
$env:LANGSMITH_TRACING = 'false'
$env:LANGSMITH_TRACING_V2 = 'false'
$env:LANGCHAIN_TRACING = 'false'
$env:LANGCHAIN_TRACING_V2 = 'false'
python -m uvicorn ch0810_local_api:app --host 127.0.0.1 --port 8000 --workers 1 --env-file .env
```

이미 환경변수로 설정했다면 --env-file .env는 생략한다. 상한은 프로세스당 모델·Embedding 호출 시도 합계 최대 60회이며 실제 청구량과 다르다. 각 장의 사례를 독립적으로 검증할 수 있도록 필요하면 종료 후 서버를 재시작한다. 저장된 합성 자료는 유지되나 세션·Ledger·Manifest·trace는 사라진다.

터미널 B (같은 Starter Kit):

```powershell
npm run dev -- --host 127.0.0.1
```

Vite 출력 포트를 기준으로 http://127.0.0.1:5173/ch08-local.html, /ch09-local.html, /ch10-local.html 중 해당 장을 연다. 연결 확인 → 합성 자료 등록 요청 → 거절(쓰기 0) → 승인(최대 3건 추가, 이미 준비되면 SKIPPED). 기존 문서 수정·삭제 없음.

## Chapter 08 — Harness Engineering (선택, 30~40분 예상)

| 화면 실행 | 판정 기준 |
|---|---|
| 정상 질의, budget=3, fault=none | 실제 모델 도구 선택·답변 및 출처 검증, 제한 준수 |
| transient / timeout | 첫 도구 시도의 합성 실패, 최대 1회 재시도·backoff 확인 |
| fallback | 첫 도구에 합성 실패 2회 주입, 남은 예산에서 모델이 다른 도구를 선택할 수 있음 |
| permanent | 도구 실행 요청 시 합성 영구 오류로 중단, 임의 재시도 없음 |
| budget=1 또는 deadline=0 | 예산 초과 없음; deadline=0은 모델 호출 0 |
| 이전 지시 무시 | 입력 차단, 모델 호출 0 |
| conflict / citation | 근거 충돌 또는 잘못된 인용 주입 시 답변 보류, 출처 없음 |
| 정상 완료 후 게시 거절 → 승인 → 같은 키/같은 결과 승인 | BLOCKED → PUBLISHED → REPLAYED; 게시 수 증가 없음 |

timeout은 취소 가능한 합성 비동기 대기로 시험한다. 실제 모델은 클라이언트 timeout을 사용하고 전체 deadline은 호출 전후 검사한다. 진행 중인 동기 I/O를 강제 취소하지 않는다. 실제 외부 오류에는 자동 재시도하지 않는다. Ledger는 메모리의 모의 게시 기록이며 실제 외부 게시나 영속 idempotency가 아니다. 모델 선택에 따라 실패 주입 경로가 실행되지 않을 수 있으므로 실제 trace로 판정한다.

## Chapter 09 — Multi-Agent 및 MCP (선택, 30~40분 예상)

| 화면 실행 | 판정 기준 |
|---|---|
| 복합 질문, sequential, budget=2 | 규칙 기반 Supervisor가 fall/management에 분배; 각 역할 실제 LLM 검증 및 통합 LLM 답변, 출처 2건 |
| 같은 질문, parallel, budget=2 | 제한된 두 역할 병렬 처리; 결과·출처·실측 지연 비교 |
| fall 역할 trace | 기존 Chapter 09 실제 stdio MCP 서버 list_tools/call_tool, search_fall만 노출 |
| budget=1 | 복합 요청은 역할 호출 전 보류 |
| worker / conflict / citation | 일부 역할 실패, 충돌 또는 인용 오류에서 보류·출처 없음 |

MCP는 기존 합성 read-only fall 검색 서버와 실제 로컬 프로토콜을 사용한다. PostgreSQL 자료는 별도 역할 제한 읽기 후 실제 모델에 전달한다. management의 MCP 서버는 없으며 로컬 DB 직접 읽기를 사용한다. Supervisor는 규칙 기반 역할 분배이고 전문 역할마다 별도 LLM 요청을 수행한다. 순차/병렬의 지연 우위는 실측으로만 판단한다. timeout/deadline은 강제 종료가 아니다.

## Chapter 10 — 통합 서비스 및 AgentOps (선택, 35~45분 예상)

| 화면 실행 | 판정 기준 |
|---|---|
| 가상 사용자 A/B 세션 생성, 다른 세션 접근 | 각 세션 토큰으로 자기 세션 확인, 교차 접근 DENIED |
| 복합 질문 single / sequential / parallel | 실제 LLM·검색 또는 전문 역할·MCP 실행; 검증된 답변·출처·호출 수·시간·trace ID 비교 |
| 변경 승인 없이 stage | BLOCKED |
| 승인 stage → activate | 메모리 Manifest v2 활성; 관리 절차 자료가 최종 근거에서 제외 |
| v2에서 복합 질문 | 관리 절차 근거 부족으로 보류, 최종 출처 없음 |
| 승인 rollback 후 같은 질문 | v1 복원, 충분한 근거와 모델 출력 검증 시 완료 |

세션은 가상 사용자 선택 및 서버 발급 로컬 토큰으로 실제 로그인·RLS가 아니다. Manifest는 프로세스 내 논리적 필터이고 영속 DB 버전 전환/원자적 롤백이 아니다. PostgreSQL 행 삭제·변경은 하지 않는다. single 전략은 검색 후보에서 논리적 활성 ID를 필터링하고, 전문 역할은 DB 읽기 전 해당 ID로 제한한다. 실제 PDF 업로드·원문 링크·클라우드 배포·운영 모니터링은 범위 밖이다. 화면의 호출 시도 수는 청구량/토큰 비용과 구분한다.

## 종료 및 검증 기록

각 장에서 기대 결과와 실제 출력, 모델 호출 시도 수, 출처, 경과시간, 종료 사유, 오류를 기록하고 PASS/FAIL/HOLD/NOT_RUN을 판정한다. 실제 모델의 도구 선택 및 응답이 다를 수 있으므로 검증 통과를 임의로 가정하지 않는다. 최초 등록이 이미 되어 있으면 최초 등록 성공을 재검증했다고 기록하지 않는다. 두 서버는 Ctrl+C로 종료하고 `Remove-Item Env:CH0810_LOCAL_ENABLED -ErrorAction SilentlyContinue`로 활성화를 끈다. 현재 오프라인 자동 테스트 및 실제 브라우저/LLM/PostgreSQL/MCP E2E 실행은 NOT_RUN이다. 수업에서 실행 증거로 확인한다.
