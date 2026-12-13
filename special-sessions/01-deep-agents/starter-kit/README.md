# SS01 SafetyMate Starter Kit

**From RAG to Personal AI Agent — LangChain Deep Agents 기반 산업안전 AI 서비스 개발** (4시간 실습)

현장 이벤트가 도착하면 담당자 프로필과 이전 판단을 참고해, 공공 안전자료를 검색하고, 조치가 필요한지
(ACTION / SILENT / HOLD) 판단하고, 사람 승인(HITL)을 거쳐 Markdown 보고서를 만드는 **개인 맞춤 안전 에이전트**를 만든다.

- UI(React), FastAPI, DB 스키마·마이그레이션, SSE 배관, 이벤트 재생, 프로필, 승인 화면은 **미리 제공**한다.
- 학생은 **에이전트의 핵심부**(지식 베이스 → Deep Agent → 개인 에이전트 → 서비스 연결)를 **TODO 18개**(ID 기준: 1교시 5, 2교시 4, 3교시 4, 4교시 5)로 채운다.
  TODO 1-5와 4-3은 코드 블록이 두 곳(1-5a·1-5b, 4-3a·4-3b)이라, 학생 파일 안의 TODO 코드 블록은 모두 20개다.
- 단계·파일·명령·통과 기준의 정본은 [STEPS.md](STEPS.md), 데이터 라이선스와 완성 코드 공개 정책은 [DATA.md](DATA.md), 코드 라이선스(MIT, 이 폴더 한정)는 [LICENSE](LICENSE)와 §8에 있다.

## 0. 준비물

| 항목 | 버전 | 확인 명령 |
|---|---|---|
| 운영체제 · 셸 | Windows 10/11, **Windows PowerShell 5.1**(Windows 기본 셸) | `$PSVersionTable.PSVersion` |
| Python | **3.12** | `py -3.12 --version` |
| Node.js | **22.13 이상(22.x) 또는 24 LTS**(npm 포함). 최소 20.19(화면 실행만 가능, 프런트엔드 단위 시험은 22.13+/24 필요). 20.19 미만이면 `check-env.ps1`이 FAIL | `node --version` |
| PostgreSQL + pgvector | 옵션 A(기본): 내 PC의 PostgreSQL 16/17에 pgvector **0.8 이상**(검색이 `hnsw.iterative_scan`을 씀) · 옵션 B(로컬 PostgreSQL이 없을 때): Docker Desktop | 아래 1-2 참고 |
| OpenAI API 키 | Live 실습용. **각자 본인 키**(비용 본인 부담). 없으면 오프라인 데모로 진행 | — |
| LangSmith API 키 | 선택(Trace 보기). 각자 본인 LangSmith 계정의 키 | — |

저장소는 **짧은 경로**(예: `C:\ss01` 또는 `D:\ss01`)에 clone한다. 경로가 길면 `npm ci`·`pip install`이 Windows 경로 길이 제한(260자)에 걸려
실패할 수 있다(`setup.ps1`은 Kit 경로가 90자를 넘고 Windows 긴 경로 설정이 꺼져 있으면 경고만 낸다. 설정은 바꾸지 않는다).

```powershell
git clone https://github.com/GilbertMoon/ai-agent-practice.git C:\ss01
cd C:\ss01\special-sessions\01-deep-agents\starter-kit
```

git 없이 받으려면 https://github.com/GilbertMoon/ai-agent-practice/archive/refs/heads/main.zip 을 받아 `C:\ss01`에 푼다
(Kit 폴더: `C:\ss01\ai-agent-practice-main\special-sessions\01-deep-agents\starter-kit`).
파일 탐색기에서 푼 스크립트가 막히면 Kit 폴더에서 `Get-ChildItem -Recurse | Unblock-File`을 한 번 실행한다.

**이미 저장소를 받아 둔 경우(이전 안내의 `-b ss01-deep-agents` 포함)** 다시 받을 필요가 없다. 최신 내용으로 맞추려면 저장소 폴더에서 다음을 실행한다.
`git pull --ff-only`는 내가 고친 파일을 덮어쓰지 않는다. 같은 파일이 원격에서도 바뀌었으면 아무것도 바꾸지 않고 멈춘다. 그때는 내 TODO 작업을
`git stash`로 잠시 치운 뒤 다시 받고 `git stash pop`으로 되돌린다(충돌이 나면 강사에게 알린다).

```powershell
cd C:\ss01
git status            # 내가 고친 파일 확인
git pull --ff-only
```

PowerShell 창을 열고 Kit 폴더로 이동한 뒤, 창마다 한 번 실행 정책을 풀어 준다.

```powershell
cd <저장소>\special-sessions\01-deep-agents\starter-kit
Set-ExecutionPolicy -Scope Process Bypass
```

## 1. 설치(수업 전에 끝내 두기)

### 1-1. 패키지 설치

```powershell
.\scripts\setup.ps1
```

이 스크립트는 다음을 한다.
- Python 가상환경(`.venv`)을 만들고, 버전을 고정한 패키지를 설치한 뒤 `pip check`를 돌린다.
- 프런트엔드에서 `npm ci`를 실행한다.
- `.env`가 없으면 `.env.example`을 복사해 만들고, DB 비밀번호만 무작위 값으로 채운다.

마지막 줄에 `SETUP: PASS`가 나오면 된다.

### 1-2. DB 준비: 옵션 A(기본) 또는 B

**옵션 A(기본): 내 PC에 설치한 PostgreSQL + pgvector(Docker 불필요)**
1. pgvector 확장(**0.8 이상**)을 설치한다. Windows에서는 PostgreSQL 설치 관리자(Stack Builder)나 pgvector 릴리스를 쓴다.
   확장을 만들 권한(CREATE EXTENSION)이 있는 계정이거나, 관리자가 DB에 `vector` 확장을 미리 만들어 두어야 한다.
   0.8 미만이면 `init-db.ps1`과 `check-env.ps1`이 FAIL로 알려 준다. `vector`가 없거나 0.8 미만인데 올리기 어렵다면 옵션 B(Docker)를 쓴다.
2. `.env`의 `SS01_DATABASE_URL`을 내 서버에 맞게 고친다. `setup.ps1`이 만든 `.env`의 기본값은 옵션 B(Docker, 포트 **5433**)를 가리키므로
   옵션 A에서는 반드시 바꾼다. 예: `postgresql://postgres:<비밀번호>@127.0.0.1:5432/ss01_student`
   - DB 이름은 `ss01_` 로 시작하고, 소문자·숫자·밑줄만 쓴다.
   - DB가 없으면 `init-db.ps1`이 만든다(계정에 CREATEDB 권한 필요).
3. `.\scripts\init-db.ps1`

**옵션 B: 로컬 PostgreSQL이 없을 때 Docker**(`.env`의 DB 줄은 setup.ps1이 만든 그대로 둔다)
```powershell
.\scripts\start-db-docker.ps1      # pgvector/pgvector:pg17 컨테이너(digest 고정, pgvector 1.0.0), 127.0.0.1:5433
.\scripts\init-db.ps1
```

`init-db.ps1`은 DB **2개**(`<이름>`, `<이름>_offline`)를 만들고 준비한다. 둘 다 `INIT-DB: PASS`가 나와야 한다.
세 번째 DB `<이름>_test`는 `init-db.ps1`이 아니라 자동 검사(`check-step.ps1`)가 처음 실행될 때 만든다.

| DB | 용도 | 내용 | 만드는 명령 |
|---|---|---|---|
| `<이름>` | Live용 | 실제 임베딩을 넣을 곳 | `init-db.ps1` |
| `<이름>_offline` | 오프라인 데모용 | 합성 교육용 문서 | `init-db.ps1` |
| `<이름>_test` | 자동 검사용 | 합성 시험 코퍼스 | `check-step.ps1`(검사 때 자동 생성) |

### 1-3. 환경 점검

```powershell
.\scripts\check-env.ps1          # 키 없이: Node.js·npm 패키지·Python·Python 패키지·.env·DB 연결·pgvector·키 설정 여부
.\scripts\check-env.ps1 -Live    # 키를 넣은 뒤: LLM·Embedding 실제 호출 1회씩(비용 아주 적음)
```

키는 `.env`에 직접 넣는다. 화면에는 set/missing만 표시된다. `.env`·`.env.example`은 VS Code 같은 편집기로 연다
(UTF-8 파일이라 PowerShell 5.1의 `Get-Content`·`type`으로 보면 한글 주석이 깨져 보인다).

| 키 | 필수 여부 |
|---|---|
| `OPENAI_API_KEY` | Live 실습에 필요. **각자 본인의 OpenAI 키**(비용 본인 부담, Live 에이전트 1회 약 12만~15만 토큰). 키가 없으면 오프라인 데모로 진행 |
| `CHAT_MODEL` | `.env.example`에 `gpt-6-luna`로 들어 있다(바꾸지 않는다) |
| `LANGSMITH_API_KEY` | 선택. 각자 본인 LangSmith 계정의 키. Trace를 보려면 `LANGSMITH_TRACING=true`로 바꾼다 |

여러 프로젝트가 같은 키 파일을 쓴다면 `.env`에 `SS01_SHARED_ENV_FILE=<키 파일 경로>`를 적어도 된다.
**`.env`는 Git에 올리지 않는다**(`.gitignore`에 포함).

## 2. 오프라인 모드와 Live 모드: 반드시 구분하기

| | Live(실습 본편) | 오프라인(키 없이 따라가기·데모) |
|---|---|---|
| 지식 베이스 | 공공 PDF 7종을 **실제 임베딩**(text-embedding-3-small) 후 pgvector 검색 | 합성 교육용 문서 3개(청크 6개) + 키워드 검색 |
| 모델 | 실제 LLM | 이벤트별 **고정 대본 모델**(판단 품질 시연이 아님) |
| DB | `<이름>` | `<이름>_offline` |
| 비용 | 발생(아래 참고) | 없음, 외부 호출 없음 |
| 명령 | `-Offline` 없이 | `-Offline` 붙여서 |

- **1교시 임베딩 실습은 Live로만 한다.** 오프라인은 실습을 대신하지 않는다.
- 키가 없거나 네트워크가 막힌 학생은 오프라인 명령으로 **흐름만** 따라간다.
- 자동 검사(`check-step.ps1`)는 둘 다 아니다. 별도 시험 DB에서 가짜 임베딩과 대본 모델로 **내 코드만** 확인한다.

## 3. 수업 진행(4교시)

각 단계의 정확한 명령, 기대 출력, PASS 기준은 [STEPS.md](STEPS.md)에 있다. 공통 흐름은 다음과 같다.

1. 학생 파일의 `[TODO x-y]` 블록 주석을 읽고, 안내된 코드를 쓴다. 대부분의 블록 주석에는 쓸 코드가 그대로 적혀 있지만,
   **직접 작성 블록 6개**(1-5b, 2-1, 2-2, 3-2, 4-3a, 4-3b)의 주석에는 정답 코드 없이 **힌트(검사가 확인하는 것)만** 있다.
   막히면 강의안의 "막히면 정답 보기"나 해당 교시 체크포인트(`checkpoints\cp0N\`) 파일을 본다.
2. 아래 명령으로 확인한다. 표에서 내 TODO가 `PASS`가 되면 다음으로 넘어간다.
   ```powershell
   .\scripts\check-step.ps1 -Step 1 -Todo 1-1
   ```
3. 교시가 끝나면 `.\scripts\check-step.ps1 -Step N`을 실행해 마지막 줄 `STEP N: PASS`를 확인한다.

| 교시 | 주제 | TODO | 핵심 확인 |
|---|---|---|---|
| 1 Build the Knowledge | 로딩 → 청킹·메타데이터 → 임베딩 → pgvector 저장 → 유사도 검색 → 검색 확인 | 1-1 ~ 1-5 | `fetch-corpus.ps1 -Sample` → `index-corpus.ps1 -Sample` → `knowledge.ps1 -Search` → `check-step -Step 1 -Live` |
| 2 Build the Deep Agent | RAG Tool, Tool calling, `create_deep_agent`, write_todos, LangSmith | 2-1 ~ 2-4 | `ask.ps1 -Question "..."` |
| 3 Build the Personal Agent | 이벤트 흐름, 프로필, 이전 판단, Subagent, 파일시스템, ACTION/SILENT/HOLD, 중복·정정 | 3-1 ~ 3-4 | `replay-event.ps1 -Offline -Reset -All` |
| 4 Build the Product | FastAPI+React 연결, SSE, 승인/거절(HITL), Markdown 보고서, Deep Agent vs Single-call | 4-1 ~ 4-5 | `init-db.ps1 -ResetRuntime -Offline` → `start-backend.ps1 -Offline` + `start-frontend.ps1`(브라우저 승인 흐름), `compare.ps1`(Live, 강사 시연), `check-ui.ps1`(수업 후·선택) |

### 놓쳤을 때: 체크포인트

```powershell
.\scripts\restore-checkpoint.ps1 -Checkpoint cp02          # 미리보기: 무엇이 바뀌는지만 표시
.\scripts\restore-checkpoint.ps1 -Checkpoint cp02 -Apply   # 실제 복구
```

`-Apply`는 다음 순서로 동작한다.
1. 바뀔 파일을 먼저 `backups\<시각>-before-cp02\`에 백업한다.
2. 파일을 교체한다.
3. 바뀐 파일 목록과 되돌리는 명령을 출력한다.

`-Apply` 없이는 아무것도 바꾸지 않는다.

| 체크포인트 | 상태 |
|---|---|
| cp01 | 1교시 완성 |
| cp02 | 2교시 완성 |
| cp03 | 3교시 완성 |
| cp04 | 전체 완성 |
| cp00 | 처음 받은 상태 |

체크포인트는 정답이기도 하다. 먼저 스스로 해 보고, 막히거나 시간이 부족할 때 쓴다.

## 4. 비용과 시간(검증 환경 측정값)

검증 환경은 Windows 10, PowerShell 5.1, Python 3.12, 로컬 pgvector, 국내 유선망이다.

| 작업 | 측정 시간 | 비고 |
|---|---|---|
| `setup.ps1`(venv + pip + pip check + npm ci) | 약 160초 | 패키지 캐시가 없는 PC·느린 망에서는 더 걸린다. **수업 전에** 끝낸다. |
| `init-db.ps1`(DB 2개 생성·마이그레이션·시드) | 약 3초 | |
| `check-env.ps1` / `-Live` | 약 1초 / 약 9초 | |
| `fetch-corpus.ps1 -Sample`(7종, 약 17.5MB) | 약 3초 | 기관 서버 상태에 따라 다르다. |
| `index-corpus.ps1 -Sample`(실제 임베딩) | 약 8초 | 청크 35개, 임베딩 토큰 약 19,000 |
| `check-step.ps1 -Step N`(교시별 자동 검사) | 7~12초 | 1교시 7초, 2교시 7초, 3교시 11초, 4교시 12초 |
| `check-step.ps1 -Step 1 -Live` | 약 10초 | |
| `ask.ps1 -Offline` / Live | 약 7초 / 약 17초 | Live: 모델 메시지 8개, 검색 1회 |
| `replay-event.ps1 -Offline -Reset -All`(7건) | 약 10초 | |
| `check-ui.ps1`(브라우저 화면 점검) | 약 110초 | 서버 2개 시작과 Playwright 실행 포함 |
| Live 에이전트 1회(E01, 승인 대기까지) | 약 65초 | 모델 호출 22회, 도구 호출 19회, Subagent 2회, 토큰 약 128,000 |
| 승인 후 재개(Live) | 약 8초 | 모델 호출 1회 |
| `compare.ps1`(Single-call 1회) | 약 13초 | 모델 호출 1회, 토큰 약 6,700 |

Live 에이전트는 실행 1회에 토큰 약 13만 개를 쓴다. 이 측정에서 Single-call은 같은 판단(ACTION)을 냈고, 토큰은 약 1/20이었다.
비용 차이가 무엇을 사는지가 4교시 분석의 주제다. 계획, 위임, 중간 산출물, 근거 수, 승인 후 재개가 그 후보다.
수강생 전원이 Live 에이전트를 여러 번 돌리면 비용과 속도 제한(rate limit)이 문제가 될 수 있다. 3교시 반복 실습은 오프라인으로 하고, Live는 1~2회만 권장한다.

## 5. 폴더 구조

```text
starter-kit/
├─ STEPS.md, README.md, DATA.md
├─ .env.example              # 자리표시 값만 있음. setup.ps1이 .env로 복사
├─ docker-compose.yml        # 옵션 B DB
├─ scripts/                  # PowerShell 5.1 스크립트(모두 이 폴더 기준 상대 경로)
├─ backend/
│  ├─ app/                   # FastAPI 앱. TODO가 있는 학생 파일 14개 포함
│  ├─ migrations/            # 001~003 SQL
│  ├─ tests/                 # 교시별 자동 검사(pytest 마커 step1~step4)
│  └─ requirements.txt, constraints.txt
├─ frontend/                 # React 19 + Vite 대시보드(완성본 제공)
├─ data/
│  ├─ corpus/manifest.json   # 공공 PDF 20종 목록(URL, SHA-256은 수동 받기 D18을 뺀 19종). 원문은 미포함
│  ├─ events/, profiles/     # 합성 이벤트·가상 담당자
│  └─ fixtures/              # 오프라인·검사용 합성 교육용 문서
├─ checkpoints/cp00~cp04/    # 교시별 학생 파일 상태
└─ tools/                    # 유지보수자용: TODO 템플릿과 체크포인트 생성기
```

## 6. 자주 막히는 곳

| 증상 | 조치 |
|---|---|
| `스크립트를 실행할 수 없습니다` | `Set-ExecutionPolicy -Scope Process Bypass` |
| `INIT-DB: FAIL`, `vector` 확장 오류 | 옵션 A: pgvector 미설치. 옵션 B로 바꾸거나 확장을 설치한다. |
| `INIT-DB: FAIL — pgvector 0.x은 너무 낮습니다` | 옵션 A: pgvector를 0.8 이상으로 올리고 DB에서 `ALTER EXTENSION vector UPDATE;`. 어렵다면 옵션 B. |
| `INIT-DB: FAIL`, 접속 오류 | 옵션 B: `.\scripts\start-db-docker.ps1`을 다시 실행한다. 옵션 A: `.env`의 주소·계정·포트를 확인한다. |
| 옵션 B에서 `.env`를 지우고 `setup.ps1`을 다시 실행한 뒤 접속 오류(비밀번호 인증 실패) | DB 비밀번호는 Docker 볼륨을 처음 만들 때 정해진다. 새 `.env`의 비밀번호는 기존 볼륨과 다르다(`setup.ps1`이 경고를 낸다). 이전 `.env`를 되살리거나, **DB 데이터(색인·실행 기록)를 모두 지워도 될 때만** Kit 폴더에서 `docker compose down -v` → `.\scripts\start-db-docker.ps1` → `.\scripts\init-db.ps1`. |
| 포트 5433이 이미 사용 중 | `.env`의 `SS01_PG_PORT`와 `SS01_DATABASE_URL` 포트를 같이 바꾼다. |
| `FETCH`에서 `MISMATCH` | 기관이 파일을 바꿨다. DATA.md 1절을 참고한다. |
| `FETCH`에서 `sha256 미등록 — 대조 생략` | 수동 받기 문서(D18)는 SHA-256이 등록되지 않아 같은 파일인지 확인하지 않는다. 실습 표본 7종과는 무관하다. |
| `check-step` 표에 `TODO` | 그 TODO의 `NotImplementedError`가 아직 남아 있다. 블록 주석의 안내(코드 또는 힌트)대로 쓰고 `raise` 줄을 지운다. |
| 앞 TODO 메시지가 뒤 TODO 검사에서 보임(`TODO … 먼저 필요 → [TODO x-y]`) | 뒤 TODO가 앞 TODO 코드를 쓰기 때문이다(FAIL이 아니다). 앞 TODO부터 PASS로 만든다. |
| 프런트엔드 포트 충돌(`Port 5173 is already in use`) | `.\scripts\start-frontend.ps1 -Port 5174` (백엔드가 8001이 아니면 `-BackendPort`도 함께 준다). 브라우저는 `http://127.0.0.1:5174` |
| 화면에서 E01을 수신했는데 승인 버튼이 없음(`이미 처리한 같은 버전`, `대체되었습니다`) | 3교시 재생에서 E01이 이미 처리되었다. 서버를 끄고 `.\scripts\init-db.ps1 -ResetRuntime -Offline` 후 다시 시작한다. |
| 백엔드 포트 충돌(`[Errno 10048]`) | 창 1 `.\scripts\start-backend.ps1 -Port 8002`(4교시 Offline 단계면 `-Offline -Port 8002`), 창 2 `.\scripts\start-frontend.ps1 -Port 5174 -BackendPort 8002`, 브라우저 `http://127.0.0.1:5174`. `-Port`는 그 서버 자신의 포트, `-BackendPort`는 화면이 API를 보낼 백엔드 포트(창 1의 `-Port`와 같은 값)다 |
| Live 명령이 키 오류 | `.\scripts\check-env.ps1 -Live`로 확인한다. 키가 없으면 같은 명령에 `-Offline`을 붙여 흐름만 따라간다. |
| `.env`에 키를 넣었는데 `check-env.ps1 -Live`의 LLM 호출이 FAIL(401) | 시스템(사용자) 환경 변수 `OPENAI_API_KEY`가 따로 설정돼 있으면 `.env`보다 그 값이 먼저 쓰인다. 현재 창에서 `Remove-Item Env:OPENAI_API_KEY` 후 다시 실행한다(영구히 바꾸려면 Windows 환경 변수 설정에서 지운다). |
| `npm ci`·`pip install`이 `파일 이름이 너무 깁니다`·경로 오류로 실패 | Kit 경로가 너무 길다. 저장소를 `C:\ss01` 같은 짧은 경로에 다시 clone한다. |
| `CHECK-ENV`의 `Node.js` 줄이 FAIL(너무 낮음) | Node.js 22.13 이상(22.x) 또는 24 LTS를 설치한다(최소 20.19). |

## 7. 알려진 한계

- 오프라인 모드의 판단은 이벤트별 고정 대본이다. 에이전트 품질 평가는 Live에서만 의미가 있다.
- Live 판단은 모델·검색 결과에 따라 실행마다 달라질 수 있다. 서버 확정 규칙(TODO 3-4)이 근거·인용이 약한 ACTION을 HOLD로 바꾼다.
- 공공 PDF 주소가 바뀌면 받기가 실패할 수 있다(DATA.md 참고).
- 이 Kit은 교육용이다. 실제 현장의 안전 판단을 대신하지 않는다. 보고서의 법령 표기는 현행 법령으로 다시 확인해야 한다.
## 8. 라이선스와 재사용

이 Kit(`special-sessions/01-deep-agents/starter-kit/` 폴더)의 SS01용으로 새로 작성한 코드에는 [MIT License](LICENSE)가 적용된다.
저장소의 다른 폴더(다른 강의·실습)에는 적용되지 않는다.

| 대상 | 조건 |
|---|---|
| 적용 범위 | 이 폴더의 백엔드·프런트엔드 코드, 스크립트, 도구, 테스트, 체크포인트 cp00~cp04, 문서(README·STEPS·DATA), SS01용으로 직접 만든 합성 데이터(`data/events`, `data/profiles`, `data/fixtures`) |
| 교육·개인 프로젝트 재사용 | 자유롭게 복사·수정·재배포할 수 있다 |
| 포트폴리오 활용 | 개인 저장소에 옮겨 공개해도 된다 |
| 해커톤 프로젝트 확장 | 이 Kit을 출발점으로 쓸 수 있다. 제출물에는 제공받은 부분과 직접 만든 부분을 구분해 적는다(`../hackathon/07-assets-vs-own-work.md`) |
| 고지 유지 | 복사·재배포할 때 `LICENSE`의 저작권 고지와 허가 문구를 함께 둔다 |
| 제3자 자료 | `setup.ps1`이 설치하는 pip·npm 패키지, Docker 이미지(`pgvector/pgvector`)는 각자의 라이선스를 따른다. 공공기관 PDF는 저장소에 없고 각 게시 페이지의 이용 조건을 따른다. PDF로 만든 청크·임베딩·보고서도 원문의 조건을 따른다(`DATA.md`). `data/corpus/manifest.json`의 문서 제목·주소는 각 기관의 것이다 |
| 제공 코드와 학생 구현 | Kit이 제공한 코드(체크포인트의 정답 블록 포함)는 MIT 고지 대상이다. 학생이 `[TODO x-y]` 자리에 직접 쓴 코드는 학생의 것이다. 정답 블록이나 체크포인트를 복구해 쓴 부분은 제공 코드로 표시한다 |
| 해커톤 자료 | 같은 저장소의 `../hackathon/` 문서는 이 LICENSE의 적용 대상이 아니다(교육용 안내 자료). 공식 대회 요건은 주최 측 페이지가 기준이다 |
