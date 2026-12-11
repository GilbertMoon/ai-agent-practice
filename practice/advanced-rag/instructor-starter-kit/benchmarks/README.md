# Chapter 02 Lesson 17.5 — 실제 모델 실행 방식 측정과 Tool Calling 실습

Lesson 17의 LCEL 체인(`book/lessons/advanced-rag/chapter02/lesson17_extension.py`)을 실제 모델에 연결해
**invoke · batch · async · stream** 실행 방식을 측정하고, **Tool Calling**(도구 선택 → Python 실행 →
`ToolMessage` → 최종 답변)을 끝까지 검증하는 실습입니다. 모든 데이터는 교육용 합성 데이터이며 DB에는 쓰지 않습니다.

## 1. 실습 목적

- 같은 체인을 네 가지 방식으로 실행하고 **전체 처리 시간 · 처리량 · 실제 토큰 사용량**을 직접 측정한다.
- 구조화 출력(`Answer`), 출처 ID, 합성 데이터 정답을 **응답마다** 검증해 "빠르지만 틀린 결과"를 걸러 낸다.
- 모델이 도구를 고르고 인자를 만들지만, **실행 여부는 애플리케이션이 검증해 결정**한다는 Tool Calling의 원리를 익힌다.

## 2. 사전 준비

| 항목 | 값 |
|---|---|
| Python | 3.12 (Starter Kit `.venv`) |
| 주요 패키지 | langchain-core 1.9.0, langchain-openai 1.8.6, openai 3.63.0, pydantic 2.14.4, langsmith 0.16.8 |
| LIVE 설정 | Starter Kit `.env`의 `OPENAI_API_KEY`, `CHAT_MODEL` (값은 출력되지 않음) |

`langchain` 통합 패키지는 필요하지 않습니다. 아래 명령은 모두 **Starter Kit 폴더**에서 실행합니다.

```powershell
Set-Location practice\advanced-rag\instructor-starter-kit
$py = '.\.venv\Scripts\python.exe'
```

## 3. OFFLINE과 LIVE의 차이

| 구분 | OFFLINE (기본) | LIVE |
|---|---|---|
| 모델 호출 | 0회 (고정 응답 · 기록된 결과 · 가짜 모델) | 실제 API 호출, 비용 발생 |
| 실행 조건 | 없음 | `--approved` **필수** + 환경 사전 점검(preflight) PASS |
| 재시도 | 해당 없음 | `max_retries=0` (실패해도 다시 보내지 않음) |
| LangSmith | 전송 안 함 | 측정 코드는 `tracing_context(enabled=False)`로 전송 안 함 |

`--approved`가 없으면 모델 클라이언트를 만들기 전에 `LIVE HOLD: approval required`로 종료(코드 2)합니다.
모듈을 import하거나 pytest를 실행해도 API는 호출되지 않습니다.

## 4~7. 실행 방식별 측정 (invoke · batch · async · stream)

| 방식 | 명령 | 측정 단위 |
|---|---|---|
| invoke | `live_benchmark.py --approved` | 2건을 **순차** 실행한 전체 시간 |
| batch | 〃 (같은 실행 안에서 측정) | 2건을 `chain.batch(max_concurrency=2)`로 **동시** 실행 |
| async | 〃 | 2건을 `ainvoke` + `asyncio.gather`(Semaphore 2)로 **동시** 실행 |
| stream | `live_stream_benchmark.py --approved` | **1건**의 첫 JSON 텍스트 조각 도착 시간과 전체 응답 시간 |

```powershell
& $py benchmarks\live_benchmark.py --test-async          # OFFLINE: 이벤트 루프 재사용 자체 검사 (호출 0)
& $py benchmarks\live_benchmark.py --approved            # LIVE: 워밍업 1회 + 반복 3회 × 3방식 × 2건 = 최대 24회
& $py benchmarks\live_stream_benchmark.py --approved     # LIVE: 워밍업 1회 + 반복 3회 = 최대 4회
```

- 반복마다 실행 순서를 회전해 순서 편향을 줄입니다. 워밍업에서 오류나 Usage 누락이 있으면 측정을 중단합니다.
- async는 **하나의 `asyncio.Runner`(이벤트 루프 1개)**를 모든 라운드에서 재사용하고, 끝나면 비동기·동기 HTTP 클라이언트를 닫습니다.
- 결과는 `live_benchmark_v3_result_<시각>.json`, `live_stream_result_<시각>.json`으로 저장됩니다(마이크로초까지 포함해 이름 충돌 방지).
  로컬 실행 결과 파일은 커밋하지 않습니다. 저장소의 `results/`에는 아래 2026-12-11 기록만 정제해 둡니다.

## 8. Tool Calling 실행

```powershell
& $py benchmarks\live_tool_calling.py                    # OFFLINE: 도구 정의 · 스키마 · 직접 실행 (호출 0)
& $py benchmarks\live_tool_calling.py live --approved    # LIVE: 도구 선택만 (모델 1회, 도구 실행 0)
& $py benchmarks\tool_message_test.py                    # OFFLINE: 기록된 LIVE 도구 호출로 실행 + ToolMessage (호출 0)
& $py benchmarks\live_tool_e2e.py --approved             # LIVE: 전체 E2E (모델 2회, 도구 1회)
& $py benchmarks\tool_security_test.py                   # OFFLINE: 입력값 · 미등록 도구 차단 10건 (호출 0)
```

E2E 흐름:

1. **LLM 호출 1** — `bind_tools([calculate_shortage], tool_choice="auto")`: 모델이 스스로 도구를 고르고 인자를 만든다.
2. **검증** — 도구 호출이 정확히 1건, 이름이 허용 목록(`TOOL_REGISTRY`)에 있음, 호출 ID 존재, 인자가 엄격한 스키마와 기대값을 만족.
3. **Python 실행** — 검증된 인자로만 `calculate_shortage` 실행.
4. **ToolMessage** — 실행 결과(JSON)를 **원래 tool call ID**를 그대로 넣은 `ToolMessage`로 만든다.
5. **LLM 호출 2** — 대화에 원래 AI 응답과 `ToolMessage`를 붙여 다시 호출하되 `tool_choice="none"`으로 추가 도구 호출을 막는다.
   그래도 도구 호출이 오면 실패로 처리한다.

## 9. ToolMessage 원리

모델은 도구를 **실행하지 않습니다**. 모델의 응답에는 "이 도구를 이 인자로 불러 달라"는 요청(`tool_calls`, 각 요청에 고유 ID)만 있습니다.
애플리케이션이 실행한 결과를 `ToolMessage(content=결과, tool_call_id=그 ID)`로 돌려주면, 모델은 ID로 요청과 결과를 짝지어
최종 답변을 만듭니다. ID가 다르면 어느 요청의 결과인지 연결되지 않으므로 `tool_message_test.py`와 E2E 모두 ID 일치를 검사합니다.

`tool_message_test.py`의 입력은 두 가지입니다.

| 입력 | 의미 |
|---|---|
| 기본값 `results/live_tool_selection_record_20261211.json` | **실제 LIVE 기록**(2026-12-11)을 정제한 것. 호출 ID만 `call_REDACTED_n`으로 바꿈 |
| `--log <파일>` | 본인이 `live_tool_calling.py live --approved > 파일`로 남긴 **원본 로그** (커밋하지 않음) |

`tests/test_benchmarks_offline.py`의 E2E 테스트는 이와 별개로 **가짜 모델(FIXTURE)**로 흐름만 검증합니다. 실제 기록이 아닙니다.

## 10. 입력값 · 미등록 도구 차단

입력 스키마 `ShortageInput`은 `strict=True`, `extra="forbid"`, `ge=0`입니다. `tool_security_test.py`의 10건:

| 정상 실행 (2) | 차단 (8) |
|---|---|
| NORMAL_ARGUMENTS (10, 8 → 2), SUFFICIENT_STOCK (8, 10 → 0) | NEGATIVE_REQUIRED, NEGATIVE_AVAILABLE, STRING_ARGUMENT(`"10"`), FLOAT_ARGUMENT(`10.5`), BOOLEAN_ARGUMENT(`True`), MISSING_ARGUMENT, EXTRA_ARGUMENT(`admin`), UNKNOWN_TOOL |

차단된 8건에서 Python 함수가 **한 번도 실행되지 않았다는 것**은 `tests/test_benchmarks_offline.py`가 spy로 확인합니다.

## 11. 실제 측정 결과 (2026-12-11, `gpt-6-luna`, Prompt V2.0)

원본은 강사 로컬에 그대로 보존했고, 저장소의 `results/`에는 식별자만 가린 사본을 두었습니다(측정값 변경 없음).
아래 표의 숫자는 ToolMessage 행을 제외하고 `results/`의 JSON에서 다시 계산해 확인했습니다(`tests/test_benchmarks_offline.py`). ToolMessage 행은 로컬 실행의 콘솔 출력값이며 JSON 근거 파일이 없습니다.

### invoke · batch · async — `results/live_benchmark_v3_result_20261211_115337_543753.json`

조건: Workload 2건 · 반복 3회 · 최대 동시성 2 · 워밍업 포함 24회 호출, **24/24 성공**, 오류 0, Usage 누락 0, 이벤트 루프 재사용 PASS(루프 1개).

| 항목 | invoke | batch | async |
|---|---:|---:|---:|
| 2건 전체 처리 시간 중앙값 (ms) | 2520.24 | 1368.62 | 1291.08 |
| 처리량 중앙값 (건/초) | 0.794 | 1.461 | 1.549 |
| 입력 토큰 (3회 합계) | 2148 | 2148 | 2148 |
| 출력 토큰 (3회 합계) | 342 | 347 | 326 |
| 전체 토큰 | 2490 | 2495 | 2474 |
| 오류율 | 0% | 0% | 0% |

워밍업 포함 전체: 입력 8592 · 출력 1342 · 합계 9934 토큰.

### stream — `results/live_stream_result_20261211_115154_655590.json`

워밍업 1회 + 측정 3회, **4/4 성공**. 첫 JSON 텍스트 조각 도착 중앙값 **1221.06 ms**, 전체 응답 중앙값 **1402.01 ms**,
텍스트 조각 중앙값 29개. 토큰: 입력 1432 · 출력 226 · 합계 1658, Usage 누락 0.

Prompt V2.0 측정 전체: 28/28 성공, 입력 10024 · 출력 1568 · 합계 11592 토큰, 오류 0.

### Tool Calling

| 단계 | 결과 |
|---|---|
| 도구 선택만 (`results/live_tool_selection_record_20261211.json`) | 1회 호출 2799.96 ms, 토큰 176/23/199, Reasoning 0, 도구 선택 · 인자 스키마 · 인자 값 PASS, 도구 실행 0 |
| ToolMessage (기록 재사용, 로컬 측정 · 콘솔 출력값) | 부족 2개, 도구 실행 2.0704 ms, 로컬 전체 4.871 ms, ID 일치 PASS, 추가 API 호출 0 |
| E2E (`results/live_tool_e2e_result_20261211_120708_075466.json`) | 호출1 2081.60 ms → 도구 0.3945 ms → 호출2 3283.55 ms, 전체 **5366.04 ms** |
| E2E 토큰 | 호출1 200/23, 호출2 260/62 → 입력 460 · 출력 85 · 합계 **545**, Reasoning 46(출력 85에 포함) |
| E2E 최종 답변 | "안전대는 2개 부족합니다." — **PASS**, API 호출 2 · 도구 실행 1 · DB 쓰기 0 |
| 보안 검사 | 10/10 PASS (정상 2, 차단 8), API 호출 0 |

## 12. 해석과 제한 사항

- **측정 단위**: invoke · batch · async의 시간은 **2건 묶음**의 전체 시간입니다. 개별 요청의 실제 지연은 따로 기록하지 않았습니다.
  invoke 2520 ms를 2로 나눈 약 1260 ms는 *환산값*이지 측정값이 아닙니다. stream은 **1건** 기준입니다.
- **동시성**: batch와 async는 2건을 동시에 보내므로 전체 시간이 대략 "더 느린 1건"에 가까워져 처리량이 invoke의 약 1.8~2배가 됩니다.
  두 방식의 차이(1368.62 vs 1291.08 ms)는 3회 반복의 작은 표본이라 우열로 해석하지 않습니다.
- **stream**: 첫 JSON 텍스트 조각 도착(1221 ms)은 *응답이 흘러오기 시작하는 시점*입니다. 구조화 출력이라 첫 조각은 JSON 시작 부분이며 답변 문장 자체는 아닙니다. 전체 응답(1402 ms)은 *답이 끝나는 시점*입니다.
  stream은 전체 시간을 줄이는 기술이 아니라 체감 대기를 줄이는 기술입니다. async와 stream은 함께 쓸 수 있습니다(`astream`).
- **LangChain `batch` ≠ 모델 제공자 Batch API**: 여기의 `batch`는 클라이언트가 요청을 동시에 보내는 것이고,
  제공자의 Batch API(작업을 제출해 나중에 받는 별도 비동기 처리)와는 다릅니다.
- **Reasoning 토큰**은 출력 토큰에 이미 포함되어 있으므로 따로 더하지 않습니다.
- **비용**: 이 모델의 승인된 단가를 확인하지 않았으므로 금액을 계산하지 않았습니다(`"cost": "NOT_CALCULATED"`).
- **Tool Calling은 직접 비교 대상이 아님**: 질문·프롬프트가 다르고 모델을 두 번 호출하므로 위 invoke 시간과 같은 조건이 아닙니다.
- **정답 검증기의 범위**: `synthetic_factual_check`(B2, 정답 8개)와 `validate_final_answer`(Tool, 부족 2개)는
  **이 합성 질문 하나에만 쓰는 보수적 문장 패턴 검사**이며 범용 의미 평가기가 아닙니다. 맞는 답의 일부 다른 표현은 거부될 수 있습니다
  (틀린 답을 통과시키는 것보다 낫다는 선택). 예를 들어 "안전대는 2개입니다."는 부족 수량이 아니라 *수량*을 말하는 문장이라 거부합니다.
- **표본 크기**: 같은 날 소규모 반복 실험(3회)이므로 모델의 일반 성능으로 확대 해석하지 않습니다.

## 13. 발생했던 오류와 해결 과정

실패 기록도 `results/`에 그대로 보존했습니다.

| 시각 (12-11) | 기록 | 현상 | 원인과 조치 |
|---|---|---|---|
| 11:30 | `live_benchmark_result_20261211_113050_287067.json` | 24건 중 16건 PASS. **정답 검증 실패 5건**, **async RuntimeError 3건** | ① 모델 답이 "교육용 합성 근거에 따르면 안전대 실제 수량은 8개입니다.", "실제 수량은 8개입니다."처럼 *맞는 답*이었는데 당시 패턴이 이 표현을 몰라 거부(false rejection) → 검증기에 해당 표현을 추가하고, 오답 · 부정 · 복수 수량 거부는 유지. 기록된 응답을 API 호출 없이 재검증해 5건 회복, 회귀 0 (`…_revalidated.json`). ② 라운드마다 `asyncio.run()`이 새 이벤트 루프를 만들고 닫는데, 같은 모델의 비동기 HTTP 클라이언트를 계속 재사용한 구조에서 발생(오류 원문은 안전상 기록하지 않음) → 이벤트 루프 하나(`asyncio.Runner`)로 모든 라운드를 실행하도록 변경(v3) |
| 11:44 | `live_benchmark_v3_result_20261211_114406_000040.json` | Prompt V1 + v3: **24/24 PASS**, 루프 1개 | async 문제 해소 확인 |
| 11:47 | `live_stream_result_20261211_114728_123012.json` | Prompt V1 stream: 4건 중 1건 **구조화 출력 계약 위반** | 모델이 "합성 자료이므로 실제 수량은 확인할 수 없다"며 보류(`abstained=true`)하면서 `sources=["FALL-01"]`을 함께 반환 → `Answer` 검증기가 거부. **Prompt V2.0**: 합성 데이터 안의 사실로 답하고 합성이라는 이유로 보류하지 말 것, 보류 시 `sources`는 빈 배열 등 규칙을 명시 |
| 11:51 | `live_stream_result_20261211_115154_655590.json` | Prompt V2.0 stream **4/4 PASS** | |
| 11:53 | `live_benchmark_v3_result_20261211_115337_543753.json` | Prompt V2.0 **24/24 PASS** | 위 11절의 결과 |
| 12:07 | `live_tool_e2e_result_20261211_120708_075466.json` | Tool Calling E2E **PASS** | |

추가로 정리 과정에서 고친 것:

- `lesson17_extension.py`의 `main()` 안에 있던 `from langsmith import tracing_context`가 함수 전체에서 이름을 지역 변수로 만들어
  새 `prompt` 모드에서 `UnboundLocalError`가 났습니다 → 모듈 상단 import만 사용. 재발 방지 테스트(`test_lesson17_extension.py`) 추가.
- `validate_final_answer`가 "안전대는 2개입니다."(수량 진술)를 통과시키던 문제를 오프라인 테스트로 재현하고 최소 범위로 수정.
- `revalidate_live_results.py`가 11:30 기록 하나의 개수(24/21/3/5)에 고정되어 있던 것을 "가용 응답 전부 PASS, 회귀 0" 기준으로 일반화하고, 결과에 로컬 경로 대신 파일 이름만 기록.
- 재검증에서 API 호출은 성공했지만 답변이 없는 응답(예: 구조화 출력 실패)을 NO_RESPONSE로 빼지 않고 실패로 집계. stream 보고서는 지원하지 않음을 명시(exit 2)하고 `--out` 옵션 추가.
- 사전 리뷰에서 발견: 콘솔이 cp949이면 모델 답변의 em dash 같은 문자 출력에서 `UnicodeEncodeError`가 나 유료 실행 결과가 저장되지 않을 수 있었음(실제 LIVE 실행에서는 발생하지 않음) → LIVE 경로에서 표준 출력의 인코딩 불가 문자를 이스케이프하고, `live_benchmark.py` 본문 예외 시에도 클라이언트를 닫고 부분 결과를 FAIL로 저장하도록 보강. 오프라인 테스트 `b05`로 재현 · 검증.
- `test_factual_check.py`가 불일치가 있어도 종료 코드 0이던 것을 수정(불일치 시 1), import만으로는 실행되지 않게 함.

## 14. API 비용과 승인 주의

- LIVE 명령은 **승인받은 경우에만** `--approved`를 붙여 실행합니다. 최대 호출 수: benchmark 24회, stream 4회, 도구 선택 1회, E2E 2회.
- 실패해도 자동 재시도하지 않습니다(`max_retries=0`). 실패한 측정을 반복 실행하면 그만큼 비용이 듭니다.
- 엔드포인트는 `https://api.openai.com/v1`로 고정되며, preflight가 다른 `OPENAI_BASE_URL`을 거부합니다.
- 결과 JSON에는 모델 응답 원문이 들어갑니다. 실제(비합성) 자료로 실행했다면 결과 파일을 공유하지 마세요.

## 15. 직접 재현하기 (OFFLINE, 비용 0)

```powershell
Set-Location practice\advanced-rag\instructor-starter-kit
$py = '.\.venv\Scripts\python.exe'
$env:LANGSMITH_TRACING = 'false'; $env:LANGCHAIN_TRACING_V2 = 'false'

& $py benchmarks\test_factual_check.py                   # 정답 검증기 10/10 MATCH
& $py benchmarks\live_benchmark.py --test-async          # ASYNC_RUNNER_TEST: PASS
& $py benchmarks\live_benchmark.py                       # LIVE HOLD: approval required (호출 없음)
& $py benchmarks\live_tool_calling.py                    # OFFLINE TOOL TEST: PASS
& $py benchmarks\live_tool_calling.py live               # LIVE HOLD
& $py benchmarks\tool_message_test.py                    # TOOL MESSAGE TEST: PASS (정제된 LIVE 기록 사용)
& $py benchmarks\live_tool_e2e.py                        # LIVE HOLD
& $py benchmarks\tool_security_test.py                   # TOOL SECURITY TEST: PASS (10/10)

# 기록된 LIVE 응답을 현재 검증기로 재검증 (live_benchmark 보고서 전용, stream 보고서는 exit 2)
# --out 을 생략하면 원본 옆에 *_revalidated.json 을 쓰므로, 커밋된 results/ 를 덮어쓰지 않게 로컬 경로를 지정합니다.
& $py benchmarks\revalidate_live_results.py --report benchmarks\results\live_benchmark_v3_result_20261211_115337_543753.json --out benchmarks\local_revalidated.json

& $py -m pytest -q tests\test_benchmarks_offline.py      # 오프라인 회귀 (가짜 모델 · spy · 기록 재계산)
```
