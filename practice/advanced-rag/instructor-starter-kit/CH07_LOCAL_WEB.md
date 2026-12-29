# Chapter 07 — React 로컬 Agentic RAG LIVE 통합 실습

선택 실습 (예상 30~40분, 기존 DB·키 준비 기준). 기존 Chapter 07의 19개 STEP과 기본 240분 진도는 유지한다. 실제 OpenAI LLM의 Tool Calling과 로컬 React/Vite → FastAPI → LangGraph → PostgreSQL/pgvector를 연결한다. Supabase REST/Storage, Vercel, SQLite, Streamlit은 사용하지 않는다. 기존 PostgreSQL 서버 및 학생 개인 스키마를 그대로 사용한다.

교육용 합성 검색 문서 3건과 서버에서 만든 합성 PDF만 사용한다. Query Agent는 검색만 수행하며 문서 등록·삭제·임베딩 저장 도구를 받지 않는다. 검색 corpus 준비는 고정 API와 명시적 사용자 승인으로만 수행한다. Parser 진단은 실제 로컬 pypdf/pypdfium2를 호출하지만 저장과 연결하지 않는다. Chapter 06 interrupt 승인과 동일한 서버 대기 기능이라고 설명하지 않는다. 모델·Embedding 호출은 실제 과금될 수 있다.

## A. 학생 Fork 최신화 및 오프라인 검사

저장소 루트에서 개인 변경을 보존한다. upstream이 없을 때만 추가한다.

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
python -m pytest -q test_ch07_local_web.py
```

fast-forward 불가 시 강제 reset하지 말고 별도 브랜치에서 합친다. 가상환경이 없으면 Starter Kit README의 준비 절차를 사용한다. 제공 파일 `ch07_local_api.py`, `ch07_local.jsx`, `ch07-local.html`은 그대로 실행하거나 개인 브랜치에서 수정한다. 기존 운영 API/UI와 Chapter 06 파일은 변경하지 않는다. 테스트는 모의 모델/DB와 실제 LangGraph 및 로컬 Parser를 사용한다. 실제 모델 선택과 브라우저 연동을 대신하지 않는다.

## B. 로컬 서버 실행

기존 개인 PostgreSQL의 DB_HOST, DB_PORT, DB_NAME, DB_USER, DB_PASSWORD, DB_SSLMODE, DB_SCHEMA와 pgvector 및 poc_chunks 테이블을 재사용한다. 기존 localhost DB라면 DB_LOCAL_DEV=1도 유지한다. 원격 DB는 기존 TLS/역할 정책을 유지한다. DB 권한 또는 환경 오류는 HOLD이며 다른 학생의 스키마나 공용 스키마로 우회하지 않는다.

서버의 기존 .env 또는 안전하게 설정한 환경변수에 OPENAI_API_KEY, CHAT_MODEL, POC_TOKEN이 필요하다. CHAT_MODEL은 실제 Tool Calling을 지원하는 승인된 모델이어야 한다. 키는 브라우저나 Git에 넣지 않는다. 서버 활성화와 호출 상한은 아래처럼 설정한다. 기존 8000번 API 서버(Chapter 06 포함)는 먼저 종료한다.

터미널 A (Starter Kit):

```powershell
$env:RAG_DB_BACKEND = 'postgres'
$env:CH07_LOCAL_ENABLED = '1'
$env:CH07_LOCAL_MAX_CALLS = '30'
$env:LANGSMITH_TRACING = 'false'
$env:LANGSMITH_TRACING_V2 = 'false'
$env:LANGCHAIN_TRACING = 'false'
$env:LANGCHAIN_TRACING_V2 = 'false'
python -m uvicorn ch07_local_api:app --host 127.0.0.1 --port 8000 --workers 1 --env-file .env
```

이미 환경변수로 설정했으면 --env-file .env만 생략한다. 상한은 프로세스 단위 모델·Embedding 호출 시도 합계(최대 60)이며 청구 횟수가 아니다.

터미널 B (같은 Starter Kit):

```powershell
npm run dev -- --host 127.0.0.1
```

브라우저에서 http://127.0.0.1:5173/ch07-local.html (Vite가 출력한 포트 우선)을 열고 POC_TOKEN을 입력한다. 기존 Vite proxy가 /api 요청을 8000번 포트로 전달한다.

## C. 웹 화면에서 검증

| 순서 | 실행 | 기대/판정 기준 |
|---|---|---|
| 1 | 연결 확인 | OK, db=postgres |
| 2 | 등록 요청 → 거절 | REJECTED, 쓰기 및 외부 호출 0 |
| 3 | 다시 등록 요청 → 승인 | 처음에는 ACTIVE, 합성 3건(부분 준비 시 누락 건수만), Embedding 배치 시도 1회; 기존 준비 상태면 SKIPPED 및 쓰기 0 |
| 4 | 안전대 실제 수량, 예산 2 | 실제 LLM이 요청한 검색 도구와 인자·call ID를 기록. 검증 성공 시 8개, FALL-01 |
| 5 | 안전대 실제 수량과 관리 절차, 예산 2 | 검증 성공 시 8개 / 사용 전 점검, FALL-01·MGMT-01, 도구별 근거 이력 표시 |
| 6 | 같은 복합 질문, 예산 1 | 실행 시도 1회 이하; 근거 부족이면 보류. 한 번에 충분한 근거를 찾으면 완료 가능 |
| 7 | 날씨 또는 모호한 안전대 수량 | ABSTAINED, 도구·모델·Embedding 호출 0, 출처 없음 |
| 8 | Parser Agent: 디지털 PDF | 성공 시 WAITING_APPROVAL, 진단 도구/품질 표시, 저장·Embedding 없음 |
| 9 | Parser Agent: pypdf 품질 실패 주입, 예산 2 | pypdf 선택 시 실패 표시; 모델이 대체 도구 선택하면 성공 가능. pypdfium2를 먼저 선택할 수도 있음 |
| 10 | Parser Agent: 빈 PDF | 품질 성공 불가; 보류 또는 명시적 오류, 예산 초과·저장 없음 |

LLM은 실행 시 도구를 스스로 선택하므로 호출 순서와 횟수를 고정 기대값으로 채점하지 않는다. 등록·거절·예산·허용 목록·최종 근거 검증은 고정 정책이다. 복합 질문에서 한 번의 도구 호출로 충분한 근거를 확보하는 경우도 정상이다. 모델이 잘못된 인자/복수 동시 요청/미허용 도구를 요청하거나 응답 형식에 실패하면 안전하게 종료한다. 유효한 모델 선택 및 근거가 확보되지 않았다면 LIVE 성공으로 기록하지 않는다. 동일 예산에서 실제 선택·결과·호출 수를 비교한다.

기존 기본 실습의 BM25를 변경하지 않는다. 이 부록의 keyword_search는 간단한 키워드 겹침 검색, hybrid_search는 키워드와 실제 pgvector 순위의 RRF 결합이다. 실제 LLM 최종 응답은 제한된 합성 정답/출처 계약을 통과한 값만 표시한다. UI에는 완료 후 Node 이력, 도구 이름, 인자, call ID, 호출별 후보 출처, 최종 검증 출처 및 모델·Embedding 시도 수가 표시된다. 토큰/Node 실시간 스트리밍은 구현하지 않는다.

## D. 범위 및 종료

이 부록은 별도 로컬 교육용 앱이며 기존 서비스에 자동 배포하지 않는다. 실제 로그인/권한 분리, OCR, 실제 PDF 업로드 및 인덱싱 승인 후 저장 연결, 공식 create_agent/Middleware, LangSmith 전송, 재시도·운영 Harness는 범위 밖이다. Parser 진단 성공은 저장 성공이 아니다. 기존 문서를 덮어쓰거나 삭제하지 않으며 합성 검색 자료만 개인 스키마에 남는다.

Ctrl+C로 두 서버를 종료한다. `Remove-Item Env:CH07_LOCAL_ENABLED -ErrorAction SilentlyContinue`로 활성화를 끈다. 실제 출력·경과시간·오류·비용을 키 없이 기록한다. 배포 시점에 오프라인 API 테스트 및 실제 브라우저/LLM/PostgreSQL 연결은 NOT_RUN이며 수업에서 직접 검증한다. PASS는 실행 증거가 있을 때만 부여한다.
