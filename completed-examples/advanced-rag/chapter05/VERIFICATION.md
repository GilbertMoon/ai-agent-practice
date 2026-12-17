# Chapter 05 완성 예제 — 검증 기록

- 검증일: 2026-12-17, Windows 11, Python 3.12.10, langgraph 1.2.25(Starter Kit `.venv`)
- 실제 모델, Embedding, DB, LangSmith, Vercel 호출은 없다. 프록시를 닫힌 주소로 돌린 상태에서 실행했다.

| 확인 | 명령 | 결과 |
|---|---|---|
| 기본 예제 테스트 | `python -m unittest test_lesson20_lab` | 14개 OK |
| 그래프 실습 파일 테스트 | `python -m unittest test_ch05_graph_lab` | 33개 OK. Python 소켓 연결을 막고 시도가 0회인지도 확인 |
| 점검 실행기 | `python check_ch05.py` | 자동 점검 16/16 PASS |
| 점검 실행기 테스트 | `python -m pytest -q` | 17 passed |

점검 실행기 테스트는 일부러 망가뜨린 실습 파일 12종을 넣어, 관련 STEP이 FAIL로 나오는지 확인한다.

| 망가뜨린 곳 | FAIL이 나와야 하는 STEP |
|---|---|
| trace의 Reducer 제거, stream 출력 바꾸기, 기본 행 F3 빼기 | S14-A |
| Citation Guard 끄기 | S12-A |
| 중복 파일의 상태 바꾸기, 본문 읽기 실패를 숨기기, 저장 행 수를 0으로 바꾸기 | S08-A |
| Edge를 잘못 잇기, 건너뛰는 Edge 추가 | S06 |
| 동등성 명령이 실패하게 만들기, 실패 때의 차이 바꾸기 | S15-A |
| 변이 하나를 무력하게 만들기 | S15-B |

자식 명령 모두에서 자동 추적 변수 4개가 `false`인지도 확인한다.

실행하지 않은 것: 실제 모델·DB·LangSmith·Vercel(NOT_RUN), macOS(NOT_VERIFIED). Linux 결과는 GitHub Actions의 `Chapter 05 offline regression`에서 확인한다.
