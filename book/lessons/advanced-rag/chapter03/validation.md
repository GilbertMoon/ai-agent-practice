# Lesson 18 실습 결과 기록 (학생용)

[chapter03.md](chapter03.md)의 18.10과 같은 표다. 이 파일을 개인 기록용으로 복사해서 작성한다. 비밀키, 연결 문자열, 실제 문서 본문, 모델 원문 응답은 기록하거나 제출하지 않는다.

환경: 개인 Fork · 커밋 SHA · Python 경로 · langchain-core·langchain-text-splitters 버전 · 실행 일시

| ID | 작업 | 실제 결과 요약 | 예상과 일치 | 외부 호출 · DB 쓰기 | 판정 |
|---|---|---|---|---|---|
| S01 | 환경 확인 | | | 0 · 0 | NOT_RUN |
| S02 | 합성 Document 로딩 | | | 0 · 0 | NOT_RUN |
| S03 | 페이지 Document와 metadata | | | 0 · 0 | NOT_RUN |
| S04 | metadata 보기 | | | 0 · 0 | NOT_RUN |
| B1 | 공식 PDF 파서 비교 | | | 0 · 0 | NOT_RUN |
| S05 | Splitter 실행 | | | 0 · 0 | NOT_RUN |
| S06 | 크기·겹침과 의도된 오류 | | | 0 · 0 | NOT_RUN |
| S07 | 고정 창 vs RCTS | | | 0 · 0 | NOT_RUN |
| S08 | 분할 설정 비교·실제 PDF 표 | | | 0 · 0 | NOT_RUN |
| S09 | chunk_id·판 구분 | | | 0 · 0 | NOT_RUN |
| B2 | 공식 PDF 청킹 비교 | | | 0 · 0 | NOT_RUN |
| S10 | Embedding | | | 0 · 0 | NOT_RUN |
| S11 | Vector Store 저장·검색 | | | 0 · 0 | NOT_RUN |
| S12 | 적재와 중복 방지 | | | 0 · 0 | NOT_RUN |
| S13 | 판 교체 | | | 0 · 0 | NOT_RUN |
| S14 | BaseRetriever.invoke() | | | 0 · 0 | NOT_RUN |
| S15 | VectorStoreRetriever 비교 | | | 0 · 0 | NOT_RUN |
| S16 | Context 정책 비교 | | | 0 · 0 | NOT_RUN |
| S17 | LCEL 답변과 인용 | | | 0 · 0 | NOT_RUN |
| S18 | UNKNOWN_SOURCE·OUTPUT_INVALID·Context 밖 후보 인용 | | | 0 · 0 | NOT_RUN |
| S19 | 근거 부족 보류 | | | 0 · 0 | NOT_RUN |
| S20 | 대표 사례·공통 평가 | | | 0 · 0 | NOT_RUN |
| S21 | 자동 테스트 31·15·pytest | | | 0 · 0 | NOT_RUN |
| B3 | MOCK API 회귀 | | | MOCK · 0 | NOT_RUN |
| B4 | 개인 DB 읽기 전용 확인 | | | DB 읽기 · 0 | NOT_RUN |
| B5 | 개인 Preview MOCK 확인 | | | MOCK · 0 | NOT_RUN |
| B6 | 증분 인덱싱 판단 | | | 0 · 0 | NOT_RUN |
| Q | 이해도 평가 1~10 | | | — | NOT_RUN |

판정은 PASS·FAIL·HOLD·NOT_RUN만 쓴다. 예상 출력을 복사한 것은 실행 증거가 아니다. 합성(FIXTURE) 결과를 실제 RAG 정확도로 해석하지 않는다. 스키마 PASS는 근거 정확성 PASS가 아니다.
