# Architecture Explorer

강의 Chapter별 **실제 완료 코드의 실행 흐름**(왼쪽)과 **강의안 Building Block**(오른쪽)을 연결해 보여 주는 정적 웹 도구.
계획·요구사항: [DEVELOPMENT_PLAN.md](DEVELOPMENT_PLAN.md)

| 경로 | 내용 |
|---|---|
| `index.html` | Chapter 목록 (CH02·CH03·CH04·CH05·CH06 공개, 나머지 준비 중) |
| `chapter02/index.html` | Chapter 02 Explorer (웹 버전, 데이터 JSON을 같은 사이트에서 읽음) |
| `chapter02/standalone.html` | 단일 파일 버전 — 인터넷 없이 더블클릭(file://)으로 열림 |
| `chapter02/public_*.json` | 공개 데이터 (스키마: `schemas/`) |
| `chapter02/public_abstraction.json` | Level 1·2 그룹 정의 (원본 실행 흐름을 바꾸지 않는 파생 뷰) |
| `chapter03/` | Chapter 03 Explorer (Release `ch03-r1`, 교수자 공개 승인 2026-12-11). 파일 구성은 chapter02와 같다 |
| `chapter04/` | Chapter 04 Explorer (Release `ch04-r1`, 교수자 공개 승인 2026-12-17). 세 파이프라인 · 단계별 사전 계산 결과(`step_details`) |
| `chapter05/` | Chapter 05 Explorer (Release `ch05-r1`, 교수자 공개 지시 2026-12-17). 두 그래프와 검증 명령 · Node마다 State 변경 표 |
| `chapter06/` | Chapter 06 Explorer (Release `ch06-r1`, 교수자 공개 지시 2026-12-17). 조건 분기 · Checkpoint · 사람 승인 · 검증 명령 |
| `shared/abstraction.js` | 공용 추상화 엔진 — 원본 실행 흐름 → Level 1 / 2 / 3 표시 모델 |
| `shared/explorer.js`, `shared/explorer.css` | 공용 화면 코드 (외부 라이브러리·CDN 없음) |

## 3단계 학습 상세도 (UI v1.1)
| Level | 보이는 것 | 기본 표시 |
|---|---|---|
| 1 요약 | 핵심 기능 묶음과 주요 데이터 흐름. 전체 구조를 한 화면에서 본다 | 실행 경로만 |
| 2 기본 | 실제 주요 함수와 호출 관계. 세부 Helper는 묶여 있다 | 실행 경로만 |
| 3 상세 | **원본 실행 흐름 전체** (이전 공개 버전과 동일) | 전체 경로 |

- Level 1·2는 `public_abstraction.json`의 그룹 정의에서 **파생**된다. 원본 `public_execution_flow.json`은 바뀌지 않는다.
- 각 Level의 그룹은 해당 파이프라인의 실행 노드를 **정확히 분할**한다(누락·중복 없음). 숨겨진 함수는 항상 화면에 있는 그룹 안에 들어가므로, `A → B → C`에서 B가 숨겨져도 `A → C` 직접 호출로 바뀌지 않는다.
- 묶인 연결선은 원본 Edge ID를 그대로 보존하고(`sources`), 화면에서 빈 원·빈 화살촉으로 구분하며, 클릭하면 원본 경로를 보여 준다.
- Chapter별 그룹 정의만 추가하면 같은 엔진을 Chapter 03~10에 재사용한다. `shared/*.js`에는 Chapter 전용 이름이 없다.
- 상세도가 없는 Chapter(= `public_abstraction.json` 미게시)는 Level 3만 제공한다.

## Deep Link
`#pipeline=query&mode=fixture&scenario=normal&level=2&node=build-prompt-input`

| 키 | 값 |
|---|---|
| `level` | `1` / `2` / `3` (없으면 Level 1, 단 `node`·`edge`·`group`이 있으면 그 요소가 보이는 Level로 자동 전환) |
| `visibility` | `active` (실행 경로만) / `all` (전체 경로) |
| `group` | 그룹 ID (`node`·`edge`·`block`은 기존과 동일) |

`level`이 없는 기존 강의자료 링크는 그대로 동작한다 (회귀 테스트 UI-IMP-17).

## 정적 시각화 원칙
- 페이지는 모델·Embedding·DB·LangSmith 어디에도 요청을 보내지 않는다 (CSP `connect-src 'self'`/`'none'`).
- MOCK/FIXTURE/LIVE는 **사전 검증된 경로의 표시 모드**이며 실제 호출이 아니다. LIVE 운영 검증은 `NOT_VERIFIED`로 표시한다.
- 공개 승인되지 않은 소스는 링크하지 않는다(`NOT_PUBLIC`).

## Chapter 03 — 두 파이프라인
- **Query**(질문 → 답변)와 **Indexing**(PDF → v2 저장소)은 별도 파이프라인 탭이며 서로 직접 연결선이 없다. 두 파이프라인은 Supabase v2 저장소(SQL 함수: Indexing은 `register_v2`·`store_v2`·`activate_v2`, Query는 `match_v2`)에서만 만난다.
- Level 1은 데이터 흐름·외부 서비스·`Ch02 유지`/`Ch03 신규`, Level 2는 Loader·품질 Gate·Document·Splitter·Embedding·Vector Store·Retriever·Context·LCEL·Structured Output·Citation Validation·Abstention 단위로 묶는다.
- 같은 함수·서비스를 두 파이프라인이 쓰면(예: `connect`, Embedding API) 파이프라인별 심볼을 따로 두어, 한 파이프라인의 노드가 다른 파이프라인의 강의안 블록을 켜지 않게 한다(저장소 블록만 공유).
- 강의안 블록이 낮아 글자와 겹치면 `svg_anchor.badge_x`/`badge_y`(선택)로 구현·실행 배지를 블록 아래에 둔다. 값이 없으면 기존 위치(블록 안 아래 모서리)다.

## Chapter 04 — 세 파이프라인 (합성 데이터 · 사전 계산)
- **A. Indexing**(`indexing`): 합성 문서 11건의 메타데이터 필터, BM25 토큰·avgdl, 합성 개념 벡터. 비교 실습에는 별도 적재가 없고 검색할 때마다 계산한다. Chapter 03 실제 PDF 적재는 `HANDOFF_EXPLANATION`(교수자 경로, `NOT_PUBLIC`, 실행 없음).
- **B. Advanced RAG Query**(`query`): 필터 → BM25·Vector → RRF → 재작성 → 재정렬 → Top-K → 근거 충분성 검증 → 답변 또는 보류 → 평가(`compare`·`metrics`). 18개 시나리오.
- **C. Deep Agents**(`deep-agents`): planner(`write_todos`) → `task` → retrieval-specialist(`search_evidence`) → evidence-verifier(`verify_evidence`) → `submit_evidence`(return_direct) → 실행기 재검증 → LCEL 답변, Guard·실행 한도 포함. 13개 시나리오(FIXTURE 대본).
- 모드는 `FIXTURE` 하나다. 값은 공개 합성 실습 코드(`book/lessons/advanced-rag/chapter04/ch04_strategy_lab.py`, `completed-examples/advanced-rag/chapter04/ch04_deep_agents`)를 로컬에서 미리 실행한 **실제 출력**이며, 페이지는 아무것도 실행하지 않는다. Deep Agents의 호출 수는 FIXTURE 대본 기준이라 강의 T3·D1의 실제 LLM 값과 다르다.
- **단계 결과**(선택 필드 `scenario.step_details`): 실행된 단계마다 입력 · 출력 · 판정(`PASS`/`HOLD`(보류)/`INFO`/`SKIP`)과 사유 · 다음 단계 · 강의 STEP · 값의 근거(`LAB_OUTPUT`/`SYNTHETIC_DISPLAY`)와 표(후보 순위, RRF, 재정렬 전·후, facet별 근거, 최종 결과)를 담는다. `scenario.lesson_ref`·`reproduce`(재현 명령)도 선택 필드다. 이 필드가 없는 Chapter(02·03)는 이전과 같이 그려진다.
- **소스 위치**: 공개 코드는 공개 저장소 Commit에 고정한 GitHub 링크(`PUBLIC_VERIFIED`)로 연결한다. 고정 전 항목은 `PUBLIC_PENDING`으로 두고 `path`·`start_line`–`end_line`만 표시한다. `check_source_links.py`가 정의 위치를 검사한다. 코드 줄이 바뀌면:
  ```bash
  python architecture/scripts/pin_source_links.py --chapter-dir architecture/chapter04 --relocate      # 행 번호 다시 찾기
  python architecture/scripts/pin_source_links.py --chapter-dir architecture/chapter04 --commit <40자 SHA>  # PUBLIC_VERIFIED 고정 링크로 전환
  python architecture/scripts/build_standalone.py                                                    # standalone 재생성
  ```
- Deep Link 예: `chapter04/#pipeline=query&mode=fixture&scenario=rerank&level=3&node=q-rerank`(STEP 08-A·08-B), `#pipeline=query&mode=fixture&scenario=conflict&level=2`(STEP 12-A), `#pipeline=deep-agents&mode=fixture&scenario=normal&level=2`(PART 05 D1).
- 강의안 블록 그림: 공개 진도 그림 `advanced_rag_ch04_00_progress.svg` + Explorer 보조 띠(y ≥ 720, Chapter 04 세부 블록 15개와 이전 Chapter 블록 4개). 원본 그림은 바꾸지 않는다(`build_block_svg.py --check`).

## Chapter 05 — 두 그래프와 검증 (합성 데이터 · 사전 계산)
- **A. Query Graph**(`query`): `retrieve → generate → validate`. 정상, 이전 판 제외, 근거 부족 3종, 검색·생성 실패, 인용 조작, 잘못된 입력. 9개 시나리오.
- **B. Indexing Graph**(`indexing`): `check_file → load → split → embed → store → verify`. 정상, 중복, 읽기 실패, 임베딩 실패, 건수 불일치. 5개 시나리오.
- **C. 비교와 검증**(`checks`): 동등성 18건, 실패 때의 차이, Failure Matrix, 변이 시험, Reducer 비교. Deep Agent와의 차이는 설명만 하며 실행하지 않는다(`HANDOFF_EXPLANATION`).
- **데이터 생성**: `scripts/build_graph_lab_data.py`가 공개 실습 파일 `ch05_graph_lab.py`를 실제로 실행해 단계 값을 쓴다. Node 단계의 "State 변경" 표는 `stream(stream_mode="updates")` 결과이고 `invoke` 결과와 같은지 생성할 때 확인한다. 손으로 값을 고치지 않는다. 시나리오의 `edge_ids`는 실제 실행 순서이며, 화면의 번호와 재생이 이 순서를 따른다.
- 실습 파일이 바뀌면 스크립트의 `SOURCE_COMMIT`을 새 공개 Commit으로 바꾸고 다시 만든다(langgraph가 있는 Starter Kit `.venv` 필요).
  ```bash
  python architecture/scripts/build_graph_lab_data.py      # --check: 저장된 데이터와 같은지만 확인
  python architecture/scripts/build_abstraction.py --chapter chapter05
  python architecture/scripts/build_standalone.py
  ```
- Deep Link 예: `chapter05/#pipeline=query&mode=fixture&scenario=retrieve-error&level=3&node=q-generate`(STEP 14-A), `#pipeline=indexing&mode=fixture&scenario=verify-mismatch&level=3&node=i-verify`(STEP 08-A).

## Chapter 06 — 조건 분기 · Checkpoint · 사람 승인 (합성 데이터 · 사전 계산)
- **A. Query Graph**(`query`): `open_turn` 뒤 Router가 경로를 고른다. 정상, 근거 부족 3종, 범위 밖, 검색·생성 실패, 인용 조작, 잘못된 입력, 둘째 턴(초기화 켬·끔). 11개 시나리오.
- **B. Indexing Graph**(`indexing`): `review`에서 멈추고 사람의 결정을 기다린다. 승인, 거절, 잘못된 결정 값, 다른 사람, 두 번 승인, 만료, 파일·설정 변경, 중복, 읽기 실패, 건수 불일치. 11개 시나리오.
- **C. 비교와 검증**(`checks`): 고정·조건 비교 9건, Command와 고정 Edge, 남의 Thread, Checkpoint 기록, 새 저장소, 실패 매트릭스 20행, 변이 8종. 7개 시나리오.
- **데이터 생성**: `scripts/build_control_lab_data.py`가 공개 실습 파일 `ch06_control_lab.py`를 실제로 실행해 단계 값을 쓴다. Node 단계의 "State 변경" 표는 `stream(stream_mode="updates")` 결과이고, 실습 명령의 결과와 같은지 생성할 때 확인한다. 손으로 값을 고치지 않는다.
- 실습 파일이 바뀌면 스크립트의 `SOURCE_COMMIT`을 새 공개 Commit으로 바꾸고 다시 만든다(langgraph가 있는 Starter Kit `.venv` 필요).
  ```bash
  python architecture/scripts/build_control_lab_data.py      # --check: 저장된 데이터와 같은지만 확인
  python architecture/scripts/build_abstraction.py --chapter chapter06
  python architecture/scripts/build_standalone.py
  ```
- Deep Link 예: `chapter06/#pipeline=query&mode=fixture&scenario=no-reset&level=3&node=q-open`(STEP 09-A), `#pipeline=indexing&mode=fixture&scenario=file-changed&level=3&node=i-review2`(STEP 15-A).

## 검증 명령 (저장소 루트에서)
```bash
# 인자가 없으면 chapters.json에서 PUBLISHED인 모든 Chapter를 검사한다 (--chapter-dir / --chapter로 하나만)
python architecture/scripts/validate_public_data.py      # 스키마 + 무결성 (추상화 포함)
python architecture/scripts/check_abstraction.py         # Level 1·2 그룹 ↔ 원본 흐름 정합성
python architecture/scripts/build_abstraction.py --check # 그룹 정의 재현성
python architecture/scripts/check_source_links.py        # 소스 링크 (--online: 문서 URL 200)
python architecture/scripts/check_public_scope.py        # 비밀·비공개 패턴 + 배포 허용 목록
python architecture/scripts/build_block_svg.py --check   # 블록 SVG = 원본 강의 SVG + 래퍼
python architecture/scripts/build_standalone.py --check  # standalone 재현성
python -m pytest architecture/tests                      # 전체 테스트 (E2E: Playwright + Chrome/Edge)
```
E2E 의존성: `pip install pytest jsonschema playwright axe-playwright-python pillow`. Windows에서는 `PYTHONUTF8=1` 설정.
