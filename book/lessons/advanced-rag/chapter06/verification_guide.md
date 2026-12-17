# Chapter 06 — Lesson 21 LangGraph 실행 제어 검증 가이드 (v0.7)

이 폴더에는 실습 파일이 두 개 있다. 목적이 다르므로 결과를 섞어 기록하지 않는다.

| 파일 | 강의안 위치 | 내용 | 테스트 |
|---|---|---|---|
| `lesson21_lab.py` | STEP 02~05, 07~09, 11, 13, 15, 16 | Chapter 05 그래프에 조건 분기·Thread·승인을 붙인 기본 예제 | `test_lesson21_lab.py` 20개 |
| `ch06_control_lab.py` | 부록 A, "-A·-B"가 붙은 STEP과 STEP 04, 06~08, 10~15 | 조건 분기, 여러 턴, 승인 대기 인덱싱, 실패 매트릭스, 변이 시험 | `test_ch06_control_lab.py` 24개 |

둘 다 실제 모델, Embedding, DB를 쓰지 않는다. 답변은 규칙 함수가 만들고 문서는 모두 합성 자료다. 명령을 실제로 실행하지 않았다면 PASS로 적지 않는다.

## 1. lesson21_lab.py

Starter Kit `.venv`를 활성화하고 저장소 루트에서 실행한다. 처음 네 줄은 LangSmith 자동 추적을 끈다(강의안 STEP 01과 같다). 새 터미널을 열면 다시 실행한다.

```powershell
$env:LANGSMITH_TRACING_V2 = 'false'
$env:LANGCHAIN_TRACING_V2 = 'false'
$env:LANGSMITH_TRACING = 'false'
$env:LANGCHAIN_TRACING = 'false'
python book/lessons/advanced-rag/chapter06/lesson21_lab.py route
python book/lessons/advanced-rag/chapter06/lesson21_lab.py command
python book/lessons/advanced-rag/chapter06/lesson21_lab.py checkpoint
python book/lessons/advanced-rag/chapter06/lesson21_lab.py memory
python book/lessons/advanced-rag/chapter06/lesson21_lab.py isolation
python book/lessons/advanced-rag/chapter06/lesson21_lab.py restart
python book/lessons/advanced-rag/chapter06/lesson21_lab.py stream
python book/lessons/advanced-rag/chapter06/lesson21_lab.py approval --decision approve
python book/lessons/advanced-rag/chapter06/lesson21_lab.py approval --decision reject
python book/lessons/advanced-rag/chapter06/lesson21_lab.py approval --decision invalid
python book/lessons/advanced-rag/chapter06/lesson21_lab.py evaluate
python book/lessons/advanced-rag/chapter06/lesson21_lab.py diagram
python -m unittest discover -s book/lessons/advanced-rag/chapter06 -p "test_lesson21_lab.py"
```

| 확인 | 기대 결과 |
|---|---|
| `route` | 방문 순서 `route` → `retrieve` → `generate` → `validate` |
| `memory` | 이전 질문의 출처는 `source_history`에 남고, 마지막 질문의 현재 `sources`는 비어 있다 |
| `isolation` | `cross_access`가 `BLOCKED` |
| `restart` | 새 saver의 저장 수 0, `memory_only` |
| `approval` | 대기 중 `published` 0, 승인한 뒤에만 1 |
| unittest | 20개 OK |

새 질문을 시작하면 현재 `sources`를 비우고, 직전 턴의 출처는 `source_history`에 남긴다. 이력에는 질문, 문서 ID, 원본, 쪽, 판, 청크 번호가 들어간다. 과거 출처를 지금 답의 근거로 쓰지 않는다.

## 2. ch06_control_lab.py

강의안은 이 파일을 `$HOME\ch06-work`에 직접 만들게 한다(부록 A). 이 폴더의 파일은 같은 코드의 공개 사본이다. 과제는 개인 파일에서 하고 Fork 안의 이 파일은 고치지 않는다.

```powershell
cd book/lessons/advanced-rag/chapter06
python ch06_control_lab.py matrix
python ch06_control_lab.py compare
python ch06_control_lab.py chat --no-reset
python ch06_control_lab.py index --scenario file_changed
python ch06_control_lab.py mutate
python ch06_control_lab.py ask --question " "     # 종료 코드 2
python -m unittest -v test_ch06_control_lab
```

| 확인 | 기대 결과 |
|---|---|
| `matrix` | 20행 모두 PASS. FAIL이 있으면 종료 코드 1 |
| `compare` | `equal` 8, `total` 9. 다른 한 행은 "오늘 날씨 어때"이고 정해 둔 차이다. 종료 코드 1 |
| `chat --no-reset` | 둘째 턴에 이전 턴의 `SUFFICIENT`와 모델 호출 1이 섞인다 |
| `index --scenario file_changed` | `REJECTED`, `APPROVAL_STALE`, 저장 0회 |
| `mutate` | 7/8 검출. 살아남은 `keep_draft`는 과제 4에서 조사한다 |
| unittest | 24개 OK |

## 3. 한 번에 점검하기

[실습 점검 실행기](../../../../completed-examples/advanced-rag/chapter06/README.md)가 위 결과를 강의안 기준과 비교한다.

## 4. 확인하지 않은 것

`InMemorySaver`와 합성 이름(`kim`, `lee`)은 영속 저장이나 인증이 아니다. 실제 모델, DB 영속화, 로그인, 브라우저 시험은 NOT_RUN이다.
