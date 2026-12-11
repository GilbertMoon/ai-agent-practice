# 빌딩블록 지도 Badge 규칙

Advanced RAG 각 Chapter의 `advanced_rag_chNN_00_progress.svg`(16개 빌딩블록 지도)에 기술 유형 Badge를 붙이는 공통 규칙과 생성 도구입니다.

- 적용 범위: **Chapter 01~10 전체** (`badges.json`의 `enabled_chapters`, 2026-12-11 표준화)
- Chapter 00(오리엔테이션)에는 빌딩블록 지도가 없어 해당 없음입니다(`not_applicable`).
- 원본은 모두 commit `24c3784`의 지도입니다. Chapter별 학습 진도 색상, 헤더, 오늘의 핵심 문구는 원본에서 그대로 읽어 옵니다.
- Architecture Explorer의 Chapter 02 화면은 원본 지도를 바이트 단위로 고정한 사본
  `images/advanced-rag/chapter02/explorer-source/advanced_rag_ch02_00_progress_r1.svg`를 읽습니다.
  그래서 강의 이미지에 Badge가 붙어도 Explorer ch02-r1 화면은 바뀌지 않습니다.

## 파일

| 파일 | 역할 |
|---|---|
| `badges.json` | Badge 매핑, Chapter별 예외, 범례 문구, 레이아웃·색상 규칙, 적용 Chapter 목록 |
| `glyph_widths.json` | Badge 폭 계산용 글자 폭 표(Noto Sans KR·Malgun Gothic 중 넓은 값) |
| `build_progress_map.py` | 원본 지도(`source_commit`)를 읽어 Badge가 들어간 SVG를 다시 그림 |
| `png_manifest.json` | 각 PNG를 렌더링한 SVG의 SHA-256. SVG가 바뀌면 PNG를 다시 렌더링하고 갱신 |
| `test_progress_map.py` | 오프라인 회귀 테스트(최신 여부, 원본 문구 순서·학습 색상 보존, Badge 위치, PNG 최신 여부, Explorer 고정 사본 원본 일치) |

## Badge 의미

Badge는 **기술 유형** 또는 **이 과정에서 그 블록을 구현하는 제품·프레임워크**를 나타냅니다.
개념이 특정 제품에 독점적으로 속한다는 뜻이 아닙니다. 지도 하단 범례에 이 문장을 항상 함께 표시합니다.

| 빌딩블록 | Badge | 비고 |
|---|---|---|
| React / Vercel | UI / Cloud | UI 라이브러리 / 클라우드 배포 |
| FastAPI | Framework | |
| LLM API | OpenAI | 이 과정에서 쓰는 제공자 |
| AgentOps | Practice | 같은 이름의 제품이 아니라 운영 관행 |
| LangChain | Framework | |
| Retriever | LangChain | 일반 개념, 이 과정의 구현 기술 |
| Advanced RAG | Technique | |
| LangGraph | Framework | |
| Checkpoint | LangGraph | 일반 개념, 이 과정의 구현 기술 |
| Agent | LangChain / LangGraph | 일반 개념, 이 과정의 구현 기술 |
| Harness | Pattern | |
| Multi-Agent / MCP | Pattern / Protocol | |
| PDF · Embedding | Pipeline | |
| Supabase · pgvector | Platform / Extension | Supabase = 플랫폼, pgvector = PostgreSQL 확장 |
| LangSmith | Platform | |
| GitHub · CI | Platform / Practice | GitHub = 플랫폼, CI = 개발 관행 |

## 디자인 규칙

- 16개 블록, 4개 영역, 학습 진도 색상(이전 #2976b5 / 오늘 #c76a10 / 후속 #a6b0bc)은 원본 그대로 둡니다.
- Badge: 흰 바탕, 회색 테두리(#b7c0cb), 글자 #3f4b59, 14px·600, 높이 22px, 좌우 여백 9px, 블록 우측 상단(6px 안쪽).
- 블록 높이를 80px에서 92px로 늘리고 제목·부제목 기준선을 53px·78px로 내려 Badge 줄과 분리합니다. 영역 높이는 110px입니다.
- 캔버스는 1280×720을 유지합니다. 오늘의 핵심 막대와 범례는 그만큼 위로 붙입니다.
- 최소 간격: Badge–제목 5px, 제목–부제목 3px, 글자–블록 테두리 4px. `test_progress_map.py`가 검사합니다.
- Badge가 200px보다 넓어지면 생성을 중단합니다. 표기를 줄이세요.

## 사용법

```bash
python tools/progress_map/build_progress_map.py            # enabled_chapters 전체 생성
python tools/progress_map/build_progress_map.py --check    # 커밋된 SVG가 최신인지 확인
python tools/progress_map/build_progress_map.py --check-copy chapter03 <다른 저장소의 사본 경로>
python -m unittest -v tools/progress_map/test_progress_map.py
```

- 원본을 git 기록(`source_commit`)에서 읽습니다. CI에서는 `fetch-depth: 0`으로 checkout해야 합니다.
- PNG 미리보기(1920×1080)는 브라우저로 SVG를 렌더링해 같은 이름의 `.png`로 저장합니다.

## 표기·규칙을 바꿀 때

1. `badges`(전체 공통) 또는 `chapter_overrides.chapterNN`(특정 Chapter만)을 고칩니다.
2. `python tools/progress_map/build_progress_map.py`로 10개 SVG를 다시 만들고, 브라우저로 PNG(1920×1080)를 다시 렌더링합니다.
3. 1280·960·768px 표시 폭에서 겹침과 잘림을 확인하고 테스트를 실행합니다.
4. 비공개 저장소의 사본 `book/lessons/advanced-rag/chapter03/figures/advanced_rag_ch03_00_progress.svg`를 같이 교체하고 `--check-copy`로 확인합니다.
   다른 Chapter의 HTML은 공개 main 이미지를 URL로 불러오므로 병합만 하면 반영됩니다.

## 작은 화면에서 읽기

1280px로 표시할 때 Badge 글자는 14px이고, 960px에서는 10.5px, 768px에서는 8.4px입니다.
Chapter 03 HTML의 이미지 확대 기능은 화면 폭이 넓을 때만 크게 보여 줍니다(1366px 화면에서 12.8px, 1920px에서 14px).
768px 화면에서는 확대 창이 화면 폭에 맞춰지므로 더 커지지 않습니다. 이때는 확대 창의 "새 탭에서 원본 보기"로 SVG를 열고 브라우저 확대(Ctrl + 휠, 핀치)를 쓰면 벡터라서 선명하게 커집니다.
