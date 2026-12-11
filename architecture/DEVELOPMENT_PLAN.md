# Advanced RAG Architecture Explorer — 전체 개발 계획

- 문서 버전: v1.2 (계획 확정)
- 이전 버전: v1.1 (2026-12-10, 검토 의견 R01~R11 반영), v1.0 (2026-12-10, 최초 계획)
- 개정일: 2026-12-10 (KST)
- 배포 대상: GilbertMoon/ai-agent-practice (Public)
- 최초 공개 목표: Chapter 02
- 상태: PLAN — 구현·검증·Pages 배포 완료를 의미하지 않는다. 이 문서는 STEP 00 산출물이다.

### 개정 요약 (v1.1 → v1.2)

v1.1 전체를 유지하고 검토 의견 M01~M05만 반영했다(§21.2).

- M01 Explorer 기준 코드 확정 조건과 실제 RAG 운영 검증 조건 분리 (§3.4)
- M02 공개 완료 코드 게시·Public Commit 고정을 STEP 07의 선행 조건으로 변경 (§4.3, §18)
- M03 Building Block 학습·구현·실행 상태 분리 (§6.2, §9.3)
- M04 DB·외부 서비스 Edge Kind 추가, 외부 호출 집계 세분화 (§9.5)
- M05 Chapter 02 최초 릴리스의 비교 화면 처리 (§7.2 UI-15)

### 개정 요약 (v1.0 → v1.1)

v1.0의 유효한 요구사항은 삭제·축소하지 않았다(부록 A 대조표). v1.1은 검토 의견 R01~R11(§21)과 교수자 추가 요구사항을 반영해 다음을 추가·구체화했다.

- 기준 소스 = 교수자용 Private Reference Implementation, 검증 상태 8개 축 분리, 미확정 시 실제 데이터 공개 HOLD (§3)
- 선별 공개 완료 코드 정책 `completed-examples/advanced-rag/chapterNN/` (§4)
- 기존 Building Block SVG 재사용·논리 ID·Group·동기화 정책 (§6)
- Chapter별 URL·Deep Link·해시 규칙과 예외 처리 (§8)
- 공개 데이터 파일명 `public_*` 및 JSON Schema Draft 2020-12 계약, Node/Edge Kind 정의 (§9)
- Private 소스 매핑 자동화와 Public 검증의 분리 (§10)
- `scripts/build_standalone.py` 기반 재현 가능한 standalone 생성 (§11)
- MVP 1 / MVP 2 개발 순서 분리(범위 축소 아님) (§12)
- 정량적 수용 기준·지원 브라우저·해상도·Playwright 테스트 ID (§13)
- 강의안·강사 스크립트 연동과 내부 배포 Gate G01~G08 대응 (§15)
- 공개 정보 노출 검사 대상 확대(Git 이력·PR·Actions 등) (§16)
- STEP 00~12 재정의와 단계별 Gate (§18)

## 1. 목표와 범위

학생이 각 Chapter의 완료 코드에서 실제로 실행되는 Method, Function, Class, Element, 연결점(Edge)과 강의안의 Building Block 간 관계를 탐색하는 교육용 인터랙티브 아키텍처를 구축한다. 실제 코드를 실행하는 RAG 서비스가 아니라 실제 코드 계약에 근거한 정적 실행 경로 시각화 도구다. 외부 모델·Embedding·DB·LangSmith 호출을 발생시키지 않는다.

Chapter별 소스 버전을 독립적으로 고정하며 새 Chapter 공개가 기존 Chapter의 흐름을 바꾸지 않도록 한다. 미구현 기능은 실행 경로에 넣지 않고 후속 학습 또는 미구현으로 표시한다. Chapter 02를 최초 공개하고 Chapter 01 및 03~10은 각각의 완료 코드와 공개 승인을 확보한 뒤 순차 추가한다.

이번 문서(STEP 00)는 계획 수립과 검증만 다룬다. Explorer 구현, 완료 코드 공개, SVG·강의안·실습 코드 수정, Pages/Vercel 설정 변경, DB 변경, 외부 모델 호출은 포함하지 않는다.

## 2. 용어

| 용어 | 정의 |
|---|---|
| Private Reference | 교수자용 Private 저장소에 있는 Chapter별 Reference Implementation. Explorer 매핑의 기준 소스다. Public 문서에는 저장소 내부 경로·SHA·검수 기록을 적지 않는다. |
| 공개 완료 코드 | Private Reference에서 교육 목적에 필요한 부분만 선별해 교수자 공개 승인 후 Public 저장소에 게시한 코드(§4). Explorer 소스 링크의 유일한 대상이다. |
| 공개 데이터 | Explorer가 읽는 `public_*.json` 및 `chapters.json`(§9). 허용 필드만 포함한다. |
| Building Block | 기존 강의안 전체 아키텍처 SVG의 기술 블록(예: React / Vercel, FastAPI, LangChain). |
| symbol / occurrence | symbol은 코드상의 정의(함수·클래스 등) 1개, occurrence는 특정 실행 경로에서 그 symbol이 호출된 1회(§9.5). |
| 릴리스 | Chapter별 공개 데이터와 공개 소스 Commit의 고정 묶음. `release_id`로 식별(§8.5). |

## 3. 기준 소스코드 정책

### 3.1 원칙

- Explorer의 기준 소스는 학생 Starter Kit가 아니라 교수자용 Private 저장소의 Chapter별 Reference Implementation이다.
- 기준 소스는 "최종 완료 코드로 확정된 Commit"이어야 한다. 과거 독립 검수 대상 Commit이나 검수 이후 수정 전 Commit을 최신 완료 코드로 간주하지 않는다.
- Public 문서·데이터·Commit·PR에는 Private 저장소의 실제 SHA, 내부 경로, 링크, 상세 검수 기록을 기록하지 않는다. 대응 관계는 Private 저장소 내부 기록으로만 관리한다(§16).
- 최종 완료 코드가 확정되지 않은 Chapter의 실제 데이터 공개는 HOLD한다. 단, 공통 UI 엔진(STEP 05~06)은 실제 코드와 무관한 합성 데이터(synthetic fixture)로 병행 개발할 수 있다. 합성 데이터는 실제 Chapter 데이터로 오인되지 않도록 `SYNTHETIC` 표시와 별도 경로를 사용한다.

### 3.2 검증 상태 8개 축

기준 소스의 상태는 아래 8개 축을 독립적으로 판정한다. 하나의 축이 PASS여도 다른 축을 PASS로 추정하지 않는다.

| 축 | 정의 | 판정 값 |
|---|---|---|
| S1 실제 소스 확정 Commit | 기준 브랜치(main)에 병합된, 이후 변경이 없는 서비스 코드 Commit | CONFIRMED / NOT_CONFIRMED |
| S2 함수 매핑 기준 Commit | 내부 함수 매핑이 고정(pin)된 Commit, S1과의 동일성 | MATCH / MISMATCH / NOT_CONFIRMED |
| S3 로컬 자동 테스트 | 기준 Commit에서 로컬 테스트 실행 결과 | PASS / FAIL / NOT_RUN |
| S4 브라우저 E2E | 기준 Commit에서 실제 브라우저 E2E(모드별) 결과 | PASS / FAIL / NOT_RUN |
| S5 원격 CI | 기준 Commit에 대한 원격 CI 실행 결과 | PASS / FAIL / NOT_VERIFIED |
| S6 클라우드 검증 | 기준 Commit을 배포한 환경의 검증 결과 | PASS / FAIL / NOT_VERIFIED / N/A(근거 필수) |
| S7 독립 검수 | 기준 Commit에 대한 독립 검수 판정 | APPROVE / REVISION / NOT_RUN |
| S8 교수자 최종 승인 | 기준 Commit을 Explorer 기준으로 사용하는 승인 | APPROVED / NOT_APPROVED |

### 3.3 Chapter 02 현재 상태 (2026-12-10 KST 확인, 요약)

Private 기록을 읽기 전용으로 확인한 결과를 공개 가능한 수준으로만 요약한다.

| 축 | 현재 상태 |
|---|---|
| S1 | NOT_CONFIRMED — Reference 변경이 Private 저장소 기준 브랜치에 아직 병합되지 않았다. |
| S2 | 내부 함수 매핑은 독립 검수 수정 후 소스에 고정되어 있다. 최종 S1이 정해지면 동일성을 다시 확인해야 한다 → NOT_CONFIRMED |
| S3 | 수정 후 소스 기준 로컬 자동 테스트 PASS 기록이 있다. S1 확정 후 재확인 필요. |
| S4 | 수정 후 소스 기준 로컬 MOCK 브라우저 E2E PASS 기록이 있다. LIVE·클라우드 브라우저 E2E는 수정 전 소스 기준 기록만 있다 → 최신 기준 일부 NOT_VERIFIED |
| S5 | NOT_VERIFIED — 실행 환경 사유로 원격 Job이 시작되지 않았다. 로컬 실행 결과는 원격 CI를 대체하지 않는다. |
| S6 | NOT_VERIFIED — 클라우드 검증은 수정 전 소스에 대해서만 있다. |
| S7 | 독립 검수에서 수정 요구가 나왔다. 수정 보고는 있으나 재검수는 실시하지 않았다 → NOT_RUN(재검수) |
| S8 | NOT_APPROVED — 기록 없음 |

### 3.4 Explorer 기준 코드 확정과 실제 RAG 운영 검증의 분리 (M01)

Explorer는 실제 외부 API를 호출하는 RAG 서비스가 아니라 코드 기반 정적 시각화 도구다. 따라서 두 판정을 분리한다.

| 구분 | 조건 | 해당 축 |
|---|---|---|
| Explorer 기준 코드 확정 | 고정 기준 소스, 실제 함수 매핑 일치, 로컬 자동 테스트 PASS, 로컬 MOCK/FIXTURE 브라우저 검증, 독립 코드 검수, 교수자 기준 코드 승인 | S1(고정 소스), S2, S3, S4(MOCK/FIXTURE), S7, S8 |
| 실제 RAG 운영 검증 | 원격 CI, 수정된 클라우드 배포 검증, LIVE 외부 서비스 검증, 운영 보안 및 비용 통제 | S5, S6, S4(LIVE) |

- Explorer 기준에서 S1은 "Explorer가 고정하는 기준 Commit"이 정해지면 충족한다. Private 기준 브랜치 병합 여부는 운영 판정에서 별도로 기록한다.
- 원격 CI와 수정 후 클라우드 LIVE 검증이 미완료이면 HOLD 또는 NOT_VERIFIED로 유지한다. 해당 상태를 숨기거나 PASS로 바꾸지 않는다. Explorer 화면과 공개 데이터의 검증 범위 표시에도 그대로 노출한다.
- 교수자가 교육용 공개를 별도로 승인한 경우, 정적 Explorer 공개는 실제 RAG 운영 승인과 분리할 수 있다. 이 경우에도 LIVE 경로는 "운영 검증 미완료" 표시와 함께 설명용으로만 표시한다.

판정: Chapter 02 실제 데이터 공개는 HOLD다(v1.1 기준). §3.4의 Explorer 기준 조건이 충족되고 교수자 교육용 공개 승인이 있으면 해제한다. STEP 01(§18)은 S1~S8을 확정하는 단계이며, 공통 UI 엔진은 합성 데이터로 개발을 계획한다.

## 4. 공개용 완료 코드 정책

학생이 Explorer에서 실제 함수명을 클릭해 소스코드를 학습할 수 있도록, 검증된 교육용 완료 코드를 선별 공개한다.

### 4.1 공개 경로

```text
completed-examples/advanced-rag/chapter02/   # 최초 대상
completed-examples/advanced-rag/chapter03/   # 이후 동일 구조 (03~10)
```

기존 `solutions/`, `practice/` 구조와 역할이 겹치지 않는지 STEP 01에서 확인하고 최종 경로는 교수자 승인으로 확정한다.

### 4.2 원칙

1. Private Reference 전체를 그대로 복제하지 않는다.
2. 교육 목적에 필요한 소스만 공개 대상으로 선정한다(공개 허용 목록 = 파일 단위 + 필요 시 심볼 단위).
3. 공개 코드와 Private Reference의 차이(제거·치환·단순화)를 Private 저장소에 내부 기록한다.
4. 공개 과정에서 동작이 달라질 수 있는 변경이 있으면 공개 코드를 별도로 재검증한다(테스트·함수 매핑·실행 경로 대조).
5. Explorer는 공개 소스의 고정 Commit(Public 저장소의 SHA)과 실제 행 번호로만 링크한다. 브랜치 이름 기반 링크를 사용하지 않는다.
6. 공개 코드가 없는 함수는 `source.status = NOT_PUBLIC`으로 표시한다.
7. 공개되지 않은 함수에 가짜 소스 링크나 유사 함수 링크를 생성하지 않는다.
8. 교수자의 별도 공개 승인 전에는 실제 완료 코드를 Public에 복사하지 않는다. 이번 STEP 00에서도 복사하지 않는다.

### 4.3 공개 절차

| 단계 | 내용 | 산출물 위치 |
|---|---|---|
| P1 공개 범위 제안 | 파일·심볼 허용 목록, 제외 이유 | Private |
| P2 교수자 공개 승인 | 허용 목록 승인 기록 | Private |
| P3 공개본 생성 | 허용 목록만 추출, 비밀정보·내부 경로·운영 설정 제거 | Private 작업 공간 |
| P4 공개본 재검증 | 테스트, 함수 위치·행 범위, 실행 경로 대조, 비밀 검사 | Private 기록 |
| P5 Public 게시 | 별도 PR로 `completed-examples/...` 추가(승인 후) | Public |
| P6 링크 고정 | Public 병합 Commit SHA와 행 범위를 공개 데이터에 기록, 링크 검증 | Public |

게시 순서(M02): ① Private 기준 코드 확정 → ② 공개 허용 목록 작성 및 승인 → ③ 공개 교육용 코드 생성 → ④ 공개본 재검증 → ⑤ Public 게시 및 Commit SHA 확정 → ⑥ Explorer 실제 소스 링크 연결. ⑤는 STEP 07(실제 데이터 통합)의 선행 조건이다. 공개 소스 승인 전에는 Private 코드를 Public 저장소의 어떤 브랜치에도 올리지 않는다. ⑤가 완료되지 않은 상태에서 Explorer를 공개해야 하면 모든 symbol을 `NOT_PUBLIC`으로 두고 소스 링크를 만들지 않는다.

### 4.4 링크 정책

- `source.status`: `PUBLIC_VERIFIED`(공개 코드·행 범위 검증됨) / `NOT_PUBLIC` / `LIBRARY`(공식 공개 문서 링크 가능) / `EXTERNAL`(외부 서비스, 공식 문서 링크 가능).
- `PUBLIC_VERIFIED`만 GitHub 소스 링크를 가진다. 형식: `https://github.com/GilbertMoon/ai-agent-practice/blob/<public_sha>/completed-examples/advanced-rag/chapterNN/<path>#L<start>-L<end>`.
- 링크 검증: 해당 SHA에 파일 존재, 행 범위 안에 해당 심볼 정의 존재(AST 확인), HTTP 200(온라인 검사).

## 5. 기술 스택

| 구성 | 기술 |
|---|---|
| 화면 및 팝업 | HTML5, dialog (비모달 플로팅 패널 기본) |
| 스타일·분할·강조 | CSS3 — Grid, CSS 변수, CSS 애니메이션(reduced-motion 존중) |
| 이벤트·상태·라우팅 | Vanilla JavaScript (ES2020 수준, 모듈 번들러 불필요) |
| 좌측 실행 흐름, 우측 Building Blocks | Inline SVG |
| Chapter별 데이터 | JSON (Schema: JSON Schema Draft 2020-12) |
| 공개 호스팅 | GitHub Pages (설정 및 실제 배포 확인 후, 현재 미설정) |
| 로컬 배포 | CSS·JS·JSON·SVG 내장 독립 HTML (`standalone.html`) |

학생용 최종 프로그램은 HTML5, CSS3, Vanilla JavaScript, Inline SVG, JSON만 사용한다. React, Node 런타임, 별도 백엔드, 외부 CDN 라이브러리 설치를 학생 실행의 전제 조건으로 두지 않는다. file://에서 fetch로 JSON을 읽는 방식은 브라우저 제한이 있으므로 독립 HTML을 별도 생성한다. 배포본에서 동적 코드 평가(eval/new Function)를 사용하지 않는다.

개발·검증 도구(학생 실행 조건 아님):

| 용도 | 도구 |
|---|---|
| 공개 데이터 검증·standalone 생성 | Python 3.12 + `jsonschema`(Draft202012Validator) |
| Python 소스 위치 분석(Private) | Python `ast` |
| JavaScript/JSX 소스 위치 분석(Private) | JSX를 지원하는 JS AST 파서(후보: Babel parser, Acorn+JSX; STEP 03에서 확정) |
| 단위·정적 검증 | pytest |
| 브라우저 E2E·접근성 자동 검사 | Playwright(Chromium 채널: Chrome, Edge) + axe-core |

## 6. 기존 Building Block SVG 재사용 정책

### 6.1 현황 (Public main 확인)

- Chapter 02 원본: `images/advanced-rag/chapter02/advanced_rag_ch02_00_progress.svg`
- 구조: 1280×720, `rect` 26개, `g` 1개(글꼴 래퍼), `text` 44개, `id` 0개, `class` 0개. v1.0 검토 결과와 동일하다.
- 구성: 3개 계층(서비스 / AI 엔진 / 데이터·운영)에 Building Block 16개, 오늘의 핵심 상자, 범례(이전 학습·오늘 학습·후속 학습).
- 원본 그림 자체에 "학습 범위 표시 · 구현 완료 또는 실행 순서 아님"이라고 적혀 있다. 따라서 우측 패널은 학습 범위 지도이며, 실행 순서는 좌측 패널이 담당한다.
- Chapter 01~10의 `*_00_progress.svg`가 같은 계층·좌표 구조를 공유한다(Chapter 01·03 표본 확인: rect 26, g 1, id 0). 이 구조 덕분에 Chapter 간 동일한 논리 ID를 쓸 수 있다.
- 이 SVG들은 외부 블로그 렌더링용으로도 공개되어 있다. 원본을 수정하면 외부 렌더링과 강의자료에 영향을 준다.
- 2026-12-11 갱신: 강의용 `*_00_progress.svg`(Chapter 01~10)에 기술 유형 Badge가 추가되어 구조가 바뀌었다(`tools/progress_map`). Explorer Chapter 02(ch02-r1)는 원본을 바이트 단위로 고정한 사본 `images/advanced-rag/chapter02/explorer-source/advanced_rag_ch02_00_progress_r1.svg`를 읽는다.

### 6.2 요구사항

- 기존 그림의 디자인, 좌표, 배치, 색상 체계를 유지한다. 임의 신규 배치로 대체하지 않는다.
- Building Block별로 안정적인 논리 ID를 부여한다(예: `bb.service.react-vercel`, `bb.service.fastapi`, `bb.service.llm-api`, `bb.service.agentops`, `bb.engine.langchain`, `bb.engine.retriever`, `bb.engine.advanced-rag`, `bb.engine.langgraph`, `bb.engine.checkpoint`, `bb.engine.agent`, `bb.engine.harness`, `bb.engine.multi-agent-mcp`, `bb.data.pdf-embedding`, `bb.data.supabase-pgvector`, `bb.data.langsmith`, `bb.data.github-ci`). 최종 목록은 STEP 02에서 확정한다.
- 블록의 사각형·제목·부제·아이콘 등 관련 요소를 하나의 `g` 그룹으로 묶는다.
- 같은 기술은 Chapter가 달라도 같은 논리 ID를 사용한다. Chapter별 차이는 상태 값으로만 표현한다.
- 상태 분리(M03): 학습 상태(`PREVIOUS` / `CURRENT` / `FUTURE`), 구현 상태(`IMPLEMENTED` / `PARTIAL` / `NOT_IMPLEMENTED`), 실행 상태(`ACTIVE` / `INACTIVE` / `CONDITIONAL`, 선택한 파이프라인·모드·시나리오 기준)를 독립적으로 관리한다. 기존 SVG의 색상은 학습 범위만 나타낸다. 학습 색상을 구현 완료나 현재 실행 상태로 해석하지 않으며, 구현·실행 상태는 색상이 아닌 별도 배지·테두리·텍스트로 표시한다.
- DOM ID 충돌 방지: 논리 ID는 `data-block-id` 속성으로 두고, DOM `id`가 필요하면 인스턴스 접두사를 붙인다(예: `ch02-r1--bb-engine-langchain`). 한 문서에 SVG가 여러 개 있어도(웹 버전 비교 화면, standalone) 중복이 없어야 한다. `<defs>`의 그라디언트·마커 ID에도 같은 접두사를 붙인다.
- 개별 Building Block은 클릭과 키보드로 선택할 수 있어야 한다(`tabindex="0"`, `role="button"`, `aria-label`, Enter/Space).
- 함수와 Building Block은 N:M으로 매핑한다(§9).
- 강의안 그림과 Explorer 그림의 시각적 동일성을 검증한다(§6.4).

### 6.3 방식 비교와 권고

| 기준 | A. 원본 SVG에 직접 ID·g 추가 | B. 원본 기반 인터랙티브 SVG 생성(권고) |
|---|---|---|
| 강의안·외부 렌더링 영향 | 원본 10개 파일 변경, 재검증 필요 | 원본 무변경 |
| 단일 원본 유지 | 원본 하나 | 원본 + 생성 규칙(블록 좌표→논리 ID 매핑) |
| 동기화 | 자동(같은 파일) | 원본 해시 검사로 강제 |
| 리스크 | 강의자료 회귀, 외부 링크 캐시 | 생성 규칙이 원본 변경을 따라가지 못할 위험 → 해시 검사로 차단 |
| Chapter 03~10 확장 | 장별 원본 수정 반복 | 같은 생성 규칙 재사용 |

권고: B. 개발용 스크립트가 원본 SVG를 읽어 블록 `rect`와 `text`를 좌표로 식별하고, `g[data-block-id]`로 묶은 Explorer 전용 SVG(`chapterNN/figures/building_blocks.svg` 또는 standalone 내장본)를 생성한다. 원본은 수정하지 않는다. 최종 방식은 교수자 승인 항목이다(§19). 이번 STEP에서는 어떤 SVG도 수정하지 않는다.

### 6.4 시각적 동일성 검증

- 생성본에서 상호작용 상태(강조·포커스)를 끈 상태를 원본과 같은 크기로 렌더링해 픽셀 비교한다(Playwright 스크린샷, 허용 차이 0픽셀이 목표. 안티앨리어싱 차이는 근거를 기록하고 기준을 STEP 04에서 확정).
- 요소 수(rect/text), 좌표, 채움색·외곽선 색, 텍스트 내용을 구조적으로 비교한다.

### 6.5 원본 변경 시 동기화 절차

1. 공개 데이터 `public_building_blocks.json`에 원본 경로와 SHA-256 해시를 기록한다.
2. 검증 스크립트가 원본 해시를 다시 계산한다. 불일치하면 FAIL로 처리하고 Explorer 생성본 갱신을 요구한다.
3. 원본 변경 PR에는 영향받는 Chapter Explorer 목록과 재생성·재검증 결과를 포함한다.
4. 블록이 추가·삭제·이름 변경되면 논리 ID 매핑과 `public_change_summary.json`을 갱신한다. 기존 논리 ID는 재사용하지 않는다(폐기 ID는 alias로만 유지).

## 7. 화면 및 인터랙션 설계

### 7.1 화면 구성

- 가용 뷰포트 전체 사용: 100% 너비, `100dvh` + `100vh` fallback, 고정 max-width 없음, 바깥 여백 4~8px.
- 상단 도구 모음은 최소화(약 44px). 상단이 좁아지면 줄바꿈을 허용한다. Chapter 선택 링크, 현재 Chapter, 검증된 릴리스, 선택한 파이프라인·모드·시나리오를 표시한다.
- 좌측 기본 55%: 실제 코드 기반 실행 흐름, 브라우저 / 백엔드 / 외부 서비스 경계, 호출·반환·오류 연결선.
- 우측 기본 45%: 기존 강의안 전체 아키텍처 SVG의 구성·배치·색상 체계를 재사용한 Building Block.
- 좌우 독립 스크롤, 분할 비율 조절(드래그 및 키보드, 25~75%), 독립 Zoom/Pan, Fit to Screen.
- Fullscreen(Fullscreen API, 미지원 시 화면 최대 레이아웃으로 대체), 좌측 또는 우측 Focus Mode(한쪽 패널 최대화 및 복귀).
- 상세 설명은 비모달 플로팅 팝업을 기본으로 해 양쪽 화면을 동시에 볼 수 있게 한다. 팝업은 기존 레이아웃을 밀어내지 않는 overlay 위치(position: fixed/absolute)를 사용한다. 필요 시 키보드 접근 가능한 dialog를 사용한다. 닫기·Escape·포커스 복귀·뷰포트 밖으로 벗어나지 않는 위치 제어.
- 좁은 화면에서는 가로 레이아웃을 강제하지 않고 위아래 전환 및 패널 집중 모드를 제공한다.
- 색상: 파랑 = 이전 장에서 확인된 구현, 주황 = 현재 장에서 추가/변경된 구현, 회색 = 후속 학습/미구현. 선택 강조는 별도 테두리·텍스트로 표시해 학습 상태와 혼동하지 않게 한다. 색상만으로 의미를 전달하지 않는다.

### 7.2 필수 인터랙션

| ID | 요구사항 | 수용 기준 | MVP |
|---|---|---|---|
| UI-01 | Chapter 링크 | 직접 URL·새로고침·뒤로 가기에서 동일 Chapter 복원. 준비 중 Chapter는 실행 페이지를 가장하지 않음 | 1 |
| UI-02 | 파이프라인 전환 | Indexing / Query 구분, 보조 실습 및 관측은 별도 표시 | 1 |
| UI-03 | 요소 선택 | Method/Function/Class/Element/Edge/Building Block 클릭·Enter/Space로 팝업 표시 | 1 |
| UI-04 | Hover | 간단 설명, 키보드 focus에서도 동일 정보 | 1 |
| UI-05 | 상세 팝업 | §7.3 필드 전체 | 1 |
| UI-06 | 양방향 Highlight | 왼쪽 선택 → 관련 우측 블록 모두 강조, 오른쪽 선택 → 관련 좌측 요소와 연결점 모두 강조. 선택 요소가 보이도록 자동 이동, 선택 해제 | 1 |
| UI-07 | Edge 선택 | 전달 데이터, 호출/응답 방향, 실행 조건, 관련 Building Block, 근거가 있는 소스 위치 | 1 |
| UI-08 | 모드 전환 | Chapter 실제 구현의 MOCK/FIXTURE/LIVE 또는 지원되는 모드만 표시. 모드별 비실행 요소 명확히 표시 | 1 |
| UI-09 | 시나리오 전환 | 정상, 근거 없음, 인증 실패, 오류 등 실제 지원 분기만 표시. 경로와 외부 호출 여부 일치 | 1 |
| UI-10 | 실행 단계 시연 | 이전/다음, 재생/정지, 초기화. 합성 경로 재생이며 실제 런타임 호출이 아님을 표시 | 2 |
| UI-11 | 화면 제어 | 독립 스크롤·Fit·Fullscreen(MVP 1), 분할선 드래그·독립 Zoom/Pan·Focus Mode(MVP 2). 팝업이 레이아웃을 밀지 않음 | 1·2 |
| UI-12 | 학습 요소 강조 | 이전/신규/후속 상태와 선택 상태 독립. LangSmith 등 선택 관측을 주 경로와 구분 | 1 |
| UI-13 | 소스 링크 | 승인된 공개 소스의 고정 commit 및 실제 행 범위로 이동. 미공개/라이브러리/외부 서비스는 상태 또는 공식 공개 문서 표시 | 1 |
| UI-14 | 접근성 | 키보드 탐색, 포커스 표시, 텍스트 대체, reduced-motion, 대비 기준(§13) | 1 |
| UI-15 | Chapter 간 비교 | 이전 릴리스 대비 추가·변경·제거 요소 표시(`public_change_summary.json`). 비교 엔진은 합성 데이터로 검증한다. Chapter 02는 최초 공개 Chapter이므로 실제 화면에는 "최초 릴리스 — 비교 대상 없음"을 표시한다. Chapter 01 전체 구현을 Chapter 02 공개의 선행 조건으로 요구하지 않는다(M05) | 2 |
| UI-16 | Deep Link | §8의 해시 규칙으로 파이프라인·모드·시나리오·선택 요소 복원 | 1 |

하나의 함수가 여러 Building Block에 해당할 수 있고 하나의 블록이 여러 함수에 연결될 수 있다. 관계는 N:M으로 관리한다. 외부 서비스는 서버 내부 함수처럼 그리지 않으며 Vercel은 호스팅 영역이지 순차 실행 단계가 아니다. 에러 연결선은 정상 경로와 구별한다.

### 7.3 상세 팝업 필드

이름과 종류(Node Kind), 주요 기능, 실행 위치(브라우저/백엔드/외부 서비스), 입력 및 출력(합성 예시), 호출자 및 피호출자, 실행 조건(모드·시나리오), 해당 Chapter, 관련 Building Block, 관련 강의안 절, 검증된 GitHub 소스 링크, 소스 공개 상태와 검증 상태. GitHub 링크는 새 창(`rel="noopener noreferrer"`)으로 열고 인터넷 연결이 필요함을 표시한다.

## 8. Chapter별 독립 버전 및 URL 정책

### 8.1 공개 순서

- Chapter 02를 최초 공개 대상으로 한다.
- Chapter 03~10은 각 장의 검증 완료 코드와 공개 승인을 확보한 뒤 순차 추가한다.
- Chapter 01은 별도 기준 코드가 확정된 후 추가한다.
- 각 Chapter의 데이터와 실행 경로는 독립 릴리스로 관리한다. 후속 Chapter 공개로 이전 Chapter의 실행 흐름이 변경되어서는 안 된다(회귀 테스트로 확인, §13).

### 8.2 경로

GitHub Pages가 현재 이 저장소에 설정되어 있지 않다(2026-12-10 확인). 기본 경로는 Pages 설정 승인·확인 후 확정한다. 후보:

```text
/ai-agent-practice/architecture/              # Chapter 목록
/ai-agent-practice/architecture/chapter02/    # Chapter 02 웹 버전
/ai-agent-practice/architecture/chapter03/
/ai-agent-practice/architecture/chapter02/standalone.html  # 다운로드용
```

Chapter는 경로(웹) 또는 독립 HTML 파일(standalone)로 구분하고, 해시에 Chapter를 넣지 않는다. 모든 내부 링크는 상대 경로로 작성해 기본 경로 변경에 영향받지 않게 한다.

### 8.3 해시 규칙 (웹·standalone 공통)

```text
#pipeline=query&mode=fixture&scenario=normal&node=build-prompt-input
```

| 키 | 값 | 기본값 |
|---|---|---|
| pipeline | `indexing` / `query` / Chapter가 선언한 보조 경로 ID(예: `exec-compare`, `observability`) | `query` |
| mode | 해당 Chapter가 지원하는 모드의 소문자(예: `mock`, `fixture`, `live`) | Chapter 기본 모드 |
| scenario | 시나리오 ID | `normal` |
| node / edge / block | 선택 요소 ID (셋 중 하나만) | 없음 |
| step | 단계 시연 위치(정수, MVP 2) | 없음 |
| release | 릴리스 ID(선택, 이전 릴리스 링크 판별용) | 현재 릴리스 |

- 키 순서는 무관하고, 알 수 없는 키는 무시한다. 값은 URL 인코딩한다.
- 파이프라인·모드·시나리오 변경은 `history.pushState`, 요소 선택은 `history.replaceState`로 기록한다(뒤로 가기가 선택마다 쌓이지 않도록).

### 8.4 상황별 처리

| 상황 | 처리 |
|---|---|
| 직접 URL 접근 | 해시를 파싱해 상태를 복원하고 선택 요소로 자동 이동 |
| 새로고침 | 해시 기준으로 동일 상태 복원 |
| 뒤로/앞으로 | `popstate`/`hashchange`로 상태 재적용, 팝업은 선택 상태에 맞춰 열거나 닫음 |
| 존재하지 않는 Node ID | 선택 없이 기본 화면 표시 + 비차단 안내("요소를 찾을 수 없음"), 오류 콘솔 출력 없음. alias가 있으면 새 ID로 이동 |
| 지원하지 않는 모드 | 기본 모드로 전환 + 안내, 해시를 `replaceState`로 정정 |
| 미공개 Chapter | 실행 화면을 렌더링하지 않고 "준비 중" 안내만 표시(`chapters.json` status 기준) |
| 이전 릴리스 링크 | `release`가 현재와 다르면 안내 표시. 이전 릴리스 보존 방식(아래)에 따라 해당 릴리스로 이동 또는 현재 릴리스에서 alias 매핑 |
| 버전 갱신·호환성 | 해시 규칙은 하위 호환으로만 확장(키 추가는 허용, 의미 변경 금지). 요소 ID 변경 시 `public_change_summary.json`의 `id_aliases`로 이전 링크를 유지 |

이전 릴리스 보존 방식(예: `chapter02/releases/<release_id>/` 보관 여부)은 교수자 결정 항목이다(§19).

### 8.5 릴리스 식별

- `release_id` 형식: `chNN-rN`(예: `ch02-r1`). 수정 릴리스는 새 release_id로 관리하고 변경 기록을 남긴다.
- 공개 데이터에는 Public 저장소의 공개 소스 Commit만 기록한다. Private 버전 식별자나 검증 원본을 내장하지 않는다.

## 9. JSON Schema 및 공개 데이터 계약

### 9.1 원칙

- Private 원본 데이터(내부 함수 매핑 등)와 공개 데이터는 파일명으로 구분한다. 공개 데이터 파일명은 `public_` 접두사를 사용한다.
- 모든 데이터 파일에 `schema_version`(SemVer 문자열)을 포함한다. 엔진은 지원하는 major 버전만 읽고, 다르면 명확한 오류 화면을 표시한다.
- 표준: JSON Schema Draft 2020-12. 검증 도구: Python `jsonschema`의 `Draft202012Validator`(+ FormatChecker). 참조 무결성은 Schema로 표현할 수 없으므로 별도 스크립트로 검사한다(§9.6).
- 추가 필드 정책: 모든 공개 Schema의 모든 객체는 `additionalProperties: false`(허용 필드 목록 방식). 공개 데이터에 허용되지 않은 필드가 들어가면 검증 FAIL이다.

### 9.2 공개 파일

| 파일 | 위치 | 역할 |
|---|---|---|
| `chapters.json` | `architecture/` | Chapter 목록, 공개 상태, 경로, 현재 release_id |
| `public_release.json` | `architecture/chapterNN/` | 릴리스 메타데이터, 공개 소스 Commit, 검증 범위 |
| `public_function_map.json` | 〃 | symbol 정의(Node 원본) |
| `public_execution_flow.json` | 〃 | 파이프라인·시나리오·occurrence·Edge |
| `public_building_blocks.json` | 〃 | Building Block 논리 ID, 상태, SVG 원본 해시 |
| `public_change_summary.json` | 〃 | 이전 릴리스 대비 변경, ID alias |

### 9.3 Schema별 필수 필드

| Schema | 필수 필드(타입) | 허용 값 / 참조 |
|---|---|---|
| Chapter (`chapters.json` 항목) | `chapter_id`(string, `^ch\d{2}$`), `title`(string), `status`(enum), `route`(string, 상대 경로 또는 null), `release_id`(string 또는 null) | status: `PUBLISHED` / `PREPARING` / `HOLD` / `PLANNED`. PUBLISHED일 때만 route·release_id 필수(조건부 Schema) |
| Release | `schema_version`, `chapter_id`, `release_id`, `release_status`, `public_source`(`repo`, `commit`(40자 hex), `base_path`) 또는 null, `public_lecture_ref`(string 또는 null), `verification_scope`(배열), `notes` | release_status: `DRAFT` / `APPROVED` / `PUBLISHED` / `SUPERSEDED`. `public_source.repo`는 Public 저장소만 허용(enum) |
| Function Map (symbol) | `symbol_id`, `name`, `kind`(Node Kind enum), `description`, `location`(`BROWSER` / `BACKEND` / `EXTERNAL` / `OFFLINE_SCRIPT`), `block_ids`(배열, 1개 이상), `lesson_ref`(배열), `source`(§4.4) | `block_ids` → Building Block ID. `source.url`은 `status=PUBLIC_VERIFIED`일 때만 허용 |
| Execution Flow | `pipelines[]`(`pipeline_id`, `label`, `kind`: `MAIN` / `AUX`), `scenarios[]`(`scenario_id`, `pipeline_id`, `modes[]`, `occurrence_ids[]`, `edge_ids[]`, `external_calls`), `occurrences[]`(`occurrence_id`, `symbol_id`, `order`, `condition`, `input_example`, `output_example`, `executed_in_modes[]`), `edges[]`(`edge_id`, `kind`, `from`, `to`, `direction`, `label`, `condition`, `data`) | `symbol_id` → Function Map. `from`/`to` → occurrence ID. `direction`: `CALL` / `RETURN` |
| Building Block | `block_id`, `label`, `tier`(`SERVICE` / `ENGINE` / `DATA_OPS`), `learning_state`(`PREVIOUS` / `CURRENT` / `FUTURE`), `implementation_state`(`IMPLEMENTED` / `PARTIAL` / `NOT_IMPLEMENTED`), `execution_state`(시나리오별: `ACTIVE` / `INACTIVE` / `CONDITIONAL`, Execution Flow에서 계산 가능하면 계산값 사용), `svg_source`(`path`, `sha256`), `svg_anchor`(원본 좌표 식별 규칙) | `block_id` 형식 `^bb\.[a-z-]+\.[a-z0-9-]+$` |
| Change Summary | `previous_release`(string 또는 null), `added[]`, `changed[]`, `removed[]`, `unchanged_count`, `id_aliases`(객체: 이전 ID → 새 ID), `evidence_status` | ID는 각 파일의 ID와 대조 |

모든 ID는 파일 안에서 유일하고 안정적이어야 한다. 허용 문자: 소문자, 숫자, `.`, `-`.

### 9.4 Node Kind

| Kind | 정의 | 예 |
|---|---|---|
| FUNCTION | 모듈 수준 함수(Python def, JS function/화살표 함수) | 요청 처리 함수 |
| METHOD | 클래스에 속한 메서드 | Runnable의 `invoke` 호출 지점 |
| CLASS | 클래스 정의(생성 지점이 아니라 정의 자체) | Pydantic 출력 모델 |
| OBJECT | 실행 중 생성되어 다음 단계에 전달되는 인스턴스 | 구성된 LCEL 체인 인스턴스 |
| CALLBACK | 다른 코드가 호출하도록 등록한 함수 | 모델 전후 콜백 핸들러 |
| REACT_COMPONENT | 렌더링 결과(JSX)를 반환하는 React 함수 컴포넌트 | 답변 표시 컴포넌트 |
| REACT_HOOK | React Hook 호출 또는 상태 setter | 결과 상태 갱신 |
| UI_ELEMENT | 학습 대상 앱이 실제로 렌더링한 DOM 요소(선택자로 식별) | 질문 입력창, 답변 영역 |
| LIBRARY_CALL | 외부 라이브러리 API 호출(코드 소유자가 아님) | `ChatPromptTemplate`, `PydanticOutputParser` |
| EXTERNAL_SERVICE | 네트워크 너머의 서비스 | Embedding API, LLM API, DB |
| DATA_OBJECT | 계층 사이를 오가는 데이터 형태(요청·응답 JSON, 검색 결과) | 질의 응답 JSON |
| DECISION | 분기를 결정하는 조건 지점(별도 함수가 아니어도 됨) | 실행 모드 결정, 근거 존재 여부 |

"Element" 모호성 해소: 실습 앱의 DOM 요소는 `UI_ELEMENT`, 그것을 만드는 React 함수는 `REACT_COMPONENT`이다. Explorer 자신의 SVG 요소(블록·노드 그림)는 Node가 아니며 데이터에 포함하지 않는다.

### 9.5 Edge Kind와 occurrence

| Kind | 의미 | direction |
|---|---|---|
| DIRECT_CALL | 같은 프로세스 안의 함수 호출 | CALL |
| HTTP_REQUEST | 브라우저→백엔드 HTTP 요청 | CALL |
| HTTP_RESPONSE | 백엔드→브라우저 HTTP 응답(오류 상태 코드 응답은 ERROR) | RETURN |
| EXTERNAL_REQUEST | 백엔드→외부 API 요청(Embedding API, Chat API 등) | CALL |
| EXTERNAL_RESPONSE | 외부 API 응답 | RETURN |
| DB_CONNECT | DB 연결 수립(PostgreSQL 프로토콜) | CALL |
| DB_QUERY | SQL 요청(신원 확인, 벡터 검색 등) | CALL |
| DB_RESPONSE | SQL 결과 반환 | RETURN |
| DATA_TRANSFER | 정상 반환값·데이터 전달 | RETURN 또는 CALL |
| CALLBACK | 등록된 콜백의 호출 | CALL |
| CONDITIONAL | 조건부 분기(`condition` 필수) | CALL |
| ERROR | 오류 반환·예외 전파(정상 반환과 별도 스타일) | RETURN |
| STATE_UPDATE | 상태 변경(React state 등) | CALL |
| RENDER | 상태 변경에 따른 렌더링 | CALL |

- 외부 호출(`EXTERNAL_REQUEST`·`DB_CONNECT`·`DB_QUERY` → EXTERNAL_SERVICE), 정상 반환(`HTTP_RESPONSE`/`EXTERNAL_RESPONSE`/`DB_RESPONSE`/`DATA_TRANSFER`), 조건부 분기(`CONDITIONAL`), 오류 반환(`ERROR`)을 Kind로 구별한다(M04).
- PostgreSQL 통신을 HTTP 통신으로 표현하지 않는다. 시나리오의 `external_calls`는 `db_connect`, `db_query`, `embedding_api`, `chat_api`, `trace_api` 등 유형별 횟수로 집계한다.
- 한 symbol이 여러 번 실행되면 occurrence를 여러 개 만든다(예: 같은 DB 경계를 두 번 통과). `symbol_id`(`sym.<영역>.<이름>`)와 `occurrence_id`(`occ.<pipeline>.<scenario>.<순번>`)는 다른 네임스페이스를 사용한다.
- 선형 목록의 단순 연결로 조건 분기를 왜곡하지 않는다. 실제 호출 순서와 객체 정의/생성, callback, 반환, 렌더링을 구별한다.

### 9.6 참조 무결성 검사(`scripts/validate_public_data.py`)

- 모든 `block_ids` → Building Block 존재
- 모든 occurrence의 `symbol_id` → Function Map 존재
- 모든 Edge의 `from`/`to` → 같은 파이프라인의 occurrence 존재
- 시나리오의 `occurrence_ids`·`edge_ids` → 존재, Edge의 양 끝이 해당 시나리오에 포함
- 시나리오 `modes` ⊆ Chapter 지원 모드, `executed_in_modes`와 일치
- `external_calls`의 유형별 횟수와 시나리오 안의 `EXTERNAL_REQUEST`·`DB_CONNECT`·`DB_QUERY` Edge 수 일치
- `id_aliases`의 대상 ID 존재, 순환 없음
- 고아 symbol·block(어디에서도 참조되지 않음)은 경고로 보고하고 의도된 경우 근거를 기록
- 모든 파일의 ID 유일성

## 10. 실제 소스 매핑 자동화

Chapter 03~10 확장 때 반복 작업을 줄이기 위해 매핑을 자동화하되, Private 작업과 Public 검증을 분리한다.

### 10.1 Private 환경(Private 저장소에 도구와 결과 유지)

| 작업 | 방법 |
|---|---|
| Python 함수·클래스 위치 | `ast`로 정의 이름·시작/끝 행 추출 |
| JavaScript/JSX 함수·React Component 위치 | JSX 지원 AST 파서로 함수 선언·컴포넌트·Hook 호출 위치 추출 |
| 정의와 행 범위 검증 | 내부 매핑의 행 범위가 AST 결과와 일치하는지 대조 |
| 호출 관계 후보 | AST 호출 그래프에서 후보 추출(확정 아님) |
| 조건부 실행 경로 | 모드·인증·근거 유무 분기 조건을 코드에서 식별, 시나리오와 대조 |
| 실행 테스트 대조 | MOCK/FIXTURE 실행의 콜백·로그 순서를 정적 결과와 비교 |
| 외부 구분 | import 출처와 네트워크 호출 지점으로 LIBRARY / EXTERNAL 분류 |
| 공개 코드 대응 | 공개본의 심볼·행 범위가 Private 대응 심볼과 같은 의미인지 검증(§4.3 P4) |

AST만으로 실제 실행 순서를 확정할 수 있다고 가정하지 않는다. 정적 분석, 실행 테스트, 수동 검수를 함께 사용하고, 세 결과가 다르면 수동 검수 결과와 근거를 기록한다.

매핑 도구는 Private 소스를 Public으로 자동 복사하지 않는다. 도구의 출력은 Private 내부 매핑이며, 공개 데이터는 허용 필드만 추출하는 별도 단계(교수자 승인 후)로 만든다.

### 10.2 Public 환경(`architecture/scripts/`)

- 공개 데이터 Schema 검증, 참조 무결성(§9.6)
- 공개 소스 링크 검증: Public Commit에 파일 존재, 행 범위에 심볼 정의 존재, 온라인 HTTP 확인
- 공개 범위 검사(§16)

Public 도구는 Private 저장소에 접근하지 않으며 Private 경로·SHA를 입력으로 받지 않는다.

## 11. Standalone 생성

### 11.1 생성 도구

- `architecture/scripts/build_standalone.py` (개발용, 학생 실행 불필요)
- 입력: `shared/`의 CSS·JS, `chapterNN/`의 공개 JSON·생성 SVG, 페이지 템플릿
- 출력: `chapterNN/standalone.html` — HTML, CSS, JavaScript, JSON, SVG를 하나의 파일에 내장

### 11.2 안전한 내장

- JSON은 `<script type="application/json" id="...">`에 넣고 `<`, `>`, `&`, U+2028, U+2029를 `\u` 이스케이프한다. 런타임에서 `JSON.parse(textContent)`로 읽는다.
- 데이터 문자열은 `textContent`/속성 API로만 렌더링하고 `innerHTML`에 데이터를 넣지 않는다.
- 링크는 HTTPS와 허용된 목적지(Public GitHub 저장소, 공식 라이브러리 문서)만 허용한다.
- Content-Security-Policy meta: `default-src 'none'`, 스크립트·스타일은 빌드 시 계산한 해시로만 허용, `connect-src 'none'`(standalone), `img-src data:`. 웹 버전은 `connect-src 'self'`.

### 11.3 검증

| ID | 항목 | 기준 |
|---|---|---|
| STD-01 | 웹 버전과 standalone의 데이터 동일성 | 내장 JSON과 웹 JSON을 정규화(키 정렬)해 비교, 100% 일치 |
| STD-02 | 화면·인터랙션 일치 | 같은 E2E 시나리오를 웹·standalone에서 실행, 결과 동일 |
| STD-03 | 재현 가능한 산출물 | 같은 입력으로 두 번 생성 시 바이트 동일(SHA-256 일치). 타임스탬프 미포함, 정렬 고정, 줄바꿈 LF |
| STD-04 | file:// 실행 | Windows Chrome/Edge에서 file://로 열어 팝업·강조·재생 동작 |
| STD-05 | 외부 CDN 의존성 없음 | 외부 `src`/`href`(스크립트·스타일·글꼴) 0건 |
| STD-06 | 외부 호출 없음 | 실행 중 네트워크 요청 0회(모델·Embedding·DB·LangSmith 포함) |
| STD-07 | 안전한 JSON 내장 | `</script>` 포함 테스트 데이터로도 문서 구조 유지 |

GitHub 소스 링크를 열 때는 인터넷 연결이 필요하다. standalone은 그 외 기능을 오프라인으로 제공한다.

## 12. MVP 개발 범위

MVP 1과 MVP 2는 개발 순서를 나누기 위한 구분이다. 요구사항을 삭제하지 않는다. 교수자의 별도 승인 없이 MVP 2 기능을 삭제하거나 최초 공개 이후로 이관하지 않는다. Chapter 02 최초 정식 공개 전 두 단계의 전체 필수 요구사항 충족이 기본 목표다.

| 구분 | 범위 |
|---|---|
| MVP 1 — 핵심 교육 기능 | Chapter별 링크, 최대 화면 활용, 좌우 2분할, 실제 실행 흐름, 기존 Building Block, 함수 및 Edge 클릭, Hover 및 상세 팝업, 공개 GitHub 소스 링크, 양방향 Highlight, Indexing/Query 전환, MOCK/FIXTURE/LIVE 경로 시연, 오류 시나리오, 독립 스크롤, Fit to Screen, Fullscreen, Deep Link |
| MVP 2 — 강의 시연 및 확장 기능 | 분할선 드래그, 독립 Zoom/Pan, Focus Mode, 단계별 실행 시연, 이전/다음 단계, 자동 재생/정지, Chapter 간 추가·변경·제거 기능 비교 |

### 12.1 작업 분해

예상 공수는 1인 기준 추정치(일)이며 확정 일정이 아니다. 실제 담당자는 정해지지 않았다.

| 작업 | 담당 역할 | 담당자 | 선행 조건 | 예상 공수 | 검증 Gate |
|---|---|---|---|---|---|
| 합성 fixture·Schema 초안 | 개발 | TBD | STEP 00 승인 | 2~3 | G-S02 |
| 라우터·Deep Link | 개발 | TBD | Schema 초안 | 1~2 | E2E-01~04 |
| 좌측 흐름 렌더러 | 개발 | TBD | Schema 초안 | 3~5 | E2E-05~07 |
| 우측 SVG 생성·제어 | 개발 | TBD | §6.3 방식 승인 | 2~4 | G-S04 |
| 팝업·Hover·양방향 강조 | 개발 | TBD | 렌더러 2종 | 3~4 | E2E-08~12 |
| 모드·시나리오·오류 경로 | 개발 | TBD | 흐름 렌더러 | 2~3 | E2E-13~15 |
| Fit·Fullscreen·독립 스크롤 | 개발 | TBD | 레이아웃 | 1~2 | E2E-16 |
| MVP 2 화면 제어(분할·Zoom/Pan·Focus) | 개발 | TBD | MVP 1 | 3~4 | E2E-17~18 |
| MVP 2 단계 시연·자동 재생 | 개발 | TBD | MVP 1 | 2~3 | E2E-19 |
| MVP 2 Chapter 비교 | 개발 | TBD | Change Summary Schema | 2~3 | E2E-20 |
| 공개 범위 선정·승인 | 교수자 | 교수자 | STEP 01 | TBD | G-S01 |
| 독립 검수 | 검수 | TBD | STEP 09 | TBD | G-S10 |

## 13. 정량적 검증 기준

### 13.1 수용 기준

| 검증 항목 | 수용 기준 |
|---|---|
| 공개 함수 매핑 대조 | 대상 100% |
| 공개 실행 경로 및 오류 분기 대조 | 대상 100% |
| Node/Edge/Block 참조 오류 | 0건 |
| 검증된 공개 GitHub 링크 오류 | 0건 |
| SVG 및 DOM ID 중복 | 0건 |
| 양방향 Highlight | 정의된 전체 매핑 테스트 통과 |
| Private 정보 노출 | 0건 |
| 외부 모델·Embedding·DB·Trace 요청 | 0회 |
| 브라우저 애플리케이션 오류(콘솔 error, 미처리 예외) | 0건 |
| 웹 및 standalone 데이터 일치 | 100% |
| 접근성 목표 | WCAG 2.1 AA |
| 일반 텍스트 대비 | 4.5:1 이상 |
| 큰 텍스트 대비 | 3:1 이상 |
| 기존 Chapter 회귀(새 Chapter 추가 후) | 기존 Chapter 공개 데이터 해시 불변, E2E 전체 통과 |

### 13.2 환경

- 지원 브라우저: Windows Google Chrome, Windows Microsoft Edge. 테스트 시 실제 브라우저 버전과 OS 빌드를 기록한다.
- 기본 해상도: 2560×1440, 1920×1080, 1366×768, 좁은 화면(예: 768×1024, 390×844), 브라우저 확대 200%·400%(reflow).

### 13.3 Playwright E2E 테스트 ID

| ID | 내용 | 관련 요구사항 |
|---|---|---|
| E2E-01 | Chapter 직접 URL 접근·새로고침 복원 | UI-01, UI-16 |
| E2E-02 | 뒤로/앞으로 이동 시 상태 복원 | UI-01, UI-16 |
| E2E-03 | 존재하지 않는 Node·지원하지 않는 모드 처리 | §8.4 |
| E2E-04 | 미공개 Chapter 안내, 실행 화면 미표시 | UI-01 |
| E2E-05 | Indexing/Query 전환과 보조 경로 구분 | UI-02 |
| E2E-06 | 모든 선택 가능 Node 클릭 → 팝업 필드 완전성 | UI-03, UI-05 |
| E2E-07 | 모든 Edge 클릭 → 방향·조건·데이터 표시 | UI-07 |
| E2E-08 | Hover·focus 간단 설명 | UI-04 |
| E2E-09 | 좌 → 우 Highlight 전체 매핑 | UI-06 |
| E2E-10 | 우 → 좌 Highlight 전체 매핑 | UI-06 |
| E2E-11 | 선택 요소 자동 이동, 선택 해제 | UI-06 |
| E2E-12 | 팝업이 레이아웃을 밀지 않음(패널 크기 불변), Escape·포커스 복귀 | UI-11, UI-14 |
| E2E-13 | 모드별 비실행 요소 표시 | UI-08 |
| E2E-14 | 시나리오별 경로·외부 호출 표시 일치 | UI-09 |
| E2E-15 | 소스 링크 상태별 표시(PUBLIC_VERIFIED만 링크) | UI-13 |
| E2E-16 | 독립 스크롤·Fit·Fullscreen | UI-11 |
| E2E-17 | 분할선 드래그·키보드 조절(25~75%) | UI-11 |
| E2E-18 | 독립 Zoom/Pan·Focus Mode | UI-11 |
| E2E-19 | 단계 시연 이전/다음·재생/정지·초기화 | UI-10 |
| E2E-20 | Chapter 비교 표시 | UI-15 |
| E2E-21 | 네트워크 요청 감시: 외부 모델·DB·Trace 0회 | §13.1 |
| E2E-22 | 콘솔 오류 0건 | §13.1 |
| E2E-23 | 해상도·확대 상태별 겹침·잘림 | §13.2 |
| E2E-24 | 키보드만으로 전체 탐색 | UI-14 |
| A11Y-01 | axe-core 자동 검사 위반 0건(AA 규칙) | UI-14 |
| A11Y-02 | 수동 검사: 포커스 순서·표시, Escape, 팝업 읽기, 200%/400% 확대, reduced-motion, 색상 외 구분 | UI-14 |

standalone은 STD-01~07(§11.3)로, 정적 검증은 `tests/schema`·`tests/mapping`·`tests/security`로 분리한다. 판정 값은 PASS / FAIL / NOT_RUN / HOLD / N/A(근거 필수)다. 미실행 테스트를 PASS로 판정하지 않는다. 자동 테스트 결과와 실제 브라우저 수동 결과를 구분해 기록한다.

### 13.4 검증 매트릭스 (v1.0 유지·보강)

| 영역 | 필수 확인 |
|---|---|
| 소스 정확성 | 모든 공개 노드/엣지/모드/분기의 기준 코드 및 행 링크 대조, 미공개 링크 없음 |
| Chapter 독립성 | 직접 링크, 뒤로/앞으로, 새로고침. 새 Chapter 추가 후 기존 데이터 불변 |
| 화면 | §13.2 해상도에서 겹침·잘림·팝업 위치 검사 |
| 인터랙션 | 모든 선택 가능한 노드·엣지·블록 클릭, 역방향 강조, 선택 해제, 키보드 |
| 시나리오 | 정상/보류/오류, MOCK/FIXTURE/LIVE 실제 지원 조건, 외부 호출 표시 |
| 오프라인 | standalone.html을 file://로 열고 팝업·강조·재생 확인. GitHub 링크는 온라인 필요 |
| 네트워크 | 정적 자원 외 모델/DB/추적 요청 0. 콘솔 및 네트워크 오류 확인 |
| 보안 | §16 전체 |
| 배포 | 실제 Pages 설정, 배포 성공, 공개 URL GET, 브라우저 재검증 |

기록에는 릴리스 ID, 테스트 ID, 결과, 실제 증거, 환경(브라우저 버전 포함), 미해결 위험을 포함한다. 구현 검증, 공개 승인, 원격 배포 검증은 독립 판정한다.

## 14. Chapter 02 실제 실행 경로 계획

아래는 검증 대상 목록이다. 실제 호출 순서는 STEP 01에서 확정한 기준 소스로 검증한 뒤 확정한다. 공개 데이터에는 공개 승인된 설명과 합성 입력·출력만 넣는다.

### 14.1 문서 인덱싱

- Chapter 01의 기존 문서 적재 및 검색 인계 구조를 "이전 Chapter 인계(PREVIOUS)" 상태로 표시한다.
- Chapter 02 서비스 자체에서 실행되지 않는 인덱싱 기능을 Chapter 02의 신규 완료 구현으로 표시하지 않는다. 별도 검증된 공개 소스가 없으면 설명과 인계 상태만 표시한다.

### 14.2 질의응답 (검증 대상 단계)

1. React 이벤트(질문 제출)
2. HTTP 요청(브라우저 → API)
3. FastAPI 요청 검증(입력 오류 분기 포함)
4. 실행 모드 결정(DECISION)
5. 조건부 인증 및 호출 한도(LIVE에서만, 실패 분기)
6. 질문 유형 분류(규칙 기반 route)
7. 검색 모드 분기
8. DB 접근 검증(실패 분기)
9. 질문 임베딩(LIVE: 외부 Embedding API)
10. 검색 근거 조회(LIVE: 외부 DB)
11. 근거 확인(근거 없음 → 보류 분기)
12. LCEL 실행: 입력 구성 → ChatPromptTemplate → 가상 모델 또는 승인 Chat Model → PydanticOutputParser
13. 모델 전후 콜백(실제 callback 위치를 모델 전후로 구분)
14. 구조화 출력 검증(출력 오류 분기)
15. 출처 계약 검증(출처 계약 오류 분기)
16. JSON 응답
17. React 상태 갱신
18. 답변 렌더링(네트워크/응답 수신 실패 분기 포함)

모드별 표시:

- MOCK: 빈 근거, LCEL/외부 호출 생략. 실행하지 않는 단계는 비실행으로 표시한다.
- FIXTURE: 합성 검색·모델과 LCEL, 외부 호출 없음.
- LIVE: 인증 및 DB 접근 검사 이후 조건부 질문 임베딩·개인 스키마 검색·Chat API. 이는 실행 경로 시연이며 사이트에서 LIVE 요청을 보내지 않는다.

소스 및 인용 형식 검증과 의미적 사실 정확성 검증을 구분한다. 의미적 근거 검증은 Chapter 02 범위에서 자동 검증되지 않음을 표시한다.

### 14.3 별도 실행 경로

- 실행 방식 비교(invoke/batch/async/stream): 보조 경로(`AUX`).
- LangSmith 합성 관측: 기본 OFF인 승인 합성 관측 경로로, 주 경로와 분리한다.

### 14.4 제외

LangGraph 등 후속 Chapter 기능을 Chapter 02 완료 코드 실행 경로에 포함하지 않는다. 우측 SVG에서는 후속 학습(회색)으로만 표시한다.

### 14.5 첫 릴리스 수용 조건

모든 공개 노드·엣지 및 모드/오류 분기가 기준 소스와 대조되고, 기존 Building Block SVG 배치가 보존되어야 한다. 공개 소스가 없는 링크는 NOT_PUBLIC으로 표시하며 Private 코드 전체 공개를 요구하지 않는다. 검증되지 않은 클라우드 운영이나 인덱싱은 별도 상태를 유지한다.

## 15. 강의안 및 강사 스크립트 연동

### 15.1 대상

- 학생용: `chapter02.md`, `chapter02.html`
- 교수자용: `chapter02_script_color.html`

이번 STEP에서는 이 파일들을 수정하지 않는다. 연동 작업은 STEP 08에서 별도 승인 후 진행한다.

### 15.2 연동 방식

- 강의안 상단 "전체 아키텍처" 절에 해당 Chapter Explorer를 여는 링크(웹 URL, standalone 안내)를 둔다.
- 관련 이론·실습 절에 특정 Node, Pipeline, Mode를 선택한 Deep Link를 둔다(§8.3). 예: LCEL 절 → `#pipeline=query&mode=fixture&node=<LCEL 입력 구성 노드>`.
- 교수자 스크립트에는 실제 강의 진행 순서에 맞춘 Explorer 시연 절차(열 링크, 선택할 요소, 설명 포인트, 단계 시연 위치)를 넣는다.
- 링크 방향: 학생 강의안 → Explorer, 교수자 스크립트 → Explorer는 허용한다. Explorer → 교수자 스크립트 링크는 금지한다. Explorer 공개 데이터의 `lesson_ref`는 학생용 강의안의 절 ID만 참조한다.
- 기존 SVG와 Explorer의 동기화 규칙은 §6.5를 따른다. 강의안의 그림이 바뀌면 Explorer 생성본도 같은 PR 또는 바로 다음 PR에서 갱신한다.

### 15.3 내부 배포 Gate G01~G08 대응

교수자용 내부 작성 가이드(v1.1)의 배포 차단 Gate를 확인했다. 원문 위치는 Private 저장소이므로 여기에는 Gate 이름과 Explorer 대응만 적는다.

| Gate | 가이드 검증 대상 | Explorer 대응 검증 |
|---|---|---|
| G01 | 학생용 MD 원문 | 강의안 MD에 추가하는 Explorer 링크·설명에 교수자 참조 0건 |
| G02 | 학생용 HTML 원문 | Explorer HTML·CSS·JS·JSON·SVG·standalone 원문에 교수자 문구·경로·주석·숨김 데이터 0건 |
| G03 | 학생용 HTML 링크/DOM | Explorer DOM의 링크·이벤트·외부 요청에 교수자 자료·Private 접근 경로 0건(E2E로 DOM 검사) |
| G04 | 학습 내용 일치 | Explorer 설명·`lesson_ref`가 강의안 절과 일치, SVG 시각적 동일성(§6.4) |
| G05 | 브라우저 확인 | E2E 전체, standalone file:// 확인 |
| G06 | 교수자 스크립트 | 스크립트의 Explorer 시연 절차가 강의 STEP 순서와 대응 |
| G07 | 배포 파일 목록 | `architecture/` 배포 허용 목록 외 파일 0건 |
| G08 | 권한 검증 | 익명 상태에서 Explorer의 모든 링크가 Public 자원만 가리키는지 확인 |

한 항목이라도 FAIL 또는 NOT_VERIFIED이면 해당 강의자료 연동 배포는 HOLD한다. 문자열 검색만으로 G02·G03·G08을 통과 처리하지 않는다.

## 16. 공개 범위 및 보안 정책

### 16.1 검사 대상

HTML, CSS, JavaScript, JSON, SVG, 생성된 standalone HTML, 테스트 데이터, 테스트 결과, Git 이력, 브랜치 이름, Commit 메시지, PR 제목 및 본문, GitHub Actions 로그 및 Artifact, 배포 결과물, Issue 및 Comment.

### 16.2 공개 금지

Private Reference 전체 소스, 승인되지 않은 코드, Private 저장소 경로 및 링크, Private Commit SHA, 상세 내부 검수 자료, API Key 및 Token, DB 연결 정보, 실제 학생 데이터, 실제 산업안전 문서 본문, 운영 로그, 실제 Trace, 내부 운영 URL(배포 Preview URL 포함), `.env`, 서명 URL, 교수자 전용 상세 함수 맵·스크립트.

### 16.3 검사 방식

- 일반 패턴 검사(Public): API Key·Token 형식, 연결 문자열, `.env` 형식, 개인 로컬 절대 경로, 배포 Preview 도메인 형식, 이메일 등. 패턴은 일반 형식만 포함한다.
- 허용 목록 검사(Public): 배포 파일 목록, JSON 필드(Schema `additionalProperties: false`), 링크 목적지(Public 저장소 고정 Commit, 공식 문서 도메인, Pages 경로)만 허용한다. 허용 목록 밖은 FAIL이다.
- Private 식별자 검사(Private): 실제 Private SHA·내부 경로 목록을 이용한 대조 검사는 Private 환경에서 Public 산출물을 입력으로 실행한다. 실제 비밀값 목록이나 내부 경로 목록 자체는 Public 검사 코드·테스트 데이터에 넣지 않는다.
- Public PR 생성·갱신 전 전체 diff, Commit 메시지, 브랜치 이름, PR 제목·본문을 검토한다.

### 16.4 운영 원칙 (v1.0 유지)

- Public HTML/JS/JSON/SVG 및 Git 이력 전체는 누구나 읽을 수 있다고 가정한다. 숨김 DOM, 난독화, 브라우저 플래그로 Private 정보를 보호하지 않는다.
- 공개용 링크는 HTTPS 및 승인된 공개 목적지만 허용하고 새 창 링크에 `rel="noopener noreferrer"`를 적용한다. 입력값은 textContent 등 안전한 방식으로 렌더링한다.
- GitHub Pages 설정 변경은 기존 사이트 영향 확인 및 권한이 있는 경우에만 수행한다. Pages 접근이 불가능하면 저장소 파일 등록과 실제 웹 배포를 구분해 보고한다.
- 이 도구의 개발·배포는 실제 RAG 서비스 배포, LIVE 활성화, DB 수정, 운영 비용 발생에 대한 승인이 아니다.
- 개발 단계에서는 비밀정보가 없는 합성 데이터만 사용한다.

## 17. 개발 디렉터리 구조

실제 파일은 후속 STEP에서 생성한다. 이번 STEP에서는 `DEVELOPMENT_PLAN.md`만 변경한다.

```text
architecture/
├── DEVELOPMENT_PLAN.md          # 이 문서
├── REQUIREMENTS.md              # (생성 예정, STEP 02) UI-xx·검증 ID 요구사항 원본
├── SOURCE_POLICY.md             # (생성 예정, STEP 01) §3·§4 공개 소스 정책 상세
├── index.html                   # Chapter 목록
├── chapters.json
├── schemas/
│   ├── chapters.schema.json
│   ├── public_release.schema.json
│   ├── public_function_map.schema.json
│   ├── public_execution_flow.schema.json
│   ├── public_building_blocks.schema.json
│   └── public_change_summary.schema.json
├── shared/
│   ├── architecture.css
│   ├── app.js                   # 초기화·상태
│   ├── router.js                # 해시 규칙(§8)
│   ├── flow_renderer.js         # 좌측 실행 흐름
│   ├── svg_controller.js        # 우측 SVG 선택·강조·Zoom/Pan
│   ├── popup.js
│   └── mapping.js               # N:M 양방향 매핑
├── scripts/
│   ├── validate_public_data.py  # Schema + 참조 무결성
│   ├── check_public_scope.py    # 패턴 + 허용 목록 검사
│   ├── check_source_links.py    # 공개 소스 링크 검증
│   ├── build_block_svg.py       # 원본 SVG → 인터랙티브 SVG (§6.3 B안 승인 시)
│   └── build_standalone.py
├── chapter02/
│   ├── index.html
│   ├── standalone.html          # 생성물
│   ├── public_release.json
│   ├── public_function_map.json
│   ├── public_execution_flow.json
│   ├── public_building_blocks.json
│   ├── public_change_summary.json
│   └── figures/
│       └── building_blocks.svg  # 생성물
├── chapter03/ ... chapter10/    # 승인 후 생성
└── tests/
    ├── schema/
    ├── mapping/
    ├── security/
    ├── standalone/
    └── e2e/

completed-examples/advanced-rag/chapter02/   # 공개 승인 후 별도 PR (§4)
```

공통 엔진과 Chapter별 데이터를 분리하고 독립 HTML은 동일 데이터로 생성한다. 합성 fixture는 `tests/` 아래에 두고 Chapter 디렉터리에 섞지 않는다. Private 원본 분석 및 검수 도구는 Private 저장소에 유지한다. 기존 저장소 디렉터리 및 강의자료는 이 계획만으로 변경하지 않는다. 실제 Pages publish source는 기존 설정·사이트 영향 확인 후 확정한다.

## 18. 개발 단계 및 Gate

STEP 00 이후 단계는 이번 작업에서 실행하지 않는다. STEP 05~06(공통 UI 엔진)은 합성 데이터로 STEP 01~04와 병행할 수 있다. 그 밖의 단계는 표의 진입 조건을 따른다. 예상 공수는 추정치이며 담당자는 모두 TBD다(교수자 승인 항목 제외).

| STEP | 목적 | 선행 조건 | 입력 자료 | 작업 범위 | 산출물 | 검증 방법 | PASS 조건 | HOLD 조건 | 다음 STEP 진입 조건 | 담당 역할 | 예상 공수 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 00 개발 계획서 v1.1 확정 | 계획 확정 | v1.0, 검토 의견 R01~R11 | v1.0, 현황 조사 | 계획서 개정 | 이 문서 v1.1 | 독립 검토 | 교수자 승인 | 교수자 결정 항목(§19) 미결 | 교수자 승인 | 개발·교수자 | 완료(검토 대기) |
| 01 Chapter 02 기준 완료 코드 및 공개 정책 확정 | S1~S8 확정, 공개 범위 승인 | STEP 00 승인 | Private Reference·검증 기록 | §3.2 8개 축 판정, 공개 허용 목록·링크 정책·공개 경로 확정 | Private 내부 기준 기록, `SOURCE_POLICY.md` | 8개 축 증거 대조 | S1 CONFIRMED, S2 MATCH, S3·S4·S5 PASS, S6 PASS 또는 N/A(근거), S7 APPROVE, S8 APPROVED, 공개 범위·승인·검증·링크 정책 확정 | 어느 축이든 미충족(현재: S1·S2·S5·S6·S7·S8) | PASS. 단 STEP 02는 정책 확정만으로 진입 가능 | 교수자·개발 | TBD(Private 기준 확정에 의존) |
| 02 공개 JSON Schema 및 데이터 계약 확정 | §9 Schema 구현 | STEP 00 승인 | §9 | Schema 6종, 합성 fixture, `REQUIREMENTS.md` | `schemas/`, `tests/schema/` | jsonschema 검증, 음성 테스트(추가 필드·잘못된 참조) | 양성 fixture 통과, 음성 fixture 전부 거부 | Node/Edge Kind·ID 규칙 미결 | PASS | 개발 | 2~3일 |
| 03 함수 매핑 및 자동 검증 도구 개발 | §10 도구 | STEP 02, (실제 데이터) STEP 01 PASS | Private Reference(Private), Schema | Private 매핑 도구, Public 검증 스크립트 | Private 도구·결과, `scripts/validate_public_data.py`, `check_source_links.py` | 매핑 대조, 참조 무결성 | 공개 대상 매핑 100% 대조, 참조 오류 0 | STEP 01 HOLD 시 실제 데이터 부분 HOLD(도구는 합성으로 검증) | 도구 PASS | 개발 | 3~5일 |
| 04 기존 SVG 인터랙티브 구조 개선 | §6 | STEP 02, §6.3 방식 승인 | 원본 SVG | 논리 ID·g 그룹·생성 스크립트 | `build_block_svg.py`, 생성 SVG, 동일성 검사 | §6.4 비교, ID 중복 검사 | 시각 차이 기준 충족, ID 중복 0, 16개 블록 선택 가능 | 방식 미승인, 원본 변경 진행 중 | PASS | 개발 | 2~4일 |
| 05 공통 UI 엔진 MVP 1 개발 | §12 MVP 1 | STEP 02(합성 데이터) | Schema, 합성 fixture | MVP 1 전체 | `shared/`, `index.html` | E2E-01~16, 21~24, A11Y-01 | 해당 테스트 전부 PASS | 테스트 NOT_RUN/FAIL | PASS | 개발 | 12~18일 |
| 06 공통 UI 엔진 MVP 2 개발 | §12 MVP 2 | STEP 05 | 동일 | MVP 2 전체 | `shared/` 확장 | E2E-17~20 + MVP 1 회귀 | 전부 PASS | 동일 | PASS | 개발 | 7~10일 |
| 07 Chapter 02 실제 데이터 통합 | 실제 데이터 | STEP 01 PASS(§3.4 Explorer 기준), 공개 완료 코드 게시 및 Public Commit 확정(§4.3 ⑤, M02. 미게시 시 전 symbol NOT_PUBLIC), 03, 04, 06 | 공개 승인 데이터 | `chapter02/public_*.json` | Chapter 02 데이터 | 참조 무결성, 경로·분기 대조 | 매핑·경로·분기 대조 100%, 참조 오류 0 | STEP 01 HOLD | PASS | 개발·교수자 | 2~4일 |
| 08 Standalone 생성 및 강의자료 연동 | §11, §15 | STEP 07 | 웹 버전 | `build_standalone.py`, 강의안·스크립트 링크(승인 후) | `standalone.html`, 강의자료 연동 PR(별도 승인) | STD-01~07, G01~G08 대응 | 전부 PASS | 강의자료 수정 미승인 시 연동 부분 HOLD | PASS | 개발·교수자 | 2~3일 |
| 09 자동 테스트 및 브라우저 E2E | 전체 검증 | STEP 08 | 웹·standalone | §13 전체 | 테스트 결과(브라우저 버전 포함) | Playwright, 수동 접근성 | §13.1 전 기준 충족 | NOT_RUN 존재 | PASS | 개발 | 3~5일 |
| 10 독립 검수 및 공개 보안 검증 | 독립 판정 | STEP 09 | 산출물 전체 | 독립 검수, §16 검사(Private 식별자 검사 포함) | 검수 보고(Private), 공개 보안 결과 | 독립 검수, 보안 검사 | 검수 승인, Private 정보 노출 0 | 지적 미해결 | 승인 | 검수·교수자 | TBD |
| 11 Chapter 02 Public 배포 | 공개 | STEP 10, 공개 완료 코드 게시(§4.3 P5), Pages 설정 승인 | 승인 산출물 | Public PR, Pages 배포 | 공개 URL | 공개 URL GET, 브라우저 재검증 | 실제 URL에서 E2E 핵심 시나리오 PASS | Pages 미설정·미승인 | 배포 확인 | 개발·교수자 | 1~2일 |
| 12 Chapter 03~10 순차 확장 | 확장 | Chapter별 STEP 01 PASS | 각 장 Reference | 장별 STEP 01·03·04·07~11 반복 | 장별 릴리스 | 장별 검증 + 기존 Chapter 회귀 | 기존 Chapter 회귀 0 | 해당 장 기준 미확정 | 장별 | 개발·교수자 | 장별 TBD |

Gate 이름 규칙: STEP NN의 Gate는 `G-SNN`(예: G-S02)이다. 강의자료 배포 Gate G01~G08(§15.3)과 구분한다.

## 19. 교수자 승인 필요 사항

1. 개발 계획서 v1.1 승인(STEP 00 종료).
2. Chapter 02 기준 완료 코드 확정(S1~S8). Private 측 병합·원격 CI·재검수·최종 승인 포함.
3. 공개 완료 코드 경로(`completed-examples/advanced-rag/chapterNN/`)와 파일·심볼 공개 허용 목록, 공개 승인.
4. SVG 방식(§6.3 A/B) 선택. 권고는 B.
5. GitHub Pages 설정(공개 소스 브랜치·경로)과 기본 URL 확정.
6. 이전 릴리스 보존 방식(§8.4).
7. 강의안·강사 스크립트 수정과 Deep Link 삽입(STEP 08).
8. 담당자·일정 확정(현재 TBD).
9. MVP 2 범위 변경이 필요한 경우(기본: 최초 공개 전 전부 충족).

## 20. 미확정 및 HOLD 항목

| 항목 | 상태 | 해소 조건 |
|---|---|---|
| Chapter 02 실제 데이터 공개 | HOLD | STEP 01 PASS |
| Chapter 02 기준 소스 S1·S2·S5·S6·S7·S8 | HOLD / NOT_VERIFIED | Private 측 병합·원격 CI·클라우드·재검수·승인 |
| 공개 완료 코드 범위·경로 | 미확정 | 교수자 승인 |
| GitHub Pages 기본 경로 | 미확정(Pages 미설정) | 설정 승인·확인 |
| SVG 방식 | 권고안 제시, 미승인 | 교수자 승인 |
| JS AST 파서 선택 | 후보 제시 | STEP 03 |
| 시각 동일성 허용 차이 | 목표 0픽셀, 세부 기준 미정 | STEP 04 |
| 담당자·일정 | TBD | 교수자 결정 |
| Chapter 01 기준 코드 | 미확정 | 별도 확정 |

## 21. 검토 의견 R01~R11 추적표

상태 정의: ACCEPTED = 계획서에 완전히 반영됨, PARTIALLY_ACCEPTED = 일부 반영·핵심 결정 미결, HOLD = 외부 조건 대기로 반영 보류, REJECTED = 반영하지 않음(근거 필수). 상태는 "계획서 반영"을 판정하며, 실행 결과(예: 기준 코드 확정)의 HOLD는 "남은 결정 사항"에 적는다.

| ID | 주제 | 기존 계획의 문제 | 수정 방향 | 반영된 절 | 검증 결과 | 남은 결정 사항 | 상태 |
|---|---|---|---|---|---|---|---|
| R01 | 기준 완료 코드 확정 | 기준 소스·확정 기준이 모호, 검증 축 혼재 | Private Reference 기준, S1~S8 분리, 미확정 시 데이터 HOLD + 합성 데이터 엔진 개발 | §3, §18 STEP 01 | 현재 상태 조사 결과 S1·S2·S5~S8 미충족 확인 | Chapter 02 기준 실제 확정(HOLD) | ACCEPTED |
| R02 | 공개 소스 정책 | NOT_PUBLIC만 정의, 학생이 볼 공개 코드 경로·절차 없음 | `completed-examples/` 선별 공개, 8개 원칙, P1~P6 절차, 링크 형식 | §4, §9.3 | 원칙 8개 모두 문서화 확인 | 공개 경로·허용 목록 승인 | ACCEPTED |
| R03 | SVG ID 및 Group | 원본 SVG에 id 0개, 블록 그룹 없음 | 논리 ID·g 그룹·접두사 DOM ID·키보드 선택·동일성 검증·동기화, A/B 비교와 B 권고 | §6 | 최신 원본 재확인(rect 26, g 1, id 0), Chapter 간 동일 구조 표본 확인 | A/B 방식 최종 선택 | PARTIALLY_ACCEPTED |
| R04 | JSON Schema | 필드 목록만 있고 타입·허용 값·추가 필드 정책 없음 | Draft 2020-12, `additionalProperties: false`, 6개 Schema 필수 필드, Node/Edge Kind, symbol/occurrence, 참조 무결성 | §9 | 요구된 6개 Schema·12개 Node Kind·9개 Edge Kind 정의 확인 | — | ACCEPTED |
| R05 | Standalone 생성 자동화 | 생성 방법·동일성 검증 없음 | `build_standalone.py`, 안전한 내장·CSP, STD-01~07 | §11 | 요구 검증 7항목 정의 확인 | — | ACCEPTED |
| R06 | MVP 및 공수 | 단일 범위, 공수·담당 없음 | MVP 1/2 순서 분리(축소 없음), 작업 분해·선행·공수·Gate | §12, §18 | 작업별 역할·선행·Gate 정의 확인 | 담당자·일정 TBD, 공수는 추정치 | PARTIALLY_ACCEPTED |
| R07 | 소스 매핑 자동화 | 수작업 전제, Chapter 확장 시 반복 | Private AST·실행 대조 도구, Public 검증 분리, 자동 복사 금지 | §10 | Private/Public 분리 확인 | JS AST 파서 선택(STEP 03) | ACCEPTED |
| R08 | 정량적 검증 | 정성적 매트릭스만 존재 | 수용 기준 표, 브라우저·해상도, E2E/A11Y ID, NOT_RUN ≠ PASS | §13 | 13개 요구 기준 + 회귀 기준 확인 | 시각 동일성 세부 허용치(STEP 04) | ACCEPTED |
| R09 | 강의자료 연동 | 강의안·스크립트 연동 계획 없음 | 링크·Deep Link·시연 절차, 링크 방향 규칙, G01~G08 대응 | §15 | 내부 작성 가이드 원문 확인 후 G01~G08 대응 작성 | 강의자료 수정 승인(STEP 08) | ACCEPTED |
| R10 | Git 및 PR 정보 노출 | 검사 대상이 파일 중심, 이력·PR·Actions 누락 | 검사 대상 확대, 패턴 + 허용 목록, Private 식별자 검사는 Private에서 실행 | §16 | 이번 Commit·PR 본문에 Private 식별자 없음 확인 | — | ACCEPTED |
| R11 | URL 라우팅 | 해시 규칙·예외 처리·호환성 정의 없음 | 경로 + 공통 해시 규칙, 8개 상황 처리, alias 호환 | §8 | 요구 상황 8개 정의 확인, Pages 미설정 확인 | Pages 기본 경로, 이전 릴리스 보존 방식 | ACCEPTED |

### 21.2 검토 의견 M01~M05 (v1.2)

| ID | 주제 | 반영된 절 | 상태 |
|---|---|---|---|
| M01 | Explorer와 실제 RAG 운영 검증 분리 | §3.4 | ACCEPTED |
| M02 | 공개 완료 코드 게시 순서, STEP 07 선행 조건 | §4.3, §18 STEP 07 | ACCEPTED |
| M03 | Building Block 학습·구현·실행 상태 분리 | §6.2, §9.3 | ACCEPTED |
| M04 | DB·외부 서비스 Edge Kind, 호출 집계 세분화 | §9.5, §9.6 | ACCEPTED |
| M05 | Chapter 비교 최초 릴리스 처리 | §7.2 UI-15 | ACCEPTED |

## 22. 최종 산출물 및 완료 정의

Chapter 02 공개 페이지, 독립 HTML, 공통 엔진, 공개 승인 데이터, Chapter 링크 목록, 변경 기록, 실행 및 검증 가이드, 테스트 결과, 보안 검증 결과, 실제 공개 URL을 제공한다. 최종 공개 전에 코드 기반 매핑 검증과 독립 브라우저 검수, 공개 범위 확인이 필요하다.

이번 문서 개정은 STEP 00의 계획 산출물이다. 실제 UI 구현, 공개 완료 코드 복사, SVG·강의자료·실습 코드 수정, 후속 Chapter 데이터 생성, GitHub Pages·Vercel 설정, DB 변경, 서비스 배포는 포함하지 않는다.

## 부록 A. v1.0 요구사항 보존 대조

| v1.0 절 | v1.1 위치 | 비고 |
|---|---|---|
| 1. 목표와 범위 | §1 | 원문 유지 + STEP 00 범위 추가 |
| 2. 기술 선택 | §5 | 표 유지, 개발 도구 추가 |
| 3. 화면 설계 | §7.1 | 전 항목 유지, Focus Mode·overlay 팝업 명시 |
| 4. 필수 인터랙션 UI-01~14 | §7.2 | 전 항목 유지, UI-15·16과 MVP 열 추가 |
| 5. 버전 및 공개 데이터 계약 | §4.4, §8.5, §9 | 파일명을 `public_*`로 변경, source.status 4종 유지 |
| 6. Chapter별 확장 로드맵 | 부록 B | 표 유지 |
| 7. Chapter 02 최초 릴리스 | §3.3, §14 | 경로·모드·분기·Indexing·보조 경로·수용 조건 유지 |
| 8. 권장 파일 구조 | §17 | schemas·scripts·tests 하위 구조 추가 |
| 9. 단계별 Gate STEP 00~11 | §18 STEP 00~12 | 재정의(요구사항에 따름) |
| 10. 검증 매트릭스·판정 값 | §13.4, §13.3 | 유지 + 정량 기준 |
| 11. 보안 및 운영 범위 | §16 | 유지 + 검사 대상 확대 |
| 12. 최종 산출물 | §22 | 유지 |

## 부록 B. Chapter별 확장 로드맵

아래는 교육과정 목표이며 실제 구현 완료 상태가 아니다. 장별 완료 코드 확인 후 실제 지원 범위로 조정한다.

| Chapter | Indexing 학습 목표 | Query 학습 목표 | 공개 상태 |
|---|---|---|---|
| 01 | 기본 Python 문서 적재 | 기본 RAG | PLANNED |
| 02 | 기존 적재 재사용, 별도 실행 | LCEL, 구조화 출력, 검증 | FIRST_RELEASE_TARGET (실제 데이터 HOLD) |
| 03 | Document, Splitter, Embedding | Retriever | PLANNED |
| 04 | 청킹 및 corpus 평가 | Hybrid, RRF, Reranking | PLANNED |
| 05 | LangGraph 고정 흐름 | Node, Edge, State | PLANNED |
| 06 | 승인·중단·재개 | Conditional Edge, Checkpoint | PLANNED |
| 07 | Parser 도구 선택 | Agentic RAG, Tool Calling | PLANNED |
| 08 | 품질·멱등성·예산 | Harness, 오류 복구 | PLANNED |
| 09 | 전문 역할 및 적재 권한 | Multi-Agent, MCP | PLANNED |
| 10 | 증분 적재, 버전, 롤백 | 통합 서비스, AgentOps | PLANNED |

각 Chapter 링크는 공개된 경우에만 활성화한다. 미공개 장은 준비 중 안내로 연결할 수 있으나 미래 기능을 완료 코드로 표시하지 않는다.
