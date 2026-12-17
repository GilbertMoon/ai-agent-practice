# Advanced RAG Chapter 03 — 학생용 실습 예제 (실행 가능, 외부 호출 없음)

Chapter 03(Document · Splitter · Embedding · Vector Store · Retriever · Context · LCEL)의 핵심 동작을
**API Key·인터넷·DB 없이** 직접 실행해 보는 예제다. 강의안 `chapter03.md`의 STEP이 이 폴더의 명령을 순서대로 사용한다.

- Chapter 02의 `completed-examples/advanced-rag/chapter02/`는 **읽기용 부분 공개본**(실행 불가)이다.
  이 폴더는 그와 달리 **직접 실행하는 실습 프로젝트**다(패키지, 테스트 포함).
- `book/lessons/advanced-rag/chapter03/lesson18_lab.py`(PDF Loader·RCTS·InMemoryVectorStore 기초)를 대체하지 않는다.
  이 예제는 lesson18에 없는 부분 — Retriever.invoke, Context 정책, 고정 창 비교, chunk_id, 문서 버전·중복 적재,
  출처 검증과 보류 — 을 다룬다.
- 모든 문서는 **교육용 합성 자료**다. 실제 산업 문서·법령이 아니며 숫자는 가상 기준이다.

## 교수자 Reference 구현과의 대응

| 이 예제 | 교수자 Reference(실제 PDF·Supabase·OpenAI) | 같은 점 / 다른 점 |
|---|---|---|
| `fixtures.py` 합성 페이지 텍스트 | 승인된 실제 PDF → Loader(pypdf / pypdfium2) → 품질 Gate | 결과 모양(페이지별 텍스트 + 출처 metadata)이 같다. PDF 파싱·품질 Gate는 lesson18 `pdf`와 강의 시연으로 본다 |
| `chunking.py` RCTS·chunk_id | RecursiveCharacterTextSplitter, `chunk_id = sha256:h32` | 규칙이 같다. 기본 설정만 합성 문서 길이에 맞춰 200/40(실제는 1000/200) |
| `store.py` 합성 Embedding + InMemoryVectorStore | text-embedding-3-small(1536차원) + Supabase pgvector `match_v2` | 흐름이 같다. 합성 Embedding은 단어·글자 조각 겹침만 반영한다(의미 이해 없음) |
| `store.py` 문서 상태·결과 코드 | PROCESSING / ACTIVE / FAILED / REVOKED, NEW_DOCUMENT / DUPLICATE / VERSION_CHANGE_DEFERRED … | 이름과 기본 규칙이 같다. 설정 불일치(`CONFIG_MISMATCH`)와 재시도·복구(`RETRY`, `TAKEOVER`)는 실제 구현에만 있고, 실제는 DB 함수와 역할 권한으로 강제한다 |
| `retriever.py` `RowsRetriever(BaseRetriever)` | 같은 이름의 Adapter | 같은 구조(검색 함수 주입, rank·similarity·provenance metadata) |
| `context.py` all / dedupe / budget(120자·2건) | 같은 정책·같은 한도 | 같다 |
| `chain.py` LCEL·RagAnswer·출처 검증 | 같은 체인, 같은 비교 기준(Context 근거) | 모델은 합성(fixture / unknown-source / truncated / abstain). 인용 표기 검사는 실제 구현이 더 엄격하다(아래 설명) |

### 출처 검증의 기준과 차이

인용한 출처 ID는 **검색 후보 전체가 아니라 모델에 전달한 Context 근거**와 비교한다. 검색 후보였더라도 Context 정책으로 빠진 출처를 인용하면 `UNKNOWN_SOURCE`다. 이 기준은 두 구현이 같다.

인용 표기 검사는 교수자 Reference가 더 엄격하다. 이 예제는 핵심 규칙만 남긴 교육용 단순화다.

| 답변 본문 | 이 예제 | 교수자 Reference |
|---|---|---|
| 인용 표기 밖에 출처 ID를 그대로 적음 | 검사하지 않아 통과 | `CITATION_CONTRACT` (`BARE_SOURCE_ID`) |
| `[출처: …]`가 맞게 있어도 `(출처: 지침서)`, `source: manual` 같은 다른 표기가 함께 있음 | 검사하지 않아 통과 | `CITATION_CONTRACT` (`MALFORMED_CITATION`) |
| 본문 인용과 `sources` 목록이 다름 | `CITATION_CONTRACT` (`INLINE_SOURCES_MISMATCH`) | `CITATION_CONTRACT` (`INLINE_NOT_IN_SOURCES` 또는 `SOURCES_NOT_CITED_INLINE`) |

## 실행 환경

Chapter 00에서 만든 **Starter Kit 가상환경**(Python 3.12, `requirements-labs.txt` 고정 버전)을 그대로 쓴다.
새 패키지를 설치하지 않는다. 필요한 패키지: langchain-core 1.9.0, langchain-text-splitters 1.2.0, pydantic 2.14.4, numpy 2.5.5.

본인 Fork가 이 폴더를 갖고 있지 않으면 GitHub에서 Fork를 원본과 동기화(Sync fork)한 뒤 `git pull`을 한다.

```powershell
Set-Location '<Fork 경로>\practice\advanced-rag\instructor-starter-kit'
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$OutputEncoding = [System.Text.UTF8Encoding]::new($false)
$env:PYTHONIOENCODING = 'utf-8'
.\.venv\Scripts\Activate.ps1
Set-Location ..\..\..\completed-examples\advanced-rag\chapter03
python -m pip check
python -m unittest discover -s tests -t .
```

예상 결과: `No broken requirements found.` / `Ran 31 tests` / `OK`.
`Ran 27 tests`가 나오면 Fork가 오래된 것이다. Fork를 원본과 동기화한 뒤 다시 실행한다.

`$OutputEncoding`은 BOM 없는 UTF-8로 둔다. BOM이 붙으면 콘솔 설정에 따라 Python 코드를 파이프로 넘기는 명령이 실패할 수 있다.

테스트는 실행 중 네트워크 소켓 생성을 막아 두므로, 외부 호출이 생기면 실패한다.

## 명령 (`python -m ch03_example <명령>`)

모든 명령은 JSON을 출력하고 매번 메모리에서 새로 적재한다(파일·DB에 쓰지 않는다).

| 명령 | 보는 것 | 대표 결과(실제 실행) |
|---|---|---|
| `corpus` | 합성 문서 6개, 쪽 수, 쪽별 글자 수 | HARNESS 3쪽(212·213·203자) 등 |
| `documents --document SYN3-HARNESS` | 페이지 Document의 `page_content`와 `metadata` | page 1~3, sha256·parser·version |
| `split-compare` | 고정 창 vs RCTS(같은 크기·겹침) | HARNESS: 고정 창 6청크(문장 중간 절단 3) vs RCTS 6청크(절단 0) |
| `config-compare` | RCTS 200/40 vs 140/20 | 작은 설정은 청크가 늘고 짧은 꼬리 조각(23·36자)이 생긴다 |
| `chunk-ids` | chunk_id·start_index·splitter_config_id | 같은 텍스트라도 버전이 바뀌면 ID가 바뀐다(`true`) |
| `index` | 1차 적재와 같은 문서 재적재 | 1차 NEW_DOCUMENT ×6(embedding 호출 6), 2차 DUPLICATE ×6(호출 0) |
| `version` | 새 판 적재 → 미룸 → 관리자 REVOKED → 새 판 ACTIVE | VERSION_CHANGE_DEFERRED → NEW_VERSION, 검색은 v2만 |
| `retrieve --question "..."` | `Retriever.invoke()` 결과 Document와 콜백 | 4건, rank 1~4, `invoked: true` |
| `context --question "..."` | all / dedupe / budget 비교 | 죔줄 질문: 4 / 3(DUPLICATE_CONTENT) / 1 |
| `ask --question "..." --policy all --model fixture` | 전체 Query 파이프라인 | 답변 + `[출처: …]`, validation PASS, semantic_grounding NOT_VERIFIED |
| `ask --model unknown-source` | Context 근거에 없는 출처 인용 | 보류, `UNKNOWN_SOURCE` |
| `ask --model truncated` | 잘린 출력 | 보류, `OUTPUT_INVALID` |
| `ask --question "비계 조립 해체 작업 절차는?" --policy budget` | Context가 비는 경우 | 보류, `NO_EVIDENCE`, model_calls 0 |
| `ask --question "내일 서울 날씨는 맑나요?"` | 관련 문서가 없는 질문 | 후보 4건(유사도 낮음), model_calls 1, 보류 |
| `scenarios` | 위 사례 7개 요약 | 표 형태 JSON |

유사도 값은 합성 Embedding으로 계산한 값이다. 실제 Reference의 유사도·답변 결과와 비교하지 않는다.

## 파일

| 파일 | 내용 |
|---|---|
| `ch03_example/fixtures.py` | 합성 문서(페이지 텍스트), 문서 바이트·SHA-256, 새 판 만들기 |
| `ch03_example/chunking.py` | 페이지 Document, RCTS 분할·검사, chunk_id, 고정 창 비교 |
| `ch03_example/store.py` | 합성 Embedding(호출 수 계측), InMemoryVectorStore, 문서 상태·결과 코드, ACTIVE만 검색 |
| `ch03_example/retriever.py` | `RowsRetriever(BaseRetriever)`, 콜백 기록 |
| `ch03_example/context.py` | Context 정책 all / dedupe / budget |
| `ch03_example/chain.py` | Prompt → 모델 → PydanticOutputParser LCEL, 출처 검증, 보류 사유 |
| `ch03_example/pipeline.py` | Query 파이프라인 `ask()`와 대표 사례 |
| `ch03_example/__main__.py` | CLI |
| `tests/test_ch03_example.py` | 명령별 동작과 실패 경로 테스트 27개(네트워크 차단) |
| `tests/test_source_boundary.py` | 출처 경계 테스트 4개(네트워크 차단). 검색 후보였지만 Context에서 빠진 출처를 인용하면 `UNKNOWN_SOURCE`인지 확인한다 |

## 한계

- 합성 Embedding은 의미를 이해하지 않는다. 실제 Embedding 모델과 검색 품질을 비교하는 용도가 아니다.
- 실제 PDF 파싱·품질 Gate·Supabase 권한·실제 LIVE 결과는 강의안의 교수자 시연과 실제 실측 표로 확인한다.
- `semantic_grounding`은 항상 `NOT_VERIFIED`다. 이 코드는 답의 뜻이 근거와 맞는지 검사하지 않는다.
