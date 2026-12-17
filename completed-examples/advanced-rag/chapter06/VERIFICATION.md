# Chapter 06 완성 예제 — 검증 기록

- 검증일: 2026-12-17, Windows 11, Python 3.12.10, langgraph 1.2.25, langgraph-checkpoint 4.3.2(Starter Kit `.venv`)
- 실제 모델, Embedding, DB, LangSmith, Vercel 호출은 없다.

| 확인 | 명령 | 결과 |
|---|---|---|
| 기본 예제 테스트 | `python -m unittest test_lesson21_lab` | 20개 OK |
| 실행 제어 실습 파일 테스트 | `python -m unittest test_ch06_control_lab` | 31개 OK. Python 소켓 연결을 막고 실행 |
| 점검 실행기 | `python check_ch06.py` | 자동 점검 18/18 PASS |
| 점검 실행기 테스트 | `python -m pytest -q` | 17 passed |

점검 실행기 테스트는 일부러 망가뜨린 실습 파일 12종을 넣어, 관련 STEP이 FAIL로 나오는지 확인한다.

| 망가뜨린 곳 | FAIL이 나와야 하는 STEP |
|---|---|
| 턴 시작의 초기화 끄기 | S09-A |
| 인용한 출처를 이력에 남기지 않기 | S10 |
| 진행 이벤트에 값까지 출력하기 | S11 |
| 검색 오류를 근거 부족으로 처리 | S11 |
| 소유자 확인 끄기 | S07 |
| 승인 전에 저장 | S13, S14 |
| 문자열 승인 받기 | S15 |
| 만료 확인 끄기, 승인 대상 변경 확인 끄기 | S15-A |
| 변이 하나를 무력하게 만들기, 기본 행 I9 빼기 | S15-B |

자식 명령 모두에서 자동 추적 변수 4개가 `false`인지도 확인한다.

실행하지 않은 것: 실제 모델·DB·영속 Checkpoint 저장소·LangSmith·Vercel(NOT_RUN), macOS(NOT_VERIFIED). Linux 결과는 GitHub Actions의 `Chapter 06 offline regression`에서 확인한다.
