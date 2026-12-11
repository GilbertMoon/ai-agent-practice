# Advanced RAG Chapter 02 — 완료 코드 (읽기용 공개본)

Chapter 02(LangChain · Model / LCEL)의 완료 코드 중 **Architecture Explorer가 함수 단위로 연결하는 파일만** 공개한 읽기용 사본이다.
Explorer의 각 함수 팝업에 있는 "소스 보기" 링크가 이 폴더의 고정 커밋 줄 번호로 연결된다.

- Explorer: `architecture/chapter02/` (GitHub Pages)
- 학생 실습 코드는 `practice/` 아래에 있으며, 이 폴더는 실습 코드를 대체하지 않는다.

## 포함 파일

| 파일 | 역할 |
|---|---|
| `src.jsx` | React 화면: 질문 입력, 모드 선택, 답변·근거·검증 표시, 실행 방식 비교 |
| `api/index.py` | FastAPI: `POST /api/query`, `POST /api/lab/modes`, 입력 검증, LIVE 승인·한도, 오류 응답 |
| `chains/prompts.py` | ChatPromptTemplate |
| `chains/models.py` | Chat Model 선택 (MOCK/FIXTURE/LIVE), 콜백 기록 |
| `chains/output_parser.py` | PydanticOutputParser 구조화 출력·출처 검증 |
| `chains/rag_chain.py` | LCEL 체인 조립 (prompt → model → parser) |
| `chains/adapters.py` | 검색 결과 → 프롬프트 입력 변환 |
| `chains/lab.py` | invoke / batch / ainvoke / stream 비교 실습 |
| `retrieval/retriever.py` | Chapter 01 Top-4 검색 (MOCK·FIXTURE·LIVE 분기) |
| `database/connection.py` | Supabase PostgreSQL 읽기 전용 연결·신원 확인 |
| `scripts/trace_synthetic.py` | 승인된 합성 입력으로만 LangSmith Trace를 남기는 선택 실습 |

## 주의

- **부분 공개본이다.** 패키지 파일(`__init__.py`), 의존성 목록, 테스트, 배포 설정은 포함하지 않으므로 이 폴더만으로는 실행되지 않는다.
- 비밀값은 코드에 없다. API 키·DB 접속 정보는 실행 환경 변수로만 주입하며 이 저장소에 포함하지 않는다.
- 기본 실행 모드는 외부 호출이 없는 MOCK/FIXTURE이며, LIVE(실제 모델·Embedding·DB 호출)는 별도 승인과 한도 설정이 있어야만 동작한다.
- 운영 검증(원격 CI, 클라우드 LIVE)은 아직 수행되지 않았다(NOT_VERIFIED).
