# 해커톤 제출 경로(심화·선택): 직접 만든 경로 A → 라이브러리 경로 B

이 문서는 **선택 과정**이다. 1교시에 PDF 로딩·청킹·색인·검색을 직접 만들어 본 뒤(경로 A),
같은 일을 LangChain·LangGraph 부품으로 다시 조립하는 방법(경로 B)과 기존 Deep Agents 구성이 어디에 들어맞는지를 정리한다.
경로 A 코드는 그대로 두고, 경로 B는 새 파일로만 추가되어 있다.

| 위치 | 내용 |
|---|---|
| `backend/app/hackathon/lc_ingest.py` | PyPDFLoader + RecursiveCharacterTextSplitter, 경로 A·B 비교(`compare_paths`) |
| `backend/app/hackathon/ingest_graph.py` | 색인 LangGraph(품질 검사 → 로더 재시도 → 청킹 → 검증 → 사람 검토 → 색인) |
| `backend/app/hackathon/query_graph.py` | 질의응답 LangGraph(검색 → 재질의 → 근거 검증 → 답변 → 인용 검증 → ANSWER/HOLD) |
| `backend/app/hackathon/deep_agents_map.py` | 기존 Deep Agent 구성과의 대응(`describe_existing_agent()`) |
| `backend/app/cli/hackathon.py`, `scripts/hackathon.ps1` | 확인 도구(마지막 줄 `HACKATHON: PASS/FAIL`) |
| `backend/tests/test_adv_hackathon.py` | 자동 검사(키·외부 네트워크 불필요) |

준비: 기본 실습 패키지에는 `langchain-community`·`langchain-text-splitters`가 없다. 경로 B를 쓰기 전에 한 번 설치한다.

```powershell
.\.venv\Scripts\python -m pip install -r backend\requirements-advanced.txt
```

설치하지 않고 실행하면 `HACKATHON: FAIL — 심화(해커톤) 경로 B에는 langchain-community·langchain-text-splitters가 필요합니다 …`로 설치 명령을 안내한다.

## 1. 공식 요건과 과정 권장 사항은 다르다

| 구분 | 내용 |
|---|---|
| 공식 해커톤 요건 | **제출 시점의 공식 대회 공지에서 직접 확인한다.** 이 문서는 요건을 정하지 않으며, 여기 적힌 어떤 항목도 공식 요건이 아니다. 제출 형식·마감·사용 가능 도구·데이터 이용 조건·심사 기준은 주최 측 공지가 기준이다. |
| 과정 권장 | 아래 내용(경로 A로 원리 이해 → 경로 B로 교체, 같은 정책 유지, 근거 없으면 HOLD, 인용 검증, 사람 승인, 측정 숫자로 설명)은 이 과정의 권장 사항이다. 제공받은 코드와 직접 만든 코드는 구분해 적는다(README 8절). |

## 2. 경로 A(학습) vs 경로 B(제출) 비교

| 단계 | 경로 A: 직접 구현(1교시 TODO) | 경로 B: 라이브러리 | 같게 유지한 것 / 다른 점 |
|---|---|---|---|
| PDF 로딩 | `pypdf.PdfReader` 쪽마다 `extract_text()` (`indexing/loader.py`) | `langchain_community` `PyPDFLoader` (내부도 pypdf) | 같은 정규화·개인정보 가림·`MIN_PAGE_CHARS=30` 정책. PyPDFLoader의 `metadata["page"]`는 **0부터** → +1 해서 1부터로 바꾼다 |
| 손상 쪽 | 쪽마다 try/except → `error_pages` 기록 후 계속 | PyPDFLoader는 쪽 단위 예외 처리가 **없다**: `load()`는 문서 전체 실패, `lazy_load()`는 그 쪽 전까지만 내보내고 멈춤 | 경로 B는 멈춘 쪽을 `error_pages`에 기록하고 남은 쪽을 pypdf로 쪽마다 추출해 잇는다(`notes`에 기록) |
| 청킹 | 문단 → 문장 → 고정 길이, 800자/겹침 120자, 쪽 경계 유지 (`indexing/chunker.py`) | `RecursiveCharacterTextSplitter(chunk_size=800, chunk_overlap=120, separators=["\n\n", "\n", ". ", "다. ", " ", ""])`를 쪽마다 적용 | 쪽을 넘지 않는다(인용이 정확한 쪽을 가리키게). 구분자 우선순위와 겹침 방식이 달라 경계가 달라진다(4절 측정) |
| chunk_id | `D05-p001-c00` | `D05-p001-l00` | 표식(c/l)이 달라 경로 B가 경로 A의 아이디를 덮어쓰지 않는다. `content_hash`(sha256)는 같은 함수 |
| 임베딩 | OpenAI 클라이언트 직접 호출(`indexing/embedder.py`, 배치·재시도·벡터 검증) | `langchain_openai.OpenAIEmbeddings`로 바꿀 수 있다 | 같은 모델(`text-embedding-3-small`)·같은 차원(1536)이면 두 방식의 벡터는 서로 바꿔 써도 된다. 벡터 검증(차원·NaN·0벡터)과 사용량 기록은 직접 붙여야 한다 |
| 벡터 저장소 | pgvector 테이블·SQL 직접 작성(`chunks`, `<=>` cosine, HNSW, `retired_at`) | `langchain-postgres`의 `PGVector` | **이 Kit에는 설치·검증되어 있지 않다.** 5절의 장단점 참고. 경로 B 그래프는 기존 `indexer.store_chunks`를 그대로 쓴다 |
| 흐름 제어 | 함수 호출 순서(`index_documents`), 서버 규칙(`decisions.py`) | LangGraph `StateGraph`(조건 분기, 재시도, `interrupt_before`, checkpointer) | 근거 없으면 HOLD, 검색되지 않은 인용이면 HOLD 원칙은 같다 |
| 에이전트 | Deep Agents Coordinator + Subagent 2개 + HITL + PostgresSaver | 새로 만들지 않는다 | 7절 대응표 |

### 임베딩을 바꿔도 되는가, 청킹을 바꾸면 무엇이 바뀌는가

- 임베딩 호출 방식만 바꾸는 경우(직접 호출 ↔ `OpenAIEmbeddings`): 모델과 차원(1536)이 같으면 이미 저장된 벡터와 새 질의 벡터를 섞어 써도 된다. 재색인이 필요 없다.
- 청크 경계를 바꾸는 경우(경로 A ↔ 경로 B 청커): **재색인이 필요하다.** chunk_id가 `-c`에서 `-l`로 모두 바뀌고, 텍스트가 같은 청크도 아이디가 다르므로 색인기의 "같은 (chunk_id, content_hash)면 임베딩 생략" 규칙에 걸리지 않아 **전부 다시 임베딩한다**(비용 발생).
- 과거 실행의 인용: 이전 실행 보고서의 `[[D05-p001-c00]]`과 `evidence` 테이블은 옛 아이디를 가리킨다. 색인기는 새 목록에 없는 청크 중
  - 어떤 실행의 근거로도 쓰이지 않은 것은 **삭제**하고,
  - 근거로 참조된 것은 지우지 않고 `retired_at`을 찍고 임베딩을 비워 **검색에서만 뺀다**(은퇴). `content_hash`에 `retired:` 표식을 붙여 같은 텍스트의 새 청크와 UNIQUE 충돌이 나지 않게 한다.
  - 그래서 옛 보고서의 인용은 원문을 계속 열람할 수 있지만, 새 검색 결과에는 나오지 않는다. 새 실행은 새 아이디만 인용한다.
- 자동 검사 `test_ingest_graph_real_index_switch_a_to_b_replaces_chunk_ids`가 이 과정을 시험 DB에서 확인한다(경로 A로 색인 → 경로 B로 재색인 → `-c` 삭제, `-l`만 남음, 전부 재임베딩).

## 3. LangGraph 흐름

### 색인 그래프(`ingest_graph.py`)

```mermaid
flowchart LR
  S([시작]) --> L[load<br/>로더 b=PyPDFLoader / a=PdfReader]
  L --> Q{quality_check<br/>텍스트 쪽 비율·오류 쪽·개인정보·글자 수}
  Q -- 통과 --> C[chunk<br/>청커 a 또는 b]
  Q -- 실패, 1회차 --> SW[switch_loader<br/>다른 로더로 1회 재시도] --> L
  Q -- 실패, 2회차 --> RP([review_pending<br/>색인하지 않음])
  C --> V{validate_chunks<br/>아이디 유일·쪽 범위·빈 청크·hash}
  V -- 이상 --> X([INVALID_CHUNKS])
  V -- 정상·품질 경계 --> H[[human_review<br/>interrupt_before 여기서 멈춤]]
  V -- 정상 --> I[index<br/>기본 dry-run]
  H -- approve --> I
  H -- reject / 결정 없음 --> R([REVIEW_REJECTED / PENDING])
  I --> E([DRY_RUN / INDEXED])
```

- 품질 기준: 텍스트 있는 쪽 비율 0.5 미만이거나 텍스트 쪽이 0이거나 파일을 못 열면 실패. 통과했더라도 오류 쪽이 있거나 비율이 0.8 미만이면 **경계** → `human_review` 앞에서 멈춘다.
- 멈춘 상태는 checkpointer(기본 `InMemorySaver`, `checkpointer="postgres"`면 기존 `PostgresSaver`, 스키마 `ss01_checkpoints`)에 저장된다. 사람이 `graph.update_state(config, {"review_decision": "approve"})` 후 `graph.invoke(None, config)`로 재개한다(`ingest_graph.resume`). 자동 검사는 **다른 그래프 인스턴스**에서 같은 thread_id로 재개해(재시작한 프로세스와 같은 상황) InMemorySaver·PostgresSaver 둘 다 확인한다.
- `index`는 기본 dry-run(임베딩·DB 쓰기 없음). dry-run이 아니면 주입한 embedder로 임베딩하고 `indexer.store_chunks`(TODO 1-4)로 저장하며, 삭제·은퇴 규칙은 `indexer.index_documents`와 같다.
- 상태의 `branch` 목록에 모든 분기 이유가 남는다(CLI가 그대로 출력).

### 질의응답 그래프(`query_graph.py`)

```mermaid
flowchart LR
  S([질문]) --> R[retrieve<br/>검색기 주입]
  R -- 0건, 1회차 --> F[reformulate<br/>사건 키워드·조사 제거] --> R
  R --> V{verify_evidence<br/>MIN_SCORE 0.45·핵심어 포함 비율}
  V -- 근거 0건 --> H1([HOLD NO_EVIDENCE])
  V -- 핵심어 미포함 --> H2([HOLD INSUFFICIENT_EVIDENCE])
  V -- 통과 --> A[answer<br/>오프라인 템플릿 / Live ChatOpenAI]
  A --> C{validate_citations<br/>모든 인용이 이번 검색 결과에 있나}
  C -- 없는 인용 / 인용 없음 --> H3([HOLD CITATION_INVALID])
  C -- 정상 --> OK([ANSWER])
```

- 오프라인: `KeywordRetriever`(DB 키워드 검색, 임베딩 없음) + `template_answer`(검색된 원문을 그대로 옮기고 `[[chunk_id]]`를 붙인다. 새 내용을 만들지 않는다).
- Live: `Retriever`(pgvector) + `make_chat_answerer()`(ChatOpenAI). 비용이 들고 자동 검사에서는 실행하지 않는다.
- 답변을 만드는 모델이 무엇이든 `validate_citations` 노드가 인용을 검사하므로, 지어낸 출처는 HOLD가 된다(서버 규칙 `decisions.py`와 같은 원칙).

## 4. 측정: 실습용 7개 문서에서 경로 A와 B의 차이

`.\scripts\hackathon.ps1 -Compare sample`로 측정했다(키·DB 불필요, 오프라인). **어느 쪽이 낫다는 판정이 아니라 차이**다.

| 문서 | 쪽 | 청크 A | 청크 B | 같은 텍스트 청크 (합집합 대비) | 한쪽에만 있는 경계 A / B | 문장 중간 시작 A / B | 겹침 글자 합 A / B | 최대 길이 A / B |
|---|---|---|---|---|---|---|---|---|
| D05 | 4 | 5 | 5 | 3 (0.429) | 1 / 1 | 1 / 1 | 120 / 95 | 725 / 784 |
| D06 | 8 | 8 | 8 | 8 (1.0) | 0 / 0 | 0 / 0 | 0 / 0 | 686 / 686 |
| D08 | 2 | 6 | 4 | 0 (0.0) | 4 / 2 | 2 / 2 | 240 / 227 | 800 / 799 |
| D12 | 4 | 5 | 5 | 3 (0.429) | 1 / 1 | 1 / 1 | 120 / 96 | 690 / 766 |
| D13 | 6 | 6 | 6 | 6 (1.0) | 0 / 0 | 0 / 0 | 0 / 0 | 736 / 736 |
| D15 | 2 | 2 | 2 | 2 (1.0) | 0 / 0 | 0 / 0 | 0 / 0 | 695 / 695 |
| D17 | 2 | 3 | 3 | 1 (0.2) | 1 / 1 | 1 / 1 | 120 / 116 | 781 / 725 |
| 합계 | 28 | 35 | 33 | 23 | | | | |

관찰
- 7개 문서 모두 두 로더의 **쪽 본문이 같았다**(28쪽 중 28쪽). 빈 쪽·오류 쪽·개인정보 가림 건수도 같았다(모두 0). PyPDFLoader도 내부에서 pypdf를 쓰기 때문이다. 차이는 전부 청커에서 나온다.
- 한 쪽이 800자 이하인 쪽은 두 경로 모두 쪽 전체가 청크 1개라 결과가 같다(D06·D13·D15).
- 긴 쪽에서 경로 A는 정확히 120자를 겹치고(앞 청크 끝 120자를 다음 청크 앞에 붙임), 경로 B는 구분자 단위로 겹치므로 120자 이하에서 달라진다(95·96·116 등).
- D08(사고사례 목록 형식, 쪽당 약 900~980자)은 빈 줄도 마침표(". ")도 없다. 경로 A는 쪽 전체가 한 문단이라 문장 분리 규칙(다·요 뒤 공백)과 고정 길이(800자) 자르기로 쪽당 3개, 경로 B는 줄바꿈(`\n`) 단위로 묶어 쪽당 2개가 되어 6 vs 4로 달라졌다.
- "문장 중간 시작"은 청크 시작 직전 글자가 `.!?。다요`가 아닌 경우를 센 어림값이다. 표·목록 형식 PDF는 마침표가 거의 없어 두 경로 모두 대부분의 경계가 이 기준으로는 "문장 중간"이다.
- 구분자 목록의 `"다. "`는 `". "`를 포함하므로, `". "`가 있는 본문에서는 먼저 쓰이지 않는다. 순서를 바꿔 보고 같은 명령으로 차이를 측정해 보는 것이 좋은 실험이다.

## 5. 벡터 저장소: 직접 SQL vs `langchain-postgres`

`langchain-postgres`(`PGVector`)는 **이 Kit에 설치되어 있지 않고 검증하지 않았다.** 바꾸려면 아래를 비교해 결정한다.

| 항목 | 지금(직접 SQL, `chunks` 테이블) | `PGVector`(라이브러리 테이블) |
|---|---|---|
| 스키마 | 우리 스키마: `chunk_id` 기본키, `document_id`·`page`·`ordinal` 열, `UNIQUE(document_id, content_hash)`, `retired_at` | 라이브러리가 정한 컬렉션·임베딩 테이블, 메타데이터는 JSON |
| 아이디 | 인용 형식(`D05-p001-c00`)을 기본키로 사용 → 서버 인용 검증과 바로 연결 | 문서 아이디를 넘길 수 있지만 인용 검증·`evidence` 외래키와 연결은 직접 맞춰야 함 |
| 증분·은퇴 | 같은 내용 임베딩 생략, 근거로 쓰인 청크 은퇴(삭제하지 않음) | 직접 구현해야 함(삭제는 쉬우나 "근거로 쓰인 것은 은퇴" 규칙은 없음) |
| 검색 | `<=>` cosine + HNSW + `MIN_SCORE` 하한 + 문서·분류 필터 SQL | 메서드 한 줄로 유사도 검색, 필터는 메타데이터 조건 |
| 장점 | 감사·재현·인용 검증에 필요한 열을 모두 통제 | 코드가 짧다, 다른 LangChain 부품과 바로 연결 |
| 비용 | SQL을 직접 관리 | 기존 데이터 이전, 인용·근거 테이블과의 연결 재설계 |

## 6. 누적 아키텍처

```mermaid
flowchart TB
  subgraph Ingest["색인(오프라인 준비)"]
    P[공공 PDF] --> LD[load<br/>A: PdfReader / B: PyPDFLoader<br/>정규화·개인정보 가림·짧은 쪽 제외]
    LD --> QC{quality_check<br/>로더 비교·재시도}
    QC --> TF[표·그림 추출 + 검증<br/>※ 확장 지점]
    TF --> CK[chunk<br/>A: 직접 chunker / B: RecursiveCharacterTextSplitter]
    CK --> VC{validate_chunks}
    VC --> HR[[human_review<br/>경계 품질일 때]]
    VC --> IX[(pgvector chunks<br/>증분·은퇴)]
    HR --> IX
  end
  subgraph Query["질의·판단(실행)"]
    EV[이벤트/질문] --> RT[retrieve<br/>research-analyst Subagent]
    RT --> VE{verify_evidence}
    VE -->|근거 없음| HOLD([HOLD])
    VE --> DC[decide<br/>Coordinator 제안 → decisions.finalize 서버 확정]
    DC -->|인용 이상| HOLD
    DC --> RP[report<br/>인용·법령 표기 검증]
    RP --> HITL[[HITL 승인<br/>send_review_request interrupt_on]]
    HITL --> OUT([발송 기록 outbox])
  end
  IX --> RT
  CP[(PostgresSaver<br/>ss01_checkpoints)] -.재개.- HITL
  CP -.재개.- HR
```

확장 지점(색인 그래프에는 아직 연결하지 않았다. 연결한다면 여기 붙인다)
- **표 구조 검증**: `quality_check`와 `chunk` 사이 노드. 심화 모듈 `indexing/tables.py`(표 추출 → 구조 검증 → 행 단위 청크, pdfplumber 필요)를 이 노드에서 부르고, 검증을 통과하지 못한 표는 일반 텍스트로 두거나 `human_review`로 보낸다. 표 청크도 쪽 경계와 chunk_id 규칙을 따른다.
- **그림 설명 검증**: 같은 위치. 심화 모듈 `indexing/figures.py`(그림 추출 → 캡션 연결 → 사람이 검토한 설명 → 청크)를 부른다. 모델이 만든 설명은 원문 텍스트와 구분해 표시하고, 근거로 인용할 때 원문과 섞지 않는다.
- **로더 비교**: `compare_paths`/`-Compare`를 색인 전에 돌려 쪽 본문·빈 쪽·오류 쪽 차이를 확인하고, `quality_check`의 로더 재시도(B → A)로 자동 대체한다.

## 7. 기존 Deep Agents 구성과의 대응

새 Deep Agent를 만들지 않는다. `.\scripts\hackathon.ps1 -DescribeAgent`가 `builder.py` 상수를 읽어 보여 준다.

| 경로 B | 기존 Deep Agents(builder.py·runs.py) |
|---|---|
| 그래프 노드 순서 | `write_todos` 계획(TodoListMiddleware) — 모델이 순서를 정하고 진행 상태를 남김 |
| `retrieve` 노드 | research-analyst Subagent의 `search_safety_documents` |
| 노드 사이 State | 작업공간 파일시스템(FilesystemBackend: `/research.md`, `/evidence.json`, `/analysis.md`) |
| 노드 분리 | `task` Tool → Subagent 위임(research-analyst, safety-analyst) |
| `verify_evidence`·`validate_citations` | 서버 확정 규칙 `decisions.finalize` |
| `interrupt_before=["human_review"]` | `interrupt_on={"send_review_request": approve/reject}` |
| checkpointer | `PostgresSaver`(스키마 `ss01_checkpoints`, thread_id = run_id) |

경로 B는 "순서가 정해진 파이프라인", Coordinator는 "모델이 순서를 정하는 에이전트"다. 둘 다 LangGraph 그래프다.
제출 프로젝트에 경로 B를 붙일 때 변경이 가장 적은 방법은 Deep Agent의 Tool 안에서 경로 B 함수를 쓰는 것이다
(예: 검색 Tool이 `query_graph`의 검색·근거 검증을 사용). Coordinator·Subagent·HITL·Checkpointer는 그대로 둔다.

## 8. 전환 순서(권장)

1. 경로 A의 TODO 1-1~1-5를 완성하고 `.\scripts\check-step.ps1 -Step 1`이 PASS인지 확인한다.
2. `pip install -r backend\requirements-advanced.txt`로 심화 패키지를 설치한다.
3. `-Compare sample`로 두 경로의 차이를 숫자로 확인한다(키·DB 불필요).
4. `-Ingest <문서> -Path b`(dry-run)로 색인 그래프의 분기 기록을 확인한다.
5. `-Ask "…" -Offline`으로 질의 그래프의 ANSWER/HOLD 분기를 확인한다.
6. 경로 B로 실제 재색인할지 결정한다. 하면 비용이 들고 chunk_id가 바뀐다(2절). 결정하면 `-Ingest <문서> -Path b -Index`.
7. 필요할 때만 Deep Agent의 Tool이 경로 B 함수를 쓰도록 연결하고, 전체 자동 검사(`pytest`)를 다시 돌린다.

## 9. 실행 명령과 기대 출력

아래 출력은 실제 실행에서 옮겼다(문서 순서·숫자는 같은 PDF·같은 버전 기준).

```powershell
.\scripts\hackathon.ps1 -Compare D05
```
```text
== D05  쪽 4 (텍스트 쪽 A 4 / B 4, 쪽 본문 동일 4), 빈 쪽 A [] / B [], 오류 쪽 A 0 / B 0, 개인정보 가림 A 없음 / B 없음
   청크 수 A 5 / B 5, 평균 길이 A 592.8 / B 587.2, 최대 A 725 / B 784
   같은 텍스트 청크 3개(합집합 대비 0.429), 시작 위치가 한쪽에만 있는 경계 A 1 / B 1
   문장 중간 시작 청크 A 1 / B 1, 겹침 글자 합 A 120 / B 95
   경계 예시 p.3: …망의하부는바닥면에서충분한높이로설치 | 2|안전대부착설비설치및안전대착용-지붕구조에맞… (문장 중간)
== 합계 1개 문서: 청크 A 5 / B 5, 같은 텍스트 청크 3개
HACKATHON: PASS — compare-chunks 1개 문서 비교(어느 쪽이 낫다는 판정이 아니라 차이 측정)
```

```powershell
.\scripts\hackathon.ps1 -Ingest D05 -Path b        # 기본 dry-run
```
```text
== D05 (청커 b, 시작 로더 b) 상태 DRY_RUN
   - load:b(시도 1) 텍스트 쪽 4/4
   - quality:통과
   - chunk:b 청크 5개
   - validate:정상
   - index:dry-run(임베딩·DB 쓰기 없음) 저장 예정 5개
   chunk_id 예: D05-p001-l00, D05-p002-l00, D05-p003-l00
HACKATHON: PASS — ingest dry-run(임베딩·DB 쓰기 없음) 1개 문서, 청커 b
```

```powershell
.\scripts\hackathon.ps1 -Ask "비계 작업발판 단부 추락을 막으려면 무엇을 확인해야 하나요?" -Offline
```
```text
== 모드: 오프라인(키워드 검색 + 원문 인용 템플릿)
== 분기 기록
   - retrieve(시도 1) '비계 작업발판 단부 추락을 막으려면 무엇을 확인해야 하나요?' → 4건
   - verify:근거 4건, 핵심어 포함 0.75
   - answer:523자
   - validate_citations:인용 3개 확인 → ANSWER
== 근거: F01-p001-c00, F01-p001-c01, F01-p002-c00, F02-p001-c00
…
== 판단: ANSWER (CITED) — 인용 3개 모두 이번 검색 결과에 있음
HACKATHON: PASS — ask 그래프 정상 종료, 판단 ANSWER(CITED)
```

관련 없는 질문(오프라인 합성 코퍼스에는 크레인 자료가 없다):
```text
.\scripts\hackathon.ps1 -Ask "타워크레인 정격하중 표시 기준은?" -Offline
   - verify:핵심어 포함 0.0 < 0.2 → HOLD(INSUFFICIENT_EVIDENCE)
HACKATHON: PASS — ask 그래프 정상 종료, 판단 HOLD(INSUFFICIENT_EVIDENCE)
```
(`HACKATHON: PASS`는 그래프가 ANSWER 또는 HOLD로 정상 종료했다는 뜻이다. HOLD는 근거가 부족할 때의 올바른 결과다.)

```powershell
.\scripts\hackathon.ps1 -DescribeAgent
```
```text
   HITL Tool: send_review_request (Coordinator에 있음)
   제외한 built-in: delete, execute, glob, grep
HACKATHON: PASS — describe-agent Subagent 2개, HITL send_review_request
```

자동 검사(키 불필요, 시험 DB 사용):
```powershell
cd backend; ..\.venv\Scripts\python -m pytest -q tests\test_adv_hackathon.py
```
경로 A TODO(1-1·1-2·1-4)가 미완성이면 그 함수를 쓰는 검사는 결과 표에 `TODO`로 표시된다.

## 10. 제출 데모 체크리스트(과정 권장)

- [ ] 공식 대회 공지에서 제출 요건을 확인하고, 이 체크리스트와 다른 점을 적어 두었다.
- [ ] 제공받은 코드와 직접 만든 코드(경로 A TODO, 경로 B 변경 사항)를 구분해 적었다.
- [ ] `-Compare sample` 결과 표(청크 수·같은 텍스트 비율·경계 차이)를 근거로 어느 경로를 쓰는지 설명했다.
- [ ] 경로를 바꿨다면 재색인했고, chunk_id가 바뀌어 옛 인용이 은퇴 청크를 가리킨다는 점을 설명할 수 있다.
- [ ] 색인 그래프의 분기 기록(품질 통과/재시도/검토 대기)을 한 번 이상 보여 줄 수 있다.
- [ ] 근거 있는 질문 → ANSWER(인용 검증), 근거 없는 질문 → HOLD 두 경우를 시연할 수 있다.
- [ ] 사람 승인(HITL) 없이는 외부 발송이 일어나지 않음을 보여 줄 수 있다.
- [ ] 비용이 드는 명령(`-Index`, Live `-Ask`)과 키 없이 되는 명령을 구분해 안내했다.
- [ ] 키·비밀번호·원문 PDF를 저장소나 발표 자료에 넣지 않았다.
- [ ] 전체 자동 검사(`pytest`) 결과를 첨부했다.

## 11. 검증하지 않은 것

- Live 경로(`-Ask` without `-Offline`의 ChatOpenAI 답변, `-Ingest -Index`의 실제 임베딩): 코드는 있지만 자동 검사에서 실행하지 않았다(비용). 실제 색인 규칙은 가짜 임베딩으로 시험 DB에서 확인했다.
- `langchain-postgres`(`PGVector`), `OpenAIEmbeddings`로의 교체: 설치·검증하지 않았다(비교표만 제공).
- 표·그림 모듈과 색인 그래프의 연결: 연결 위치만 표시했다(각 모듈 자체의 검사는 해당 모듈 문서·검사를 따른다).
- 이미지 전용(스캔) PDF: 두 경로 모두 텍스트를 얻지 못해 빈 쪽으로 처리된다. OCR은 다루지 않는다.
