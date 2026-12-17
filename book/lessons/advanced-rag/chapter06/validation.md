# Chapter 06 실습 검증 기록 양식 (v0.7)

개인 기록 파일(예: `$HOME\ch06-work\ch06_record.md`)에 복사해 쓴다. 강의안 21.7의 기록 표와 같은 양식이다. 판정은 PASS·FAIL·HOLD·NOT_RUN·NOT_MEASURED·N/A 중 하나다. 비밀키, 연결 문자열, 실제 문서 본문, Preview 주소는 적지 않는다.

먼저 적을 것: Fork 커밋 SHA, Python 경로, langgraph 버전(1.2.25), langgraph-checkpoint 버전(4.3.2), 실행 일시.

| ID | 작업 | 실제 결과 요약 | 예상과 일치 | 외부 호출 · DB 쓰기 | 판정 |
|---|---|---|---|---|---|
| S01 | 환경 | | | 0 · 0 | NOT_RUN |
| S01-A | 실행 제어 실습 파일 | | | 0 · 0 | NOT_RUN |
| S02 | 조건 Edge | | | 0 · 0 | NOT_RUN |
| S03 | 오류 경로 | | | 0 · 0 | NOT_RUN |
| S04 | Command와 고정 Edge | | | 0 · 0 | NOT_RUN |
| S04-A | 고정·조건 그래프 비교 | | | 0 · 0 | NOT_RUN |
| S05 | Thread별 상태 | | | 0 · 0 | NOT_RUN |
| S06 | Checkpoint 기록 | | | 0 · 0 | NOT_RUN |
| S07 | 남의 Thread 차단 | | | 0 · 0 | NOT_RUN |
| S08 | 메모리 저장의 한계 | | | 0 · 0 | NOT_RUN |
| S09 | 대화 기록·출처 이력 | | | 0 · 0 | NOT_RUN |
| S09-A | 이전 턴 섞임 재현 | | | 0 · 0 | NOT_RUN |
| S10 | 오류 턴과 다음 턴 | | | 0 · 0 | NOT_RUN |
| S11 | 진행 이벤트 | | | 0 · 0 | NOT_RUN |
| S12 | 남길 값·지울 값 | | | 0 · 0 | NOT_RUN |
| S13 | 승인 대기 | | | 0 · 0 | NOT_RUN |
| S14 | 승인·거절 | | | 0 · 0 | NOT_RUN |
| S15 | 잘못된 승인·자동 테스트 20 | | | 0 · 0 | NOT_RUN |
| S15-A | 승인 대상 변경 | | | 0 · 0 | NOT_RUN |
| S15-B | 매트릭스·변이 시험 | | | 0 · 0 | NOT_RUN |
| D1 | 저장할 값 판단 | | | 0 · 0 | NOT_RUN |
| S16 | 공통 평가·Starter Kit 회귀 | | | 0 · 0 | NOT_RUN |
| B1 | 영속 Checkpoint 저장소 | | | 승인 시 · 승인 시 | HOLD |
| B2 | LangSmith 합성 기록 | | | 승인 시 · 0 | HOLD |
| P1~P5 | 필수 과제 1~5 | | | 0 · 0 | NOT_RUN |
| E1~E3 | 확장 과제 | | | 0 · 0 | NOT_RUN |
| Q | 이해도 평가 1~12 | | | — | NOT_RUN |

합성 결과를 실제 RAG 정확도로 해석하지 않는다. 메모리 저장으로 확인한 결과를 "서버를 다시 시작해도 이어진다"고 적지 않는다.
