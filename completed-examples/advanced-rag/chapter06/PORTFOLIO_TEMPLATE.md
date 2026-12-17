# Chapter 06 포트폴리오 작성 양식

Starter Kit의 개인 `PORTFOLIO.md` 끝에 아래 절을 덧붙인다. Chapter 01~05에서 쓴 내용은 지우지 않는다.

- 실제로 잰 값과 예시값을 구분한다. 예시값에는 "예시"라고 적는다.
- 판정은 `PASS`, `FAIL`, `HOLD`, `NOT_RUN`, `NOT_MEASURED`, `N/A` 중 하나로 적는다. 하지 않은 일은 `NOT_RUN`, 재지 않은 값은 `NOT_MEASURED`, 승인을 기다리는 일은 `HOLD`다.
- 비밀값, 원본 PDF, 실제 평가 질문, 토큰, 보호된 URL은 적지 않는다.

## Chapter 06 — LangGraph 실행 제어: 조건 분기 · Checkpoint · 사람 승인

### 만든 것
- 조건부 Query Graph(방문 Node 표)와 승인 대기 Indexing Graph
- 실행 모드: FIXTURE (모델·DB·외부 호출 0)

### 확인한 결과 (직접 실행한 값만)
| 항목 | 내 결과 | 판정 |
|---|---|---|
| 고정·조건 그래프 비교 | | NOT_RUN |
| 이전 턴 섞임 재현과 방지 | | NOT_RUN |
| 승인 전 임베딩·저장 호출 수 | | NOT_RUN |
| 승인 대상이 바뀐 경우 | | NOT_RUN |
| 매트릭스 · 변이 시험 | | NOT_RUN |

### 내가 바꾼 것과 배운 점
- 과제에서 추가한 갈림길·승인 조건·변이:
- 기대와 달랐던 결과와 원인:

### 하지 않은 것
- 영속 Checkpoint 저장소, 실제 로그인, 실제 모델·DB: NOT_RUN
