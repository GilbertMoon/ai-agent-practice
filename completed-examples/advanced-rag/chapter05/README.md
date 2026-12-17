# Advanced RAG Chapter 05 — 완성 예제와 실습 점검

Chapter 05 실습을 마친 뒤 결과가 강의안과 같은지 확인하는 폴더다. API Key, 인터넷, DB가 필요 없다.

## 무엇이 어디에 있나

| 필요한 것 | 파일 |
|---|---|
| 완성된 그래프 코드(강의안 부록 A와 같은 코드) | [ch05_graph_lab.py](../../../book/lessons/advanced-rag/chapter05/ch05_graph_lab.py) |
| Chapter 04 실습을 그래프로 옮긴 기본 예제 | [lesson20_lab.py](../../../book/lessons/advanced-rag/chapter05/lesson20_lab.py) |
| 명령별 기대 결과 | [검증 가이드](../../../book/lessons/advanced-rag/chapter05/verification_guide.md) |
| STEP별 기록 양식 | [validation.md](../../../book/lessons/advanced-rag/chapter05/validation.md) |
| 실습 점검 실행기 | [check_ch05.py](check_ch05.py) |
| 포트폴리오 작성 양식 | [PORTFOLIO_TEMPLATE.md](PORTFOLIO_TEMPLATE.md) |
| 이 폴더의 검증 기록 | [VERIFICATION.md](VERIFICATION.md) |

완성 코드를 이 폴더에 또 복사하지 않았다. 사본이 여러 개면 서로 달라질 수 있기 때문이다.

## 실행

Chapter 05는 Starter Kit의 `.venv`를 그대로 쓴다. Chapter 04의 `.venv-deep`이 켜져 있으면 먼저 `deactivate`한다.

```powershell
Set-Location '<Fork 경로>\practice\advanced-rag\instructor-starter-kit'
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$OutputEncoding = [System.Text.UTF8Encoding]::new($false)
$env:PYTHONIOENCODING = 'utf-8'
.\.venv\Scripts\Activate.ps1
Set-Location ..\..\..\completed-examples\advanced-rag\chapter05
python check_ch05.py
```

`$HOME\ch05-work\ch05_graph_lab.py`가 있으면 그 개인 파일을, 없으면 공개 사본을 점검한다. 다른 파일은 `--lab <경로>`로 지정한다.

약 30초 걸린다(PC마다 다르다). 마지막 줄이 아래와 같으면 정상이다.

```text
자동 점검 16/16 PASS · 직접 기록할 항목: S01, S01-A, S05, S07, S10, D1, S16
```

결과를 파일로 남기려면 새 파일 이름을 준다. 같은 이름의 파일이 있으면 덮어쓰지 않고 종료 코드 2로 끝난다.

```powershell
python check_ch05.py --record (Join-Path $HOME 'ch05-work\ch05_check.md')
```

직접 기록할 7개 항목은 파일에 `NOT_RUN`으로 적힌다. 실행기가 대신 판정하지 않으므로 강의안 STEP을 수행하고 직접 고친다.

## 무엇을 점검하나

| ID | 점검 내용 |
|---|---|
| S02 | 직접 실행과 Graph 결과가 같다 |
| S03 | 내부 필드가 최종 출력에 섞이지 않는다 |
| S04 | Reducer가 있으면 누적, 없으면 덮어쓰기 |
| S06 | 두 그래프의 고정 Edge |
| S08 | 빈 질문은 종료 코드 2 |
| S08-A | 적재 5경우의 상태 |
| S09 | 검색 후보와 인용을 구분한다 |
| S11 | 복합 질문: k=3은 인용 2개, k=1은 보류 |
| S12 | 지원하지 않는 질문은 보류 |
| S12-A | 근거 부족 3종은 모델 0회, 조작한 인용은 거부 |
| S13 | stream의 Node 순서 |
| S14 | 검색·생성·인용 실패의 trace |
| S14-A | Failure Matrix 모두 PASS(행을 추가해도 된다) |
| S15 | 평가 5행과 자동 테스트 14개 |
| S15-A | 직접 실행과 그래프 18건 이상 모두 동등 |
| S15-B | 변이 6개 이상 검출 |

과제로 `DOCS`나 `QUESTIONS`를 바꿨다면 S12-A처럼 정해진 질문을 쓰는 항목이 달라질 수 있다. FAIL이 나오면 내가 바꾼 내용 때문인지 먼저 확인한다.

## 문제가 생겼을 때

| 증상 | 확인할 것 |
|---|---|
| `ModuleNotFoundError: langgraph` | Starter Kit `.venv`를 활성화했는지 확인한다 |
| 모든 항목이 FAIL | Fork가 최신인지, `chapter01`~`chapter05` 실습 폴더가 모두 있는지 확인한다 |
| 한두 항목만 FAIL | 강의안의 같은 STEP 명령을 직접 실행해 오류 내용을 본다 |
| `--record 파일이 이미 있다` | 다른 파일 이름을 쓴다 |

## 이 점검으로 알 수 없는 것

- 실제 모델의 답변 품질, 비용, 응답 시간
- 실제 PDF 파싱, Embedding, Supabase 적재
- LangSmith 전송과 Vercel 배포
