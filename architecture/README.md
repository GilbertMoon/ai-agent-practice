# Architecture Explorer

강의 Chapter별 **실제 완료 코드의 실행 흐름**(왼쪽)과 **강의안 Building Block**(오른쪽)을 연결해 보여 주는 정적 웹 도구.
계획·요구사항: [DEVELOPMENT_PLAN.md](DEVELOPMENT_PLAN.md)

| 경로 | 내용 |
|---|---|
| `index.html` | Chapter 목록 (CH02만 공개, 나머지 준비 중) |
| `chapter02/index.html` | Chapter 02 Explorer (웹 버전, 데이터 JSON을 같은 사이트에서 읽음) |
| `chapter02/standalone.html` | 단일 파일 버전 — 인터넷 없이 더블클릭(file://)으로 열림 |
| `chapter02/public_*.json` | 공개 데이터 (스키마: `schemas/`) |
| `shared/` | 공용 화면 코드 (외부 라이브러리·CDN 없음) |

## 정적 시각화 원칙
- 페이지는 모델·Embedding·DB·LangSmith 어디에도 요청을 보내지 않는다 (CSP `connect-src 'self'`/`'none'`).
- MOCK/FIXTURE/LIVE는 **사전 검증된 경로의 표시 모드**이며 실제 호출이 아니다. LIVE 운영 검증은 `NOT_VERIFIED`로 표시한다.
- 공개 승인되지 않은 소스는 링크하지 않는다(`NOT_PUBLIC`).

## 검증 명령 (저장소 루트에서)
```bash
python architecture/scripts/validate_public_data.py      # 스키마 + 무결성
python architecture/scripts/check_source_links.py        # 소스 링크 (--online: 문서 URL 200)
python architecture/scripts/check_public_scope.py        # 비밀·비공개 패턴 + 배포 허용 목록
python architecture/scripts/build_block_svg.py --check   # 블록 SVG = 원본 강의 SVG + 래퍼
python architecture/scripts/build_standalone.py --check  # standalone 재현성
python -m pytest architecture/tests                      # 전체 테스트 (E2E: Playwright + Chrome/Edge)
```
E2E 의존성: `pip install pytest jsonschema playwright axe-playwright-python`. Windows에서는 `PYTHONUTF8=1` 설정.
