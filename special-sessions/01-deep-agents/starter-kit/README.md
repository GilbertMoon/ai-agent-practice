# SS01 SafetyMate Starter Kit

**From RAG to Personal AI Agent — LangChain Deep Agents 기반 산업안전 AI 서비스 개발** (수업 240분, 휴식 10분×3 포함. 시간표는 §3)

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
| LangSmith API 키 | **필수(Live 기본 경로)**. 2·3·4교시에 Trace를 직접 연다. 각자 본인 LangSmith 계정의 키와 본인 프로젝트. 점검 줄 이름의 `(선택)`은 "마지막 줄 판정에 들어가지 않는다"는 뜻이지 수업에서 빼도 된다는 뜻이 아니다 | `.\scripts\check-env.ps1 -Live`의 `LangSmith(선택)` 줄 |

설치 파일은 공식 사이트에서 받는다.

| 항목 | 공식 다운로드·안내 | 주의 |
|---|---|---|
| Python 3.12 | https://www.python.org/downloads/windows/ | 설치 화면에서 `py` launcher를 함께 설치한다(`py -3.12 --version`으로 확인) |
| Node.js | https://nodejs.org/en/download | 22.x(22.13 이상) 또는 24 LTS |
| Docker Desktop(옵션 B) | https://www.docker.com/products/docker-desktop/ · WSL2 안내 https://learn.microsoft.com/windows/wsl/install | WSL2를 켜고 재부팅한 뒤 Docker Desktop을 실행해 둔다 |
| PostgreSQL(옵션 A) | https://www.postgresql.org/download/windows/ · pgvector https://github.com/pgvector/pgvector | Windows에서 pgvector 0.8 이상은 설치가 까다롭다(빌드가 필요할 수 있다) |

DB 기본은 옵션 A(이미 PostgreSQL + pgvector 0.8 이상이 있는 PC)다. **PostgreSQL을 이번에 처음 설치한다면 옵션 B(Docker)를 권한다**(pgvector가 들어 있는 이미지를 쓰므로 확장을 따로 설치하지 않는다). 옵션은 1-2에서 고른다.

저장소는 **짧은 경로**(예: `C:\dev\ss01`)에 clone한다. 경로가 길면 `npm ci`·`pip install`이 Windows 경로 길이 제한(260자)에 걸려
실패할 수 있다(`setup.ps1`은 Kit 경로가 90자를 넘고 Windows 긴 경로 설정이 꺼져 있으면 경고만 낸다. 설정은 바꾸지 않는다).

교육용 기본은 **Git clone → `C:\dev\ss01`** 이다.

```powershell
git clone https://github.com/GilbertMoon/ai-agent-practice.git C:\dev\ss01
Set-Location C:\dev\ss01\special-sessions\01-deep-agents\starter-kit
```

받은 방식마다 Kit 폴더가 다르다. **내가 받은 방식의 한 줄만** 실행한다.

| 받은 방식 | Kit 폴더로 이동하는 명령 |
|---|---|
| Git clone(기본, 위 명령) | `Set-Location C:\dev\ss01\special-sessions\01-deep-agents\starter-kit` |
| GitHub main ZIP(https://github.com/GilbertMoon/ai-agent-practice/archive/refs/heads/main.zip 의 `ai-agent-practice-main.zip`을 `C:\dev\ss01`에 풂) | `Set-Location C:\dev\ss01\ai-agent-practice-main\special-sessions\01-deep-agents\starter-kit` |
| 교수자가 배포한 학생 통합 ZIP(`C:\dev\ss01`에 풂) | `Set-Location C:\dev\ss01\SS01-SafetyMate\starter-kit` |

ZIP을 파일 탐색기에서 풀었는데 스크립트가 막히면 Kit 폴더에서 `Get-ChildItem -Recurse | Unblock-File`을 한 번 실행한다.

**강의안 열기(받은 방식별)** — 공개 저장소에는 강의안 폴더가 없다. 강의안은 교수자가 배포한 학생 통합 ZIP에만 들어 있다.

| 받은 방식 | 학생 통합 ZIP을 푸는 곳 | 강의안 |
|---|---|---|
| Git clone 또는 GitHub main ZIP | **별도 폴더 `C:\dev\ss01-lecture`**(강의안을 열 때만 쓴다. Kit 실습은 `C:\dev\ss01`의 Kit에서 한다) | `C:\dev\ss01-lecture\SS01-SafetyMate\lecture\SS01_LECTURE.html` |
| 학생 통합 ZIP | `C:\dev\ss01` | `C:\dev\ss01\SS01-SafetyMate\lecture\SS01_LECTURE.html` |

학생 통합 ZIP을 clone 폴더(`C:\dev\ss01`) 안에 풀지 않는다. 저장소 안에 추적되지 않는 폴더가 생기고, ZIP을 먼저 풀어 둔 폴더에는 `git clone`이 실패한다.

**이미 저장소를 받아 둔 경우(이전 안내의 `-b ss01-deep-agents` 포함)** 다시 받을 필요가 없다. 최신 내용으로 맞추려면 저장소 폴더에서 다음을 실행한다. 이전 안내대로 `ss01-deep-agents` 브랜치로 받았다면 `git pull`만으로는 `main`의 최신 내용으로 바뀌지 않으므로 `git switch main`을 먼저 한다(`switch`가 내 변경 때문에 멈추면 아래 `git stash` 안내를 따르고, 그래도 안 되면 강사에게 알린다).
`git pull --ff-only`는 내가 고친 파일을 덮어쓰지 않는다. 같은 파일이 원격에서도 바뀌었으면 아무것도 바꾸지 않고 멈춘다. 그때는 내 TODO 작업을
`git stash`로 잠시 치운 뒤 다시 받고 `git stash pop`으로 되돌린다(충돌이 나면 강사에게 알린다).

```powershell
Set-Location C:\dev\ss01
git status            # 내가 고친 파일 확인
git fetch origin
git switch main
git pull --ff-only
```

PowerShell 창을 열 때마다 위 표의 `Set-Location` 한 줄로 Kit 폴더로 이동한 뒤, 창마다 한 번 실행 정책을 풀어 준다.

```powershell
Set-ExecutionPolicy -Scope Process Bypass -Force
```

`-Force`가 있으면 확인 질문(기본값 `N`) 없이 바로 적용된다. 이 설정은 지금 창에만 적용되고, 창을 닫으면 사라진다.

## 1. 설치(수업 전에 끝내 두기)

사전 준비 S0-1~S0-4(설치, DB 준비, `check-env.ps1`, `check-env.ps1 -Live`)는 **수업 시간(240분) 밖**에서 끝낸다.
Python·Node.js·PostgreSQL+pgvector(또는 Docker) 설치, OpenAI API 키 발급, LangSmith 계정, 프로젝트 받기도 여기에 들어간다.
S0-4(`check-env.ps1 -Live`)는 필수 Live STEP 7개 중 첫 번째다(§2).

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
   옵션 A에서는 반드시 바꾼다. 아래는 `.env` 한 줄의 **설명용 틀**이다(실행 명령이 아니다. `<...>`를 내 값으로 바꿔 `.env`에 적는다).
   ```template
   SS01_DATABASE_URL=postgresql://postgres:<내 DB 비밀번호>@127.0.0.1:5432/ss01_student
   ```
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
| `CHAT_MODEL` | `.env`의 `CHAT_MODEL` 값(기본 `gpt-6-luna`, `.env.example`에 들어 있다). 교수자가 대체 값을 공지하면 그 줄만 바꾼다 |
| `OPENAI_EMBEDDING_MODEL` | `text-embedding-3-small`(1536차원). 바꾸지 않는다 |
| `LANGSMITH_API_KEY` | 본인 LangSmith 계정의 키를 넣는다 |
| `LANGSMITH_TRACING` | `.env.example`에는 `false`로 들어 있다. **`true`로 바꾼다**(키와 함께 있어야 Trace가 켜진다) |
| `SS01_LANGSMITH_PROJECT` | `.env.example`에 주석(`# SS01_LANGSMITH_PROJECT=ss01-starter-kit`)으로 들어 있다. 주석을 풀고 **본인 프로젝트 이름**을 적는다. 적지 않으면 `ss01-starter-kit`. 일반 `LANGSMITH_PROJECT`는 Kit이 이 값으로 덮어쓰므로 `SS01_LANGSMITH_PROJECT`를 쓴다 |

`.env`에 직접 적을 값의 **설명용 틀**(실행 명령이 아니다. `<...>`를 내 값으로 바꾼다. 이 값을 Slack·화면 공유·Git에 올리지 않는다):

```template
OPENAI_API_KEY=<내 OpenAI API 키>
LANGSMITH_API_KEY=<내 LangSmith API 키>
LANGSMITH_TRACING=true
SS01_LANGSMITH_PROJECT=<내 LangSmith 프로젝트 이름>
```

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
- Offline은 지우지 않는다. 키 미준비·한도 초과(429)·네트워크 장애 때의 대체, 예외 시나리오(중복·정정·무관·정보 부족·해결·거절(근거 부족은 E05 별도 재생)) 반복, 진도 복구, 수업 후 복습에 쓴다. S3-4의 Offline 7건 재생은 **선택 실습**이다(수업 중 필수 완료 조건이 아니다).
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

### 필수 Live STEP 7개(학생이 직접 수행)

| STEP | 내용 |
|---|---|
| S0-4 | Live 환경 확인(`check-env.ps1 -Live`, 수업 전) |
| S1-5 | 실제 Embedding·pgvector 색인 |
| S1-6 | 실제 Query Embedding·Vector 검색 |
| S2-2 | 실제 Deep Agent ask·LangSmith Trace |
| S3-4 | 실제 Live E01 재생·승인 대기 |
| S4-5 | FastAPI+React에서 Live 승인·재개, E08 정정·거절, 보고서 다운로드 |
| S4-6 | Single-call vs Deep Agent 실제 비교 |

- 판정은 **모델이 쓴 문장이 아니라** 구조(표·필드·출력 형식), 실제 실행 여부(모드 `Live`), 검색 근거, 상태 변화(승인 대기 → 승인·재개, Outbox 증감 등)로 한다. 모델 답변 문구가 강의 예시와 달라도 된다.
- **Offline 결과로는 `LIVE_PASS`가 될 수 없다.**

### 학생 최종 완료 상태

STEP 판정 라벨(위 표), 에이전트 판단(`ACTION`/`SILENT`/`HOLD`), 승인 상태(`PENDING_APPROVAL`/`APPROVED`/`REJECTED`/`SUPERSEDED` 등)와 **다른 값**이다. 수업이 끝날 때 하나만 고른다.

| 완료 상태 | 뜻 |
|---|---|
| `COMPLETE_LIVE` | 모든 필수 항목 완료: A(필수 Live STEP 7개) 전부 `LIVE_PASS` + B(필수 로컬 실습·자동 검사) 전부 PASS + C(필수 개념) 확인 |
| `COMPLETE_OFFLINE` | B·C는 완료했고 과정 흐름은 Offline으로 끝냈지만, A(필수 Live) 중 `LIVE_PENDING`이 남아 있다. Offline 대체가 있는 A 항목은 `OFFLINE_PASS`, Offline 대체가 없는 A 항목(S0-4·S1-5·S1-6·S4-6)은 `LIVE_PENDING`이어도 `COMPLETE_OFFLINE`이 될 수 있다. 수업 후 Live 재검증이 필요하다 |
| `PARTIAL` | 필수 STEP 일부를 하지 못함 |
| `BLOCKED` | 환경 문제로 진행 불가 |
| `NOT_RUN` | 실습을 시작하지 않음 |

체크리스트 분류: A 필수 Live · B 필수 로컬 실습(TODO·자동 검사) · C 필수 개념 이해 · D 선택·확장(예: Offline 7건 재생) · E 장애 대응·복구.

## 3. 수업 진행(4교시)

### 시간표(240분, 휴식 포함)

| 교시 | 주제 | 이론 | 실습 | 휴식 | 상대 시각 |
|---|---|---|---|---|---|
| 1 | Knowledge Base | 16 | 37 | 10 | 00:00 이론 → 00:16 실습 → 00:53 휴식 → 01:03 |
| 2 | Deep Agents | 16 | 37 | 10 | 01:03 이론 → 01:19 실습 → 01:56 휴식 → 02:06 |
| 3 | Personal Agent | 15 | 37 | 10 | 02:06 이론 → 02:21 실습 → 02:58 휴식 → 03:08 |
| 4 | Product & Live E2E | 16 | 36 | 0 | 03:08 이론(13) → 03:21 실습 → 03:57 최종 정리(3, 4교시 이론에 포함) → 04:00 |
| 합계 | | 63 | 147 | 30 | 240분(휴식 제외 210분 = 이론 30% · 실습 70%) |

STEP별 실습 시간(분). 교수자 짧은 설명·코드 작성·실행·모델/Embedding 대기·결과 확인·브라우저 조작·Trace 확인·간단한 장애 대응을 포함한다.

| 교시 | STEP별 시간 |
|---|---|
| 1 (37) | S1-1 3 · S1-2 5 · S1-3 4 · S1-4 4 · S1-5 9 · S1-6 12 |
| 2 (37) | S2-1 8 · S2-2 17 · S2-3 4 · S2-4 8 |
| 3 (37) | S3-1 7 · S3-2 7 · S3-3 6 · S3-4 17(선택 Offline 7건 재생은 이 시간에 들어 있지 않다) |
| 4 (36) | S4-1 3 · S4-2 4 · S4-3 6 · S4-4 3 · S4-5 14 · S4-6 6 |

사전 준비 S0-1~S0-4는 수업 시간 밖이다(§1).

### 진행 상황 공유

진행 상황은 교수자가 연 **Slack 스레드**에 빈 양식(STEP, 판정 라벨, 막힌 곳)을 채워 올린다. 판정 칸은 직접 고른다(미리 PASS로 채우지 않는다).
API 키, DB 비밀번호, 개인정보, 비공개 LangSmith Trace 링크는 올리지 않는다. 오류는 키 값이 가려진 메시지 줄만 올린다.

### 진행 흐름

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
| 3 Build the Personal Agent | 이벤트 흐름, 프로필, 이전 판단, Subagent, 파일시스템, ACTION/SILENT/HOLD, 중복·정정 | 3-1 ~ 3-4 | `replay-event.ps1 -Event E01_scaffold_fall_v1.json`(`-Reset` 없이). 승인 대기 건을 4교시까지 그대로 둔다 | **선택 실습**: `replay-event.ps1 -Offline -Reset -All`(예외 시나리오 7건, Offline DB만 사용, `OFFLINE_PASS`, Live 대체 아님, 수업 중 필수 완료 조건 아님). ACTION·SILENT·HOLD·승인·거절·중복·정정 **개념**은 3교시 이론에서 필수로 다룬다 |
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
- Live CLI 실행(`replay-event.ps1` 등)이 끝나기 전에 Ctrl+C로 끊지 않는다. 끊으면 다음 명령이 그 실행을 `FAILED`(중단)로 닫고 `REPLAY: FAIL`(`EXISTING_INTERRUPTED`)을 보여 준다. 그때는 같은 명령에 `-RetryFailed`를 붙여 다시 실행한다(Live 비용이 한 번 더 든다). CLI 실행이 끝난 뒤에 `start-backend.ps1`을 켠다(백엔드는 다른 창이 처리 중인 실행은 건드리지 않지만, 처리하던 프로세스가 사라진 실행은 시작할 때 `FAILED`로 닫는다).
- **실행이 `RUNNING`(또는 `QUEUED`)인 동안 백엔드를 끄거나 다시 켜지 않는다.** 백엔드는 자동 재시작(`--reload`)이 없어서 4교시 TODO를 고친 뒤 다시 켜야 하는데, 그때 첫 분석 중인 실행(예: E08 수신 직후)이 있으면 다시 켜는 순간 그 실행이 `FAILED`(`INTERRUPTED_BY_RESTART`)가 된다(`-RetryFailed`로 다시 실행할 수 있지만 1~3분·비용이 더 든다). 승인·거절 뒤 재개 중이던 실행은 다시 켤 때 이어서 끝난다: 발송 전이면 같은 결정으로 재개하고, Mock 발송이 이미 기록됐으면 다시 보내지 않고 완료 기록(보고서 10절·`COMPLETED`)만 마무리한다. 화면에서 `WAITING_APPROVAL`이나 `COMPLETED`가 된 것을 보고 끈다.
- **TODO 4-1 전에는 승인도 거절도 누르지 않는다**(TODO 4-1이 PASS가 될 때까지). 재개가 실패해 실행이 `FAILED`가 되고 그 승인 요청은 되살릴 수 없다(승인이면 승인 상태도 `FAILED`, 거절이면 `REJECTED`로 남는다. E08을 받기 전이면 `-RetryFailed`로 그 이벤트를 처음부터 다시 실행할 수는 있다).
- E08(`EVT-SCF-001 v2`, 같은 사건의 실질 정정)은 **E01 승인을 끝낸 뒤** 수신한다. E01이 승인 대기인 채로 E08이 도착하면 E01 승인 요청은 새 버전에 의해 무효화(`SUPERSEDED`)된다.
- 같은 사건을 다시 돌리려고 이벤트 파일을 복사해 version이나 event_id를 바꾸지 않는다. 뒤의 E08·E09가 `EVENT_VERSION_CONFLICT`, `STALE_VERSION`, `DUPLICATE_EVENT` 등으로 막혀 4교시 흐름이 깨진다.

### 문제가 생겼을 때: 복구 순서(초기화는 마지막)

`replay-event.ps1 -Reset`, `init-db.ps1 -ResetRuntime`, DB 전체 초기화, 실행 일괄 삭제는 **일반 오류 복구의 첫 방법이 아니다.** 다음 순서로 본다.

1. 현재 실행 상태 확인(화면 `처리 이력`, 또는 CLI 출력의 `상태`·`승인` 열)
2. 오류 메시지 확인
3. API 키·환경 설정 확인(`.\scripts\check-env.ps1 -Live`)
4. DB 연결 확인(`.\scripts\check-env.ps1`의 DB 줄)
5. 기존 실행(Run) 조회: 같은 버전을 다시 받으면 새 실행 없이 기존 실행이 열린다
6. 재개 가능 여부 확인: `WAITING_APPROVAL`이면 화면에서 그대로 승인·거절할 수 있다. `FAILED`(중단 포함)면 원인을 고친 뒤 같은 재생 명령에 `-RetryFailed`
7. 별도 테스트 DB를 쓸 수 있는지 검토(Offline 대체 경로는 `<이름>_offline` DB만 쓴다)
8. 필요한 데이터 백업(아래)
9. 강사 확인과 학생 본인의 명시적 동의 후에만 제한적으로 초기화

- **실행 1건만 지우거나 되돌리는 기능은 Kit에 없다**(CLI·API·스크립트 모두 없음). 초기화는 메인 DB 실행 기록 전체 단위다.
- `FAILED`가 된 버전은 **자동으로는** 다시 실행되지 않는다(같은 명령을 다시 쳐도 비용이 새로 들지 않게). 화면 수신은 안내만 보여 준다. 다시 실행하려면 원인(키·한도·네트워크)을 고친 뒤 같은 재생 명령에 `-RetryFailed`를 붙인다. 실패 기록과 다른 실행의 승인·Mock Outbox 기록은 그대로 남고, 초기화는 필요 없다. E08(같은 이벤트의 v2)을 이미 받은 뒤에는 E01을 `-RetryFailed`로 다시 실행해도 `STALE_VERSION`(SILENT)으로 끝나 새 판단이 나오지 않는다. 그때는 E08로 승인·비교한다.

  ```powershell
  .\scripts\replay-event.ps1 -Event E01_scaffold_fall_v1.json -RetryFailed
  ```

**3교시 E01이 `FAILED`일 때(예: `429`, Ctrl+C)**: 초기화하지 않는다. 먼저 위 `-RetryFailed`로 다시 실행한다(`REPLAY: PASS — 1건(새 실행 1건)`이면 그대로 4교시로). 다시 해도 실패하거나 시간이 없으면 E08로 이어 간다.
1. 4교시에 E01 대신 수신함의 `EVT-SCF-001 v2`(E08)를 `수신`해 승인 대기 → **승인**으로 S4-5 승인·재개를 확인한다.
2. S4-6은 E08로 비교한다.
   ```powershell
   .\scripts\compare.ps1 -Event E08_scaffold_fall_v2_material_correction.json
   ```
   (E01이 **판단 전에** `FAILED`가 됐으면 E01 비교는 Single-call을 실행하기 전에 `COMPARE: FAIL — Deep Agent 실행이 FAILED 상태라 …`로 멈춘다(비용 없음). 판단 뒤 재개 단계에서 실패한 경우도 실행 상태가 `FAILED`이므로 같은 이유로 멈춘다. E01이 `FAILED`면 어느 경우든 E08로 비교한다.)
3. Live E01은 `LIVE_PENDING`으로 적는다. 이때 Live로 거절할 대상이 남지 않으므로 거절 흐름은 `LIVE_PENDING`(또는 Offline 화면에서 확인했다면 `OFFLINE_PASS`)으로 적는다.

**비교 해석 주의**: Deep Agent 실행은 시작할 때 판단 입력(이벤트 본문·프로필·기존 문서·색인·모델 설정·이전 처리 상태)을 기록한다(입력 스냅샷). `compare.ps1`은 Single-call에 지금 DB 상태가 아니라 이 기록을 넣고, `[1] 입력 조건` 표에 두 시점 값을 나란히 보여 준다. 그래서 E08을 받은 뒤(S4-5 이후)에 E01을 비교해도 같은 입력으로 비교된다(`참고: 지금 DB의 이전 처리 상태`는 정보 행).

| 마지막 줄 | 종료 코드 | 뜻 |
|---|---|---|
| `COMPARE: PASS — 같은 입력 조건(Agent 실행 시작 시점 기록)으로 비교했습니다.` | 0 | 두 판단이 나왔고 입력 조건이 같다. **정답이라는 뜻이 아니다** |
| `COMPARE: FAIL — …` | 1 | Deep Agent 기록 없음·FAILED, 또는 Single-call 실패 |
| `COMPARE: INDEX_NOT_READY — …` | 2 | 색인이 비어 모델을 부르지 않았다 |
| `COMPARE: LIMITED — 두 쪽 판단은 나왔지만 같은 입력 조건이 아닙니다(…)` | 3 | `[1]` 표에 `다름` 행이 있다. 판단 차이를 구조 차이로 해석하지 않는다 |

Deep Agent가 검색을 여러 번, Single-call이 한 번 하는 것은 설계상 차이다(근거 수·인용이 달라질 수 있다).

**전체 초기화(마지막 수단)**: 위 순서로도 안 되고, **강사가 확인하고 학생 본인이 동의한 경우에만**, 3교시 안 또는 수업 후 재검증 때 한다(**4교시 수업 중에는 하지 않는다**). 순서는 **백업(아래) → 초기화 명령** 이다.

| 구분 | 내용 |
|---|---|
| 지워지는 것(메인 DB, **모든 사용자**) | 실행 기록(`runs`), 이벤트 등록(`events`), 승인 이력(`approvals`), 보고서(`reports`), 근거 기록(`evidence`), 실행 이벤트(`run_events`), 사용자 이벤트 상태(`user_event_state`), Mock Outbox(`outbox`), LangGraph checkpointer 기록, 폴더 `outputs\workspaces`·`outputs\outbox` |
| 남는 것 | 색인 문서·청크·**Embedding**(다시 임베딩하지 않는다), 프로필·평가 자료, 스키마, Offline DB, `.env`, `data\`, `backups\` |
| 다시 할 것 | E01 Live 재실행(Live 에이전트 1회분: 약 1~3분, 토큰 약 10만~17만. Starter Kit 실측은 약 60~66초, 약 10.1만~14.4만. §4) |
| 초기화 명령 | 아래 블록 하나만 쓴다. 키 확인(`check-env.ps1 -Live`)이 PASS일 때만 지우고, 초기화가 PASS일 때만 E01을 다시 실행한다 |

```powershell
.\scripts\check-env.ps1 -Live; if ($LASTEXITCODE -eq 0) { .\scripts\init-db.ps1 -ResetRuntime; if ($LASTEXITCODE -eq 0) { .\scripts\replay-event.ps1 -Event E01_scaffold_fall_v1.json } }
```

- `CHECK-ENV (Live): FAIL`이 나오면 아무것도 지우지 않고 멈춘다. 키·한도 문제를 먼저 해결한다(§6).
- `replay-event.ps1 -Reset`은 키를 확인하기 **전에** 메인 DB를 지우므로 Live 복구용 초기화 명령으로 쓰지 않는다(Offline 반복용 `-Offline -Reset`만 쓴다).

초기화 전에 지킬 기록이 있으면 백업한다. 아래 백업·복구 명령은 **검증 환경에서 실행해 보지 않은 참고 명령**이다. 백엔드와 CLI를 모두 끈 뒤 Kit 폴더(§0 표의 `Set-Location` 줄로 이동한 창)에서 실행한다.

옵션 B(Docker) 백업과 복구. `-U ss01`·`-d ss01_student`는 `docker-compose.yml`의 `POSTGRES_USER`·`POSTGRES_DB` 값(옵션 B 기본)이다. `.env`의 `SS01_DATABASE_URL`에서 DB 이름을 바꿨다면 `-d` 값을 그 이름으로 바꾼다.

```powershell
# 옵션 B 백업 — 실행 검증 안 됨
if (Test-Path .\scripts\check-env.ps1) {
    New-Item -ItemType Directory -Force backups\db | Out-Null
    docker exec ss01-student-pgvector pg_dump -U ss01 -d ss01_student -Fc -n ss01_safetymate -n ss01_checkpoints -f /tmp/ss01_backup.dump
    docker cp ss01-student-pgvector:/tmp/ss01_backup.dump backups\db\ss01_backup.dump
    Copy-Item -Recurse -Force outputs\workspaces, outputs\outbox backups\db\ -ErrorAction SilentlyContinue
} else { Write-Host "Kit 폴더가 아닙니다. §0 표의 Set-Location 줄로 Kit 폴더로 이동한 뒤 다시 실행하세요. 백업하지 않았습니다." -ForegroundColor Red }
```

```powershell
# 옵션 B 복구 — 실행 검증 안 됨
if ((Test-Path .\scripts\check-env.ps1) -and (Test-Path backups\db\ss01_backup.dump)) {
    docker cp backups\db\ss01_backup.dump ss01-student-pgvector:/tmp/ss01_backup.dump
    docker exec ss01-student-pgvector pg_restore -U ss01 -d ss01_student --clean --if-exists --single-transaction /tmp/ss01_backup.dump
    if ($LASTEXITCODE -eq 0) {
        Remove-Item -Recurse -Force outputs\workspaces, outputs\outbox -ErrorAction SilentlyContinue
        Copy-Item -Recurse -Force backups\db\workspaces, backups\db\outbox outputs\ -ErrorAction SilentlyContinue
    } else { Write-Host "pg_restore가 실패했습니다. 작업 폴더(outputs)는 바꾸지 않았습니다. 강사에게 알립니다." -ForegroundColor Red }
} else { Write-Host "Kit 폴더가 아니거나 backups\db\ss01_backup.dump 가 없습니다. 복구하지 않았습니다." -ForegroundColor Red }
```

옵션 A(내 PC PostgreSQL) 백업과 복구. DB 주소는 `.env`의 `SS01_DATABASE_URL`에서 읽고, `pg_dump.exe`·`pg_restore.exe`는 설치된 PostgreSQL 버전 폴더에서 찾는다. 주소에 비밀번호가 들어 있으므로 `$u`를 화면에 출력하거나 공유하지 않는다.

```powershell
# 옵션 A 백업 — 실행 검증 안 됨
$m = $null; if ((Test-Path .\scripts\check-env.ps1) -and (Test-Path .env)) { $m = Select-String -Path .env -Pattern '^\s*SS01_DATABASE_URL\s*=\s*(.+)$' | Select-Object -First 1 }
$pgbin = (Get-ChildItem 'C:\Program Files\PostgreSQL\*\bin\pg_dump.exe' -ErrorAction SilentlyContinue | Sort-Object { [int]($_.Directory.Parent.Name -replace '\D.*','') } -Descending | Select-Object -First 1).DirectoryName
if ($m -and $pgbin) {
    $u = $m.Matches[0].Groups[1].Value.Trim().Trim('"').Trim("'")
    New-Item -ItemType Directory -Force backups\db | Out-Null
    & "$pgbin\pg_dump.exe" --dbname=$u -Fc -n ss01_safetymate -n ss01_checkpoints -f backups\db\ss01_backup.dump
    Copy-Item -Recurse -Force outputs\workspaces, outputs\outbox backups\db\ -ErrorAction SilentlyContinue
} else { Write-Host "Kit 폴더의 .env에서 SS01_DATABASE_URL 줄 또는 pg_dump.exe를 찾지 못했습니다(Kit 폴더·PostgreSQL 설치 확인). 백업하지 않았습니다." -ForegroundColor Red }
```

```powershell
# 옵션 A 복구 — 실행 검증 안 됨
$m = $null; if ((Test-Path .\scripts\check-env.ps1) -and (Test-Path .env)) { $m = Select-String -Path .env -Pattern '^\s*SS01_DATABASE_URL\s*=\s*(.+)$' | Select-Object -First 1 }
$pgbin = (Get-ChildItem 'C:\Program Files\PostgreSQL\*\bin\pg_restore.exe' -ErrorAction SilentlyContinue | Sort-Object { [int]($_.Directory.Parent.Name -replace '\D.*','') } -Descending | Select-Object -First 1).DirectoryName
if ($m -and $pgbin -and (Test-Path backups\db\ss01_backup.dump)) {
    $u = $m.Matches[0].Groups[1].Value.Trim().Trim('"').Trim("'")
    & "$pgbin\pg_restore.exe" --dbname=$u --clean --if-exists --single-transaction backups\db\ss01_backup.dump
    if ($LASTEXITCODE -eq 0) {
        Remove-Item -Recurse -Force outputs\workspaces, outputs\outbox -ErrorAction SilentlyContinue
        Copy-Item -Recurse -Force backups\db\workspaces, backups\db\outbox outputs\ -ErrorAction SilentlyContinue
    } else { Write-Host "pg_restore가 실패했습니다. 작업 폴더(outputs)는 바꾸지 않았습니다. 강사에게 알립니다." -ForegroundColor Red }
} else { Write-Host "Kit 폴더의 .env에서 SS01_DATABASE_URL 줄, pg_restore.exe 또는 backups\db\ss01_backup.dump 를 찾지 못했습니다. 복구하지 않았습니다." -ForegroundColor Red }
```

- PowerShell 5.1에서 `docker exec … pg_dump > 파일`처럼 `>`로 받지 않는다(덤프 파일이 깨진다). 위처럼 컨테이너 안에 쓰고 `docker cp`로 꺼낸다.
- `.env`의 `SS01_DATABASE_URL` 값은 한 줄로 쓰고 줄 끝에 주석(`# …`)을 붙이지 않는다(위 블록은 앞뒤 따옴표만 벗긴다).
- 복구(`--clean`)는 두 스키마를 백업 시점으로 통째로 되돌린다(그 시점의 청크·Embedding·프로필 포함). 파일도 백업 시점과 같게 하려고, `pg_restore`가 성공(`$LASTEXITCODE`가 0)했을 때만 현재 `outputs\workspaces`·`outputs\outbox`를 먼저 지운 뒤 백업 사본을 복사한다. 그래서 백업 뒤에 생긴 실행 기록·작업 폴더는 사라진다. 백업할 때 없던 폴더(예: E01 승인 전이라 `outbox`가 없음)는 건너뛴다. `pg_restore`가 실패하면 작업 폴더는 그대로 두고 빨간 줄을 출력한다.
- 각 블록은 여러 줄을 한 번에 붙여 넣어도 되도록 `if`로 묶었다. Kit 폴더가 아니거나 `.env`·백업 파일·`pg_dump.exe`/`pg_restore.exe`를 찾지 못하면 아무것도 바꾸지 않고 빨간 줄만 출력한다. 여러 PostgreSQL 버전이 있으면 폴더 이름의 숫자가 가장 큰 버전(예: 17)을 쓴다.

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
| `replay-event.ps1 -Offline -Reset -All`(7건, 선택) | 약 10초 | |
| `check-ui.ps1`(브라우저 화면 점검) | 약 110초 | 서버 2개 시작과 Playwright 실행 포함 |
| Live 에이전트 1회(E01, 승인 대기까지) | 약 60~66초(1~3분 가능) | Starter Kit 실측: 모델 호출 20~23회, 도구 호출 17~20회, Subagent 2회, 토큰 약 10.1만~14.4만. (참고: 강사용 Reference App은 약 14.3만~15.6만으로 다른 앱의 측정값) |
| 승인 후 재개(Live) | 약 4~8초 | 모델 호출 1회, 토큰 약 5천~8천 |
| E08 수신(Live, 승인 대기까지) | 약 66초(1~3분 가능) | Starter Kit 실측: 모델 호출 20회 안팎, 토큰 약 10.5만~17만(105,422·117,829·169,645) |
| E08 거절 처리 | 약 3~4초 | 거절도 모델 호출 1회(거절 결과를 받아 마무리), Starter Kit 1회 실측 토큰 6,339 |
| `compare.ps1`(Single-call 1회) | 약 13~15초 | 모델 호출 1회, 토큰 약 6,600~6,800 |

이 측정에서 Single-call은 Deep Agent와 같은 판단(ACTION)을 냈고, 토큰은 약 1/16~1/20이었다(같은 입력 조건, `COMPARE: PASS`).
비용 차이가 무엇을 사는지가 4교시 분석의 주제다. 계획, 위임, 중간 산출물, 근거 수, 승인 후 재개가 그 후보다.
Live 결과(판단·토큰·시간)는 실행마다 달라진다. 위 값은 참고값이며 PASS 기준이 아니다.

### 학생 1인 Live 예상 사용량(참고)

비용은 **토큰으로만** 적는다. 단가를 확인하지 않았으므로 금액은 적지 않는다(본인 요금제의 단가로 직접 계산한다).

| 단계 | 사용량 | 근거 |
|---|---|---|
| `check-env.ps1 -Live` | 수십 토큰 | Starter Kit 실측 |
| 1교시 색인 | **Embedding** 약 1.9만 토큰 | Starter Kit 실측 |
| 1교시 검색·`check-step.ps1 -Step 1 -Live` | 질의 Embedding 소량(수십) | 미측정 |
| 2교시 ask | 약 2만 토큰 | Starter Kit 실측 |
| 3교시 E01 재생 + 4교시 승인 후 재개 | 약 10.1만~14.4만 + 약 5천~8천 토큰 | Starter Kit 실측 |
| 4교시 E08 수신 | 약 10.5만~17만 토큰(Live 에이전트 1회분, 실행마다 다름) | Starter Kit 실측 105,422·117,829·169,645(강사용 Reference App은 약 14.7만) |
| 4교시 E08 거절 처리 | 약 6천~8천 토큰(모델 호출 1회) | Starter Kit 실측 6,339·9,666 |
| 4교시 compare | 약 7천 토큰 | Starter Kit 실측 6,609~6,747 |
| **1회 완주 합계** | **약 26만~38만 토큰(추정)**. 이 중 Embedding은 약 1.9만, 나머지는 Chat 모델 토큰 | 한 번 측정한 예: Chat 300,353 + Embedding 19,133 = 319,486. 다른 날 필수 경로 일부(E01·E08·compare, ask·check-env 제외) Chat 224,332 + Embedding 19,133 |

- 위 합계는 각 단계를 **한 번씩** 실행했을 때다. 한 번 측정한 값이라 학생마다·실행마다 다르고, 검색 질의 Embedding은 측정하지 않았으며, 토큰 수는 청구 금액과 같지 않다. 에이전트 실행(E01·E08 같은 Live 이벤트 재생, `-RetryFailed` 포함)을 한 번 더 할 때마다 약 10만~17만 토큰이 더 든다. 사용량과 결과는 실행마다 달라지며 보장하지 않는다.
- 개인 키의 사용 한도(분당 토큰 등)가 낮으면 `429`(rate limit)가 날 수 있다. Kit은 모델 호출을 2회까지 다시 시도한다. 그래도 실패하면 `check-env`·색인·검색·ask·compare는 1~2분 뒤 한 번만 다시 하거나 그 단계를 `LIVE_PENDING`으로 적는다. **E01·E08 이벤트 재생(Live 에이전트 실행)이 실패했으면** 같은 명령은 `REPLAY: FAIL`만 보여 준다. 한도가 풀린 뒤 같은 명령에 `-RetryFailed`를 붙여 한 번만 다시 실행한다(`-Reset` 금지, §3). 한도 초과(`insufficient_quota`)는 기다려도 풀리지 않는다(결제·한도 설정 확인).
- 같은 Live 에이전트 실행을 여러 번 반복하지 않는다. 예외 시나리오 반복은 Offline(선택)으로 한다.
- 각자 본인 OpenAI 키와 본인 LangSmith를 쓴다(공용 키 없음).
- 30명이 동시에 Live를 실행하는 부하는 측정하지 않았다. 동시 실행 성능은 보장하지 않는다. 운영 권장안(실측 아님): 5명 × 6그룹으로 나눠 그룹별 Live 시작을 1분 간격으로 띄운다. 기다리는 동안 Trace 읽기, 코드 해석 질문 정리, DB 확인 SQL을 해 본다.

## 5. 폴더 구조

```text
starter-kit/
├─ STEPS.md, README.md, DATA.md
├─ .env.example              # 자리표시 값만 있음. setup.ps1이 .env로 복사
├─ docker-compose.yml        # 옵션 B DB
├─ scripts/                  # PowerShell 5.1 스크립트(모두 이 폴더 기준 상대 경로)
├─ backend/
│  ├─ app/                   # FastAPI 앱. TODO가 있는 학생 파일 14개 포함
│  ├─ migrations/            # 001~006 SQL(005·006은 선택 심화 기능용 표, 기본 실습에도 자동 적용)
│  ├─ tests/                 # 교시별 자동 검사(pytest 마커 step1~step4) + test_adv_*(선택 심화 검사)
│  └─ requirements.txt, constraints.txt, requirements-advanced.txt(선택)
├─ frontend/                 # React 19 + Vite 대시보드(완성본 제공)
├─ data/
│  ├─ corpus/manifest.json   # 공공 PDF 20종 목록(URL, SHA-256은 수동 받기 D18을 뺀 19종). 원문은 미포함
│  ├─ events/, profiles/     # 합성 이벤트·가상 담당자
│  └─ fixtures/              # 오프라인·검사용 합성 교육용 문서
├─ docs/advanced/            # 선택 심화·해커톤 확장 안내(아래 9절)
├─ checkpoints/cp00~cp04/    # 교시별 학생 파일 상태
└─ tools/                    # 유지보수자용: TODO 템플릿과 체크포인트 생성기
```

## 6. 자주 막히는 곳

**명령의 마지막 줄과 종료 코드.** 명령 바로 다음에 `$LASTEXITCODE`를 입력하면 숫자로 확인할 수 있다.

| 명령 | 마지막 줄 → 종료 코드 |
|---|---|
| `replay-event.ps1` | `REPLAY: PASS — N건(새 실행 M건), 모드 …` → 0 · `REPLAY: EXISTING`(이미 처리됨, 새 실행 없음) → 0 · `REPLAY: FAIL`(+ `복구: … -RetryFailed …`) → 1 · `REPLAY: INDEX_NOT_READY` → 2 · `REPLAY: IN_PROGRESS`(다른 창이 처리 중) → 3 |
| `compare.ps1` | `COMPARE: PASS`(같은 입력 조건) → 0 · `COMPARE: FAIL` → 1 · `COMPARE: INDEX_NOT_READY` → 2 · `COMPARE: LIMITED`(입력 조건 다름) → 3 |
| `ask.ps1`·`knowledge.ps1 -Search` | 색인이 비어 있으면 `ASK:`/`SEARCH: INDEX_NOT_READY` → 2(모델 호출 0) |
| `start-frontend.ps1`·`start-backend.ps1` | `ALREADY_RUNNING`(화면만)·`PORT_IN_USE`·`FAIL` → 1 · Ctrl+C로 정상 중지 → 0. 모르는 인자를 주면 오류로 멈춘다 |

재생 표의 `결과` 칸: `NEW_…`(이번에 새로 실행) · `EXISTING_COMPLETED`·`EXISTING_WAITING_APPROVAL`(이미 처리됨) · `EXISTING_IN_PROGRESS`(처리 중) · `NEW_FAILED`(이번 실행 실패)·`EXISTING_FAILED`·`EXISTING_INTERRUPTED`(실패·중단 → `-RetryFailed`) · `EXISTING_FAILED_AFTER_SEND`(검토 요청 기록 뒤 실패 → `-RetryFailed` 불가, 강사에게) · `EXISTING_SEND_UNVERIFIED`(발송 여부를 확정할 수 없음 → 자동 재발송·`-RetryFailed` 없음, 강사에게). `EXISTING_…`은 새 실행의 증거가 아니다. 사유 코드가 `DUPLICATE_EVENT`·`NON_MATERIAL_CHANGE`·`STALE_VERSION`·`ALREADY_RESOLVED`이면 LLM 없이 코드(Gate)가 끝낸 것이다.

| 증상 | 조치 |
|---|---|
| `스크립트를 실행할 수 없습니다` | 새 창마다 `Set-ExecutionPolicy -Scope Process Bypass -Force` |
| `INIT-DB: FAIL`, `vector` 확장 오류 | 옵션 A: pgvector 미설치. 옵션 B로 바꾸거나 확장을 설치한다. |
| `INIT-DB: FAIL — pgvector 0.x은 너무 낮습니다` | 옵션 A: pgvector를 0.8 이상으로 올리고 DB에서 `ALTER EXTENSION vector UPDATE;`. 어렵다면 옵션 B. |
| `INIT-DB: FAIL`, 접속 오류 | 옵션 B: `.\scripts\start-db-docker.ps1`을 다시 실행한다. 옵션 A: `.env`의 주소·계정·포트를 확인한다. |
| `INIT-DB: FAIL — DB 서버에 닿지 않습니다` | 옵션 A: Windows 서비스 `postgresql-x64-버전`을 시작한다(`Get-Service postgresql*`로 확인). 옵션 B: `.\scripts\start-db-docker.ps1`. `.env`의 호스트·포트도 확인한다. |
| `INIT-DB: FAIL — DB 서버는 켜져 있지만 접속이 거부됐습니다` | `.env`의 `SS01_DATABASE_URL` 사용자·비밀번호가 PostgreSQL 설치 때 정한 값과 같은지 확인한다. 비밀번호에 `@` `:` `/` `#`가 있으면 URL 인코딩이 필요하다. |
| `INIT-DB: FAIL — … DB를 만들 권한(CREATEDB)이 없습니다` | 관리자 계정으로 psql에서 안내된 `CREATE DATABASE` 문을 실행하거나, 계정에 `CREATEDB` 권한을 받은 뒤 다시 실행한다. DB가 없기만 하면 `init-db.ps1`이 서버 언어(한국어·영어)와 상관없이 직접 만든다. |
| 옵션 B에서 `.env`를 지우고 `setup.ps1`을 다시 실행한 뒤 접속 오류(비밀번호 인증 실패) | DB 비밀번호는 Docker 볼륨을 처음 만들 때 정해진다. 새 `.env`의 비밀번호는 기존 볼륨과 다르다(`setup.ps1`이 경고를 낸다). 먼저 이전 `.env`를 되살린다. 그래도 안 되면 `docker compose down -v`는 DB 데이터(색인·실행 기록)를 모두 지우므로, §3 복구 순서대로 필요한 데이터를 백업하고 **강사 확인과 본인 동의가 있을 때만** Kit 폴더에서 `docker compose down -v` → `.\scripts\start-db-docker.ps1` → `.\scripts\init-db.ps1`. |
| 포트 5433이 이미 사용 중 | `.env`의 `SS01_PG_PORT`와 `SS01_DATABASE_URL` 포트를 같이 바꾼다. |
| `FETCH`에서 `MISMATCH` | 기관이 파일을 바꿨다. DATA.md 1절을 참고한다. |
| `FETCH`에서 `sha256 미등록 — 대조 생략` | 수동 받기 문서(D18)는 SHA-256이 등록되지 않아 같은 파일인지 확인하지 않는다. 실습 표본 7종과는 무관하다. |
| 전체 `pytest` 결과 표에 `선택 심화 검사` 줄이 FAIL | 선택 확장 기능 검사다. 기본 TODO 1-1~4-5가 모두 PASS가 되기 전에는 실패하는 것이 정상이고, 기본 실습 통과 조건이 아니다. `check-step.ps1`에는 나오지 않는다. |
| `check-step` 표에 `TODO` | 그 TODO의 `NotImplementedError`가 아직 남아 있다. 블록 주석의 안내(코드 또는 힌트)대로 쓰고 `raise` 줄을 지운다. |
| 앞 TODO 메시지가 뒤 TODO 검사에서 보임(`TODO … 먼저 필요 → [TODO x-y]`) | 뒤 TODO가 앞 TODO 코드를 쓰기 때문이다(FAIL이 아니다). 앞 TODO부터 PASS로 만든다. |
| `FRONTEND: ALREADY_RUNNING — 이 프로젝트의 프런트엔드가 이미 실행 중입니다: <주소> (PID …)` | 이 Kit의 화면 서버가 이미 떠 있다. 새로 띄우지 말고 출력된 주소를 그대로 연다. 다시 띄우려면 그 창에서 Ctrl+C로 먼저 끈다(스크립트는 다른 프로세스를 끄지 않는다). 일부러 두 번째 화면을 띄울 때만 `-BypassViteLock` |
| `FRONTEND: PORT_IN_USE — 포트 5173 을(를) <프로그램> (PID …) 이(가) 쓰고 있습니다` | 다른 프로그램이 포트를 쓴다. 바로 아래 줄 `빈 포트로 시작:  .\scripts\start-frontend.ps1 -Port <빈 포트> -BackendPort <백엔드 포트>`를 그대로 실행하고 브라우저를 그 포트로 연다 |
| `FRONTEND: FAIL — Vite가 종료 코드 N 로 끝났습니다` | 화면 서버가 오류로 끝났다. 위 오류 메시지를 읽는다(대개 `npm ci` 미완료 → `.\scripts\setup.ps1`) |
| 창 2에 `!!  백엔드 127.0.0.1:<포트> 가 응답하지 않습니다 …`, 화면에 `HTTP_502`·데이터가 비어 보임 | 백엔드가 꺼져 있거나 `-BackendPort`가 백엔드 `-Port`와 다르다. 창 1을 켜거나, 창 2를 Ctrl+C 후 맞는 `-BackendPort`로 다시 시작한다 |
| Live 화면에서 E01을 다시 `수신`했더니 `이미 처리한 같은 버전입니다(기존 실행을 표시).` | 정상이다. 3교시에 E01을 이미 처리했으므로 새 실행 없이 기존 실행이 열린다. 그 실행(또는 `처리 이력`·`승인함`의 `실행 열기`)에서 승인한다. 메인 DB를 초기화하지 않는다. |
| Offline 화면에서 E01을 수신했는데 승인 버튼이 없음(`이미 처리한 같은 버전`, `대체되었습니다`) | Offline 재생에서 E01이 이미 처리되었다. 서버를 끄고 `.\scripts\init-db.ps1 -ResetRuntime -Offline` 후 `.\scripts\start-backend.ps1 -Offline`으로 다시 시작한다(Offline DB만 비운다). |
| Live `replay-event.ps1`의 `결과`가 `EXISTING_WAITING_APPROVAL`·`EXISTING_COMPLETED`, 마지막 줄 `REPLAY: EXISTING — …(새 실행 0건)` | 이미 처리한 같은 버전이다(멱등, 종료 코드 0, 비용 없음). 이미 만든 실행을 그대로 쓴다. Live에서는 `-Reset`을 붙이지 않는다(메인 DB의 승인 대기 건과 비교용 기록이 지워진다). |
| `결과` `EXISTING_IN_PROGRESS`, `REPLAY: IN_PROGRESS`(종료 코드 3) | 다른 창(또는 백엔드)이 아직 처리 중이다. 끝날 때까지 기다린 뒤 같은 명령으로 확인한다. `-RetryFailed`를 쓰지 않는다. |
| `ASK:`·`SEARCH:`·`REPLAY:`·`COMPARE: INDEX_NOT_READY — NO_DOCUMENTS (문서 0 · 청크 0 · 임베딩 0) — …`(종료 코드 2) | 메인 DB 색인이 비어 있다. 모델을 부르지 않았다(비용 0). 출력 끝 명령대로 `.\scripts\fetch-corpus.ps1 -Sample` → `.\scripts\index-corpus.ps1 -Sample` 후 같은 명령. `NO_EMBEDDINGS`·`DB_UNREACHABLE`·`SCHEMA_MISSING`도 출력된 명령을 따른다. 검색 결과 0건은 `SEARCH: NO_MATCH`(색인은 있음) |
| 3교시 Live E01을 Ctrl+C로 끊은 뒤 같은 명령이 `결과` `EXISTING_INTERRUPTED`, 상태 `FAILED`, `REPLAY: FAIL` + `복구: … -RetryFailed …`(종료 코드 1) | 끊긴 실행을 다음 명령이 `FAILED`(중단)로 닫았다. `.\scripts\replay-event.ps1 -Event E01_scaffold_fall_v1.json -RetryFailed` → `REPLAY: PASS — 1건(새 실행 1건)`. 초기화는 필요 없다. |
| 같은 명령이 `결과` `EXISTING_FAILED` + `REPLAY: FAIL`(종료 코드 1) | 이전 실행이 429·시간 초과 등으로 실패했다. 원인을 고친 뒤 같은 명령에 `-RetryFailed`. 그래도 실패하면 §3의 E08 경로. |
| `결과` `EXISTING_FAILED_AFTER_SEND`("검토 요청은 이미 Mock Outbox에 기록됐지만 그 뒤 처리가 끊겼습니다 …") | 승인된 검토 요청이 Mock Outbox에 기록된 뒤 실패했다. 같은 알림이 두 번 나가지 않도록 `-RetryFailed`도 적용되지 않는다(보호 동작). 화면 `승인함`의 Mock Outbox와 `처리 이력`을 확인하고 강사에게 알린다. |
| `결과` `EXISTING_SEND_UNVERIFIED`, 화면 `실행이 실패했습니다: SEND_UNVERIFIED: …` | 승인 상태와 Mock Outbox 기록이 서로 맞지 않아 (정상 경로에서는 생기지 않는 상태) 발송 여부를 확정할 수 없다. 같은 알림이 두 번 나가지 않도록 자동으로 다시 보내지 않고 `-RetryFailed`도 적용되지 않는다(보호 동작). 화면 `승인함`의 Mock Outbox와 `처리 이력`을 확인하고 강사에게 알린다. |
| 3교시 Live E01이 `FAILED`(예: `429`) | 초기화하지 않는다. §3 "문제가 생겼을 때"의 순서대로: 4교시에 E08을 수신해 승인 흐름을 하고, S4-6은 `.\scripts\compare.ps1 -Event E08_scaffold_fall_v2_material_correction.json`으로 비교한다. 이벤트 파일의 version을 올려 다시 돌리지 않는다. 전체 초기화는 강사 확인과 본인 동의가 있을 때만 하는 마지막 수단이다(§3). |
| 백엔드를 켰더니 3교시 Live 실행이 `FAILED` | Live CLI 실행이 끝나기 전에 백엔드를 켰다. 백엔드는 시작할 때 진행 중이던 실행을 `FAILED`로 닫는다. CLI 실행이 끝난 뒤 켠다. 이미 `FAILED`면 위 행을 따른다. |
| 4교시 TODO를 고치고 백엔드를 다시 켰더니 E08이 `FAILED` | 실행이 `RUNNING`인 동안 백엔드를 껐다 켰다(`INTERRUPTED_BY_RESTART`). 화면 재수신은 새 실행을 만들지 않는다. 창 3에서 `.\scripts\replay-event.ps1 -Event E08_scaffold_fall_v2_material_correction.json -RetryFailed`로 다시 실행한 뒤 화면 `처리 이력`에서 연다. 같은 실수를 막으려면 `WAITING_APPROVAL`·`COMPLETED`를 확인한 뒤 끈다(초기화하지 않는다). |
| 백엔드 포트 충돌(`BACKEND: PORT_IN_USE — 포트 8001 …` + `빈 포트로 시작: …`, 종료 코드 1) | 출력된 두 명령을 그대로 쓴다. 예: 창 1 `.\scripts\start-backend.ps1 -Port 8002`(Offline 대체 경로면 `-Offline -Port 8002`), 창 2 `.\scripts\start-frontend.ps1 -Port 5174 -BackendPort 8002`, 브라우저 `http://127.0.0.1:5174`. `-Port`는 그 서버 자신의 포트, `-BackendPort`는 화면이 API를 보낼 백엔드 포트(창 1의 `-Port`와 같은 값)다 |
| Live 명령이 키 오류 | `.\scripts\check-env.ps1 -Live`로 확인한다. 당장 해결되지 않으면 같은 명령에 `-Offline`을 붙여 흐름만 확인하고(`OFFLINE_PASS`) 그 단계를 `LIVE_PENDING`으로 적는다. |
| Live 실행 중 `429`(rate limit) | 개인 키의 사용 한도에 걸렸다. 색인·검색·ask·compare는 1~2분 기다린 뒤 한 번만 다시 실행한다. 반복되면 `LIVE_PENDING`으로 적고 Offline으로 흐름을 확인한다. **E01·E08 이벤트 재생이 실패(`FAILED`)했으면** 한도가 풀린 뒤 같은 명령에 `-RetryFailed`를 붙여 한 번만 다시 실행한다. 그래도 안 되면 강사에게 알리고 §3 복구 순서대로 한다. `insufficient_quota`는 기다려도 풀리지 않는다. |
| `check-env.ps1 -Live`는 PASS인데 `LangSmith(선택)` 줄이 FAIL 또는 INFO | `.env`의 `LANGSMITH_API_KEY`, `LANGSMITH_TRACING=true`, `SS01_LANGSMITH_PROJECT`를 확인한다. 이 줄은 마지막 줄 판정에 들어가지 않으므로 직접 확인해야 한다. |
| `ask.ps1` 출력이 `LangSmith: 꺼짐(…)` | `LANGSMITH_API_KEY`가 비었거나 `LANGSMITH_TRACING`이 `true`가 아니다. |
| `.env`에 키를 넣었는데 `check-env.ps1 -Live`의 LLM 호출이 FAIL(401) | 시스템(사용자) 환경 변수 `OPENAI_API_KEY`가 따로 설정돼 있으면 `.env`보다 그 값이 먼저 쓰인다. 현재 창에서 `Remove-Item Env:OPENAI_API_KEY` 후 다시 실행한다(영구히 바꾸려면 Windows 환경 변수 설정에서 지운다). |
| `npm ci`·`pip install`이 `파일 이름이 너무 깁니다`·경로 오류로 실패 | Kit 경로가 너무 길다. 저장소를 `C:\dev\ss01` 같은 짧은 경로에 다시 clone한다. |
| `CHECK-ENV`의 `Node.js` 줄이 FAIL(너무 낮음) | Node.js 22.13 이상(22.x) 또는 24 LTS를 설치한다(최소 20.19). |

## 7. 알려진 한계

- 오프라인 모드의 판단은 이벤트별 고정 대본이다. 에이전트 품질 평가는 Live에서만 의미가 있다.
- Live 판단은 모델·검색 결과에 따라 실행마다 달라질 수 있다(E01도 ACTION이 아닐 수 있다). 서버 확정 규칙(TODO 3-4)이 근거·인용이 약한 ACTION을 HOLD로 바꾼다.
- 학생 화면은 타임라인, 간단한 Subagent·근거·계획·파일 탭, 사용량 한 줄 요약을 보여 준다. Tool 호출별 분해·입력/출력 토큰 분리 같은 세부 값은
  LangSmith Trace, API(`/api/runs/{id}`의 `usage`), DB(`runs.usage`)에서 확인한다.
- 기본 실습의 비용은 토큰·호출 수로 보고한다. 선택 확장 기록표(9절)는 단가표 기준 **추정** 금액을 함께 적는다(실제 청구는 공급자 콘솔 확인). 여러 명이 동시에 Live를 실행하는 부하는 측정하지 않았다.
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

## 9. 선택 심화·해커톤 확장

기본 실습(240분, TODO 1-1~4-5)을 마친 뒤 하는 선택 활동이다. 기본 실습 통과 조건이 아니며, 추가 키 없이 오프라인으로 먼저 해 볼 수 있다. 유료 호출(Live·Vision·다른 공급자 모델)은 명령에 따로 표시했다.

| 주제 | 안내 | 명령 | 추가 설치·키 |
|---|---|---|---|
| 승인 유효시간·재검증·알림·상세 화면 | [APPROVALS_AND_NOTIFICATIONS.md](docs/advanced/APPROVALS_AND_NOTIFICATIONS.md) | `approval.ps1`, `replay-event.ps1 -Renew` | 없음(알림 기본은 미리보기 파일) |
| LangSmith·RAG 품질 기록표 | [RAG_QUALITY_RECORD.md](docs/advanced/RAG_QUALITY_RECORD.md) | `knowledge.ps1 -QuestionId -Record`, `record.ps1` | 없음(LangSmith는 선택) |
| 역할별 모델·단가 | [ROLE_MODELS.md](docs/advanced/ROLE_MODELS.md) | `.env`의 `SS01_*_MODEL` | claude 모델은 `ANTHROPIC_API_KEY` |
| 외부 안전 공지 수집 | [EXTERNAL_NOTICE_SOURCES.md](docs/advanced/EXTERNAL_NOTICE_SOURCES.md) | `collect-notices.ps1` | 없음(실제 RSS 요청은 선택) |
| PDF 표·그림 | [PDF_TABLE_FIGURE_SURVEY.md](docs/advanced/PDF_TABLE_FIGURE_SURVEY.md) | `extras.ps1` | `requirements-advanced.txt` · Vision API는 유료·선택 |
| 추가 평가(5종 평가셋) | [EVALUATION.md](docs/advanced/EVALUATION.md) | `evaluate.ps1` | `requirements-advanced.txt`(1단계) · 2단계 Live는 유료 |
| 해커톤 제출 구조(LangChain·LangGraph) | [HACKATHON_ARCHITECTURE.md](docs/advanced/HACKATHON_ARCHITECTURE.md) | `hackathon.ps1` | `requirements-advanced.txt` |

자동 검사: 전체 `pytest`의 `선택 심화 검사` 줄(`backend\tests\test_adv_*.py`). 이 검사의 PASS는 오프라인 확인이며 실제 Slack 수신·Live 판단·Vision 결과의 확인이 아니다.
