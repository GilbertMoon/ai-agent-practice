# Chapter 06 — 로컬 웹 End-to-End 통합 실습

선택 부록 C (예상 25~35분, 미리 준비된 DB·키 기준). 기본 STEP 01~16은 변경하지 않는다. React/Vite, FastAPI, LangGraph, 기존 PostgreSQL/pgvector, 실제 OpenAI Chat Model 및 Embedding을 연결한다. Supabase REST/Storage, Vercel 배포, SQLite, Streamlit은 사용하지 않는다. 기존 PostgreSQL 서버는 그대로 사용하므로 서버 자체가 반드시 localhost일 필요는 없다. 웹/API 서버만 localhost에 띄운다.

**주의:** 승인된 교육용 합성 문서 한 건과 고정 질문만 쓴다. 기존 자료를 덮어쓰거나 삭제하지 않는다. 실습은 개인 스키마의 기존 `poc_chunks`에 전용 ID를 한 건 추가한다. 실제 모델·Embedding API 과금이 발생할 수 있다. 키와 토큰은 서버 환경변수에서만 읽으며, 브라우저에는 실습용 POC_TOKEN만 직접 입력한다. 실제 데이터, 운영 계정, 공유 스키마, 실제 산업안전 판단에 사용하지 않는다.

## C01. 최신 소스와 환경 (Windows PowerShell)

학생 Fork의 저장소 루트에서 자신의 변경 사항을 먼저 확인한다. upstream이 없다면 추가하고, 이미 있다면 생략한다.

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
python -m pytest -q test_ch06_local_web.py
```

로컬 변경·분기 때문에 fast-forward가 불가능하면 파일을 지우거나 강제 reset하지 말고 별도 작업 브랜치에서 합친다. 기존 가상환경이 없다면 Starter Kit README의 준비 절차를 사용한다. 오프라인 API 테스트는 실제 FastAPI/LangGraph와 모의 DB·LLM을 이용하며, 브라우저와 실제 PostgreSQL·LLM 연동 검증을 대신하지 않는다. 새 파일 `ch06_local_api.py`, `ch06_local.jsx`, `ch06-local.html`을 그대로 실행하거나 개인 브랜치에서 수정한다. 기존 `api/index.py`, `src.jsx`, Vite 설정은 변경하지 않는다.

## C02. 서버 실행

기존에 검증한 개인 PostgreSQL 환경의 DB_HOST, DB_PORT, DB_NAME, DB_USER, DB_PASSWORD, DB_SSLMODE, DB_SCHEMA를 유지한다. 기존 로컬 개발 구성은 DB_LOCAL_DEV=1과 loopback DB_HOST를 그대로 쓴다. 원격 PostgreSQL은 기존 역할·TLS 정책을 그대로 따른다. 기존 pgvector 및 개인 스키마의 poc_chunks 테이블이 필요하며 새 DB나 테이블을 만들지 않는다. 연결 실패 시 HOLD; 다른 계정이나 공용 스키마로 우회하지 않는다.

기존 서버용 `.env` 또는 안전하게 설정한 환경변수에 OPENAI_API_KEY, CHAT_MODEL, POC_TOKEN이 있어야 한다. 실제 키를 명령 예시·소스·커밋·브라우저에 넣지 않는다. `.env` 파일을 쓰는 경우 아래 --env-file 옵션을 사용하고, 이미 환경변수로 설정했다면 해당 옵션만 뺀다.

터미널 A (Starter Kit, 기존 8000번 API가 실행 중이면 종료):

```powershell
$env:RAG_DB_BACKEND = 'postgres'
$env:CH06_LOCAL_ENABLED = '1'
$env:CH06_LOCAL_MAX_CALLS = '20'
$env:LANGSMITH_TRACING = 'false'
$env:LANGSMITH_TRACING_V2 = 'false'
$env:LANGCHAIN_TRACING = 'false'
$env:LANGCHAIN_TRACING_V2 = 'false'
python -m uvicorn ch06_local_api:app --host 127.0.0.1 --port 8000 --workers 1 --env-file .env
```

터미널 B (같은 Starter Kit, 기존 Vite가 있다면 재사용):

```powershell
npm run dev -- --host 127.0.0.1
```

브라우저에서 http://127.0.0.1:5173/ch06-local.html 을 연다(Vite가 다른 포트를 출력하면 그 포트를 사용). 기존 Vite proxy가 /api를 8000으로 전달한다. POC_TOKEN 입력 후 연결 확인: OK, db=postgres, checkpoint=memory. 실제 키는 백엔드에만 있다.

## C03. 화면 실습과 PASS 기준

| 순서 | 웹 화면 동작 | 기대 결과 |
|---|---|---|
| 1 | 등록 요청(처음 실행, 합성 자료 미등록 상태) | WAITING_APPROVAL, next=review, provider_attempts=0, writes=0 |
| 2 | 거절 | REJECTED, provider_attempts=0, writes=0 |
| 3 | 다시 등록 요청 → 승인(5분 이내) | ACTIVE, provider_attempts=1, writes=1 |
| 4 | 연결 확인 → 등록 요청 다시 | document_ready=true; SKIPPED, writes=0, provider_attempts=0 |
| 5 | 새 Thread → A동 안전대 실제 보유 수량은? | COMPLETED, 8개, 출처 1건, Embedding/LLM 시도 2회 |
| 6 | 같은 Thread → 필요 수량은? | COMPLETED, 10개, 기존 턴 기록 유지, 현재 출처 1건 |
| 7 | 같은 Thread → 오늘 날씨 어때? | ABSTAINED, 출처 없음, provider_attempts=0, retrieve/generate 미방문 |
| 8 | 새 Thread → 필요 수량은? | ABSTAINED, 출처 없음, provider_attempts=0 |
| 9 | 승인 대기 5분 초과(미등록 상태에서 선택) | 승인해도 REJECTED_EXPIRED, 쓰기 0 |

이미 합성 문서가 저장되어 있으면 1~3, 9번을 새로 검증했다고 기록하지 않는다. 이전 실습 데이터를 삭제하지 않고 해당 행은 NOT_RUN/N/A로 기록하거나 교수자가 별도 개인 실습 환경을 준비한다. 정상 답변을 얻지 못하면 LLM 출력이 정해진 수량 계약을 충족했는지 확인하고 결과를 FAIL/HOLD로 기록한다. 실제 비용·호출 수는 제공자 대시보드와 대조한다. provider_attempts는 프로세스의 시도 횟수이지 청구 횟수가 아니다.

질의 중 Node 이름은 NDJSON으로 브라우저에 전달된다(토큰 스트리밍 아님). 이전 턴의 답·출처는 초기화하되 최근 10턴의 기록은 보존한다. 후속 질문은 교육용 규칙으로 해석한다. 새 Thread는 상태가 분리된다. 승인 요청은 실제 LangGraph interrupt/Command 재개를 쓴다. 승인 만료·요청 ID·지문을 확인한 뒤에만 저장한다.

## C04. 한계와 종료

서버 종료 후 Checkpoint와 승인 대기는 사라지고 PostgreSQL에 저장된 문서는 남는다. 이 부록의 Checkpoint는 InMemorySaver이며 PostgreSQL 영속 Checkpoint는 별도 B1 범위다. 단일 사용자 로컬용으로 실제 로그인·권한 분리·다중 서버·범용 검색/검증·PDF 등록·배포는 범위 밖이다. 한 개의 합성 문서와 고정 질문만 검증하며, 실제 서비스 품질 평가는 아니다. 기존 PostgreSQL의 개인 스키마 연결 정책과 데이터는 그대로 유지한다.

두 터미널에서 Ctrl+C로 종료한다. API 활성화를 끄려면 `Remove-Item Env:CH06_LOCAL_ENABLED -ErrorAction SilentlyContinue`를 실행한다. 실행 결과는 비밀값 없이 기록한다. 본 예제는 제공 시점에 오프라인 API 테스트 및 실제 PostgreSQL·LLM·브라우저 통합 실행을 검증하지 않았으므로 첫 실행에서 C01~C03을 직접 확인해야 한다.
