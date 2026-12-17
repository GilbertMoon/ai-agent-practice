# Lesson 19 실습 결과 기록 (학생용 v0.7)

Chapter 04 강의안 v0.7의 "실습 결과 기록" 표와 같은 양식이다. 이 파일을 Fork 밖 개인 기록 파일(예: `$HOME\ch04-work\ch04_record.md`)로 복사해서 작성한다. 비밀키, 연결 문자열, 실제 문서 본문, 모델 원문 응답, Preview URL은 기록하거나 제출하지 않는다.

환경: 개인 Fork · 커밋 SHA · Python 경로 · numpy·pytest 버전 · 실행 일시 · (D3을 했다면) `.venv-deep`의 deepagents 버전

| ID | 작업 | 실제 결과 요약 | 예상과 일치 | 외부 호출 · DB 쓰기 | 판정 |
|---|---|---|---|---|---|
| S01 | 환경·기준선 | | | 0 · 0 | NOT_RUN |
| S01-A | 비교 실습 파일 | | | 0 · 0 | NOT_RUN |
| S02 | BM25 | | | 0 · 0 | NOT_RUN |
| S03 | Vector·Hybrid | | | 0 · 0 | NOT_RUN |
| S04 | 메타데이터 필터 | | | 0 · 0 | NOT_RUN |
| S04-B | 필터 없음 비교 | | | 0 · 0 | NOT_RUN |
| S05 | 재작성 | | | 0 · 0 | NOT_RUN |
| S06 | 재작성과 검색 | | | 0 · 0 | NOT_RUN |
| S07 | 재정렬 | | | 0 · 0 | NOT_RUN |
| S08 | 보존 조건 | | | 0 · 0 | NOT_RUN |
| S08-A | 후보 추적 | | | 0 · 0 | NOT_RUN |
| S08-B | 전략 차이 질문 | | | 0 · 0 | NOT_RUN |
| S09 | 유사 오답 | | | 0 · 0 | NOT_RUN |
| S10 | 무관·모호 | | | 0 · 0 | NOT_RUN |
| S11 | 복합 근거 | | | 0 · 0 | NOT_RUN |
| S12 | 비지원 표현 | | | 0 · 0 | NOT_RUN |
| S12-A | 근거 상태 7가지 | | | 0 · 0 | NOT_RUN |
| D1 | 실행 기록 계산 | | | 0 · 0 | NOT_RUN |
| D2 | 전략 선택 | | | 0 · 0 | NOT_RUN |
| D3 | Deep Agents 공개 실습(FIXTURE, 확장) | | | 0 · 0 | NOT_RUN |
| S13 | 평가 조건 고정 | | | 0 · 0 | NOT_RUN |
| S14 | 전략별 평가·DX-01 | | | 0 · 0 | NOT_RUN |
| S14-B | 지표 손계산·비교 | | | 0 · 0 | NOT_RUN |
| S14-C | 다중 질의 | | | 0 · 0 | NOT_RUN |
| S15 | 자동 테스트 14 | | | 0 · 0 | NOT_RUN |
| S16 | Starter Kit 회귀 | | | 0 · 0 | NOT_RUN |
| B1 | 실제 PDF 청킹·BM25 | | | 0 · 0 | NOT_RUN |
| B2 | 다중 PDF 평가 설계 | | | 0 · 0 | NOT_RUN |
| B3 | MOCK API 회귀 | | | MOCK · 0 | NOT_RUN |
| B4 | 개인 DB 읽기 전용 | | | DB 읽기 · 0 | NOT_RUN |
| B5 | 개인 Preview MOCK | | | MOCK · 0 | NOT_RUN |
| B6 | LangSmith 요약 Run | | | 승인 시 · 0 | NOT_RUN |
| P1~P6 | 필수 과제 1~6 | | | 0 · 0 | NOT_RUN |
| E1~E4 | 확장 과제(비교 실습 파일) | | | 0 · 0 | NOT_RUN |
| E5~E6 | 확장 과제(Deep Agents 공개 실습) | | | 0 · 0 | NOT_RUN |
| Q | 이해도 평가 1~10 | | | — | NOT_RUN |

판정은 PASS·FAIL·HOLD·NOT_RUN·NOT_MEASURED·N/A 여섯 가지만 쓴다(뜻은 강의안의 판정 표). 예상 출력을 복사한 것은 실행 증거가 아니다. T1~T4는 교수자 시연이므로 기록 표에 넣지 않는다.

- 합성 결과(비교 실습 파일, Deep Agents FIXTURE 실습)를 실제 RAG 정확도나 실제 LLM의 계획 능력으로 해석하지 않는다.
- D3의 FIXTURE 대본 모델은 실제 LLM이 아니다. 토큰 수는 문자 수로 만든 합성 값이다.
- 자동 테스트는 세 가지를 따로 기록한다. 강의안 STEP 15의 `test_lesson19_lab` 14개, 비교 실습 파일의 `python -m unittest -v test_ch04_strategy_lab`(이 폴더), Deep Agents 공개 실습의 pytest(`completed-examples/advanced-rag/chapter04`).
