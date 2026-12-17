# Chapter 05 — Lesson 20 LangGraph 검증 가이드 (v0.7)

이 폴더에는 실습 파일이 두 개 있다. 목적이 다르므로 결과를 섞어 기록하지 않는다.

| 파일 | 강의안 위치 | 내용 | 테스트 |
|---|---|---|---|
| `lesson20_lab.py` | STEP 02~15 ("-A·-B"가 없는 STEP) | Chapter 04 실습을 그래프로 옮긴 기본 예제 | `test_lesson20_lab.py` 14개 |
| `ch05_graph_lab.py` | 부록 A, "-A·-B"가 붙은 STEP과 STEP 03·04·08 | Query Graph·Indexing Graph·실패 매트릭스·변이 시험 | `test_ch05_graph_lab.py` 33개 |

둘 다 실제 모델, Embedding, DB를 쓰지 않는다. 답변은 규칙 함수가 만들고 문서는 모두 합성 자료다. 명령을 실제로 실행하지 않았다면 PASS로 적지 않는다.

## 1. lesson20_lab.py

Starter Kit `.venv`를 활성화하고 저장소 루트에서 실행한다. 처음 네 줄은 LangSmith 자동 추적을 끈다(강의안 STEP 01과 같다). 새 터미널을 열면 다시 실행한다.

```powershell
$env:LANGSMITH_TRACING_V2 = 'false'
$env:LANGCHAIN_TRACING_V2 = 'false'
$env:LANGSMITH_TRACING = 'false'
$env:LANGCHAIN_TRACING = 'false'
python book/lessons/advanced-rag/chapter05/lesson20_lab.py state
python book/lessons/advanced-rag/chapter05/lesson20_lab.py reducer
python book/lessons/advanced-rag/chapter05/lesson20_lab.py diagram
python book/lessons/advanced-rag/chapter05/lesson20_lab.py ask
python book/lessons/advanced-rag/chapter05/lesson20_lab.py ask --fault retrieve
python book/lessons/advanced-rag/chapter05/lesson20_lab.py stream
python book/lessons/advanced-rag/chapter05/lesson20_lab.py compare
python book/lessons/advanced-rag/chapter05/lesson20_lab.py evaluate
python -m unittest discover -s book/lessons/advanced-rag/chapter05 -p "test_lesson20_lab.py"
```

| 확인 | 기대 결과 |
|---|---|
| `stream` | `retrieve` → `generate` → `validate` 순서 |
| `ask --fault retrieve` | `ERROR`, trace는 `ERROR / SKIPPED / SKIPPED` |
| `compare` | `equal`이 `true` |
| `evaluate` | 5행 모두 `equivalent`가 `true` |
| unittest | 14개 OK |

## 2. ch05_graph_lab.py

강의안은 이 파일을 `$HOME\ch05-work`에 직접 만들게 한다(부록 A). 이 폴더의 파일은 같은 코드의 공개 사본이다. 과제는 개인 파일에서 하고 Fork 안의 이 파일은 고치지 않는다.

```powershell
cd book/lessons/advanced-rag/chapter05
python ch05_graph_lab.py matrix
python ch05_graph_lab.py index --fault verify
python ch05_graph_lab.py ask --fault citation
python ch05_graph_lab.py compare --repeat 5
python ch05_graph_lab.py mutate
python ch05_graph_lab.py ask --question " "     # 종료 코드 2
python -m unittest -v test_ch05_graph_lab
```

| 확인 | 기대 결과 |
|---|---|
| `matrix` | 14행 모두 PASS. FAIL이 있으면 종료 코드 1 |
| `index --fault verify` | `FAILED`, 행 3개는 저장됐지만 `active`는 `false` |
| `ask --fault citation` | `ABSTAINED`, `CITATION_NOT_ALLOWED`, 인용 없음 |
| `compare` | `equal` 18, `total` 18 |
| `mutate` | 7개 중 6개 검출. `tie_order`는 살아남는다(과제 4에서 다룬다) |
| unittest | 33개 OK |

여러 명령을 한 번에 점검하려면 [점검 실행기](../../../../completed-examples/advanced-rag/chapter05/README.md)를 쓴다.

## 3. 결과를 해석할 때

- 직접 실행과 그래프가 같다는 것은 **동작이 같다**는 뜻이다. 정확도가 좋아졌다는 뜻이 아니다.
- 출력된 시간은 내 PC에서 규칙 함수를 돌린 시간이다. 실제 모델 응답 시간이 아니다.
- State와 저장소는 실행이 끝나면 사라진다. 조건부 Edge, 체크포인트, 승인 대기는 Chapter 06에서 다룬다.
- 실제 모델·Supabase·LangSmith·Vercel은 이 실습 범위가 아니다. 승인받아 실행하지 않았다면 `HOLD` 또는 `NOT_RUN`으로 적는다.
