# Chapter 02 — 학생용 실행 파일

개인 Fork를 승인된 최신 공개 저장소 버전으로 동기화하고 기존 Starter Kit 가상환경을 활성화한 뒤 chapter02 폴더에서 실행합니다. 기존 학생 변경사항을 덮어쓰지 마세요.

| 파일 | 실행 명령 | 실행 위치 |
|---|---|---|
| lesson17_lab.py | `python lesson17_lab.py messages` | chapter02 |
| lesson17_extension.py | `python lesson17_extension.py offline` | chapter02 |
| check_prompt.py | `python check_prompt.py` | chapter02 |
| check_lcel_types.py | `python check_lcel_types.py` | chapter02 |
| check_structured_output.py | `python check_structured_output.py` | chapter02 |
| check_personal_db.py | `python ..\\..\\..\\book\\lessons\\advanced-rag\\chapter02\\check_personal_db.py` | Starter Kit |
| check_preview.ps1 | `.\\check_preview.ps1` 또는 `.\\check_preview.ps1 -Local` | chapter02 |
| 자동 테스트 | `python -m unittest -v test_lesson17_lab test_lesson17_extension` | chapter02 |

Fixture 실행 전 LANGSMITH_TRACING 및 LANGCHAIN_TRACING_V2를 false로 설정합니다. DB 검증은 본인 승인 계정·스키마만 읽기 전용으로 확인합니다. 실제 접속 정보는 기존 로컬 .env에서 읽으며 공개하지 않습니다. Preview는 본인 승인 URL만 사용하고 LIVE는 false입니다. LIVE/trace는 별도 명시적 승인 후에만 실행합니다. 실습 결과는 실제 실행으로 판정합니다.
