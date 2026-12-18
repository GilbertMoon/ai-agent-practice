# SS01 LangChain Deep Agents 수업 그림

SafetyMate(산업안전 RAG → Deep Agent → 이벤트 기반 개인 에이전트 + HITL 승인 → FastAPI·React) 강의안에서 쓰는 그림 모음이다.
모든 그림은 1920×1080이고 SVG 원본과 PNG가 함께 있다. 그림 속 함수·도구·상태·이벤트 이름은 starter-kit 코드
(`backend/app`, `frontend/src`)의 실제 이름이다. 오른쪽 위 단계 표시 띠에서 채워진 칸이 그 그림의 단계다.

## 다시 만들기

```powershell
python images\special-sessions\01-deep-agents\tools\make_stage_images.py --png          # 전체
python images\special-sessions\01-deep-agents\tools\make_stage_images.py --png --only stage03
```

- 표준 라이브러리만 쓴다. `--png`는 설치된 Chrome 또는 Edge를 headless로 띄워 SVG를 1920×1080으로 캡처한다.
- 글꼴은 `Noto Sans KR → Malgun Gothic` 순서로 찾는다. 코드 글자는 `Consolas`.
- 글자가 카드보다 길면(추정 폭) 실행 끝에 `WARN` 줄이 나온다. 고친 뒤에는 PNG를 직접 열어 확인한다.
- `setup/` 그림 9종은 이 스크립트로 만들지 않았다(같은 모양을 따라 그렸다).

## STAGE 1

STAGE 1(PDF→청크, 임베딩+pgvector, 질의·검색)은 기존 `images/ss01/stage1/knowledge-flow.svg`,
`images/ss01/stage1/evidence-check.svg`를 쓴다. 여기서 다시 만들지 않았다.

## 그림 목록

### 전체

**`overview/ss01_overview_01_cumulative_architecture`** — SafetyMate는 STAGE 1~4를 아래에서 위로 쌓아 만든다.
그림 읽는 법: 아래 띠(STAGE 1 지식·검색)부터 위로 읽는다. 각 띠의 칸 4개가 그 교시에 추가되는 부품이고, 위 층은 아래 층을 지우지 않고 그대로 쓴다.
오른쪽 점선 칸은 기본 Kit 실습 밖의 심화(선택) 주제다.

### STAGE 2 · Deep Agent

**`stage02/ss01_stage02_01_rag_vs_deep_agent`** — RAG 파이프라인과 Deep Agent의 차이.
그림 읽는 법: 왼쪽은 1교시 RAG로, 검색 1회 → LLM 1회 순서가 코드에 고정돼 있다. 오른쪽은 `create_deep_agent(name="basic_rag_agent")`로,
LLM과 Tools(`write_todos`, `search_documents`) 사이를 모델이 필요한 만큼 오간다. 같은 검색기를 쓰고 순서를 정하는 주체만 다르다는 점을 짚는다.

**`stage02/ss01_stage02_02_coordinator_subagent`** — Coordinator가 `task`로 Subagent 2개에 차례로 위임한다.
그림 읽는 법: 위 카드가 Coordinator(`name="safetymate"`, TODO 2-4)다. ① `research-analyst`에 먼저 맡기고, 그 결과를 받은 뒤 ② `safety-analyst`에 맡긴다.
점선 화살표는 돌아오는 결과(`EVIDENCE:`, `RECOMMENDATION:`)와 파일 전달이다. 아래 띠는 공유 작업공간과 꺼 둔 기본 도구다.

**`stage02/ss01_stage02_03_planning_todo`** — `write_todos` 계획과 상태(`pending`/`in_progress`/`completed`).
그림 읽는 법: 위 세 칸은 같은 todos 목록이 시간에 따라 바뀌는 모습이다(왼쪽 → 오른쪽). 아래 줄은 코드 경로로,
`TodoListMiddleware()` → `write_todos` 호출 → `state["todos"]` → `plan_updated` SSE 이벤트 → PlanView 탭 순서다.

**`stage02/ss01_stage02_04_tool_calling`** — `@tool` 함수가 스키마가 되고, 모델이 `tool_call`로 요청한다.
그림 읽는 법: 위 줄 ①→③, 오른쪽 아래로 내려와 ④→⑥ 순서(ㄷ자)로 읽는다. ①은 TODO 2-1의 `search_documents`,
⑤의 `chunk_id`가 ⑥ 답변의 `[[chunk_id]]` 인용으로 이어지는 것을 강조한다.

**`stage02/ss01_stage02_05_virtual_filesystem`** — 가상 파일시스템과 보고서 산출물.
그림 읽는 법: 왼쪽 세 역할이 쓰는 파일이 가운데 `FilesystemBackend(virtual_mode=True)`의 `workspace/<user_id>/<run_id>/` 폴더에 모인다.
오른쪽은 서버가 `reports.py`로 9·10절(출처, 승인 상태)을 붙여 보고서를 완성하고 API·화면 탭으로 보여 주는 단계다.

### STAGE 3 · 개인 에이전트

**`stage03/ss01_stage03_01_event_decision_flow`** — 이벤트 도착 → `register` → `pre_gate` → Deep Agent → `finalize`.
그림 읽는 법: 윗줄을 왼쪽에서 오른쪽으로 읽고, `pre_gate()`(TODO 3-1)에서 세 갈래로 나뉜다: 같은 버전 재수신(existing), 서버가 LLM 없이 끝내는 SILENT(deterministic),
Deep Agent(agent). agent 경로는 `submit_decision`(LLM 제안) → `finalize()`(서버 확정, TODO 3-4)로 내려가며, 왼쪽 아래가 최종 `runs.status`다.

**`stage03/ss01_stage03_02_personalization_state`** — 프로필과 이전 처리 상태로 개인화한다.
그림 읽는 법: 위쪽은 조회 도구 3개가 `get_case_context()` 하나로 묶여 Coordinator에 들어가는 구조다(TODO 3-2는 `get_user_profile`).
아래쪽은 `data/events/replay_order.json`의 건설현장 담당자 재생 순서로, 같은 사건의 버전·재게시에 따라 path와 판단이 어떻게 달라지는지 보여 준다("기대"는 재생 순서 파일의 기대값이다).

**`stage03/ss01_stage03_03_action_silent_hold`** — 판단 3종과 `reason_code`, 서버 강등 규칙.
그림 읽는 법: 세 열이 `ACTION`/`SILENT`/`HOLD`이고 각 열에 쓸 수 있는 `reason_code`와 그다음 일이 있다. ¹ 표시는 `pre_gate`가 LLM 없이 정하는 SILENT다.
아래 띠는 `apply_action_rules`(TODO 3-4)가 ACTION을 HOLD로 바꾸는 네 경우다.

**`stage03/ss01_stage03_04_hitl_approve_resume`** — `interrupt` → 승인/거절 → 같은 run 재개 → Mock Outbox.
그림 읽는 법: 윗줄 ①~④, 오른쪽에서 내려와 아랫줄 ⑤~⑦ 순서로 읽는다. 강조한 칸(②④⑤)이 HITL의 핵심(멈춤·사람의 결정·`Command(resume=…)`로 재개)이다.
아래 점선 띠는 대기 중 예외(`EXPIRED`, `SUPERSEDED`)로, 어느 쪽도 자동 승인·발송하지 않는다.

### STAGE 4 · 제품화

**`stage04/ss01_stage04_01_fastapi_react`** — React(Vite :5173) ↔ FastAPI(:8001) ↔ runs.py ↔ PostgreSQL.
그림 읽는 법: 왼쪽 화면 구성요소가 HTTP로 가운데 API를 부르고, 진행 상황은 점선(SSE)으로 돌아온다. 오른쪽은 실행 오케스트레이터와 두 스키마
(`ss01_safetymate`, `ss01_checkpoints`)다. TODO 4-2 표시는 SSE 엔드포인트다.

**`stage04/ss01_stage04_02_sse_progress`** — `run_events` 테이블 기반 SSE와 실제 이벤트 이름.
그림 읽는 법: 윗줄은 이벤트가 저장되고 전송되는 경로다. 가운데 세 줄은 ACTION 실행 한 번에서 나오는 이벤트 순서이며(`useRunStream.ts`의 `STREAM_TYPES`),
승인 대기에서 `stream_paused`로 멈췄다가 승인 후 `stream_end`로 끝난다. 아래 두 칸은 재연결과 종료 조건이다.

**`stage04/ss01_stage04_03_langsmith_trace`** — 명령별 LangSmith 루트 run 이름과 Trace 펼친 모양.
그림 읽는 법: 왼쪽 표에서 실행한 명령으로 찾을 run 이름(`ss01_retrieval`, `ss01_basic_agent`, `safetymate_initial`/`_nudge`/`_resume`, `ss01_eval_*`)을 고른다.
오른쪽은 `safetymate_initial`을 펼친 예시 순서이고, `safetymate_resume`과는 metadata의 `thread_id`(= run_id)로 이어진다.

**`stage04/ss01_stage04_04_agent_vs_single_call`** — Deep Agent와 Single-call(baseline) 비교.
그림 읽는 법: 왼쪽 두 카드는 같은 입력에서 구조만 다른 두 방식이고, 오른쪽 표는 `compare.ps1` 결과 표의 실제 행 이름이다.
"측정값" 칸은 학생이 자기 실행 결과로 채운다. 같은 판단이라면 추가 토큰·시간이 무엇을 샀는지 토론한다.

**`stage04/ss01_stage04_05_sse_push_vs_polling`** — SSE는 push인가, polling인가(STAGE 4 이론 "FastAPI와 SSE Streaming"에서 쓴다).
그림 읽는 법: 위 세 카드는 Polling·SSE·WebSocket의 요청 횟수와 방향을 비교한다. 아래 줄은 SafetyMate의 실제 구현이다.
Agent 실행이 `run_events`에 기록하고, FastAPI `stream()`이 0.5초마다 새 `seq`를 조회해(서버 안쪽 polling) 새 행을
`to_sse`(TODO 4-2)로 바꿔 열린 연결로 보낸다(브라우저 쪽 push). 브라우저는 0.5초마다 새 요청을 보내지 않는다.

### 심화 · 선택

**`advanced/ss01_advanced_01_hackathon_architecture`** — 해커톤 경로 A(직접 구현) vs 경로 B(LangChain·LangGraph).
그림 읽는 법: 같은 줄의 왼쪽(A)과 오른쪽(B)은 같은 일을 하는 부품이고, 가운데 칩은 두 경로가 같게 유지하는 정책이다.
아래 점선 띠는 `hackathon.ps1 -DescribeAgent`가 보여 주는 기존 Deep Agent 구성과의 대응이다. 공식 해커톤 요건이 아니라 과정 권장 사항이다.

**`advanced/ss01_advanced_02_model_routing`** — 역할별 모델 선택(`SS01_COORDINATOR_MODEL`/`SS01_RESEARCH_MODEL`/`SS01_SAFETY_MODEL`).
그림 읽는 법: 왼쪽 `.env`에서 비운 역할은 `CHAT_MODEL`을 쓰고, `role_models()`가 세 역할이 모두 같으면 기본 단일 모델 경로로 간다.
다르면 오른쪽 세 역할에 각각 다른 모델 객체가 붙는다. 도구·프롬프트·서버 규칙은 바뀌지 않는다.

**`advanced/ss01_advanced_03_always_on_scheduling`** — 외부 공지 상시 수집(`collect-notices.ps1`, 선택 · Phase 2 개념).
그림 읽는 법: 윗줄은 Kit에 있는 수집기 흐름(출처 → `collect_once()` → 항목 분류)이고, 오른쪽 아래 "전달"은 기본으로 꺼져 있다가 켜면 STAGE 3 `submit_event`로 들어간다.
왼쪽 아래 점선 칸은 Kit에 없는 운영 개념(OS 스케줄러, 웹훅 푸시)이며 기본 실습에서는 다루지 않는다.

**`advanced/ss01_advanced_04_single_call_vs_deep_agent_measured`** — 같은 질문 9개에 대한 Single-call과 Deep Agent의 실측 비교(2026-12-15, 18회, 채점 방식 v1).
그림 읽는 법: 윗줄은 정확도(분모가 서로 달라 분수로 적었다), 아랫줄은 입력 토큰과 시간 합계다. 표본이 작은 1회 측정이며 질문 하나에 답하는 일만 쟀다.

**`advanced/ss01_advanced_05_when_to_use_deep_agents`** — Deep Agents를 언제 쓰는가: Single-call → 고정 워크플로 → Deep Agent.
그림 읽는 법: 왼쪽에서 시작해 필요한 기능이 있을 때만 오른쪽으로 간다. 아래 6개 질문에 "예"가 거의 없으면 Deep Agent의 추가 비용을 설명하기 어렵다.
