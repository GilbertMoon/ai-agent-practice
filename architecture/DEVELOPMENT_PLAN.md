# Advanced RAG Architecture Explorer — 전체 개발 계획

- 문서 버전: v1.0 (계획)
- 작성일: 2026-12-10 (KST)
- 배포 대상: GilbertMoon/ai-agent-practice (Public)
- 최초 공개 목표: Chapter 02
- 상태: PLAN — 구현·검증·Pages 배포 완료를 의미하지 않는다.

## 1. 목표와 범위

학생이 각 Chapter의 완료 코드에서 실제로 실행되는 Method, Function, Class, Element, 연결점(Edge)과 강의안의 Building Block 간 관계를 탐색하는 교육용 인터랙티브 아키텍처를 구축한다. 실제 코드를 실행하는 RAG 서비스가 아니라 실제 코드 계약에 근거한 정적 실행 경로 시각화 도구다. 외부 모델·Embedding·DB·LangSmith 호출을 발생시키지 않는다.

Chapter별 소스 버전을 독립적으로 고정하며 새 Chapter 공개가 기존 Chapter의 흐름을 바꾸지 않도록 한다. 미구현 기능은 실행 경로에 넣지 않고 후속 학습 또는 미구현으로 표시한다. Chapter 02를 최초 공개하고 Chapter 01 및 03~10은 각각의 완료 코드와 공개 승인을 확보한 뒤 순차 추가한다.

## 2. 기술 선택

| 구성 | 기술 |
|---|---|
| 화면 및 팝업 | HTML5, dialog |
| 스타일·분할·강조 | CSS Grid, CSS 변수, CSS 애니메이션 |
| 이벤트 및 상태 | Vanilla JavaScript |
| 좌측 실행 흐름, 우측 Building Blocks | Inline SVG |
| Chapter별 데이터 | JSON |
| 공개 호스팅 | GitHub Pages (설정 및 실제 배포 확인 후) |
| 로컬 배포 | CSS·JS·JSON·SVG 내장 독립 HTML |

React, Node 런타임, 백엔드, CDN 라이브러리 설치를 학생 실행의 전제 조건으로 두지 않는다. 개발/검증 도구는 선택적으로 사용할 수 있다. file://에서 fetch로 JSON을 읽는 방식은 브라우저 제한이 있으므로 독립 HTML을 별도 생성한다. 배포본에서 동적 코드 평가(eval/new Function)를 사용하지 않는다.

## 3. 화면 설계

- 데스크톱 기본: 가용 뷰포트 전체 사용(100% 너비, 100dvh 및 100vh fallback), 고정 max-width 없음, 바깥 여백 4~8px, 상단 도구 모음 약 44px. 상단이 좁아지면 줄바꿈을 허용한다.
- 좌측 55%: 실제 코드 기반 실행 흐름, 브라우저 / 백엔드 / 외부 서비스 경계, 호출·반환·오류 연결선.
- 우측 45%: 기존 강의안 전체 아키텍처 SVG의 구성·배치·색상 체계를 재사용한 Building Block. 임의 신규 배치로 대체하지 않는다.
- 분할선 드래그 및 키보드 조절(25~75%), 양쪽 독립 스크롤·확대·축소·Pan·Fit to Screen. 각 패널 최대화 및 복귀, 전체 화면 API와 지원되지 않을 때의 대체 동작.
- Chapter 선택 링크와 직접 접근 URL을 상단에 배치한다. 현재 Chapter, 검증된 버전, 선택한 모드 및 파이프라인을 표시한다.
- 상세 설명은 플로팅 비모달 팝업을 기본으로 해 양쪽 화면을 동시에 볼 수 있게 한다. 필요 시 키보드 접근 가능한 dialog를 사용한다. 닫기·Escape·포커스 복귀·뷰포트 밖으로 벗어나지 않는 위치 제어.
- 좁은 화면에서는 가로 레이아웃을 강제하지 않고 위아래 전환 및 패널 집중 모드를 제공한다.
- 파랑: 이전 장에서 확인된 구현, 주황: 현재 장에서 추가/변경된 구현, 회색: 후속 학습/미구현. 선택 강조는 별도 테두리·텍스트로 표시해 학습 상태와 혼동하지 않게 한다. 색상만으로 의미를 전달하지 않는다.

## 4. 필수 인터랙션

| ID | 요구사항 | 수용 기준 |
|---|---|---|
| UI-01 | Chapter 링크 | 직접 URL·새로고침·뒤로 가기에서 동일 Chapter 복원; 준비 중 Chapter는 실행 페이지를 가장하지 않음 |
| UI-02 | 파이프라인 전환 | Indexing / Query 구분; 보조 실습 및 관측은 별도 표시 |
| UI-03 | 요소 선택 | Method/Function/Class/Element/Edge 클릭·Enter/Space로 팝업 표시 |
| UI-04 | Hover | 간단 설명, 키보드 focus에서도 동일 정보 |
| UI-05 | 상세 팝업 | 기능, 실행 위치, 종류, 호출자/피호출자, 실행 조건, 합성 입력·출력, 관련 Chapter, 출처 링크 및 링크 상태 |
| UI-06 | 양방향 Highlight | 왼쪽 선택 → 관련 우측 블록 모두 강조, 오른쪽 선택 → 관련 좌측 요소 모두 강조; 자동 이동 및 선택 해제 |
| UI-07 | Edge 선택 | 전달 데이터, 호출/응답 방향, 실행 조건, 관련 Building Block, 근거가 있는 소스 위치 |
| UI-08 | 모드 전환 | Chapter 실제 구현의 MOCK/FIXTURE/LIVE 또는 지원되는 모드만 표시; 모드별 비실행 요소 명확히 표시 |
| UI-09 | 시나리오 전환 | 정상, 근거 없음, 인증 실패, 오류 등 실제 지원 분기만 표시; 경로와 외부 호출 여부가 일치 |
| UI-10 | 실행 단계 시연 | 이전/다음, 재생/정지, 초기화; 합성 경로 재생이며 실제 런타임 호출이 아님을 표시 |
| UI-11 | 화면 제어 | 분할 조절, 패널 확대, Fit, Zoom, Pan, Fullscreen; 팝업이 레이아웃을 밀지 않음 |
| UI-12 | 학습 요소 강조 | 이전/신규/후속 상태와 선택 상태 독립; LangSmith 등 선택 관측을 주 경로와 구분 |
| UI-13 | 소스 링크 | 승인된 공개 소스의 고정 commit 및 실제 행 범위로 이동; 미공개/라이브러리/외부 서비스는 적절한 상태나 공식 공개 문서 표시 |
| UI-14 | 접근성 | 키보드 탐색, 포커스 표시, 텍스트 대체, reduced-motion, 충분한 대비 |

하나의 함수가 여러 Building Block에 해당할 수 있고 하나의 블록이 여러 함수에 연결될 수 있다. 관계는 N:M으로 관리한다. 외부 서비스는 서버 내부 함수처럼 그리지 않으며 Vercel은 호스팅 영역이지 순차 실행 단계가 아니다. 에러 연결선은 정상 경로와 구별한다.

## 5. 버전 및 공개 데이터 계약

각 Chapter별로 완료 코드와 강의안 기준을 확정한 후, 교수자 검증 자료에서 공개 승인된 설명만 추출한다. 원본 상세 함수 매핑, Private 소스 경로/링크/커밋, 운영 설정 및 실제 Trace는 Public에 복제하지 않는다. Public 소스 링크는 별도로 실제 공개 코드와 대응 관계를 확인한다. 공개 대응 소스가 없으면 source.status=NOT_PUBLIC으로 표시하고 가짜 링크나 유사 함수 링크를 만들지 않는다.

| 파일 | 핵심 필드 |
|---|---|
| chapters.json | schema_version, chapter_id, title, status, route, release_id |
| release.json | chapter_id, release_id, approved_public_source_revision(있을 경우), public_lecture_revision, verification_scope, release_status, notes |
| function_map.json | id, name, kind, description, location, input_example, output_example, conditions, block_ids, source, lesson_ref |
| execution_flow.json | pipelines, scenarios, node_refs, edge_ids, from, to, direction, label, condition, ordered_steps |
| building_blocks.json | id, label, SVG element id, introduced_chapter, status, related_node_ids |
| change_summary.json | previous_release, added, changed, removed, unchanged, evidence_status |

source는 status(PUBLIC_VERIFIED / NOT_PUBLIC / LIBRARY / EXTERNAL), 공개 URL(검증된 경우), 공개 파일 경로와 행 범위(해당 시)만 포함한다. 모든 ID는 안정적이고 유일해야 한다. 노드/엣지/블록/시나리오 참조 무결성을 검사한다. 반복 호출(예: 동일 DB 서비스 경계 여러 번 통과)은 동일 symbol과 별도 occurrence ID로 표현한다. 선형 목록의 단순 연결로 조건 분기를 왜곡하지 않는다. 실제 호출 순서와 객체 정의/생성, callback, 반환, 렌더링을 구별한다.

Chapter별 기준 버전은 새 릴리스 시 고정한다. 수정 릴리스는 새 release_id로 관리하고 변경 기록을 남긴다. 공개 승인 없이 Private 버전 식별자나 검증 원본을 내장하지 않는다.

## 6. Chapter별 확장 로드맵

아래는 교육과정 목표이며 실제 구현 완료 상태가 아니다. 장별 완료 코드 확인 후 실제 지원 범위로 조정한다.

| Chapter | Indexing 학습 목표 | Query 학습 목표 | 공개 상태 |
|---|---|---|---|
| 01 | 기본 Python 문서 적재 | 기본 RAG | PLANNED |
| 02 | 기존 적재 재사용, 별도 실행 | LCEL, 구조화 출력, 검증 | FIRST_RELEASE_TARGET |
| 03 | Document, Splitter, Embedding | Retriever | PLANNED |
| 04 | 청킹 및 corpus 평가 | Hybrid, RRF, Reranking | PLANNED |
| 05 | LangGraph 고정 흐름 | Node, Edge, State | PLANNED |
| 06 | 승인·중단·재개 | Conditional Edge, Checkpoint | PLANNED |
| 07 | Parser 도구 선택 | Agentic RAG, Tool Calling | PLANNED |
| 08 | 품질·멱등성·예산 | Harness, 오류 복구 | PLANNED |
| 09 | 전문 역할 및 적재 권한 | Multi-Agent, MCP | PLANNED |
| 10 | 증분 적재, 버전, 롤백 | 통합 서비스, AgentOps | PLANNED |

각 Chapter 링크는 공개된 경우에만 활성화한다. 미공개 장은 준비 중 안내로 연결할 수 있으나 미래 기능을 완료 코드로 표시하지 않는다.

## 7. Chapter 02 최초 릴리스 상세 계획

### 7.1 기준 확정

교수자 승인 완료 코드의 고정 버전, 최신 강의안, 실제 함수 매핑 및 실행 흐름과 검증 보고서를 대조한다. 현재 시점에는 최종 공개 기준이 확정되었다고 단정하지 않는다. 로컬 검증과 원격 CI/클라우드 검증은 별도 범위다. 공개 승인된 함수 설명·합성 예시만 추출한다.

### 7.2 화면 경로

- Query: React 이벤트 → HTTP 요청 → FastAPI 입력 검증 및 실행 모드 → 조건부 인증/한도 → 규칙 기반 route → retrieve → 근거 확인 → 조건부 LCEL 실행 → 구조화 출력/출처 검증 → 응답 → React 상태/렌더링.
- MOCK: 빈 근거, LCEL/외부 호출 생략. FIXTURE: 합성 검색·모델과 LCEL, 외부 호출 없음. LIVE: 인증 및 DB 접근 검사 이후 조건부 질문 임베딩·개인 스키마 검색·Chat API. 이는 실행 경로 시연이며 사이트에서 LIVE 요청을 보내지 않는다.
- LCEL: 입력 구성 → ChatPromptTemplate → 가상 모델 또는 승인 Chat Model → PydanticOutputParser. 실제 callback 위치를 모델 전후로 구분한다.
- 분기: 입력 오류, LIVE 인증/한도 실패, DB 검증 실패, 빈 근거, 출력 오류, 출처 계약 오류, 네트워크/응답 수신 실패. 실제 기준 버전에서 지원 여부를 확인한다.
- Indexing: Chapter 01 사전 적재 경로는 Chapter 02 서비스에서 실행되는 코드로 가장하지 않는다. 별도 검증된 공개 소스가 없으면 설명 및 인계 상태만 표시한다.
- 실행 방식 비교(invoke/batch/async/stream)는 별도 보조 경로. LangSmith는 기본 OFF인 승인 합성 관측 경로. LangGraph는 Chapter 02 주 실행 경로에 포함하지 않는다.
- 소스 및 인용 형식 검증과 의미적 사실 정확성 검증을 구분한다.

### 7.3 첫 릴리스 수용 조건

모든 공개 노드·엣지 및 모드/오류 분기가 기준 소스와 대조되고, 기존 Building Block SVG 배치가 보존되어야 한다. 공개 소스가 없는 링크는 NOT_PUBLIC으로 표시하며 Private 코드 전체 공개를 요구하지 않는다. 검증되지 않은 클라우드 운영이나 인덱싱은 별도 상태를 유지한다.

## 8. 권장 파일 구조

```text
architecture/
├── DEVELOPMENT_PLAN.md
├── index.html
├── chapters.json
├── shared/
│   ├── architecture.css
│   ├── architecture.js
│   ├── flow_renderer.js
│   ├── popup.js
│   └── block_mapping.js
├── chapter02/
│   ├── index.html
│   ├── standalone.html
│   ├── release.json
│   ├── function_map.json
│   ├── execution_flow.json
│   ├── building_blocks.json
│   ├── change_summary.json
│   └── figures/
├── chapter03/ ... chapter10/  # 승인 후 생성
└── tests/
```

공통 엔진과 Chapter별 데이터를 분리하고 독립 HTML은 동일 데이터로 생성한다. 기존 저장소 디렉터리 및 강의자료는 이 계획만으로 변경하지 않는다. 실제 Pages publish source는 기존 설정·사이트 영향 확인 후 확정한다.

## 9. 단계별 개발 및 검증 Gate

| STEP | 작업 | 완료 조건 |
|---|---|---|
| 00 | 요구사항 및 계획 등록 | 계획 검토, 범위 확정 |
| 01 | Chapter 02 완료 코드 기준 고정 | 기준 SHA와 범위 내부 검증, 공개 승인 상태 확정 |
| 02 | 함수/연결점 공개 매핑 | 전체 대상 대조, 공개 링크 검증, 누락·오류 상태 기록 |
| 03 | 기존 SVG Building Block 매핑 | 배치 보존, ID 유일, N:M 관계 검증 |
| 04 | 공통 렌더러 개발 | 화면 2분할, 독립 스크롤/Zoom/Pan/Focus |
| 05 | 인터랙션 개발 | 팝업, Hover, 양방향 강조, 엣지, 키보드, 모드/시나리오 |
| 06 | Chapter 02 페이지 및 독립 HTML | 동일 데이터, Chapter 직접 링크, 오프라인 실행 |
| 07 | 정적 검증 | JSON 참조, 링크, 공개 데이터, SVG/HTML ID, 비밀정보 검사 |
| 08 | 브라우저 E2E | UI-01~14 실측, 오류 및 좁은 화면 검증 |
| 09 | 독립 검수 | 발견 사항 해결, 공개 승인 및 릴리스 판정 |
| 10 | Public PR 및 배포 | 범위 확인, 병합 후 Pages 실 URL과 페이지 동작 확인 |
| 11 | Chapter 03~10 반복 | 각 장 기준 코드 확인, 독립 릴리스 및 기존 장 회귀 |

STEP 01~10은 순서대로 진행하며 소스 확인과 화면 엔진 설계는 병행 가능하다. 개발 단계에서는 비밀정보가 없는 합성 데이터만 사용한다. 자동 테스트 결과와 실제 브라우저 결과를 구분하고 테스트 미실행을 PASS로 기록하지 않는다.

## 10. 검증 매트릭스

| 영역 | 필수 확인 |
|---|---|
| 소스 정확성 | 모든 공개 노드/엣지/모드/분기의 기준 코드 및 행 링크 대조; 미공개 링크 없음 |
| Chapter 독립성 | 직접 링크, 뒤로/앞으로, 새로고침; 새 Chapter 추가 후 기존 데이터 불변 |
| 화면 | 1920×1080, 1366×768, 좁은 화면 예시에서 겹침·잘림·팝업 위치 검사 |
| 인터랙션 | 모든 선택 가능한 노드·엣지·블록 클릭, 역방향 강조, 선택 해제, 키보드 |
| 시나리오 | 정상/보류/오류, MOCK/FIXTURE/LIVE 실제 지원 조건, 외부 호출 표시 |
| 오프라인 | standalone.html을 file://로 열고 팝업·강조·재생 확인; GitHub 링크는 온라인 필요 |
| 네트워크 | 정적 자원 외 모델/DB/추적 요청 0; 콘솔 및 네트워크 오류 확인 |
| 보안 | 공개 허용 목록 검사, Private 링크/소스/로그/환경값/학생 데이터 제외, HTML escape 및 안전 URL |
| 배포 | 실제 Pages 설정, 배포 성공, 공개 URL GET, 브라우저 재검증 |

판정: PASS / FAIL / NOT_RUN / HOLD / N/A(근거 필수). 구현 검증, 공개 승인, 원격 배포 검증은 독립 판정한다. 기록에는 릴리스 ID, 테스트 ID, 결과, 실제 증거, 환경, 미해결 위험을 포함한다.

## 11. 보안 및 운영 범위

- Public HTML/JS/JSON/SVG 및 Git 이력 전체는 누구나 읽을 수 있다고 가정한다. 숨김 DOM, 난독화, 브라우저 플래그로 Private 정보를 보호하지 않는다.
- .env, API key, DB 접속 문자열, 토큰, 실제 문서 본문, 실제 사용자 데이터, 운영 로그, 서명 URL, 교수자 전용 상세 함수 맵/소스는 공개 금지.
- 공개용 링크는 HTTPS 및 승인된 공개 목적지만 허용하고 새 창 링크에 rel=noopener noreferrer를 적용한다. 입력값은 textContent 등 안전한 방식으로 렌더링한다.
- GitHub Pages 설정 변경은 기존 사이트 영향 확인 및 권한이 있는 경우에만 수행한다. Pages 접근이 불가능하면 저장소 파일 등록과 실제 웹 배포를 구분해 보고한다.
- 이 도구의 개발·배포는 실제 RAG 서비스 배포, LIVE 활성화, DB 수정, 운영 비용 발생에 대한 승인이 아니다.

## 12. 최종 산출물 및 완료 정의

Chapter 02 공개 페이지, 독립 HTML, 공통 엔진, 공개 승인 데이터, Chapter 링크 목록, 변경 기록, 실행 및 검증 가이드, 테스트 결과, 보안 검증 결과, 실제 공개 URL을 제공한다. 최종 공개 전에 코드 기반 매핑 검증과 독립 브라우저 검수, 공개 범위 확인이 필요하다.

이번 문서 등록은 STEP 00의 계획 수립 산출물이며 실제 UI 구현, 후속 Chapter 데이터 생성, 기존 강의자료 수정, GitHub Pages 설정 및 서비스 배포는 포함하지 않는다.
