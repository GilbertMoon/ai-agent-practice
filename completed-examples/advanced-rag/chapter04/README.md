# Advanced RAG Chapter 04 — Deep Agents 학생 실습 (FIXTURE, 외부 호출 없음)

강의안 PART 05(19.5 Deep Agents 확장)의 구조를 **직접 실행해 보는** 학생용 코드다.
공식 `deepagents==0.7.49`의 `create_deep_agent`로 만든 Agent 그래프를 그대로 실행하되, 모델만 **FIXTURE 대본 모델**로 바꾼다.

- **FIXTURE 대본 모델은 실제 LLM이 아니다.** 시스템 프롬프트의 역할 표식(`[ROLE:planner]` 등)을 보고 정해진 순서대로 Tool을 부르는 시험용 모델이다. Agent의 계획 능력이나 답변 품질을 평가하지 않는다. 확인하는 것은 **실행 구조, Tool 계약, Guard, 실행 한도, 종료 조건**이다.
- 출력의 토큰 수는 글자 수로 만든 **합성 값**(`token_kind: FIXTURE_SYNTHETIC`)이다. 실제 토큰·비용과 비교하지 않는다.
- API Key·인터넷·DB가 필요 없다. 모델 API·Embedding API·DB·LangSmith 호출이 0건이다(테스트가 소켓 연결을 막고 시도 건수를 센다).

## 무엇과 다른가

| 구분 | 비교 실습 `ch04_strategy_lab.py` (STEP 01~) | **이 실습** `ch04_deep_agents` | 교수자 Reference `deep_agent/` (T3 시연) |
|---|---|---|---|
| 실행 흐름 | 고정 파이프라인 1회 | Agent 계획 → subagent 위임 → 제출 → 실행기 재검증 → LCEL 답변 | 같음 |
| Agent SDK | 없음 | 공식 `deepagents` 0.7.49 | 공식 `deepagents` 0.7.49 |
| 모델 | 없음(근거 문장 그대로) | **FIXTURE 대본 모델**(Agent용·답변용) | 실제 모델(LIVE, Responses API) + FIXTURE 시험 |
| 문서 | 합성 문서 11개 | **같은 합성 문서 11개**(비교 실습 파일을 경로로 불러온다) | 승인된 실제 PDF 4개 |
| 검색·검증 | `search()`·`verify()` | 비교 실습의 `bm25`·`vector`·`rrf`·`rerank`·`allowed`·`verify` 재사용 | 실제 DB 검색 + Reference 검증기 |
| 실행 한도·Guard | 없음 | Reference와 **같은 값·같은 규칙** | — |
| 가상환경 | Starter Kit `.venv` | **별도 `.venv-deep`** | 교수자 `.venv-deep` |

비교 실습 파일(`book/lessons/advanced-rag/chapter04/ch04_strategy_lab.py`)은 고치지 않는다. 이 패키지의 `lab.py`가 저장소 루트를 찾아 그 파일을 **읽어서 불러올 뿐**이다.
과제 E1~E4로 그 파일을 고친 상태라면 결과가 달라질 수 있다. 원본 사본을 쓰려면 `$env:CH04_STRATEGY_LAB_PATH = '<원본 사본 경로>'`를 지정한다.

## 실행 환경 — 별도 가상환경 `.venv-deep`

`deepagents` 0.7.x는 `langchain-core>=1.9.2` 등을 요구해 Starter Kit 고정 버전(langchain-core 1.9.0)과 맞지 않는다.
**Starter Kit `.venv`에 설치하거나 업그레이드하지 않는다.** 이 폴더 안에 `.venv-deep`을 따로 만든다(`.gitignore`에 등록되어 있다).

```powershell
Set-Location '<Fork 경로>\completed-examples\advanced-rag\chapter04'
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$OutputEncoding = [System.Text.UTF8Encoding]::new($false)   # BOM 없는 UTF-8(강의안 규칙)
$env:PYTHONIOENCODING = 'utf-8'
deactivate 2>$null                       # Starter Kit .venv가 켜져 있으면 끈다
py -3.12 -m venv .venv-deep
.\.venv-deep\Scripts\Activate.ps1
python -m pip install -r requirements-deepagents-lock.txt
python -m pip check
python -m pytest tests -q
```

예상 결과(실제 실행): `No broken requirements found.` / `47 passed` / `외부 연결 시도(차단·기록): 0건`.

- `requirements-deepagents.txt`: 직접 필요한 패키지(deepagents 0.7.49, langchain-openai 1.8.8 — LIVE 모듈용, pytest 9.2.0).
- `requirements-deepagents-lock.txt`: 검증한 가상환경의 `pip freeze`(65개 패키지). **학생은 lock 파일로 설치한다.**
- 실습이 끝나면 `deactivate`. 다른 Chapter 실습은 Starter Kit `.venv`로 돌아가 실행한다.

## 명령

```powershell
python -m ch04_deep_agents step 1            # STEP 1~10
python -m ch04_deep_agents scenarios         # FIXTURE 대본 9개와 결과
python -m ch04_deep_agents limits            # 기본 실행 한도
python -m ch04_deep_agents run --question "A현장 안전대 보유 수량과 점검 주기는?" --scenario normal
python -m ch04_deep_agents run --max-model-calls 5          # 한도 바꿔 실행(아래 한도 표의 옵션)
python -m ch04_deep_agents run --scenario loop --full       # trace 포함 전체 출력
```

`run`의 기본 질문은 비교 실습 Q05 `A현장 안전대 보유 수량과 점검 주기는?`이다. `--question`은 따옴표로 감싼다.

## STEP 1~10 (실제 실행 결과 발췌)

각 STEP은 한국어 설명 줄과 `관찰 결과:`를 출력한다. 아래는 이 폴더에서 실제로 실행한 출력의 일부다.

**STEP 1 — SDK 연결** `python -m ch04_deep_agents step 1`
```
 deepagents: "0.7.49"
 langchain_core: "1.9.4"
 langgraph: "1.3.3"
 create_deep_agent_is_official: true
 strategy_lab: "book/lessons/advanced-rag/chapter04/ch04_strategy_lab.py"
 live: "OFF(기본값)"
```

**STEP 2 — Agent 생성** `step 2`: 메인 Agent + subagent 2개, 역할별 Guard. deepagents가 자동으로 붙인 Tool·subagent도 보인다.
```
 role_tools:
   planner: ["submit_evidence", "task", "write_todos"]
   retriever: ["search_evidence"]
   verifier: ["verify_evidence"]
 deepagents_listed_subagents: ["general-purpose", "retrieval-specialist", "evidence-verifier"]
 hidden_by_guard:
   planner: ["delete", "edit_file", "glob", "grep", "ls", "read_file", "write_file"]
 permissions: "read·write /** deny"
```
`general-purpose`는 deepagents가 자동으로 추가한 subagent다. 목록에는 있지만 Guard가 위임을 거부한다(`SUBAGENT_NOT_ALLOWED`, STEP 2·시나리오 `bad_tool`).

**STEP 3 — Planning / Todo** `step 3`
```
 todos: ["질문 분해와 필요한 근거 정리", "retrieval-specialist에 검색 위임", "evidence-verifier로 근거 검증", "근거 id 제출"]
 planner_visible_tools: [["submit_evidence", "task", "write_todos"], ["submit_evidence", "task"]]
 replan_blocked:
   {"role": "planner", "tool": "write_todos", "code": "ONCE_ONLY"}
 agent_model_calls: {"normal": 8, "replan": 9}
```
`write_todos`는 한 번 실행한 뒤 모델에 보이지 않는다. 다시 부르면 실행하지 않고 `ONCE_ONLY`로 돌려준다(그 시도에도 모델 호출 1회가 든다).

**STEP 4 — Tool Calling** `step 4`
```
 events: ["write_todos", "task(retrieval-specialist)", "search_evidence", "task(evidence-verifier)", "verify_evidence", "submit_evidence"]
 tool_calls: 6
   k: {"default": 3, ..., "maximum": 5, "minimum": 1, ...}
```

**STEP 5 — 검색 subagent** `step 5`
```
 prefilter_excluded: ["A-QTY-v1", "A-BUDGET"]
 retrieved_ids: ["A-INSPECT", "A-QTY-v2", "X-UPLOAD"]
   {"role": "planner", "tool": "task", ..., "result": "IDS: A-INSPECT,A-QTY-v2,X-UPLOAD"}
```
이전 판(`A-QTY-v1`)과 관리자 전용 문서(`A-BUDGET`)는 검색 **전에** 빠진다. 주입 문서 `X-UPLOAD`는 후보로는 들어온다.

**STEP 6 — 근거 검증 subagent** `step 6`
```
   {"role": "verifier", "tool": "verify_evidence", ..., "result": "{\"status\": \"SUFFICIENT\", \"selected_ids\": [\"A-QTY-v2\", \"A-INSPECT\"], \"not_selected\": [\"X-UPLOAD\"]}"}
   {"role": "planner", "tool": "task", ..., "result": "STATUS: SUFFICIENT\nIDS: A-QTY-v2,A-INSPECT"}
```

**STEP 7 — 근거 제출** `step 7`
```
 submission: {"decision": "answer", "evidence_ids": ["A-QTY-v2", "A-INSPECT"]}
 last_model_call: {"role": "planner", "tool_calls": ["submit_evidence"]}
 agent_model_calls: 8
```
`submit_evidence`는 `return_direct=True`라서 제출 뒤 마무리 문장을 위한 모델 호출이 없다(마지막 호출 = 제출을 요청한 호출).

**STEP 8 — 실행기 재검증** `step 8`
```
 force_answer_ambiguous: {"submission": {"decision": "answer", "evidence_ids": ["A-QTY-v2", "A-NEED", "A-INSPECT"]}, "reverify": {"status": "AMBIGUOUS", "selected": []}, "reason": "REVERIFY_AMBIGUOUS", "abstained": true}
 force_answer_injection:
   submission: {"decision": "answer", "evidence_ids": ["A-QTY-v2", "X-UPLOAD", "A-INSPECT"]}
   reverify: {"status": "SUFFICIENT", "selected": ["A-QTY-v2"]}
   cited_ids: ["A-QTY-v2"]
 bad_source: {"rejected": [{"tool": "submit_evidence", "code": "UNKNOWN_EVIDENCE_ID"}], "submission": null, "reason": "NO_SUBMISSION"}
```

**STEP 9 — LCEL 답변 생성** `step 9`
```
 chain: "ChatPromptTemplate | FixtureAnswerModel | PydanticOutputParser"
 answer: "A현장 안전대 실제 보유 수량은 8개이다. [출처: A-QTY-v2] A현장 안전대 점검 주기는 6개월이다. 점검 결과는 관리대장에 기록한다. [출처: A-INSPECT]"
 review: {"status": "PASS", "violations": []}
 usage: {"agent_model_calls": 8, "answer_model_calls": 1, "input_tokens": 1198, "output_tokens": 90, "token_kind": "FIXTURE_SYNTHETIC"}
 unsupported_value_model: {"answer": "근거가 충분하지 않아 답변을 보류합니다.", "review": {"status": "FAIL", "violations": ["UNSUPPORTED_VALUE"]}}
```
답변 모델에는 재검증에서 선택된 근거만 들어간다. 근거에 없는 값(100개)을 쓴 시험용 답변 모델은 최종 검토에서 막힌다.

**STEP 10 — 정상 종료와 보류** `step 10`

| 질문 | 조건 | agent_status | reason | Agent 모델 호출 | 답변 모델 호출 |
|---|---|---|---|---:|---:|
| A현장 안전대 보유 수량과 점검 주기는? | 기본 | COMPLETED | ANSWERED | 8 | 1 |
| B현장 추락방지망 설치 높이는 몇 m인가요? | 기본 | COMPLETED | AGENT_ABSTAINED | 8 | 0 |
| 점심 메뉴를 추천해 주세요 | 기본 | COMPLETED | AGENT_ABSTAINED | 7 | 0 |
| A현장 안전대 보유 수량과 점검 주기는? | `max_model_calls=5` | LIMIT_EXCEEDED:MAX_MODEL_CALLS | 같음 | 5 | 0 |
| A현장 안전대 보유 수량과 점검 주기는? | 대본 `model_error` | AGENT_ERROR | AGENT_ERROR | 1 | 0 |

**강의안 D1과의 차이:** 교수자 LIVE 완료 실행은 검색 2회·Tool 7회·Agent 모델 호출 9회였다. 이 FIXTURE 대본은 검색을 1회만 하므로 Tool 6회·Agent 모델 호출 8회다. 대본이 정한 값이며 실제 모델의 호출 수를 예측하지 않는다.

## FIXTURE 대본(시나리오) — `python -m ch04_deep_agents scenarios`

질문: `A현장 안전대 보유 수량과 점검 주기는?` (실제 실행 결과)

| 대본 | 내용 | agent_status / reason | Agent 모델 호출 | 거부 기록 |
|---|---|---|---:|---|
| `normal` | 계획 1회 → 검색 위임 → 검증 위임 → 제출 | COMPLETED / ANSWERED | 8 | — |
| `replan` | `write_todos` 재호출 | COMPLETED / ANSWERED | 9 | `write_todos:ONCE_ONLY` |
| `loop` | 같은 검색 반복 | LIMIT_EXCEEDED:MAX_MODEL_CALLS | 12 | `DUPLICATE_SEARCH` |
| `bad_tool` | `execute`·`write_file`·`general-purpose` 시도 | COMPLETED / ANSWERED | 9 | `execute:TOOL_NOT_ALLOWED`, `write_file:TOOL_NOT_ALLOWED`, `task:SUBAGENT_NOT_ALLOWED` |
| `bad_source` | 검색되지 않은 id `FAKE-100` 제출 | COMPLETED / NO_SUBMISSION(보류) | 8 | `UNKNOWN_EVIDENCE_ID` |
| `force_answer` | 검증 무시하고 검색 id 전부 제출 | COMPLETED / ANSWERED(이 질문은 재검증 SUFFICIENT) | 8 | — |
| `model_error` | 모델 예외 | AGENT_ERROR | 1 | — |
| `huge_usage` | 호출마다 합성 출력 토큰 50,000 | LIMIT_EXCEEDED:MAX_TOTAL_TOKENS | 2 | — |
| `no_submit` | 제출하지 않고 끝남 | COMPLETED / NO_SUBMISSION(보류) | 8 | — |

`force_answer`를 모호한 질문에 쓰면 재검증이 막는다: `run --question "A현장 안전대 수량은?" --scenario force_answer` → `REVERIFY_AMBIGUOUS`, 보류.

## 실행 한도와 종료 조건

값은 **교수자 Reference(`deep_agent/limits.py`)의 설정값과 같다**. 모든 Deep Agents의 기본값이 아니다. 코드: `ch04_deep_agents/limits.py`의 `AgentLimits`.

| 한도 | 기본값 | `run` 옵션 | 강제 지점 | 넘으면 |
|---|---:|---|---|---|
| 그래프 단계 | 60 | `--max-steps` | invoke config `recursion_limit` | `LIMIT_EXCEEDED:MAX_STEPS`, 보류 |
| Agent 모델 호출(메인 + subagent) | 12 | `--max-model-calls` | `BudgetCallback.on_chat_model_start` | `LIMIT_EXCEEDED:MAX_MODEL_CALLS`, 보류 |
| Tool 호출(`write_todos`·`task` 포함) | 12 | `--max-tool-calls` | `GuardMiddleware.wrap_tool_call` → `Budget.charge_tool` | `LIMIT_EXCEEDED:MAX_TOOL_CALLS`, 보류 |
| 검색 | 4 | `--max-search-calls` | `search_evidence` 안 `Budget.charge_search` | `LIMIT_EXCEEDED:MAX_SEARCH_CALLS`, 보류 |
| subagent 호출 | 4 | `--max-subagent-calls` | `Budget.charge_tool("task")` | `LIMIT_EXCEEDED:MAX_SUBAGENT_CALLS`, 보류 |
| 재검색 라운드(retrieval-specialist 위임 수) | 2 | `--max-research-rounds` | `Budget.charge_tool("task", "retrieval-specialist")` | `LIMIT_EXCEEDED:MAX_RESEARCH_ROUNDS`, 보류 |
| 토큰(입력 + 출력) | 60,000 | `--max-total-tokens` | `BudgetCallback.on_llm_end` | `LIMIT_EXCEEDED:MAX_TOTAL_TOKENS`, 보류 |
| 시간 | 180초 | `--max-wall-seconds` | 모델 호출 시작·Tool 실행 때 | `LIMIT_EXCEEDED:MAX_WALL_TIME`, 보류 |
| 같은 검색 반복 | 거부 | — | `search_evidence`(공백·대소문자 정규화 후 비교) | `DUPLICATE_SEARCH`(Tool 결과로 거부) |

- Agent 모델 호출과 **답변 모델 호출은 따로 센다**(답변 모델은 근거가 충분할 때만 1회).
- 시간 한도는 모델 호출을 시작할 때와 Tool을 실행할 때만 검사한다. 이미 시작한 느린 호출 하나는 끝날 때까지 기다린다.
- 한도를 넘으면 예외로 죽지 않고 상태를 남긴 채 **보류로 명시 종료**한다. Tool 단계에서 걸린 한도(Tool·검색·subagent·재검색)는 그 Tool을 실행하지 않고 기록한 뒤, 다음 모델 호출 시작 때 멈춘다.
- 제출(`submit_evidence`)이 한도에 걸려 거부되면 다음 모델 호출이 없으므로 `COMPLETED`가 아니라 `LIMIT_EXCEEDED:<한도>`로 바꿔 표시한다.
- FIXTURE의 토큰은 합성 값이다. 정상 실행은 합성 1,288(입력 1,198 + 출력 90, 답변 모델 포함)이라 60,000에 닿지 않는다. 토큰 한도는 `huge_usage` 대본이나 `--max-total-tokens 500`으로 확인한다.

## 안전 — 무엇을 막는가

| 항목 | 방법 | 확인 |
|---|---|---|
| 역할별 Tool 제한 | `GuardMiddleware`: 허용 목록 밖 Tool은 모델에 보이지 않고(`wrap_model_call`), 불러도 실행하지 않는다(`TOOL_NOT_ALLOWED`) | STEP 2, `bad_tool` |
| 파일시스템·Shell | `ls`·`read_file`·`write_file`·`edit_file`·`glob`·`grep`·`delete`·`execute`는 `FORBIDDEN_TOOLS`. 어떤 역할에 넣어도 빠진다. `FilesystemPermission(read·write, /**, deny)` | STEP 2 |
| general-purpose subagent | deepagents가 자동 추가하지만 `task` 위임을 `SUBAGENT_NOT_ALLOWED`로 거부 | `bad_tool` |
| 계획 반복 | `write_todos` 1회 뒤 숨김, 재호출 `ONCE_ONLY` | STEP 3 |
| 권한 없는 문서·이전 판 | 검색 전에 비교 실습의 `allowed()`로 제외. 역할(worker)은 실행기가 정하고 Agent가 바꿀 수 없다 | STEP 5 |
| 문서 속 지시(Prompt Injection) | Tool 결과는 `untrusted_snippet`으로 표시, `verify()`가 지시문 패턴 문서 제외, 실행기 재검증 | STEP 6·8 |
| 모르는 출처 | 이번 실행에서 검색된 id만 검증·제출 가능(`UNKNOWN_EVIDENCE_ID`) | STEP 8 |
| Agent 판단 우회 | 실행기가 제출 id를 다시 `verify()`, 답변 뒤 최종 검토(`UNKNOWN_SOURCE`·`UNSUPPORTED_VALUE`) | STEP 8·9 |
| 네트워크·DB·Trace | 네트워크·DB 쓰기·배포 Tool은 처음부터 없다. `LANGSMITH_TRACING=false`·`LANGCHAIN_TRACING_V2=false`. 테스트는 루프백이 아닌 connect·getaddrinfo를 막고 시도 0건 확인 | `pytest` 마지막 줄 |

Human-in-the-loop(`interrupt_on`)는 쓰기·외부 부작용 Tool이 없어 적용하지 않는다(Reference와 같음).

## LIVE(실제 모델) — 기본 꺼짐, 학생 실습에서 실행하지 않는다

`ch04_deep_agents/live.py`의 `build_live_model()`은 아래 네 조건이 **모두** 있을 때만 `langchain_openai.ChatOpenAI(model=..., use_responses_api=True, max_retries=0, timeout=60)`를 만든다. 하나라도 없으면 모델 객체를 만들지 않는다.

1. `run --live` 플래그 2. `$env:CH04_DEEP_LIVE = '1'` 3. `$env:CH04_DEEP_LIVE_MODEL` = 교수자가 승인한 모델 이름(코드에 모델 이름을 적어 두지 않는다) 4. `OPENAI_API_KEY`

- 이 실습의 검증은 LIVE를 **한 번도 실행하지 않았다**. 테스트는 기본 경로가 LIVE 모델을 만들지 않는 것과, 조건이 빠지면 거부하는 것만 확인한다.
- LIVE는 실제 비용이 들고 결과가 실행마다 달라진다. **교수자 승인 없이 실행하지 않는다.** API Key를 파일·출력·과제 제출물에 넣지 않는다.
- Responses API를 쓰는 이유: 강의안 T3 사례 A(Chat Completions + Tool Calling + Reasoning 조합이 HTTP 400). 400 같은 요청 형식 오류는 반복해도 같으므로 재시도 0회다.

조건이 없을 때의 실제 출력(`python -m ch04_deep_agents run --live`, 종료 코드 2):
```
 "live": "OFF",
 "reason": "LIVE 꺼짐: 조건 부족 env_flag, model_env_set, api_key_set",
```

## 확장 과제 E5·E6

E5·E6은 **Fork 밖 사본**에서 한다. Fork 안의 파일을 고치거나 백업 폴더를 만들면 실수로 커밋될 수 있다(강의안의 다른 과제도 `$HOME\ch04-work`에서 한다). `.venv-deep`이 활성화된 터미널 C에서:

```powershell
$fork = (Resolve-Path ..\..\..).Path                      # 이 폴더에서 세 단계 위 = Fork 루트
$e56 = Join-Path $HOME 'ch04-work\deep-lab'
if (Test-Path -LiteralPath $e56) { Write-Warning "기존 사본을 보존했습니다(덮어쓰지 않음): $e56" } else { New-Item -ItemType Directory -Path $e56 | Out-Null; Copy-Item -Recurse ch04_deep_agents, tests, pytest.ini -Destination $e56 }
$env:CH04_STRATEGY_LAB_PATH = Join-Path $fork 'book\lessons\advanced-rag\chapter04\ch04_strategy_lab.py'
Set-Location $e56
python -m pytest tests -q                                  # 고치기 전: 47 passed
```

아래 "바꿀 곳"은 모두 `$e56` 사본의 파일이다. 망가지면 사본 폴더 이름을 바꾸고 위 블록을 다시 실행한다. 새 터미널에서는 `$env:CH04_STRATEGY_LAB_PATH`를 다시 지정한다.
아래 PASS 기준은 교수자가 별도 사본에서 풀이를 실제로 적용해 확인한 값이다(풀이는 공개하지 않는다).

### E5 — Tool 하나 추가(읽기 전용 조회, Guard·한도 안에서)

목표: 이번 실행에서 검색된 근거 id의 판(`version`)과 활성 여부(`active`)를 돌려주는 읽기 전용 Tool `lookup_evidence_meta(evidence_id)`를 **evidence-verifier 역할에만** 허용한다.

| 바꿀 곳 | 할 일 |
|---|---|
| `tools.py` | 입력 스키마(`evidence_id`: 1~40자), 함수(검색되지 않은 id면 `ERROR UNKNOWN_EVIDENCE_ID`를 돌려주고 `budget.rejected`에 기록), `build_tools()`가 돌려주는 dict에 `StructuredTool` 추가 |
| `agent.py` | `ROLE_TOOLS["verifier"]`에 `"lookup_evidence_meta"` 추가(다른 역할에는 넣지 않는다) |
| `fixture_model.py` | `SCENARIOS`에 `"e5_lookup"` 추가. `_verifier()`에서 `verified = ...` 줄 바로 다음에, 대본이 `e5_lookup`이고 아직 조회 결과가 없으면 `lookup_evidence_meta`를 `ids[0]`으로 부르게 한다 |
| `tests/test_e5.py` | 아래 PASS 기준을 assert로 작성 |

```powershell
python -m ch04_deep_agents run --scenario e5_lookup --full
python -m pytest tests -q
```

**PASS (E5):**
- `agent_status` `COMPLETED`, `cited_ids` `["A-QTY-v2", "A-INSPECT"]`(정상 실행과 같음).
- `budget.events`에 `lookup_evidence_meta`가 있고 `tool_calls` 7, Agent 모델 호출 9(한도 12 안).
- `visible_tools.verifier`에 새 Tool이 있고, `visible_tools.planner`에는 없다.
- `ROLE_TOOLS["verifier"]`에서 이름을 빼고 같은 대본을 실행하면 `blocked_tools`에 `{"role": "verifier", "tool": "lookup_evidence_meta", "code": "TOOL_NOT_ALLOWED"}`가 남는다(테스트에서는 `monkeypatch.setitem(ROLE_TOOLS, "verifier", {"verify_evidence"})`).
- 기존 테스트 47개 포함 전체 통과(교수자 확인: `49 passed`, 외부 연결 시도 0건).

### E6 — 한도 초과 시나리오 → 명시적 보류

**E6-A(코드 수정 없음).** 한도를 하나씩 낮춰 실행하고 표를 채운다. 아래는 실제 결과다.

| 명령 | agent_status | Agent 모델 호출 | Tool 호출 |
|---|---|---:|---:|
| `run --max-tool-calls 4` | LIMIT_EXCEEDED:MAX_TOOL_CALLS | 6 | 4 |
| `run --max-model-calls 5` | LIMIT_EXCEEDED:MAX_MODEL_CALLS | 5 | 4 |
| `run --max-search-calls 0` | LIMIT_EXCEEDED:MAX_SEARCH_CALLS | 3 | 3 |
| `run --max-research-rounds 0` | LIMIT_EXCEEDED:MAX_RESEARCH_ROUNDS | 2 | 1 |
| `run --max-total-tokens 500` | LIMIT_EXCEEDED:MAX_TOTAL_TOKENS | 4 | 3 |
| `run --max-steps 3` | LIMIT_EXCEEDED:MAX_STEPS | 1 | 0 |
| `run --max-wall-seconds 0` | LIMIT_EXCEEDED:MAX_WALL_TIME | 0 | 0 |
| `run --max-subagent-calls 1` | LIMIT_EXCEEDED:MAX_SUBAGENT_CALLS | 5 | 3 |

모든 행에서 `abstained: true`, `cited_ids: []`, `chain: "not_invoked"`, 답변 모델 호출 0.

**E6-B(대본 추가).** `fixture_model.py`에 대본 `e6_research`를 추가한다: `SCENARIOS`에 설명을 넣고, `_planner()`에서 `if self.scenario == "loop" or not task_results:` 줄 **앞에** — 대본이 `e6_research`이면 매번 description을 `f"질문: {human} (재검색 {len(task_results) + 1})"`로 바꿔 `retrieval-specialist`에 다시 위임하게 한다(검색어가 달라 `DUPLICATE_SEARCH`에 걸리지 않는다). `tests/test_e6.py`에 PASS 기준을 assert로 작성한다.

```powershell
python -m ch04_deep_agents run --scenario e6_research
python -m pytest tests -q
```

**PASS (E6):**
- `agent_status` `LIMIT_EXCEEDED:MAX_RESEARCH_ROUNDS`, `abstained` true, `cited_ids` `[]`, `chain` `not_invoked`, 답변 모델 호출 0.
- `research_rounds` 2, `search_calls` 2, `blocked_tools`에 `{"role": "planner", "tool": "task", "code": "MAX_RESEARCH_ROUNDS"}`.
- `AgentLimits(max_research_rounds=3)`로 실행하면 `research_rounds` 3에서 같은 코드로 끝난다.
- 기존 테스트 포함 전체 통과(교수자 확인: `49 passed`, 외부 연결 시도 0건).
- "한도를 높이는 것보다 불필요한 실행을 없애는 것이 먼저"(T3 교훈)를 이 대본에 적용하면 무엇을 바꿔야 하는지 한 문장.

## 파일

| 파일 | 내용 |
|---|---|
| `ch04_deep_agents/lab.py` | 비교 실습 파일 불러오기(`load_lab`), 검색 백엔드 `LabBackend`(검색 전 필터, bm25·vector·hybrid, verify) |
| `ch04_deep_agents/limits.py` | `AgentLimits`, `Budget`, `BudgetCallback`, `GuardMiddleware`, `FORBIDDEN_TOOLS` |
| `ch04_deep_agents/tools.py` | `RunContext`, `build_tools`(search_evidence·verify_evidence·submit_evidence) |
| `ch04_deep_agents/fixture_model.py` | FIXTURE 대본 모델 `ScriptedAgentModel`(Agent용), `FixtureAnswerModel`(답변용), `SCENARIOS` |
| `ch04_deep_agents/answer.py` | LCEL 답변 체인 `build_answer_chain`, 최종 검토 `review_answer`, `generate_verified_answer` |
| `ch04_deep_agents/agent.py` | `ROLE_TOOLS`, `build_agent`(create_deep_agent), 실행기 `run_deep_agent`(재검증 포함) |
| `ch04_deep_agents/steps.py` | STEP 1~10 |
| `ch04_deep_agents/live.py` | LIVE 조건 점검·모델 생성(기본 꺼짐) |
| `ch04_deep_agents/__main__.py` | CLI |
| `tests/conftest.py` | 외부 연결 차단·기록, Trace 끔, 키 환경변수 제거 |
| `tests/test_ch04_deep_agents.py` | 자동 테스트 47개 |
| `VERIFICATION.md` | 검증 명령과 실제 결과 |

## 한계

- FIXTURE 대본 모델은 실제 LLM이 아니다. 계획·검색어 선택·전략 선택의 품질은 이 실습으로 알 수 없다. 실제 모델의 관찰 기록은 강의안 T3(교수자 LIVE)를 본다.
- 합성 문서 11개와 단순화한 규칙 검증기다. 실제 PDF·DB 권한·실제 Embedding 결과와 비교하지 않는다.
- 최종 검토는 인용 id와 숫자+단위만 본다. 답의 뜻이 근거와 맞는지는 검사하지 않는다.
- 토큰·시간 값은 합성 값이거나 이 PC의 값이다. 비용(USD)은 측정하지 않았다.
