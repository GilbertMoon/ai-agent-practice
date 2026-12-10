"""Build chapter02/public_abstraction.json: Level 1 / Level 2 group definitions (UI v1.1, STEP 02).

The original execution flow (public_execution_flow.json) is never modified. Levels 1 and 2 are
*derived views* of it: each level declares groups whose member_occurrence_ids form an exact
partition of the pipeline's occurrences, so every displayed node and edge traces back to real data
and no call relationship can be invented (a hidden node is always inside a group that is itself
shown, so A -> B -> C never collapses into "A calls C").

Invariants enforced here and re-checked by validate_public_data.py:
  * every member occurrence exists and belongs to the group's pipeline
  * the member sets of one level partition that pipeline exactly (no gaps, no overlap)
  * all members of a group share one lane
  * representative_occurrence_id is a real member, or null for an explicit CONCEPT_GROUP
  * level 2 refines level 1 (every level-2 group lies inside exactly one level-1 group)
  * stage_id exists in the pipeline's stage list

Deterministic: same inputs -> byte-identical output.

usage: python architecture/scripts/build_abstraction.py [--check]
"""
import json
import sys
from pathlib import Path

ARCH = Path(__file__).resolve().parents[1]
CH = ARCH / "chapter02"
OUT = CH / "public_abstraction.json"
SCHEMA_VERSION = "1.0.0"

# ---------------------------------------------------------------- stage bands (STEP 03.2)
STAGES = {
    "query": [
        ("q.s1", "1. 사용자 입력 및 요청", "질문을 입력하고 브라우저가 백엔드로 요청을 보낸다."),
        ("q.s2", "2. API 요청 검증 및 실행 모드", "요청 본문을 검증하고 MOCK·FIXTURE·LIVE 실행 모드를 정한다."),
        ("q.s3", "3. 문서 검색 및 근거 확인", "질문을 분류하고 모드에 맞는 방법으로 근거 문서를 찾는다."),
        ("q.s4", "4. LCEL 답변 생성", "근거가 있으면 모델을 고르고 LangChain 실행 체인으로 답변을 만든다."),
        ("q.s5", "5. 구조화 출력 및 출처 검증", "구조화된 출력과 인용 출처가 계약을 지키는지 검사한다."),
        ("q.s6", "6. 응답 및 화면 렌더링", "응답을 구성해 돌려주고 화면에 답변·근거·검증 결과를 표시한다."),
    ],
    "indexing": [
        ("i.s1", "1. Chapter 01 문서 적재", "이전 Chapter에서 PDF를 임베딩해 벡터 테이블에 저장한 단계이다."),
        ("i.s2", "2. Chapter 02 검색 (읽기)", "Chapter 02는 적재된 청크를 읽기 전용으로 검색한다."),
    ],
    "exec-compare": [
        ("x.s1", "1. 비교 요청 (브라우저)", "실행 방식 비교 패널에서 요청을 보낸다."),
        ("x.s2", "2. 백엔드 LCEL 실행 방식", "같은 체인을 네 가지 실행 방식으로 수행한다."),
        ("x.s3", "3. 결과 응답 및 표시", "측정 결과를 돌려주고 비교 표로 보여 준다."),
    ],
    "observability": [
        ("o.s1", "1. 서버 기본 상태", "질의응답 서버는 추적을 끈 상태로 시작한다."),
        ("o.s2", "2. 승인된 합성 Trace 실행", "교수자가 승인해 실행하는 별도 스크립트가 합성 입력으로 Trace를 보낸다."),
        ("o.s3", "3. Trace 조회", "보낸 Trace를 다시 읽어 확인한다."),
    ],
}

# (group_id, label, sublabel, lane, stage_id, representative or None, [members], description, input, output, condition)
G = {
    ("query", 1): [
        ("q1.request", "사용자 질문 및 요청", "React 화면 → fetch", "BROWSER", "q.s1", "ask",
         ["app-render", "ui-question", "ui-ask", "ask", "callquery-request"],
         "화면을 그리고 질문을 입력받아 submit 이벤트에서 POST /api/query 요청을 보낸다.",
         "사용자가 입력한 질문 문자열, 실행 모드 선택", "HTTP 요청 (JSON 본문)", "모든 질의 (MOCK·FIXTURE·LIVE)"),
        ("q1.api-entry", "API 요청 검증 및 실행 모드", "Pydantic · 모드 · LIVE 접근", "BACKEND", "q.s2", "query",
         ["query-model", "query", "mode-decision", "check-live-access", "take-live-slot", "recorder-create"],
         "요청 본문을 Pydantic으로 검증하고 실행 모드를 정한다. LIVE일 때만 접근 권한과 호출 한도를 확인한다.",
         "HTTP JSON 본문, Authorization 헤더", "검증된 Query 객체와 실행 모드 (또는 HTTP 422·403·429)",
         "모든 질의. LIVE 접근 확인은 body.live=true일 때만 실행"),
        ("q1.retrieval", "질문 분류 및 문서 검색", "route · retrieve · DB · 임베딩", "BACKEND", "q.s3", "retrieve",
         ["route", "is-regulation", "retrieve", "retrieve-mode", "retrieve-fixture", "retrieve-live",
          "load-db-settings", "embedding-model-name", "db-connect", "verify-identity",
          "embed-question", "embed-query-lib", "search-personal", "schema-object", "validate-rows"],
         "질문 종류를 분류하고 실행 모드에 따라 근거를 찾는다. MOCK은 검색 없음, FIXTURE는 합성 근거, LIVE는 임베딩 후 벡터 검색이다.",
         "질문 문자열, 실행 모드", "근거 문서 청크 0~4건", "모든 질의 (검색 방법은 모드별로 분기)"),
        ("q1.answer", "근거 확인 및 답변 생성", "evidence · 모델 선택 · generate", "BACKEND", "q.s4", "generate-answer",
         ["evidence-decision", "select-model", "create-openai", "generate-answer", "parse-error-summary"],
         "근거가 있는지 확인하고, 있으면 모델을 골라 답변 생성을 지시한다. 근거가 없으면 모델을 부르지 않고 보류한다.",
         "질문, 질문 종류, 근거 목록", "답변 결과 또는 NO_EVIDENCE 보류", "근거 1건 이상일 때만 모델 호출"),
        ("q1.lcel", "LangChain LCEL 실행", "프롬프트 → 모델 → 파서", "BACKEND", "q.s4", "chain-invoke",
         ["build-rag-chain", "chain-invoke", "build-prompt-input", "rag-prompt", "fixture-model",
          "chatopenai-invoke", "cb-start", "cb-end", "answer-parser", "rag-answer"],
         "입력 구성 → ChatPromptTemplate → Chat Model(또는 Fixture Model) → PydanticOutputParser 순서로 실행 체인을 돌린다.",
         "질문·질문 종류·근거가 담긴 dict", "RagAnswer 객체 (또는 OutputParserException)",
         "근거가 있을 때. FIXTURE는 Fixture Model, LIVE는 ChatOpenAI"),
        ("q1.validate", "구조화 출력 및 출처 검증", "validate_sources", "BACKEND", "q.s5", "validate-sources",
         ["validate-sources", "parse-citations"],
         "모델이 인용한 출처가 실제로 검색된 근거인지, 인용 계약을 지켰는지 검사한다.",
         "RagAnswer, 검색된 근거 목록", "validation PASS 또는 UNKNOWN_SOURCE·CITATION_CONTRACT 오류",
         "모델이 답변을 돌려준 경우"),
        ("q1.response", "응답 구성 및 HTTP 반환", "build_response · 미들웨어", "BACKEND", "q.s6", "build-response",
         ["build-response", "query-error", "utf8-middleware"],
         "결과를 응답 dict로 만들고 UTF-8 JSON 미들웨어를 거쳐 HTTP 응답으로 돌려준다. 예외는 HTTP 503으로 바꾼다.",
         "모드·질문 종류·근거·답변 결과", "HTTP 200 JSON (또는 422·403·429·503)", "모든 질의"),
        ("q1.render", "응답 수신 및 화면 출력", "setResult · AnswerView", "BROWSER", "q.s6", "answer-view",
         ["callquery-response", "set-result", "app-rerender", "status-line", "ui-status", "answer-view", "ui-answer"],
         "응답을 받아 종류를 분류하고 React 상태를 바꿔 상태 줄·답변·근거·검증 결과를 화면에 표시한다.",
         "HTTP 응답 {kind, status, ok, traceId, body}", "화면에 표시된 상태 줄과 답변 영역", "모든 질의"),
        ("q1.ext-db", "Supabase PostgreSQL", "외부 서비스 · 네트워크 너머", "EXTERNAL", "q.s3", "db-ext-search",
         ["db-ext-connect", "db-ext-session", "db-ext-search"],
         "접속·인증, 신원 확인 SELECT와 SET LOCAL, poc_match_chunks 벡터 검색을 처리하는 외부 데이터베이스이다.",
         "TLS 연결, SQL 문과 질문 벡터", "연결, 계정·스키마 정보, 청크 행 최대 4건", "LIVE 모드에서만 호출"),
        ("q1.ext-embed", "Embedding API", "외부 서비스 · 네트워크 너머", "EXTERNAL", "q.s3", "ext-embeddings",
         ["ext-embeddings"],
         "질문 문자열을 1536차원 벡터로 바꿔 주는 외부 임베딩 서비스이다.",
         "질문 문자열", "1536차원 임베딩 벡터", "LIVE 모드에서만 호출 (재시도 0)"),
        ("q1.ext-chat", "Chat API (LLM)", "외부 서비스 · 네트워크 너머", "EXTERNAL", "q.s4", "ext-chat",
         ["ext-chat"],
         "프롬프트를 받아 답변 메시지를 돌려주는 외부 Chat 모델 서비스이다.",
         "ChatPromptValue (메시지 목록)", "AIMessage (JSON 본문)", "LIVE 모드에서 근거가 있을 때만 호출 (재시도 0)"),
    ],
    ("query", 2): [
        ("q2.ask", "ask(e) — submit 이벤트 처리", "App 화면·입력 요소 포함", "BROWSER", "q.s1", "ask",
         ["app-render", "ui-question", "ui-ask", "ask"],
         "App()이 그린 질문 입력창과 버튼에서 submit 이벤트를 받아 질문을 읽는다.",
         "submit 이벤트", "질문 문자열, 실행 모드", "사용자가 질문 버튼을 누를 때"),
        ("q2.callquery", "callQuery() — fetch POST /api/query", None, "BROWSER", "q.s1", "callquery-request",
         ["callquery-request"], "질문을 JSON 본문으로 만들어 POST /api/query를 보낸다.",
         "질문, live 여부, 토큰", "HTTP 요청", "모든 질의"),
        ("q2.query-model", "Query 요청 모델 검증 (Pydantic)", None, "BACKEND", "q.s2", "query-model",
         ["query-model"], "요청 본문을 함수 실행 전에 검증한다. 빈 질문·1000자 초과·모드 충돌은 422로 거부한다.",
         "HTTP JSON 본문", "Query 객체 또는 HTTP 422", "모든 /api/query 요청"),
        ("q2.query", "query(body, authorization)", "ModelCallRecorder 포함", "BACKEND", "q.s2", "query",
         ["query", "recorder-create"], "질의 처리를 조율하는 엔드포인트 함수이다. 모델 호출 횟수를 기록할 recorder를 만든다.",
         "검증된 Query 객체, Authorization 헤더", "응답 dict", "모든 질의"),
        ("q2.mode-decision", "모드 결정 (body.live / body.fixture)", "조건 분기", "BACKEND", "q.s2", "mode-decision",
         ["mode-decision"], "요청 본문을 보고 MOCK·FIXTURE·LIVE 중 실행 모드를 정한다.",
         "body.live, body.fixture", "실행 모드", "모든 질의"),
        ("q2.live-access", "check_live_access(authorization)", "take_live_slot 포함", "BACKEND", "q.s2", "check-live-access",
         ["check-live-access", "take-live-slot"], "LIVE 요청일 때만 토큰과 프로세스 단위 호출 한도를 확인한다.",
         "Authorization 헤더", "통과 또는 HTTP 403·429", "LIVE 모드일 때만"),
        ("q2.route", "route(question) — 질문 분류", "is_regulation 포함", "BACKEND", "q.s3", "route",
         ["route", "is-regulation"], "질문이 규정 질의인지 예방 질의인지 분류한다.",
         "질문 문자열", "regulation | prevention", "모든 질의"),
        ("q2.retrieve", "retrieve(question, mode, http_counts)", "검색 모드 분기 포함", "BACKEND", "q.s3", "retrieve",
         ["retrieve", "retrieve-mode"], "실행 모드에 따라 검색 방법을 고르는 검색 진입점이다. MOCK은 빈 목록을 돌려준다.",
         "질문 문자열, 실행 모드", "근거 목록 0~4건", "모든 질의"),
        ("q2.retrieve-fixture", "retrieve_fixture(question)", None, "BACKEND", "q.s3", "retrieve-fixture",
         ["retrieve-fixture"], "단어 겹침으로 합성 근거를 고른다. 외부 호출이 없다.",
         "질문 문자열", "합성 근거 최대 4건", "FIXTURE 모드일 때만"),
        ("q2.retrieve-live", "retrieve_live(question, http_counts)", "설정·모델명 사전 검사 포함", "BACKEND", "q.s3", "retrieve-live",
         ["retrieve-live", "load-db-settings", "embedding-model-name"],
         "DB 설정과 임베딩 모델명을 먼저 확인한 뒤 실제 검색을 수행한다.",
         "질문 문자열, http_counts", "근거 0~4건", "LIVE 모드일 때만"),
        ("q2.db", "connect(settings, read_only=True)", "verify_identity 포함", "BACKEND", "q.s3", "db-connect",
         ["db-connect", "verify-identity"], "읽기 전용으로 접속해 계정·스키마 신원을 확인하고 statement_timeout을 건다.",
         "DbSettings", "신원이 확인된 연결 (또는 DatabaseGateError)", "LIVE 모드일 때만"),
        ("q2.embed", "embed_question(question, http_counts)", "OpenAIEmbeddings 포함", "BACKEND", "q.s3", "embed-question",
         ["embed-question", "embed-query-lib"], "질문을 임베딩 벡터로 바꾸고 1536개의 유한 실수인지 확인한다.",
         "질문 문자열", "1536차원 벡터", "LIVE 모드일 때만"),
        ("q2.search", "search_personal_schema(conn, settings, vector)", "스키마 확인·행 검증 포함", "BACKEND", "q.s3", "search-personal",
         ["search-personal", "schema-object", "validate-rows"],
         "개인 스키마의 poc_match_chunks를 호출해 유사 청크를 찾고 행 계약을 검사한다.",
         "연결, 질문 벡터", "계약을 통과한 청크 행 최대 4건", "LIVE 모드일 때만"),
        ("q2.evidence", "근거 존재 확인 (if evidence)", "조건 분기", "BACKEND", "q.s4", "evidence-decision",
         ["evidence-decision"], "근거가 1건 이상인지 확인한다. 없으면 모델을 호출하지 않는다.",
         "근거 목록", "모델 호출 여부", "모든 질의"),
        ("q2.select-model", "select_chat_model(kind, http_counts)", "create_openai_chat_model 포함", "BACKEND", "q.s4", "select-model",
         ["select-model", "create-openai"], "FIXTURE면 Fixture Model, LIVE면 ChatOpenAI 객체를 고른다.",
         "모델 종류, http_counts", "모델 객체", "근거 1건 이상일 때"),
        ("q2.generate", "generate_answer(question, route, evidence, model)", "parse_error_summary 포함", "BACKEND", "q.s4", "generate-answer",
         ["generate-answer", "parse-error-summary"],
         "실행 체인을 만들어 호출하고 결과·오류를 정리한다. 근거가 없으면 조기 보류한다.",
         "질문, 질문 종류, 근거, 모델", "답변 결과 dict", "모든 질의"),
        ("q2.build-chain", "build_rag_chain(model)", None, "BACKEND", "q.s4", "build-rag-chain",
         ["build-rag-chain"], "입력 구성·프롬프트·모델·파서를 이어 붙여 RunnableSequence를 만든다.",
         "모델 객체", "RunnableSequence", "근거가 있을 때"),
        ("q2.chain-invoke", "chain.invoke() — RunnableSequence", None, "BACKEND", "q.s4", "chain-invoke",
         ["chain-invoke"], "LCEL 실행 체인을 한 번 실행한다.",
         "{question, route, evidence}", "RagAnswer", "근거가 있을 때"),
        ("q2.prompt-input", "build_prompt_input(inputs)", "LCEL 1단계", "BACKEND", "q.s4", "build-prompt-input",
         ["build-prompt-input"], "체인 입력 dict를 프롬프트가 쓸 payload로 바꾼다.",
         "{question, route, evidence}", "프롬프트 payload", "근거가 있을 때"),
        ("q2.prompt", "ChatPromptTemplate (RAG_PROMPT)", "LCEL 2단계", "BACKEND", "q.s4", "rag-prompt",
         ["rag-prompt"], "payload를 채워 모델에 보낼 메시지 목록을 만든다.",
         "프롬프트 payload", "ChatPromptValue", "근거가 있을 때"),
        ("q2.fixture-model", "Fixture Model — fixture_chat_model()", "LCEL 3단계 (FIXTURE)", "BACKEND", "q.s4", "fixture-model",
         ["fixture-model"], "외부 호출 없이 미리 정한 JSON 답변을 돌려주는 RunnableLambda이다.",
         "ChatPromptValue", "AIMessage(JSON)", "FIXTURE 모드일 때만"),
        ("q2.chat-model", "Chat Model — ChatOpenAI.invoke()", "LCEL 3단계 (LIVE) · 콜백 포함", "BACKEND", "q.s4", "chatopenai-invoke",
         ["chatopenai-invoke", "cb-start", "cb-end"],
         "외부 Chat API를 한 번 호출한다. 호출 직전·직후 콜백이 사용량과 종료 이유를 기록한다.",
         "ChatPromptValue", "AIMessage (또는 호출 예외)", "LIVE 모드일 때만 (재시도 0)"),
        ("q2.parser", "PydanticOutputParser (ANSWER_PARSER)", "LCEL 4단계 · RagAnswer 검증", "BACKEND", "q.s4", "answer-parser",
         ["answer-parser", "rag-answer"], "모델 응답을 RagAnswer 스키마로 엄격하게 검증한다. 어긋나면 예외를 던진다.",
         "AIMessage", "RagAnswer (또는 OutputParserException)", "근거가 있을 때"),
        ("q2.validate", "validate_sources(answer, evidence)", "parse_citations 포함", "BACKEND", "q.s5", "validate-sources",
         ["validate-sources", "parse-citations"], "인용한 출처 번호를 뽑아 검색된 근거와 대조하고 인용 계약을 확인한다.",
         "RagAnswer, 근거 목록", "validation PASS 또는 출처 오류", "모델이 답변을 돌려준 경우"),
        ("q2.build-response", "build_response(mode, question_type, evidence, result)", None, "BACKEND", "q.s6", "build-response",
         ["build-response"], "모드·질문 종류·근거·답변·검증 결과를 하나의 응답 dict로 만든다.",
         "모드, 질문 종류, 근거, 답변 결과", "응답 dict", "오류 없이 처리된 질의"),
        ("q2.query-error", "query() 예외 처리 → HTTP 503", "오류 경로", "BACKEND", "q.s6", "query-error",
         ["query-error"], "DB·모델 호출 예외를 잡아 HTTP 503과 추적 ID로 바꾼다.",
         "발생한 예외", "HTTP 503 + X-Trace-Id", "LIVE 모드에서 외부 호출이 실패할 때"),
        ("q2.middleware", "utf8_json(request, call_next) 미들웨어", None, "BACKEND", "q.s6", "utf8-middleware",
         ["utf8-middleware"], "응답을 charset=utf-8 JSON으로 내보낸다.",
         "응답 dict 또는 오류", "HTTP 응답", "모든 응답"),
        ("q2.callquery-response", "callQuery() — 응답 수신·분류", None, "BROWSER", "q.s6", "callquery-response",
         ["callquery-response"], "HTTP 응답을 받아 정상·오류·네트워크 실패로 분류한다.",
         "HTTP 응답 또는 fetch 실패", "{kind, status, ok, traceId, body}", "모든 질의"),
        ("q2.set-result", "setResult(result)", "App 재렌더링 포함", "BROWSER", "q.s6", "set-result",
         ["set-result", "app-rerender"], "결과를 React 상태에 넣어 화면을 다시 그린다.",
         "분류된 결과 객체", "변경된 화면 상태", "모든 질의"),
        ("q2.status", "statusLine(result)", "상태 줄 요소 포함", "BROWSER", "q.s6", "status-line",
         ["status-line", "ui-status"], "HTTP 상태와 실행 모드를 한 줄로 보여 준다.",
         "결과 객체", "상태 줄 텍스트", "모든 질의"),
        ("q2.answer-view", "AnswerView({ body })", "답변·근거·검증 영역 포함", "BROWSER", "q.s6", "answer-view",
         ["answer-view", "ui-answer"], "답변, 인용 근거, 검증 결과를 화면에 표시한다.",
         "응답 본문", "표시된 답변 영역", "응답 본문이 있을 때"),
        ("q2.ext-db-connect", "Supabase PostgreSQL ① 접속·인증", "외부 서비스", "EXTERNAL", "q.s3", "db-ext-connect",
         ["db-ext-connect"], "TLS 접속과 계정 인증을 처리한다.", "접속 요청", "연결", "LIVE 모드일 때만"),
        ("q2.ext-db-session", "Supabase PostgreSQL ② 신원 SELECT · SET LOCAL", "외부 서비스", "EXTERNAL", "q.s3", "db-ext-session",
         ["db-ext-session"], "현재 계정·스키마를 알려 주고 세션 제한을 적용한다.", "SQL 문", "계정·스키마 정보", "LIVE 모드일 때만"),
        ("q2.ext-db-search", "Supabase PostgreSQL ③ poc_match_chunks 벡터 검색", "외부 서비스", "EXTERNAL", "q.s3", "db-ext-search",
         ["db-ext-search"], "poc_match_chunks로 유사한 청크를 찾아 돌려준다.", "질문 벡터", "청크 행 최대 4건", "LIVE 모드일 때만"),
        ("q2.ext-embed", "Embedding API", "외부 서비스", "EXTERNAL", "q.s3", "ext-embeddings",
         ["ext-embeddings"], "질문 문자열을 1536차원 임베딩 벡터로 바꿔 주는 외부 서비스이다.", "질문 문자열", "1536차원 벡터", "LIVE 모드일 때만"),
        ("q2.ext-chat", "Chat API (LLM)", "외부 서비스", "EXTERNAL", "q.s4", "ext-chat",
         ["ext-chat"], "프롬프트를 받아 답변 메시지를 돌려준다.", "ChatPromptValue", "AIMessage", "LIVE 모드에서 근거가 있을 때만"),
    ],
    ("indexing", 1): [
        ("i1.ingest", "Chapter 01 문서 적재", "이전 Chapter 인계", "BACKEND", "i.s1", "i-ingest",
         ["i-pdf", "i-ingest"], "Chapter 01에서 PDF를 잘라 임베딩하고 벡터 테이블에 저장한 단계이다. Chapter 02에서는 실행하지 않는다.",
         "PDF 문서", "청크 + 임베딩 벡터", "Chapter 01에서 이미 수행 (설명용)"),
        ("i1.ext-embed", "Embedding API", "외부 서비스", "EXTERNAL", "i.s1", "i-ext-embeddings",
         ["i-ext-embeddings"], "적재할 청크를 벡터로 바꾼 외부 임베딩 서비스이다.", "청크 텍스트", "임베딩 벡터", "Chapter 01 적재 시"),
        ("i1.ext-db", "Supabase PostgreSQL · poc_chunks", "외부 서비스 · 벡터 테이블", "EXTERNAL", "i.s1", "i-ext-supabase",
         ["i-ext-supabase", "i-poc-chunks"], "청크와 벡터를 저장한 외부 데이터베이스와 vector(1536) 테이블이다.",
         "청크 + 벡터", "저장된 poc_chunks 행", "Chapter 01 적재 시"),
        ("i1.retrieve", "retrieve_live() — Chapter 02 검색", "읽기 전용", "BACKEND", "i.s2", "i-retrieve-live",
         ["i-retrieve-live"], "Chapter 02는 적재된 청크를 읽기 전용으로 검색만 한다.", "질문 벡터", "유사 청크", "Chapter 02 LIVE 질의"),
    ],
    ("indexing", 2): [
        ("i2.pdf", "PDF 문서 (Chapter 01 적재 대상)", None, "BACKEND", "i.s1", "i-pdf",
         ["i-pdf"], "적재 대상이 된 원본 PDF 문서이다.", "—", "문서 텍스트", "Chapter 01 적재 시"),
        ("i2.ingest", "Chapter 01 문서 적재 (이전 Chapter)", None, "BACKEND", "i.s1", "i-ingest",
         ["i-ingest"], "PDF를 잘라 임베딩하고 저장한 이전 Chapter의 적재 과정이다.", "PDF 문서", "청크 + 벡터", "Chapter 01에서 이미 수행"),
        ("i2.ext-embed", "Embedding API (Chapter 01 적재 시)", "외부 서비스", "EXTERNAL", "i.s1", "i-ext-embeddings",
         ["i-ext-embeddings"], "청크를 벡터로 바꾼 외부 임베딩 서비스이다.", "청크 텍스트", "임베딩 벡터", "Chapter 01 적재 시"),
        ("i2.ext-db", "Supabase PostgreSQL (Chapter 01 적재 시)", "외부 서비스", "EXTERNAL", "i.s1", "i-ext-supabase",
         ["i-ext-supabase"], "청크와 벡터를 저장한 외부 데이터베이스이다.", "청크 + 벡터", "저장 완료", "Chapter 01 적재 시"),
        ("i2.chunks", "poc_chunks (vector(1536) 청크 테이블)", None, "EXTERNAL", "i.s1", "i-poc-chunks",
         ["i-poc-chunks"], "Chapter 02가 검색하는 청크·벡터 테이블이다.", "—", "청크 행", "적재 결과"),
        ("i2.retrieve", "retrieve_live() — Chapter 02 LIVE 검색", "읽기 전용", "BACKEND", "i.s2", "i-retrieve-live",
         ["i-retrieve-live"], "Chapter 02는 이 테이블을 읽기 전용으로 검색한다.", "질문 벡터", "유사 청크", "Chapter 02 LIVE 질의"),
    ],
    ("exec-compare", 1): [
        ("x1.ui", "비교 요청 (브라우저)", "LabPanel · runModes", "BROWSER", "x.s1", "x-runmodes",
         ["x-app", "x-labpanel", "x-ui-lab-run", "x-runmodes"],
         "실행 방식 비교 패널을 그리고 버튼을 누르면 비교 요청을 보낸다.", "버튼 클릭", "HTTP 요청", "FIXTURE 모드 실습"),
        ("x1.backend", "lab_modes() 백엔드 실행", "run_modes_async", "BACKEND", "x.s2", "x-lab-modes",
         ["x-lab-modes", "x-run-modes-async"], "같은 질문 묶음을 네 가지 실행 방식으로 돌려 시간을 잰다.",
         "질문 목록", "방식별 측정 결과", "FIXTURE 모드 실습"),
        ("x1.exec", "LCEL 4가지 실행 방식", "invoke · batch · ainvoke · stream", "BACKEND", "x.s2", None,
         ["x-invoke", "x-batch", "x-ainvoke", "x-stream"],
         "같은 체인을 순차 invoke, batch, 비동기 ainvoke, stream 네 가지로 실행해 비교한다. 개념 묶음이며 대표 함수는 없다.",
         "질문 목록", "방식별 소요 시간", "FIXTURE 모드 실습 (외부 호출 없음)"),
        ("x1.response", "응답 반환", "utf8_json 미들웨어", "BACKEND", "x.s3", "x-mw",
         ["x-mw"], "측정 결과를 UTF-8 JSON으로 돌려준다.", "측정 결과", "HTTP 200 JSON", "FIXTURE 모드 실습"),
        ("x1.render", "비교 결과 표시", "setData · 비교 표", "BROWSER", "x.s3", "x-ui-lab-table",
         ["x-set-data", "x-labpanel-rerender", "x-ui-lab-table"], "결과를 상태에 넣고 비교 표로 보여 준다.",
         "측정 결과 JSON", "화면의 비교 표", "FIXTURE 모드 실습"),
    ],
    ("exec-compare", 2): [
        ("x2.ui", "LabPanel() 렌더링", "App · 실행 버튼 포함", "BROWSER", "x.s1", "x-labpanel",
         ["x-app", "x-labpanel", "x-ui-lab-run"], "실행 방식 비교 패널과 실행 버튼을 그린다.", "—", "비교 패널 화면", "FIXTURE 모드 실습"),
        ("x2.runmodes", "runModes()", None, "BROWSER", "x.s1", "x-runmodes",
         ["x-runmodes"], "버튼을 누르면 비교 실행을 요청하고 결과를 기다린다.", "버튼 클릭", "HTTP 요청", "FIXTURE 모드 실습"),
        ("x2.lab-modes", "lab_modes()", None, "BACKEND", "x.s2", "x-lab-modes",
         ["x-lab-modes"], "실행 방식 비교를 받아 처리하는 FastAPI 엔드포인트이다.", "HTTP 요청", "측정 결과", "FIXTURE 모드 실습"),
        ("x2.run-async", "run_modes_async(questions)", None, "BACKEND", "x.s2", "x-run-modes-async",
         ["x-run-modes-async"], "네 가지 실행 방식을 차례로 수행하며 시간을 잰다.", "질문 목록", "방식별 결과", "FIXTURE 모드 실습"),
        ("x2.invoke", "chain.invoke(x) × N", "순차 실행", "BACKEND", "x.s2", "x-invoke",
         ["x-invoke"], "질문을 하나씩 순서대로 실행한다.", "질문 목록", "답변 목록", "FIXTURE 모드 실습"),
        ("x2.batch", "chain.batch(inputs, max_concurrency=2)", "묶음 실행", "BACKEND", "x.s2", "x-batch",
         ["x-batch"], "질문을 묶어 동시에 둘씩 실행한다.", "질문 목록", "답변 목록", "FIXTURE 모드 실습"),
        ("x2.ainvoke", "chain.ainvoke(x) × N (asyncio.gather)", "비동기 실행", "BACKEND", "x.s2", "x-ainvoke",
         ["x-ainvoke"], "asyncio.gather로 여러 질문을 비동기로 함께 실행한다.", "질문 목록", "답변 목록", "FIXTURE 모드 실습"),
        ("x2.stream", "stream_chain.stream(x)", "조각 전달", "BACKEND", "x.s2", "x-stream",
         ["x-stream"], "결과를 조각으로 나누어 받는다.", "질문 1건", "조각 묶음", "FIXTURE 모드 실습"),
        ("x2.mw", "utf8_json(request, call_next) 미들웨어", None, "BACKEND", "x.s3", "x-mw",
         ["x-mw"], "결과를 UTF-8 JSON으로 내보낸다.", "측정 결과", "HTTP 200 JSON", "FIXTURE 모드 실습"),
        ("x2.set-data", "setData(json)", "LabPanel 재렌더링 포함", "BROWSER", "x.s3", "x-set-data",
         ["x-set-data", "x-labpanel-rerender"], "결과를 상태에 넣어 패널을 다시 그린다.", "측정 결과 JSON", "변경된 화면 상태", "FIXTURE 모드 실습"),
        ("x2.table", "table#lab-table (비교 결과 표)", None, "BROWSER", "x.s3", "x-ui-lab-table",
         ["x-ui-lab-table"], "방식별 소요 시간을 표로 보여 준다.", "측정 결과", "비교 표", "FIXTURE 모드 실습"),
    ],
    ("observability", 1): [
        ("o1.off", "서버 시작 시 LangSmith 추적 OFF", "기본 상태", "BACKEND", "o.s1", "o-server-off",
         ["o-server-off"], "질의응답 서버는 추적을 끈 상태로 시작한다. 학생 질의는 LangSmith로 가지 않는다.",
         "—", "추적 비활성 상태", "서버 시작 시 항상"),
        ("o1.script", "승인된 합성 Trace 스크립트", "trace_synthetic · tracing_context", "BACKEND", "o.s2", "o-trace-main",
         ["o-trace-main", "o-tracing-context"],
         "교수자가 승인해 따로 실행하는 스크립트가 합성 입력으로만 추적을 켠다. 질의응답 서버와 무관하다.",
         "합성 질문·근거", "추적이 켜진 실행 구간", "교수자 승인 후 별도 실행"),
        ("o1.chain", "build_rag_chain(FIXTURE_MODEL).invoke()", "합성 입력", "BACKEND", "o.s2", "o-chain-invoke",
         ["o-chain-invoke"], "Fixture Model로 체인을 실행해 Trace를 만든다. 외부 모델 호출은 없다.",
         "합성 입력", "RagAnswer + Trace", "스크립트 실행 시"),
        ("o1.ext", "LangSmith", "외부 서비스", "EXTERNAL", "o.s2", "o-ext-langsmith",
         ["o-ext-langsmith"], "실행 Trace를 받아 저장하고 조회해 주는 외부 관측 서비스이다.",
         "실행 Trace", "저장된 run", "스크립트 실행 시에만"),
        ("o1.readback", "read_back(client, run_id)", "확인", "BACKEND", "o.s3", "o-read-back",
         ["o-read-back"], "보낸 Trace를 다시 읽어 저장되었는지 확인한다.", "run_id", "조회된 run", "스크립트 실행 시"),
    ],
    ("observability", 2): [
        ("o2.off", "서버 시작 시 LangSmith 추적 OFF", "기본 상태", "BACKEND", "o.s1", "o-server-off",
         ["o-server-off"], "질의응답 서버는 추적을 끈 상태로 시작한다.", "—", "추적 비활성 상태", "서버 시작 시 항상"),
        ("o2.main", "trace_synthetic.main() (별도 합성 관측 스크립트)", None, "BACKEND", "o.s2", "o-trace-main",
         ["o-trace-main"], "승인 후 따로 실행하는 합성 관측 스크립트의 진입점이다.", "합성 질문·근거", "run_id", "교수자 승인 후"),
        ("o2.context", "langsmith.tracing_context(enabled=True)", None, "BACKEND", "o.s2", "o-tracing-context",
         ["o-tracing-context"], "이 with 구간 안에서만 LangSmith 추적을 켠다. 서버 설정은 바뀌지 않는다.", "—", "추적이 켜진 실행 구간", "스크립트 실행 시"),
        ("o2.chain", "build_rag_chain(FIXTURE_MODEL).invoke(합성 입력)", None, "BACKEND", "o.s2", "o-chain-invoke",
         ["o-chain-invoke"], "Fixture Model로 체인을 실행한다. 외부 모델 호출은 없다.", "합성 입력", "RagAnswer + Trace", "스크립트 실행 시"),
        ("o2.ext", "LangSmith", "외부 서비스", "EXTERNAL", "o.s2", "o-ext-langsmith",
         ["o-ext-langsmith"], "Trace를 저장하고 조회해 준다.", "실행 Trace", "저장된 run", "스크립트 실행 시에만"),
        ("o2.readback", "read_back(client, run_id)", None, "BACKEND", "o.s3", "o-read-back",
         ["o-read-back"], "보낸 Trace를 다시 읽어 확인한다.", "run_id", "조회된 run", "스크립트 실행 시"),
    ],
}


def build():
    flow = json.loads((CH / "public_execution_flow.json").read_text(encoding="utf-8"))
    occ = {o["occurrence_id"]: o for o in flow["occurrences"]}
    pipelines = []
    for p in flow["pipelines"]:
        pid = p["pipeline_id"]
        stages = [{"stage_id": s, "label": l, "description": d} for s, l, d in STAGES[pid]]
        levels = []
        for lv in (1, 2):
            groups = []
            for (gid, label, sub, lane, stage, rep, members, desc, gin, gout, cond) in G[(pid, lv)]:
                groups.append({
                    "group_id": gid, "label": label, "sublabel": sub, "lane": lane, "stage_id": stage,
                    "kind": "FUNCTION_GROUP" if rep else "CONCEPT_GROUP",
                    "representative_occurrence_id": rep,
                    "member_occurrence_ids": sorted(members, key=lambda m: occ[m]["order"]),
                    "description": desc, "input": gin, "output": gout, "condition": cond,
                })
            levels.append({"level": lv, "groups": groups})
        pipelines.append({"pipeline_id": pid, "stages": stages, "levels": levels})
    return {
        "schema_version": SCHEMA_VERSION,
        "chapter_id": flow["chapter_id"],
        "release_id": flow["release_id"],
        "detail_level": 3,
        "default_level": 1,
        "level_labels": [
            {"level": 1, "label": "Level 1 요약", "short": "L1",
             "description": "핵심 기능 묶음과 주요 데이터 흐름만 본다. 전체 구조를 한눈에 파악하기 위한 화면이다.",
             "default_visibility": "active"},
            {"level": 2, "label": "Level 2 기본", "short": "L2",
             "description": "실제 주요 함수와 호출 관계를 본다. 세부 Helper 함수는 묶여 있다.",
             "default_visibility": "active"},
            {"level": 3, "label": "Level 3 상세", "short": "L3",
             "description": "원본 실행 흐름 전체를 본다. 모든 함수·연결선·조건부 경로·미실행 함수를 포함한다.",
             "default_visibility": "all"},
        ],
        "pipelines": pipelines,
    }


def dumps(obj):
    return json.dumps(obj, ensure_ascii=False, indent=1, sort_keys=False) + "\n"


def main():
    text = dumps(build())
    if "--check" in sys.argv:
        ok = OUT.exists() and OUT.read_text(encoding="utf-8") == text
        print("ABSTRACTION_UP_TO_DATE" if ok else "ABSTRACTION_STALE: run build_abstraction.py")
        return 0 if ok else 1
    OUT.write_text(text, encoding="utf-8", newline="\n")
    d = json.loads(text)
    print(json.dumps({"groups": {p["pipeline_id"]: {l["level"]: len(l["groups"]) for l in p["levels"]}
                                 for p in d["pipelines"]}}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
