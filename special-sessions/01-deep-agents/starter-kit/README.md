# SS01 SafetyMate Starter Kit

**From RAG to Personal AI Agent — LangChain Deep Agents 기반 산업안전 AI 서비스 개발** (4시간 실습)

현장 이벤트가 도착하면 담당자 프로필과 이전 판단을 참고해, 공공 안전자료를 검색하고, 조치가 필요한지
(ACTION / SILENT / HOLD) 판단하고, 사람 승인(HITL)을 거쳐 Markdown 보고서를 만드는 **개인 맞춤 안전 에이전트**를 만든다.

- UI(React), FastAPI, DB 스키마·마이그레이션, SSE 배관, 이벤트 재생, 프로필, 승인 화면은 **미리 제공**한다.
- 학생은 **에이전트의 핵심부**(지식 베이스 → Deep Agent → 개인 에이전트 → 서비스 연결)를 **TODO 18개**(ID 기준: 1교시 5, 2교시 4, 3교시 4, 4교시 5)로 채운다.
  TODO 1-5와 4-3은 코드 블록이 두 곳(1-5a·1-5b, 4-3a·4-3b)이라, 학생 파일 안의 TODO 코드 블록은 모두 20개다.
- 단계·파일·명령·통과 기준의 정본은 [STEPS.md](STEPS.md), 데이터 라이선스와 완성 코드 공개 정책은 [DATA.md](DATA.md), 코드 라이선스(MIT, 이 폴더 한정)는 [LICENSE](LICENSE)와 §8에 있다.
- **기본 경로는 Live다.** 각자 본인 OpenAI 키로 실제 임베딩·pgvector 검색·Deep Agent·Tool Calling·Subagent를 실행하고,
  본인 LangSmith 프로젝트에서 Trace를 보고, 브라우저에서 승인·재개하고, 실제 Single-call과 비교한다.
  Offline(`-Offline`)은 키 미준비·한도 초과·네트워크 장애 때의 대체 경로이자 예외 시나리오 반복용이다. **Offline만으로 Live 실습을 완료 처리하지 않는다**(§2).

## 0. 준비물

| 항목 | 버전 | 확인 명령 |
|---|---|---|
| 운영체제 · 셸 | Windows 10/11, **Windows PowerShell 5.1**(Windows 기본 셸) | `$PSVersionTable.PSVersion` |
| Python | **3.12** | `py -3.12 --version` |
| Node.js | **22.13 이상(22.x) 또는 24 LTS**(npm 포함). 최소 20.19(화면 실행만 가능, 프런트엔드 단위 시험은 22.13+/24 필요). 20.19 미만이면 `check-env.ps1`이 FAIL | `node --version` |
| PostgreSQL + pgvector | 옵션 A(기본): 내 PC의 PostgreSQL 16/17에 pgvector **0.8 이상**(검색이 `hnsw.iterative_scan`을 씀) · 옵션 B(로컬 PostgreSQL이 없을 때): Docker Desktop | 아래 1-2 참고 |
| OpenAI API 키 | **필수(Live 기본 경로)**. 각자 본인 키(비용 본인 부담, 1인 예상 사용량은 §4). 수업 전에 준비하지 못했으면 Offline으로 흐름만 따라가고 `LIVE_PENDING`으로 기록한다 | `.\scripts\check-env.ps1 -Live` |
| LangSmith API 키 | Live 기본 경로에 포함(2교시 이후 Trace 읽기). 각자 본인 LangSmith 계정의 키와 본인 프로젝트 | `.\scripts\check-env.ps1 -Live`의 `LangSmith(선택)` 줄 |

저장소는 **짧은 경로**(예: `C:\ss01` 또는 `D:\ss01`)에 clone한다. 경로가 길면 `npm ci`·`pip install`이 Windows 경로 길이 제한(260자)에 걸려
실패할 수 있다(`setup.ps1`은 Kit 경로가 90자를 넘고 Windows 긴 경로 설정이 꺼져 있으면 경고만 낸다. 설정은 바꾸지 않는다).

```powershell
git clone https://github.com/GilbertMoon/ai-agent-practice.git C:\ss01
cd C:\ss01\special-sessions\01-deep-agents\starter-kit
```

git 없이 받으려면 https://github.com/GilbertMoon/ai-agent-practice/archive/refs/heads/main.zip 을 받아 `C:\ss01`에 푼다
(Kit 폴더: `C:\ss01\ai-agent-practice-main\special-sessions\01-deep-agents\starter-kit`).
파일 탐색기에서 푼 스크립트가 막히면 Kit 폴더에서 `Get-ChildItem -Recurse | Unblock-File`을 한 번 실행한다.

**이미 저장소를 받아 둔 경우(이전 안내의 `-b ss01-deep-agents` 포함)** 다시 받을 필요가 없다. 최신 내용으로 맞추려면 저장소 폴더에서 다음을 실행한다. 이전 안내대로 `ss01-deep-agents` 브랜치로 받았다면 `git pull`만으로는 `main`의 최신 내용으로 바뀌지 않으므로 `git switch main`을 먼저 한다(`switch`가 내 변경 때문에 멈추면 아래 `git stash` 안내를 따르고, 그래도 안 되면 강사에게 알린다).
`git pull --ff-only`는 내가 고친 파일을 덮어쓰지 않는다. 같은 파일이 원격에서도 바뀌었으면 아무것도 바꾸지 않고 멈춘다. 그때는 내 TODO 작업을
`git stash`로 잠시 치운 뒤 다시 받고 `git stash pop`으로 되돌린다(충돌이 나면 강사에게 알린다).

```powershell
cd C:\ss01
git status            # 내가 고친 파일 확인
git fetch origin
git switch main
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

키는 `.env`에 직접 넣는다. 화면에는 set/missing만 표시된다. `.env`·`.env.example`은 VS Code 같은 편집기로 연다
(UTF-8 파일이라 PowerShell 5.1의 `Get-Content`·`type`으로 보면 한글 주석이 깨져 보인다).

| `.env` 항목 | Live 기본 경로에서 할 일 |
|---|---|
| `OPENAI_API_KEY` | **본인 OpenAI 키를 넣는다**(필수). 비용 본인 부담 |
| `CHAT_MODEL` | `.env.example`에 `gpt-6-luna`로 들어 있다(바꾸지 않는다) |
| `OPENAI_EMBEDDING_MODEL` | `text-embedding-3-small`(1536차원). 바꾸지 않는다 |
| `LANGSMITH_API_KEY` | 본인 LangSmith 계정의 키를 넣는다 |
| `LANGSMITH_TRACING` | `.env.example`에는 `false`로 들어 있다. **`true`로 바꾼다**(키와 함께 있어야 Trace가 켜진다) |
| `SS01_LANGSMITH_PROJECT` | `.env.example`에 주석(`# SS01_LANGSMITH_PROJECT=ss01-starter-kit`)으로 들어 있다. 주석을 풀고 **본인 프로젝트 이름**을 적는다. 적지 않으면 `ss01-starter-kit`. 일반 `LANGSMITH_PROJECT`는 Kit이 이 값으로 덮어쓰므로 `SS01_LANGSMITH_PROJECT`를 쓴다 |

그다음 두 명령을 차례로 실행한다. **`-Live` 점검은 수업 전 필수다.**

```powershell
.\scripts\check-env.ps1          # 키 없이: Node.js·npm 패키지·Python·Python 패키지·.env·DB 연결·pgvector·키 설정 여부
.\scripts\check-env.ps1 -Live    # 키를 넣은 뒤: LLM·Embedding 실제 호출 1회씩(수십 토큰) + LangSmith 연결 확인
```

| 확인할 줄 | 통과 기준 |
|---|---|
| `LLM 호출` | `PASS` |
| `Embedding 호출` | `PASS`(`dim 1536`) |
| `LangSmith(선택)` | `PASS`(`project <내 프로젝트>`). 키가 없으면 `INFO`. **이 줄이 FAIL이어도 마지막 줄은 PASS가 될 수 있으므로 직접 확인한다.** PASS여도 `LANGSMITH_TRACING=true`인지는 확인하지 않는다(`.env`를 눈으로 보고, S2-2 ask 출력의 LangSmith 줄로 확인) |
| 마지막 줄 | `CHECK-ENV (Live): PASS` |

여러 프로젝트가 같은 키 파일을 쓴다면 `.env`에 `SS01_SHARED_ENV_FILE=<키 파일 경로>`를 적어도 된다
(그 파일에서는 `OPENAI_API_KEY`, `CHAT_MODEL`, `OPENAI_EMBEDDING_MODEL`, `LANGSMITH_*`만 읽는다. `SS01_LANGSMITH_PROJECT`는 Kit의 `.env`에 적는다).
**`.env`는 Git에 올리지 않는다**(`.gitignore`에 포함).

## 2. 오프라인 모드와 Live 모드: 반드시 구분하기

| | Live(기본 경로, 실습 본편) | 오프라인(대체 경로·반복용) |
|---|---|---|
| 지식 베이스 | 공공 PDF 7종을 **실제 임베딩**(text-embedding-3-small) 후 pgvector 검색 | 합성 교육용 문서 3개(청크 6개) + 키워드 검색 |
| 모델 | 실제 LLM(`gpt-6-luna`) | 이벤트별 **고정 대본 모델**(판단 품질 시연이 아님) |
| DB | `<이름>` | `<이름>_offline` |
| LangSmith Trace | 본인 프로젝트에 기록 | 꺼짐 |
| 비용 | 발생(토큰, §4) | 없음, 외부 호출 없음 |
| 명령 | `-Offline` 없이 | `-Offline` 붙여서 |

- **모든 학생의 기본 경로는 Live다.** 1교시 색인·검색, 2교시 ask, 3교시 E01 재생, 4교시 브라우저 승인과 비교를 Live로 한다.
- Offline은 지우지 않는다. 키 미준비·한도 초과(429)·네트워크 장애 때의 대체, 예외 시나리오(중복·정정·무관·정보 부족·해결·거절(근거 부족은 E05 별도 재생)) 반복, 진도 복구에 쓴다.
- **Offline으로 확인한 것은 `OFFLINE_PASS`이고 Live 완료가 아니다.** Live를 못 한 단계는 `LIVE_PENDING`으로 적고 수업 후 Live로 다시 확인한다.
- 자동 검사(`check-step.ps1`)는 둘 다 아니다. 별도 시험 DB에서 가짜 임베딩과 대본 모델로 **내 코드만** 확인한다. 결과는 "자동 검사 PASS"로 따로 적는다.

### 실습 상태 표기

| 표기 | 뜻 |
|---|---|
| `LIVE_PASS` | 실제 OpenAI·pgvector·Deep Agent로 실행했고 PASS 기준을 실제 출력으로 확인 |
| `OFFLINE_PASS` | `-Offline`(고정 대본)으로 흐름을 확인. **Live 완료가 아니다** |
| `LIVE_PENDING` | 키·한도·네트워크 문제로 Live를 아직 못 함. 수업 후 Live 재검증 필요 |
| `FAIL` | 실행했지만 기준 미충족(오류와 복구 시도를 함께 기록) |
| `BLOCKED` | 환경 문제(DB 접속 불가 등)로 실행 자체가 막힘 |
| `NOT_RUN` | 아직 실행 안 함 |

에이전트가 내는 `HOLD`(근거 부족으로 보류)는 **업무 판단 결과**이지 실습 상태가 아니다. Live 재생 결과가 HOLD여도 PASS 기준을 채웠다면 `LIVE_PASS`다.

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

| 교시 | 주제 | TODO | 핵심 확인(Live 기본 경로) | Offline 대체·반복 |
|---|---|---|---|---|
| 1 Build the Knowledge | 로딩 → 청킹·메타데이터 → 임베딩 → pgvector 저장 → 유사도 검색 → 검색 확인 | 1-1 ~ 1-5 | `fetch-corpus.ps1 -Sample` → `index-corpus.ps1 -Sample` → `knowledge.ps1 -Search "..."` → `check-step.ps1 -Step 1 -Live` | 없음(임베딩 실습은 Live로만). 키가 없으면 `LIVE_PENDING` |
| 2 Build the Deep Agent | RAG Tool, Tool calling, `create_deep_agent`, write_todos, LangSmith Trace | 2-1 ~ 2-4 | `ask.ps1 -Question "..."` → 본인 LangSmith 프로젝트에서 `ss01_basic_agent` Trace 확인 | `ask.ps1 -Offline -Question "..."` |
| 3 Build the Personal Agent | 이벤트 흐름, 프로필, 이전 판단, Subagent, 파일시스템, ACTION/SILENT/HOLD, 중복·정정 | 3-1 ~ 3-4 | `replay-event.ps1 -Event E01_scaffold_fall_v1.json`(`-Reset` 없이). 승인 대기 건을 4교시까지 그대로 둔다 | **필수 학습 활동(S3-4 (3))**: `replay-event.ps1 -Offline -Reset -All`(예외 시나리오 7건, Offline DB만 사용, `OFFLINE_PASS`, Live 대체 아님) |
| 4 Build the Product | FastAPI+React 연결, SSE, 승인/거절(HITL), Markdown 보고서, Deep Agent vs Single-call | 4-1 ~ 4-5 | `start-backend.ps1` + `start-frontend.ps1` → 3교시 E01 실행을 열어 승인 → E08 수신·거절 → `compare.ps1 -Event E01_scaffold_fall_v1.json` | `init-db.ps1 -ResetRuntime -Offline` → `start-backend.ps1 -Offline`, `check-ui.ps1`(수업 후·선택) |

### Live 기본 경로: 교시 사이에 이어지는 실행 상태

CLI(`replay-event.ps1`, `compare.ps1`)와 백엔드(`start-backend.ps1`)는 Live에서 **같은 메인 DB**(`<이름>`)를 쓴다.
그래서 3교시에 만든 승인 대기 건을 4교시 화면에서 열어 승인하고, 4교시 비교가 그 기록을 읽는다.

| 시점 | 명령·화면 | 다음 교시로 넘기는 것 |
|---|---|---|
| 수업 전 | `check-env.ps1 -Live` → `CHECK-ENV (Live): PASS` | 동작하는 키·LangSmith 프로젝트 |
| 1교시 | `index-corpus.ps1 -Sample` → `INDEX: PASS`, `check-step.ps1 -Step 1 -Live` → `STEP 1 LIVE: PASS` | 메인 DB의 실제 임베딩 색인 |
| 2교시 | `ask.ps1 -Question "비계 작업발판 추락을 막으려면?"` → `ASK: PASS` | Trace 읽는 법 |
| 3교시 | `replay-event.ps1 -Event E01_scaffold_fall_v1.json` → 대개 `WAITING_APPROVAL`·`PENDING_APPROVAL` | **E01 승인 대기 건**(사용자 `u-construction`) |
| 4교시 | 화면에서 프로필 `건설현장 안전관리자 (합성)` → E01 실행 열기 → 승인 → E08 `수신` → 거절 → `compare.ps1 -Event E01_scaffold_fall_v1.json` | 비교표, 실행 기록 |

**이 연결을 끊는 행동(하지 않는다)**
- Live에서 `replay-event.ps1 -Reset`(`-Offline` 없이) 또는 `init-db.ps1 -ResetRuntime`(`-Offline` 없이)을 실행하면 메인 DB의 실행 이력이 모두 지워진다.
  3교시 승인 대기 건과 4교시 비교에 쓸 E01 기록이 사라진다. 색인·프로필은 남는다. Offline 초기화는 항상 `-Offline`을 함께 붙인다.
- Live CLI 실행(`replay-event.ps1` 등)이 끝나기 전에 Ctrl+C로 끊거나 `start-backend.ps1`을 켜지 않는다. 백엔드가 시작될 때 진행 중이던 실행을 `FAILED`로 닫는다.
- **TODO 4-1이 PASS가 되기 전에는 승인하지 않는다.** 승인 처리가 실패하면 그 승인과 실행이 `FAILED`가 되고 되돌릴 수 없다.
- E08(`EVT-SCF-001 v2`, 같은 사건의 실질 정정)은 **E01 승인을 끝낸 뒤** 수신한다. E01이 승인 대기인 채로 E08이 도착하면 E01 승인 요청은 새 버전에 의해 무효화(`SUPERSEDED`)된다.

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
| `check-env.ps1` / `-Live` | 약 1초 / 약 9초 | `-Live`: 수십 토큰 |
| `fetch-corpus.ps1 -Sample`(7종, 약 17.5MB) | 약 3초 | 기관 서버 상태에 따라 다르다. |
| `index-corpus.ps1 -Sample`(실제 임베딩) | 약 5~8초 | 청크 35개(참고 실측값), 임베딩 토큰 약 19,000 |
| `check-step.ps1 -Step N`(교시별 자동 검사) | 7~12초 | 1교시 7초, 2교시 7초, 3교시 11초, 4교시 12초 |
| `check-step.ps1 -Step 1 -Live` | 약 10초 | 질의 임베딩 소량 |
| `ask.ps1 -Offline` / Live | 약 7초 / 약 9~17초 | Live: 모델 호출 4회, 검색 1회, 토큰 약 2만 |
| `replay-event.ps1 -Offline -Reset -All`(7건) | 약 10초 | |
| `check-ui.ps1`(브라우저 화면 점검) | 약 110초 | 서버 2개 시작과 Playwright 실행 포함 |
| Live 에이전트 1회(E01, 승인 대기까지) | 약 65초(1~3분 가능) | 모델 호출 20~25회, 도구 호출 약 20회, Subagent 2회, 검색 3회, 토큰 약 12만~16만 |
| 승인 후 재개(Live) | 약 4~8초 | 모델 호출 1회, 토큰 약 8천 |
| `compare.ps1`(Single-call 1회) | 약 13초 | 모델 호출 1회, 토큰 약 6,600~7,000 |

이 측정에서 Single-call은 Deep Agent와 같은 판단(ACTION)을 냈고, 토큰은 약 1/20이었다.
비용 차이가 무엇을 사는지가 4교시 분석의 주제다. 계획, 위임, 중간 산출물, 근거 수, 승인 후 재개가 그 후보다.
Live 결과(판단·토큰·시간)는 실행마다 달라진다. 위 값은 참고값이며 PASS 기준이 아니다.

### 학생 1인 Live 예상 사용량(참고)

비용은 **토큰으로만** 적는다. 단가를 확인하지 않았으므로 금액은 적지 않는다(본인 요금제의 단가로 직접 계산한다).

| 단계 | 사용량 |
|---|---|
| `check-env.ps1 -Live` | 수십 토큰 |
| 1교시 색인 | 임베딩 약 1.9만 토큰 |
| 1교시 검색·`check-step.ps1 -Step 1 -Live` | 질의 임베딩 소량 |
| 2교시 ask | 약 2만 토큰 |
| 3교시 E01 재생 + 4교시 승인 후 재개 | 약 12만~16만 + 약 8천 토큰 |
| 4교시 E08 수신(거절 시나리오) | 약 12만~16만 토큰(추정, E01 기준. 직접 측정 아님) |
| 4교시 compare | 약 7천 토큰 |
| **합계** | **약 30만~40만 토큰(추정)**(실행에 따라 다르다) |

- 개인 키의 사용 한도(분당 토큰 등)가 낮으면 `429`(rate limit)가 날 수 있다. Kit은 모델 호출을 2회까지 다시 시도한다. 그래도 실패하면 잠시 뒤 다시 하거나 그 단계를 `LIVE_PENDING`으로 적는다.
- 같은 Live 에이전트 실행을 여러 번 반복하지 않는다. 예외 시나리오 반복은 Offline으로 한다.
- 30명이 동시에 Live를 실행하는 부하는 측정하지 않았다. 동시 실행 성능은 보장하지 않는다.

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
| Live 화면에서 E01을 다시 `수신`했더니 `이미 처리한 같은 버전입니다(기존 실행을 표시).` | 정상이다. 3교시에 E01을 이미 처리했으므로 새 실행 없이 기존 실행이 열린다. 그 실행(또는 `처리 이력`·`승인함`의 `실행 열기`)에서 승인한다. 메인 DB를 초기화하지 않는다. |
| Offline 화면에서 E01을 수신했는데 승인 버튼이 없음(`이미 처리한 같은 버전`, `대체되었습니다`) | Offline 재생에서 E01이 이미 처리되었다. 서버를 끄고 `.\scripts\init-db.ps1 -ResetRuntime -Offline` 후 `.\scripts\start-backend.ps1 -Offline`으로 다시 시작한다(Offline DB만 비운다). |
| Live `replay-event.ps1` 출력에 `(이미 처리한 같은 버전 → 새 실행 없음. 처음부터 다시 보려면 -Reset)` | Live에서는 이 안내대로 `-Reset`을 붙이지 않는다. 메인 DB의 승인 대기 건과 비교용 기록이 지워진다. 이미 만든 실행을 그대로 쓴다. |
| 3교시 Live E01을 Ctrl+C로 끊은 뒤 같은 명령이 상태 `RUNNING` + `(이미 처리한 같은 버전 …)` + `REPLAY: PASS` | 끊긴 실행은 `RUNNING`으로 남는다. 이 `PASS`는 완료가 아니다. 4교시 백엔드를 켜면 `FAILED`로 바뀌므로 아래 FAILED 행을 따른다. E01은 `LIVE_PENDING`. |
| 3교시 Live E01이 `FAILED`(예: `429`) | 같은 버전은 다시 실행되지 않는다(멱등, 화면 수신도 새 실행을 만들지 않는다). ① 그대로 4교시로 가서 E08로 승인 흐름을 하고, S4-6은 `.\scripts\compare.ps1 -Event E08_scaffold_fall_v2_material_correction.json`으로 비교한다(FAILED E01로 비교하면 표가 나온 뒤 `COMPARE: FAIL`). ② 마지막 수단: **메인 DB에 지킬 승인 대기·완료 건이 없을 때만**, 3교시 안 또는 수업 후 재검증 때만(4교시 수업 중 금지), 강사 확인 후 `.\scripts\check-env.ps1 -Live`가 PASS인 것을 먼저 보고 `.\scripts\replay-event.ps1 -Reset -Event E01_scaffold_fall_v1.json`으로 다시 실행한다(모든 사용자의 실행 기록·checkpointer가 지워진다). 안 되면 `LIVE_PENDING`으로 적는다. |
| 백엔드를 켰더니 3교시 Live 실행이 `FAILED` | Live CLI 실행이 끝나기 전에 백엔드를 켰다. 백엔드는 시작할 때 진행 중이던 실행을 `FAILED`로 닫는다. CLI 실행이 끝난 뒤 켠다. |
| 백엔드 포트 충돌(`[Errno 10048]`) | 창 1 `.\scripts\start-backend.ps1 -Port 8002`(Offline 대체 경로면 `-Offline -Port 8002`), 창 2 `.\scripts\start-frontend.ps1 -Port 5174 -BackendPort 8002`, 브라우저 `http://127.0.0.1:5174`. `-Port`는 그 서버 자신의 포트, `-BackendPort`는 화면이 API를 보낼 백엔드 포트(창 1의 `-Port`와 같은 값)다 |
| Live 명령이 키 오류 | `.\scripts\check-env.ps1 -Live`로 확인한다. 당장 해결되지 않으면 같은 명령에 `-Offline`을 붙여 흐름만 확인하고(`OFFLINE_PASS`) 그 단계를 `LIVE_PENDING`으로 적는다. |
| Live 실행 중 `429`(rate limit) | 개인 키의 사용 한도에 걸렸다. 잠시 기다린 뒤 다시 실행한다. 반복되면 `LIVE_PENDING`으로 적고 Offline으로 흐름을 확인한다. |
| `check-env.ps1 -Live`는 PASS인데 `LangSmith(선택)` 줄이 FAIL 또는 INFO | `.env`의 `LANGSMITH_API_KEY`, `LANGSMITH_TRACING=true`, `SS01_LANGSMITH_PROJECT`를 확인한다. 이 줄은 마지막 줄 판정에 들어가지 않으므로 직접 확인해야 한다. |
| `ask.ps1` 출력이 `LangSmith: 꺼짐(…)` | `LANGSMITH_API_KEY`가 비었거나 `LANGSMITH_TRACING`이 `true`가 아니다. |
| `.env`에 키를 넣었는데 `check-env.ps1 -Live`의 LLM 호출이 FAIL(401) | 시스템(사용자) 환경 변수 `OPENAI_API_KEY`가 따로 설정돼 있으면 `.env`보다 그 값이 먼저 쓰인다. 현재 창에서 `Remove-Item Env:OPENAI_API_KEY` 후 다시 실행한다(영구히 바꾸려면 Windows 환경 변수 설정에서 지운다). |
| `npm ci`·`pip install`이 `파일 이름이 너무 깁니다`·경로 오류로 실패 | Kit 경로가 너무 길다. 저장소를 `C:\ss01` 같은 짧은 경로에 다시 clone한다. |
| `CHECK-ENV`의 `Node.js` 줄이 FAIL(너무 낮음) | Node.js 22.13 이상(22.x) 또는 24 LTS를 설치한다(최소 20.19). |

## 7. 알려진 한계

- 오프라인 모드의 판단은 이벤트별 고정 대본이다. 에이전트 품질 평가는 Live에서만 의미가 있다.
- Live 판단은 모델·검색 결과에 따라 실행마다 달라질 수 있다(E01도 ACTION이 아닐 수 있다). 서버 확정 규칙(TODO 3-4)이 근거·인용이 약한 ACTION을 HOLD로 바꾼다.
- 학생 화면은 타임라인, 간단한 Subagent·근거·계획·파일 탭, 사용량 한 줄 요약을 보여 준다. Tool 호출별 분해·입력/출력 토큰 분리 같은 세부 값은
  LangSmith Trace, API(`/api/runs/{id}`의 `usage`), DB(`runs.usage`)에서 확인한다.
- 비용은 토큰·호출 수로만 보고한다(금액 미산정). 여러 명이 동시에 Live를 실행하는 부하는 측정하지 않았다.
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
