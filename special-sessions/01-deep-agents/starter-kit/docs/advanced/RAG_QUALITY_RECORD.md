# (선택 확장) LangSmith와 RAG 품질 기록표

6·8·14·19·20번 실습 뒤에 같은 형식으로 한 줄씩 기록한다. LangSmith가 꺼져 있어도 기록표는 만들어진다(이때 Trace 칸은 비어 있다).

## 1. 검색 한 번을 기록(6·8번 뒤)

```powershell
.\scripts\knowledge.ps1 -Search "비계 작업발판 안전난간 설치 기준" -QuestionId Q01 -Record outputs\records\search.jsonl
```

- 결과 순위·점수와 함께 임베딩 시간(embed_ms)·DB 시간(db_ms)이 기록된다.
- LangSmith가 켜져 있으면(`LANGSMITH_API_KEY` + `LANGSMITH_TRACING=true`) `ss01_retrieval` Trace가 남는다. 검색 결과는 같다(추적 여부가 결과를 바꾸지 않는다).

## 2. 실행 한 번을 기록(14·19·20번 뒤)

```powershell
.\scripts\record.ps1 -Latest -Practice 14 -QuestionId Q01     # 가장 최근 실행
.\scripts\record.ps1 -RunId <실행 ID> -Practice 19            # 특정 실행
.\scripts\record.ps1 -Template                                # 빈 기록표
```

결과: `outputs\records\quality_sheet.csv` (한 실행 = 한 줄)

| 칸 | 채우는 방법 |
|---|---|
| 실습·질문 ID | 명령의 `-Practice`, `-QuestionId` |
| 실행 별칭·버전 | 자동(사건 ID·버전) |
| 기대 근거 | **학생이 실행 전에** 적는다(문서·쪽) |
| 실제 Top 3·최초 적중 순위 | 자동 + 학생 확인 |
| 주장·인용 판정 | **학생 판정**(주장마다 인용 근거에 실제로 있는지) |
| 모델/도구 횟수, 입력/출력 토큰 | 자동(모델별) |
| 처리 ms·비용 | 자동(비용은 추정값) |
| 실패 단계 | 학생 판정(검색·판단·보고서·승인 중 어디서) |
| 변경 변수·재검증 | 학생이 바꾼 것 하나와 다시 돌린 결과 |

- `처리 ms`는 에이전트 실행 단계(최초·재개 등)의 합이라 사람 승인 대기 시간은 들어가지 않는다. 대기 시간이 필요하면 승인 상세 화면의 요청 시각과 결정 시각으로 따로 적는다.
- 상세 값(`run_id`, `thread_id`, LangSmith 최초·재개 root run ID, 판단, 인용 ID, 승인 상태, Outbox 건수, 알림 상태, 모델, 비용 추정)은 같은 줄의 상세 칸에 함께 남는다.
- 공유할 때는 Trace 링크·키·개인 정보를 빼고 공유한다.

## 3. 자동 검사

`backend\tests\test_adv_trace_models.py`가 추적을 껐을 때와 켰을 때 검색 결과가 같은지, 기록표 한 줄이 실행 기록과 맞는지를 오프라인으로 확인한다. 실제 LangSmith 화면 확인은 Live 확인이 필요하다.
