# Advanced RAG Chapter 06 — 완성 예제와 실습 점검

Chapter 06 실습을 마친 뒤 결과가 강의안과 같은지 확인하는 폴더다. API Key, 인터넷, DB가 필요 없다.

## 무엇이 어디에 있나

| 필요한 것 | 파일 |
|---|---|
| 완성된 실행 제어 코드(강의안 부록 A와 같은 코드) | [ch06_control_lab.py](../../../book/lessons/advanced-rag/chapter06/ch06_control_lab.py) |
| Chapter 05 그래프에 조건 분기·Thread·승인을 붙인 기본 예제 | [lesson21_lab.py](../../../book/lessons/advanced-rag/chapter06/lesson21_lab.py) |
| 명령별 기대 결과 | [검증 가이드](../../../book/lessons/advanced-rag/chapter06/verification_guide.md) |
| STEP별 기록 양식 | [validation.md](../../../book/lessons/advanced-rag/chapter06/validation.md) |
| 실습 점검 실행기 | [check_ch06.py](check_ch06.py) |
| 포트폴리오 작성 양식 | [PORTFOLIO_TEMPLATE.md](PORTFOLIO_TEMPLATE.md) |
| 이 폴더의 검증 기록 | [VERIFICATION.md](VERIFICATION.md) |

완성 코드를 이 폴더에 또 복사하지 않았다. 사본이 여러 개면 서로 달라질 수 있기 때문이다.

## 실행

Chapter 06은 Starter Kit의 `.venv`를 그대로 쓴다. Chapter 04의 `.venv-deep`이 켜져 있으면 먼저 `deactivate`한다.

```powershell
Set-Location '<Fork 경로>\practice\advanced-rag\instructor-starter-kit'
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$OutputEncoding = [System.Text.UTF8Encoding]::new($false)
$env:PYTHONIOENCODING = 'utf-8'
.\.venv\Scripts\Activate.ps1
$env:LANGSMITH_TRACING_V2 = 'false'
$env:LANGCHAIN_TRACING_V2 = 'false'
$env:LANGSMITH_TRACING = 'false'
$env:LANGCHAIN_TRACING = 'false'
Set-Location ..\..\..\completed-examples\advanced-rag\chapter06
python check_ch06.py
```

추적 끄기 네 줄은 강의안 STEP 01과 같다. 점검 실행기도 자기가 실행하는 모든 명령에서 자동 추적을 끈다.

`$HOME\ch06-work\ch06_control_lab.py`가 있으면 그 개인 파일을, 없으면 공개 사본을 점검한다. 어느 파일을 점검했는지는 첫 줄과 기록 파일에 적힌다. 다른 파일은 `--lab <경로>`로 지정한다.

약 1분 걸린다(PC마다 다르다). 마지막 줄이 아래와 같으면 정상이다.

```text
자동 점검 18/18 PASS · 직접 기록할 항목: S01, S01-A, S12, D1, S16-회귀
```

결과를 파일로 남기려면 새 파일 이름을 준다. 폴더는 미리 있어야 한다(`ch06-work`는 강의안 STEP 01-A에서 만든다). 같은 이름의 파일이 있으면 덮어쓰지 않고 종료 코드 2로 끝난다.

```powershell
python check_ch06.py --record (Join-Path $HOME 'ch06-work\ch06_check.md')
```

직접 기록할 5개 항목은 파일에 `NOT_RUN`으로 적힌다. 실행기가 대신 판정하지 않으므로 강의안 STEP을 수행하고 직접 고친다.

## 무엇을 점검하나

| ID | 점검 내용 |
|---|---|
| S02 | 답변은 Node 4개, 보류는 2개만 방문한다 |
| S03 | 검색 실패는 `ERROR`로 끝나고 생성 Node를 방문하지 않는다 |
| S04 | `Command` Node에 고정 Edge가 남으면 둘 다 실행된다 |
| S04-A | 고정 그래프와 조건 그래프의 차이는 정해 둔 1건뿐이다. 과제 1에서 새 Node를 더한 뒤에는 차이가 2건이 되어 FAIL로 나오는 것이 맞다 |
| S05 | 두 Thread의 질문과 출처가 나뉘어 있다 |
| S06 | Checkpoint 7개의 순서와 다음 Node |
| S07 | 남의 Thread와 없는 Thread에 같은 답을 준다 |
| S08 | 새 saver에는 이전 상태가 없다 |
| S09 | 대화 기록 3개, 출처 이력 2개, 마지막 턴의 현재 출처 0건 |
| S09-A | 초기화를 끄면 이전 턴의 근거와 호출 수가 섞인다 |
| S10 | 오류 턴 다음 턴이 정상이고, 이력에는 인용한 출처만 있다 |
| S11 | 진행 이벤트에는 이름·상태·코드만 있다 |
| S13 | 승인 전 임베딩 0회, 저장 0회 |
| S14 | 승인은 저장 1회, 거절은 0회, `review`는 2회 실행 |
| S15 | 잘못된 승인 3종 차단, 자동 테스트 20개 |
| S15-A | 기다리는 동안 바뀐 경우를 포함한 7경우의 상태·사유·호출 수 |
| S15-B | 기본 20행을 포함한 매트릭스 모두 PASS(행을 추가해도 된다), 기본 변이 7종 검출(`keep_draft`는 어느 결과든 된다) |
| S16 | 공통 평가 5문항 |

이 점검은 강의안의 **기본** 결과와 비교한다. 과제로 갈림길, `DOCS`, `QUESTIONS`, 승인 조건을 바꿨다면 관련 항목이 FAIL이 될 수 있다. 코드가 틀렸다는 뜻이 아니다. 기본 결과는 과제 전에 따로 둔 원본 파일로 확인한다.

```powershell
python check_ch06.py --lab (Join-Path $HOME 'ch06-work\ch06_control_lab_orig.py')
```

## 문제가 생겼을 때

| 증상 | 확인할 것 |
|---|---|
| `langgraph가 없는 Python이다` | Starter Kit `.venv`를 활성화한다 |
| 개인 파일을 쓰는 항목이 모두 FAIL이고 메시지가 `SyntaxError` 등이다 | 개인 파일을 직접 실행해 오류 줄을 고친다 |
| `--record의 폴더가 없다` | 폴더를 먼저 만들거나 있는 폴더를 쓴다 |
| 모든 항목이 FAIL | Fork가 최신인지, `chapter04`~`chapter06` 실습 폴더가 모두 있는지 확인한다 |
| 한두 항목만 FAIL | 강의안의 같은 STEP 명령을 직접 실행해 오류 내용을 본다 |
| `--record 파일이 이미 있다` | 다른 파일 이름을 쓴다 |

## 이 점검으로 알 수 없는 것

- 프로세스를 다시 시작한 뒤의 복구(저장은 `InMemorySaver`뿐이다)
- 실제 로그인과 권한(`kim`·`lee`는 합성 이름이다)
- 실제 모델의 답변 품질, 비용, 응답 시간
- 실제 PDF 파싱, Embedding, Supabase 적재, LangSmith 전송, Vercel 배포
