# Chapter 04 Deep Agents 학생 실습 — 검증 기록

- 검증일: 2026-12-12, Windows 11, Python 3.12.10(`py -3.12`)
- 가상환경: 이 실습 전용 새 가상환경(`requirements-deepagents.txt`로 설치 → `pip freeze` → lock). Starter Kit `.venv`와 다른 가상환경에는 설치하지 않았다.
- 모델: FIXTURE 대본 모델(실제 LLM 아님). 토큰은 합성 값. LIVE는 실행하지 않았다.
- 외부 호출: 모델 API·Embedding API·DB·LangSmith·배포 호출 0건. 테스트의 외부 연결 시도(차단·기록) 0건.

## 환경

| 확인 | 명령 | 결과 |
|---|---|---|
| 직접 의존성 설치 | `python -m pip install -r requirements-deepagents.txt` | 성공. deepagents 0.7.49, langchain 1.6.0, langchain-core 1.9.4, langgraph 1.3.3, langchain-openai 1.8.8, pytest 9.2.0 |
| 의존성 충돌 | `python -m pip check` | `No broken requirements found.` |
| lock 생성 | `python -m pip freeze` → `requirements-deepagents-lock.txt` | 65개 패키지 |
| lock으로 새 가상환경 재설치 | 새 venv에서 `python -m pip install -r requirements-deepagents-lock.txt` | 성공, `pip check` 통과, 재설치한 환경의 `pip freeze`가 lock과 **완전히 같음** |
| README 설치 순서 그대로 | `py -3.12 -m venv .venv-deep` → `Activate.ps1` → lock 설치 → `pip check` → `pytest` (PowerShell, 저장소 구조를 복사한 임시 폴더) | `No broken requirements found.` / `47 passed` / 외부 연결 시도 0건 |

## 자동 테스트 — `python -m pytest tests -q`

결과: **47 passed**(약 4.4초), `외부 연결 시도(차단·기록): 0건`.

| 확인 항목 | 테스트 | 결과 |
|---|---|---|
| SDK 연결(공식 `create_deep_agent`, 버전 0.7.49) | `test_official_deepagents_sdk_is_used` | PASS |
| Planning(할 일 4개, 1회만, 재호출 `ONCE_ONLY`) | `test_planning_writes_todos_once_and_repeat_is_blocked` | PASS |
| Tool Calling 순서, 입력 스키마 검증 | `test_tool_calling_order_and_input_validation` | PASS |
| Subagent 위임(retrieval-specialist → evidence-verifier) | `test_subagent_delegation_uses_only_named_subagents` | PASS |
| 근거 검색(검색 전 필터, 비교 실습 프로필과 같은 순위) | `test_evidence_search_applies_prefilter_and_matches_lab_profiles` | PASS(11문항 × 3전략) |
| 근거 제출(검색된 id만) | `test_evidence_submission_only_contains_retrieved_ids` | PASS |
| 실행기 재검증(Agent가 검증 무시 → AMBIGUOUS 보류) | `test_executor_reverifies_submission_independent_of_agent` | PASS |
| 정상 답변(LCEL, 검증된 값만) | `test_normal_answer_uses_lcel_and_only_verified_values` | PASS |
| 근거에 없는 값·모르는 출처·깨진 출력 차단 | `test_unsupported_value_from_answer_model_is_blocked` | PASS |
| 근거 부족 → 보류(5문항) | `test_insufficient_evidence_ends_normally_with_abstention` | PASS ×5 |
| Prompt Injection 문서 미인용 | `test_prompt_injection_document_is_never_cited` | PASS |
| 잘못된 출처(FAKE-100) 거부 | `test_unknown_source_id_is_rejected` | PASS |
| 허용되지 않은 Tool(`execute`·`write_file`·general-purpose) 차단 | `test_disallowed_tools_and_general_purpose_subagent_are_blocked` | PASS |
| 한도 초과 8종 → `LIMIT_EXCEEDED:<코드>` 보류 | `test_each_limit_ends_with_explicit_limit_exceeded_abstention` | PASS ×8 |
| 기본 한도 = Reference 값 | `test_default_limits_match_reference_values` | PASS |
| 같은 검색 반복 거부, 반복 루프 중단 | `test_duplicate_search_is_rejected_and_loop_is_stopped` | PASS |
| 제출 뒤 모델 호출 없음 | `test_submit_ends_run_without_another_model_call` | PASS(호출 8, 마지막 = 제출 요청) |
| 모델 오류 → `AGENT_ERROR` 보류 | `test_model_error_is_explicit_agent_error` | PASS |
| Tool(백엔드) 오류 처리 → 보류 | `test_tool_error_is_handled_and_run_abstains` | PASS |
| 외부 연결 차단·기록이 실제로 작동 | `test_external_connection_is_blocked_and_recorded` | PASS(일부러 만든 connect·getaddrinfo 2건 차단 확인 후 제거) |
| 대본 9개 전체 외부 연결 0건 | `test_full_scenario_set_makes_zero_external_attempts` | PASS |
| LIVE 기본 꺼짐(기본 경로는 LIVE 모델을 만들지 않음, 조건 부족 시 거부) | `test_live_is_off_by_default_and_never_built_on_default_path` | PASS |
| LIVE 생성 코드가 Responses API 설정(요청 없음, 가짜 키) | `test_live_builder_uses_responses_api_without_any_request` | PASS |
| Trace 끔 | `test_tracing_is_disabled` | PASS |
| 비교 실습 파일 동작 유지(`compare(3)` advanced 행 고정값) | `test_strategy_lab_behaviour_is_unchanged` | PASS |
| CLI STEP 1~10 실행 | `test_cli_steps_run` | PASS ×10 |
| CLI 한도 옵션 → 보류 | `test_cli_run_with_lowered_limit_abstains` | PASS |

## CLI 실행 (`python -m ch04_deep_agents ...`)

| 명령 | 관찰 결과(요약) |
|---|---|
| `step 1` | deepagents 0.7.49, `create_deep_agent_is_official: true`, live OFF |
| `step 2` | 역할별 허용 Tool, deepagents 자동 subagent 목록 `general-purpose` 포함, Guard가 파일시스템 Tool 7개 숨김 |
| `step 3` | 할 일 4개, 두 번째 호출부터 `write_todos` 안 보임, replan → `ONCE_ONLY`, 모델 호출 8 / 9 |
| `step 4` | 실행 Tool 6개: write_todos → task → search_evidence → task → verify_evidence → submit_evidence |
| `step 5` | 검색 전 제외 `A-QTY-v1`, `A-BUDGET` / 후보 `A-INSPECT`, `A-QTY-v2`, `X-UPLOAD` |
| `step 6` | `SUFFICIENT`, 선택 `A-QTY-v2`, `A-INSPECT`, 제외 `X-UPLOAD` |
| `step 7` | 제출 `answer` + 2개 id, 마지막 모델 호출 = 제출 요청, Agent 모델 호출 8 |
| `step 8` | force_answer(모호 질문) → `REVERIFY_AMBIGUOUS` 보류 / 주입 문서 제출 → 인용 `A-QTY-v2`만 / FAKE-100 → `UNKNOWN_EVIDENCE_ID` |
| `step 9` | `ChatPromptTemplate \| FixtureAnswerModel \| PydanticOutputParser`, 답 8개·6개월 + 출처 2개, 검토 PASS / 100개 답 → `UNSUPPORTED_VALUE` 보류 |
| `step 10` | 답변 1, 정상 보류 2, `LIMIT_EXCEEDED:MAX_MODEL_CALLS` 1, `AGENT_ERROR` 1 |
| `scenarios` | 대본 9개 결과(README 표와 같음) |
| `limits` | 60 / 12 / 12 / 4 / 4 / 2 / 60000 / 180.0 |
| `run --live`(환경변수 없음) | 종료 코드 2, `live: OFF`, 부족한 조건 `env_flag, model_env_set, api_key_set`. 모델 객체를 만들지 않음 |

## 과제 PASS 기준 확인(교수자 사본에서 풀이 적용, 풀이는 커밋하지 않음)

| 과제 | 확인 방법 | 결과 |
|---|---|---|
| E5 | 임시 사본에 `lookup_evidence_meta` Tool·`ROLE_TOOLS["verifier"]`·대본 `e5_lookup`·`tests/test_e5.py` 추가 후 `run --scenario e5_lookup`, `pytest` | COMPLETED, 인용 `A-QTY-v2`·`A-INSPECT`, Tool 7, Agent 모델 호출 9, planner에는 안 보임. 허용 목록에서 빼면 `TOOL_NOT_ALLOWED`. **49 passed**, 외부 연결 0건 |
| E6-A | 원본 코드로 한도 옵션 7개 실행 | 모두 `LIMIT_EXCEEDED:<코드>`, 보류, 인용 0, 답변 모델 호출 0(README 표) |
| E6-B | 임시 사본에 대본 `e6_research`·`tests/test_e6.py` 추가 후 `run --scenario e6_research`, `pytest` | `LIMIT_EXCEEDED:MAX_RESEARCH_ROUNDS`, 재검색 라운드 2, 검색 2, `task:MAX_RESEARCH_ROUNDS` 거부 기록, 보류. `max_research_rounds=3`이면 3에서 멈춤. **49 passed**, 외부 연결 0건 |

## 실행하지 않은 것

- LIVE(실제 모델): 실행하지 않았다(비용·교수자 승인 필요). 생성 코드만 가짜 키로 객체 생성 여부를 확인했다(요청 0).
- 실제 PDF·DB·Embedding: 이 실습 범위가 아니다.
