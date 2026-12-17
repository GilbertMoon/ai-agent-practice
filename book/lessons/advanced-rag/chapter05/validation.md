# Chapter 05 실습 검증 기록 양식 (v0.7)

개인 기록 파일(예: `$HOME\ch05-work\ch05_record.md`)에 복사해 쓴다. 판정은 PASS·FAIL·HOLD·NOT_RUN 중 하나다. 비밀키, 연결 문자열, 실제 문서 본문, Preview 주소는 적지 않는다.

먼저 적을 것: Fork 커밋 SHA, Python 경로, langgraph 버전(1.2.25), 실행 일시.

| ID | 작업 | 실제 결과 요약 | 예상과 일치 | 판정 |
|---|---|---|---|---|
| S01 | 환경 | | | NOT_RUN |
| S01-A | 그래프 실습 파일 만들기 | | | NOT_RUN |
| S02 | 직접 실행과 Graph 비교 | | | NOT_RUN |
| S03 | State 스키마 | | | NOT_RUN |
| S04 | Reducer | | | NOT_RUN |
| S05 | Node 구성 | | | NOT_RUN |
| S06 | Edge | | | NOT_RUN |
| S07 | compile·invoke | | | NOT_RUN |
| S08 | 잘못된 입력 | | | NOT_RUN |
| S08-A | Indexing Graph | | | NOT_RUN |
| S09 | 검색 Node | | | NOT_RUN |
| S10 | 생성 Node | | | NOT_RUN |
| S11 | 검증·복합 질문 | | | NOT_RUN |
| S12 | 비지원 표현 | | | NOT_RUN |
| S12-A | 근거 상태·Citation Guard | | | NOT_RUN |
| S13 | stream | | | NOT_RUN |
| S14 | 실패 주입 | | | NOT_RUN |
| S14-A | Failure Matrix | | | NOT_RUN |
| S15 | 평가·자동 테스트 14개 | | | NOT_RUN |
| S15-A | 동등성·실행 시간 | | | NOT_RUN |
| S15-B | Mutation Testing | | | NOT_RUN |
| D1 | 전략 선택 | | | NOT_RUN |
| S16 | Starter Kit 회귀 | | | NOT_RUN |
| B1 | LangSmith 합성 Trace | | | HOLD |
| B2 | Vercel Preview | | | HOLD |
| P1~P6 | 필수 과제 | | | NOT_RUN |
| E1~E3 | 확장 과제 | | | NOT_RUN |
| Q | 이해도 평가 1~12 | | | NOT_RUN |

합성 결과를 실제 RAG 정확도로 해석하지 않는다.
