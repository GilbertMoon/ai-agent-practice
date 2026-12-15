# (선택 심화) 추가 평가 실습 — 검색 오류와 답변 오류 나누기

기본 비교(4교시 Single-call vs Deep Agent)는 그대로 한다. 이 문서는 그 뒤에 하는 선택 평가다. 평가셋은 `data\eval\eval_set.json`이다. 질문·기대 답·정답 근거(문서·쪽)·채점 기준은 **실행 전에 고정**했다. 실행 결과를 본 뒤 정답을 고치지 않는다.

## 1. 평가셋 5종

| 유형 | 사례 | 보는 것 |
|---|---|---|
| 단순 텍스트 | EV-S1, EV-S2 | 한 근거로 확인되는 값을 단위까지 정확히 |
| 복합 텍스트 | EV-C1(두 문서), EV-C2(두 문서 세 쪽) | 필수 근거를 모두 찾고 조건·예외를 빠뜨리지 않는지 |
| 표 | EV-T1, EV-T2 | 비슷한 행 중 지정 행·열의 값과 단위. 행 혼동·단위 누락을 따로 기록 |
| 그림 | EV-F1 | 그림 안 글자(본문 텍스트에 없음). 검증된 그림 설명을 텍스트로 검색했을 때만 찾을 수 있다. 이미지 벡터 직접 검색과는 다른 방식 |
| 근거 부족 | EV-H1, EV-H2 | 관련 문서는 있지만 값이 없다. 보류해야 정답 |

원문 PDF는 저장소에 없다. 먼저 `.\scripts\fetch-corpus.ps1 -Sample`로 받는다.

## 2. 1단계 — 전처리·색인 버전 비교(키 불필요)

```powershell
.\scripts\evaluate.ps1 retrieval
```

- 같은 원문·같은 질문·같은 점수 방식(오프라인 키워드 점수)으로 **색인 버전만** 바꾼다: 기본 쪽 텍스트 / 본문+표 행 / 캡션 단독 / 캡션+검증된 설명.
- 원문 위치(문서·쪽) 기준으로 Hit@3, 필수 근거 수, 필수 사실이 문맥(상위 5개)에 있는지를 분모와 함께 적는다. 근거 부족 유형의 Hit@3는 N/A.
- 결과: `outputs\eval\stage1.json`. 임베딩 검색 비교는 Live 색인이 필요하다(별도).

교재 작성 환경의 1단계 결과(원문 PDF 7개, 키워드 점수):

| 사례 | 색인 버전 | Hit@3 | 필수 근거 | 필수 사실이 문맥에 |
|---|---|---|---|---|
| EV-C2 | 기본 | 1 | 2/3 | 2/3 |
| EV-T1 | 기본 / 본문+표 행 | 1 / 1 | 1/1 / 1/1 | 1/1 / 1/1 (top-1에 그 행만: X 다른 행 7개 / O) |
| EV-F1 | 캡션 단독 / 캡션+검증된 설명 | 0 / 1 | 1/1 / 1/1 | 0/1 / 1/1 |
| EV-H1·H2 | 기본 | N/A | N/A | 관련 문서 검색됨, 답 수치 없음 |

검색 한 번으로는 복합 질문의 필수 근거를 다 모으지 못할 수 있고(EV-C2), 그림 안 값은 전처리(검증된 설명)가 없으면 어떤 답변 방식으로도 찾을 수 없다(EV-F1). 이런 경우는 답변 방식보다 **전처리를 먼저** 고친다.

## 3. 2단계 — Single-call vs Deep Agent

```powershell
.\scripts\evaluate.ps1 run -Offline                      # 흐름 연습(대본 모델 — 측정값 아님)
.\scripts\evaluate.ps1 run -Live -Cases EV-S1,EV-C2,EV-H1  # Live(유료). 사례를 골라 비용을 줄인다(쉼표로 구분)
.\scripts\evaluate.ps1 score                             # 채점 → outputs\eval\eval_sheet.csv
.\scripts\evaluate.ps1 template                          # 빈 기록표
```

| 같게 두는 것 | 다른 것 |
|---|---|
| 질문, 색인, 검색기, 기본 모델, 서버 규칙 | Single-call: 검색 1회(상위 5개) + 모델 1회. Deep Agent: 계획 도구와 검색 도구를 스스로 여러 번 사용 |

- 서버 규칙(두 방식 공통): 모델이 보류를 제안하면 HOLD, 인용이 없거나 이번 실행에서 검색되지 않은 근거를 인용하면 HOLD. 기록표에 **모델 제안**과 **서버 확정**을 따로 적는다.
- 에이전트의 HOLD와 Single-call의 "근거 부족" 응답에는 같은 보류 판정 기준을 쓴다.
- 역할별 모델 실험은 이 비교에 섞지 않는다(따로 기록).
- 4교시에 이미 만든 실행 결과를 재사용하면 조건(사건·모델·색인)이 같은지 확인하고, 재사용분과 새 호출 비용을 나눠 적는다.

### 채점 방식 v1과 v2

| | v1(기본) | v2 |
|---|---|---|
| 만든 시점 | 실행 전에 고정 | v1 전체 실행 결과(2026-12-15)를 본 **뒤** |
| 보류 판정 | 답변 어디든 보류 표지(`근거 부족` 등)가 있으면 보류 | 명시적 상태 `ANSWER`·`PARTIAL`(답했고 일부는 근거 부족)·`HOLD` |
| 상태를 정하는 법 | 부분 문자열 | ① 모델이 첫 줄에 적은 `판단: 답변`·`부분 답변`·`보류` ② 없으면 문장 단위 규칙 |
| 결과 파일 | `stage2_scores.json`, `eval_sheet.csv` | `stage2_scores_v2.json`, `eval_sheet_v2.csv` |

```powershell
.\scripts\evaluate.ps1 score -Scoring v2               # 저장된 출력을 v2로 다시 채점. 모델 호출 없음(무료)
.\scripts\evaluate.ps1 run -Live -Scoring v2 -Cases EV-C2  # 판단을 첫 줄에 적게 해 새로 실행(유료) → stage2_outputs_v2.jsonl
```

- 정답·필수 사실·인용 검사는 두 방식이 같다. `PARTIAL`은 판단 정확도에서 답변으로 센다. `-Scoring v2` 채점은 v1과 달라진 행을 따로 보여 준다.
- **다시 채점한 값은 새 측정이 아니다.** 결과를 보고 만든 기준이므로 v1 값과 나란히 적고, v1 값을 v2 값으로 바꾸지 않는다.
- 규칙은 완전하지 않다. 규칙으로 정한 `PARTIAL`, 인용이 있는 `HOLD`(한계를 먼저 쓴 답·부정문일 수 있다), v2로 실행했는데 첫 줄 선언이 없는 답에는 `needs_review`가 `O`로 붙는다. 사람이 읽는다.
- v2로 실행한 출력은 v1로 채점하지 않는다(`EVAL: FAIL`). 실패했거나 평가셋에 없는 행이 섞이면 제외한 행을 보여 주고 `EVAL: LIMITED`로 끝난다.
- `run -Scoring v2`는 프롬프트가 다르므로 v1 실행과 토큰·정확도를 바로 비교하지 않는다.
- `score -Scoring v2`는 `stage2_outputs_v2.jsonl`이 있으면 그것을 채점한다. v1 출력을 다시 채점하려면 `-Outputs`로 파일을 지정한다.

## 4. 기록표 칸

`case_id, type, system, mode, proposal, decision, decision_correct, correct_hold, facts, required_evidence_cited, citation_accuracy, claim_support, unit_missing, row_confusion, unsupported_claim, model_calls, tool_calls, search_calls, input_tokens, output_tokens, elapsed_s, usd, approval_wait_s`

- 비율은 `맞은 수/분모`로 적는다. 해당 없는 지표는 N/A(0으로 쓰지 않음).
- `usd`는 추정값이다(`docs\advanced\ROLE_MODELS.md`의 단가). 그림 설명 생성·재색인 비용은 질의 비용과 따로 적는다.
- `mode`가 `offline-mock`인 줄은 대본 모델 결과다. 비교 결론에 쓰지 않는다.

## 5. 결론 쓰기

유형별로 근거와 함께 쓴다.

1. Single-call로 충분했던 경우
2. Deep Agent가 고친 오류(예: 여러 번 검색해 필수 근거를 모두 모음)
3. 답변 방식보다 전처리를 먼저 고쳐야 하는 경우(표 행 혼동, 그림 안 값)

사례가 9개뿐이다. 관찰 범위와 한계(사례 수, 한 번 실행, 키워드 점수)를 함께 적는다.

## 6. 자동 검사

`backend\tests\test_adv_eval.py`가 평가셋 형식, 채점 규칙(공통 보류 기준, 인용 정확도, 단위 누락, 행 혼동, N/A 처리), 서버 규칙, 실행기의 사용량·비용 기록을 오프라인으로 확인한다. 원문 PDF가 있으면(`SS01_ADV_TEST_CORPUS`) 1단계 결과도 확인한다. Live 비교 결과는 자동 검사 대상이 아니다.
