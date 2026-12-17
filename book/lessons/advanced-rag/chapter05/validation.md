# Chapter 05 실습 검증 기록 양식 (v0.7)

개인 기록 파일(예: `$HOME\ch05-work\ch05_record.md`)에 복사해 쓴다. 강의안 20.8의 기록 표와 같은 양식이다. 판정은 PASS·FAIL·HOLD·NOT_RUN·NOT_MEASURED·N/A 중 하나다. 비밀키, 연결 문자열, 실제 문서 본문, Preview 주소는 적지 않는다.

먼저 적을 것: Fork 커밋 SHA, Python 경로, langgraph 버전(1.2.25), 실행 일시.

| ID | 작업 | 실제 결과 요약 | 예상과 일치 | 외부 호출 · DB 쓰기 | 판정 |
|---|---|---|---|---|---|
| S01 | 환경 | | | 0 · 0 | NOT_RUN |
| S01-A | 그래프 실습 파일 만들기 | | | 0 · 0 | NOT_RUN |
| S02 | 직접 실행과 Graph 비교 | | | 0 · 0 | NOT_RUN |
| S03 | State 스키마 | | | 0 · 0 | NOT_RUN |
| S04 | Reducer | | | 0 · 0 | NOT_RUN |
| S05 | Node 구성 | | | 0 · 0 | NOT_RUN |
| S06 | Edge | | | 0 · 0 | NOT_RUN |
| S07 | compile·invoke | | | 0 · 0 | NOT_RUN |
| S08 | 잘못된 입력 | | | 0 · 0 | NOT_RUN |
| S08-A | Indexing Graph | | | 0 · 0 | NOT_RUN |
| S09 | 검색 Node | | | 0 · 0 | NOT_RUN |
| S10 | 생성 Node | | | 0 · 0 | NOT_RUN |
| S11 | 검증·복합 질문 | | | 0 · 0 | NOT_RUN |
| S12 | 비지원 표현 | | | 0 · 0 | NOT_RUN |
| S12-A | 근거 상태·Citation Guard | | | 0 · 0 | NOT_RUN |
| S13 | stream | | | 0 · 0 | NOT_RUN |
| S14 | 실패 주입 | | | 0 · 0 | NOT_RUN |
| S14-A | Failure Matrix | | | 0 · 0 | NOT_RUN |
| S15 | 평가·자동 테스트 14개 | | | 0 · 0 | NOT_RUN |
| S15-A | 동등성·실행 시간 | | | 0 · 0 | NOT_RUN |
| S15-B | Mutation Testing | | | 0 · 0 | NOT_RUN |
| D1 | 전략 선택 | | | 0 · 0 | NOT_RUN |
| S16 | Starter Kit 회귀 | | | 0 · 0 | NOT_RUN |
| B1 | LangSmith 합성 Trace | | | 승인 시 · 0 | HOLD |
| B2 | Vercel Preview | | | 승인 시 · 0 | HOLD |
| P1~P6 | 필수 과제 | | | 0 · 0 | NOT_RUN |
| E1~E3 | 확장 과제 | | | 0 · 0 | NOT_RUN |
| Q | 이해도 평가 1~12 | | | — | NOT_RUN |

합성 결과를 실제 RAG 정확도로 해석하지 않는다.
