# My Safety RAG Portfolio

## Chapter 01 — Basic RAG baseline

### 1. 서비스 목적과 대상 사용자

- 산업안전 관련 문서를 기반으로 근거 중심의 질의응답 서비스를 제공한다.
- 산업안전 교육생 및 현장 안전관리자를 대상으로 한다.
- 실제 현장의 안전 판단을 대체하지 않는 교육용 AI 서비스이다.

### 2. 전체 아키텍처와 구현한 빌딩블록

- Frontend: React, Vite
- Backend: Python, FastAPI
- Database: Supabase PostgreSQL, pgvector
- Embedding: OpenAI Embeddings
- LLM: ChatOpenAI
- Workflow: LangGraph
- Observability: LangSmith
- PDF Parsing: pypdfium2

### 3. 직접 수정한 기능 및 파일

- src.jsx: 서비스 제목 개인화
- src.jsx: 배경색 변경
- src.jsx: 검색 후보 문서명 및 페이지 표시
- src.jsx: 검색 결과가 없는 경우 안내 문구 표시
- scripts/ingest.py: 개인 PostgreSQL 스키마 기반 문서 적재 연동
- api/index.py: 개인 PostgreSQL 스키마 기반 벡터 검색 연동

기존 API 계약, 안전 안내 문구, HTTP 상태 표시 및 JSON 출력 기능을 유지하였다.

### 4. 데이터셋 및 모델 설정

- LIVE 데이터: 승인된 산업안전 PDF 1개
- 문서 페이지: 3페이지
- 적재 청크: 3개
- Embedding Model: text-embedding-3-small
- Embedding Dimension: 1536
- LLM Model: gpt-6-luna
- LIVE Top-K: 4
- Fixture Dataset: fixture-v1
- Fixture Top-K: 3

### 5. 실제 측정 지표 및 한계

| 평가 항목 | 결과 |
|---|---|
| LIVE 관련 질문 | PASS |
| LIVE 복합 질문 | PASS |
| LIVE 무관 질문 답변 보류 | PASS |
| LIVE 부분 기준선 | 3/3 PASS |
| Fixture 자동 평가 | 5/5 PASS |
| Fixture 단위 테스트 | 7/7 PASS |
| Fixture 모델 API 호출 | 0회 |
| LangSmith Trace 연동 | PASS |
| Supabase 개인 스키마 적재 및 검색 | PASS |

LIVE 평가는 3개 질문을 사용한 부분 기준선이며 전체 공식 개발셋 평가를 의미하지 않는다.

### 6. 테스트 및 빌드 결과

| 검증 항목 | 결과 |
|---|---|
| React MOCK 질문 응답 | PASS |
| 검색 후보 빈 목록 표시 | PASS |
| LIVE 검색 후보 UI 표시 | NOT_RUN |
| 안전 안내 문구 유지 | PASS |
| HTTP 200 응답 | PASS |
| React Production Build | PASS |
| Vite 빌드 시간 | 504ms |
| 전체 회귀 테스트 | 재검증 필요 |
| 개인 DB 격리 Gate | 미완료 |

### 7. Preview URL

- Local Frontend: http://localhost:5173
- Local Backend: http://127.0.0.1:8000
- Vercel Preview: 배포 후 기록 예정
- 배포 Commit SHA: 기록 예정

### 8. 다음 Chapter에서 개선할 점

- 문서 검색 정확도 향상
- 검색 후보의 관련성과 근거 충분성 평가
- 복합 질문 처리 개선
- 답변 보류 전략 개선
- LangSmith 기반 성능 및 비용 분석
- 전체 회귀 테스트 및 데이터 격리 검증

### 9. 보안 및 데이터 관리

- API Key와 토큰은 환경변수로 관리한다.
- 개인 데이터베이스 계정과 스키마를 사용한다.
- 비밀값, 원본 PDF, 민감 질문 및 보호된 Trace URL은 공개 저장소에 포함하지 않는다.
- 공개 저장소에는 공개 가능한 실습 결과와 요약만 기록한다.