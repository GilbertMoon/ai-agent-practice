# Architecture Explorer

강의 Chapter별 **실제 완료 코드의 실행 흐름**(왼쪽)과 **강의안 Building Block**(오른쪽)을 연결해 보여 주는 정적 웹 도구.
계획·요구사항: [DEVELOPMENT_PLAN.md](DEVELOPMENT_PLAN.md)

| 경로 | 내용 |
|---|---|
| `index.html` | Chapter 목록 (CH02·CH03 공개, 나머지 준비 중) |
| `chapter02/index.html` | Chapter 02 Explorer (웹 버전, 데이터 JSON을 같은 사이트에서 읽음) |
| `chapter02/standalone.html` | 단일 파일 버전 — 인터넷 없이 더블클릭(file://)으로 열림 |
| `chapter02/public_*.json` | 공개 데이터 (스키마: `schemas/`) |
| `chapter02/public_abstraction.json` | Level 1·2 그룹 정의 (원본 실행 흐름을 바꾸지 않는 파생 뷰) |
| `chapter03/` | Chapter 03 Explorer (Release `ch03-r1`, 초안). 파일 구성은 chapter02와 같다 |
| `shared/abstraction.js` | 공용 추상화 엔진 — 원본 실행 흐름 → Level 1 / 2 / 3 표시 모델 |
| `shared/explorer.js`, `shared/explorer.css` | 공용 화면 코드 (외부 라이브러리·CDN 없음) |

## 3단계 학습 상세도 (UI v1.1)
| Level | 보이는 것 | 기본 표시 |
|---|---|---|
| 1 요약 | 핵심 기능 묶음과 주요 데이터 흐름. 전체 구조를 한 화면에서 본다 | 실행 경로만 |
| 2 기본 | 실제 주요 함수와 호출 관계. 세부 Helper는 묶여 있다 | 실행 경로만 |
| 3 상세 | **원본 실행 흐름 전체** (이전 공개 버전과 동일) | 전체 경로 |

- Level 1·2는 `public_abstraction.json`의 그룹 정의에서 **파생**된다. 원본 `public_execution_flow.json`은 바뀌지 않는다.
- 각 Level의 그룹은 해당 파이프라인의 실행 노드를 **정확히 분할**한다(누락·중복 없음). 숨겨진 함수는 항상 화면에 있는 그룹 안에 들어가므로, `A → B → C`에서 B가 숨겨져도 `A → C` 직접 호출로 바뀌지 않는다.
- 묶인 연결선은 원본 Edge ID를 그대로 보존하고(`sources`), 화면에서 빈 원·빈 화살촉으로 구분하며, 클릭하면 원본 경로를 보여 준다.
- Chapter별 그룹 정의만 추가하면 같은 엔진을 Chapter 03~10에 재사용한다. `shared/*.js`에는 Chapter 전용 이름이 없다.
- 상세도가 없는 Chapter(= `public_abstraction.json` 미게시)는 Level 3만 제공한다.

## Deep Link
`#pipeline=query&mode=fixture&scenario=normal&level=2&node=build-prompt-input`

| 키 | 값 |
|---|---|
| `level` | `1` / `2` / `3` (없으면 Level 1, 단 `node`·`edge`·`group`이 있으면 그 요소가 보이는 Level로 자동 전환) |
| `visibility` | `active` (실행 경로만) / `all` (전체 경로) |
| `group` | 그룹 ID (`node`·`edge`·`block`은 기존과 동일) |

`level`이 없는 기존 강의자료 링크는 그대로 동작한다 (회귀 테스트 UI-IMP-17).

## 정적 시각화 원칙
- 페이지는 모델·Embedding·DB·LangSmith 어디에도 요청을 보내지 않는다 (CSP `connect-src 'self'`/`'none'`).
- MOCK/FIXTURE/LIVE는 **사전 검증된 경로의 표시 모드**이며 실제 호출이 아니다. LIVE 운영 검증은 `NOT_VERIFIED`로 표시한다.
- 공개 승인되지 않은 소스는 링크하지 않는다(`NOT_PUBLIC`).

## Chapter 03 — 두 파이프라인
- **Query**(질문 → 답변)와 **Indexing**(PDF → v2 저장소)은 별도 파이프라인 탭이며 서로 직접 연결선이 없다. 두 파이프라인은 Supabase v2 저장소(SQL 함수: Indexing은 `register_v2`·`store_v2`·`activate_v2`, Query는 `match_v2`)에서만 만난다.
- Level 1은 데이터 흐름·외부 서비스·`Ch02 유지`/`Ch03 신규`, Level 2는 Loader·품질 Gate·Document·Splitter·Embedding·Vector Store·Retriever·Context·LCEL·Structured Output·Citation Validation·Abstention 단위로 묶는다.
- 같은 함수·서비스를 두 파이프라인이 쓰면(예: `connect`, Embedding API) 파이프라인별 심볼을 따로 두어, 한 파이프라인의 노드가 다른 파이프라인의 강의안 블록을 켜지 않게 한다(저장소 블록만 공유).
- 강의안 블록이 낮아 글자와 겹치면 `svg_anchor.badge_x`/`badge_y`(선택)로 구현·실행 배지를 블록 아래에 둔다. 값이 없으면 기존 위치(블록 안 아래 모서리)다.

## 검증 명령 (저장소 루트에서)
```bash
# 인자가 없으면 chapters.json에서 PUBLISHED인 모든 Chapter를 검사한다 (--chapter-dir / --chapter로 하나만)
python architecture/scripts/validate_public_data.py      # 스키마 + 무결성 (추상화 포함)
python architecture/scripts/check_abstraction.py         # Level 1·2 그룹 ↔ 원본 흐름 정합성
python architecture/scripts/build_abstraction.py --check # 그룹 정의 재현성
python architecture/scripts/check_source_links.py        # 소스 링크 (--online: 문서 URL 200)
python architecture/scripts/check_public_scope.py        # 비밀·비공개 패턴 + 배포 허용 목록
python architecture/scripts/build_block_svg.py --check   # 블록 SVG = 원본 강의 SVG + 래퍼
python architecture/scripts/build_standalone.py --check  # standalone 재현성
python -m pytest architecture/tests                      # 전체 테스트 (E2E: Playwright + Chrome/Edge)
```
E2E 의존성: `pip install pytest jsonschema playwright axe-playwright-python pillow`. Windows에서는 `PYTHONUTF8=1` 설정.
