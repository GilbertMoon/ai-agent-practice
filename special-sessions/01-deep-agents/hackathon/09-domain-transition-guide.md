# 09. 도메인 전환 가이드 — 공통 프로젝트를 나만의 프로젝트로

**[권장]** 이 문서 전체가 교수자 권장안이다. 공식 요건과의 관계는 [01](01-official-requirements-and-scoring.md)을 본다. 공식 페이지는 "분야와 화면 형태는 자유"라고 한다. [공식]

## 0. 먼저 1문장으로

> "(사용자)는 (이벤트)가 생길 때마다 (수고)를 한다. 내 에이전트는 묻지 않아도 (판단)하고 (결과물)까지 준비하며, (외부 행동)은 승인 후에만 한다."

이 문장이 안 써지면 코드를 바꾸기 전에 주제를 다시 고른다. 그다음 [10](10-when-to-use-deep-agents.md)으로 Deep Agents가 맞는 문제인지 확인한다.

## 1. 개인 저장소 만들기(강의 저장소와 분리)

| 방법 | 장점 | 주의 |
|---|---|---|
| **새 저장소 + 필요한 폴더 복사(권장)** | 내 이력만 남는다. 비공개로 시작했다가 제출 때 공개할 수 있다 | 출처 표기를 README에 직접 남긴다 |
| GitHub Fork | 원본 변경을 받기 쉽다 | 공개 저장소의 Fork는 공개로 만들어진다. 강의 저장소 전체 이력·파일이 따라온다. 실수로 원본에 PR을 보내기 쉽다 |

### 새 저장소 절차(PowerShell)

```powershell
# 1) GitHub에서 빈 저장소 생성(README·.gitignore 없이). 처음엔 Private 권장
# 2) 작업 폴더 준비: 강의 저장소의 Starter Kit 폴더만 복사한다.
#    비밀(.env)·가상환경·패키지·산출물·백업은 복사하기 "전에" 제외한다(복사한 뒤 지우는 방식은 실수로 남기 쉽다).
#    /XD는 폴더 이름(.venv, node_modules, outputs, backups — backups는 restore-checkpoint.ps1이 만든 백업),
#    /XF는 파일 이름(.env)을 어느 깊이에 있든 제외한다. robocopy는 종료 코드 0~7이 성공이다.
robocopy <강의 저장소 경로>\special-sessions\01-deep-agents\starter-kit my-agent /E /XD .venv node_modules outputs backups /XF .env
cd my-agent
# 3) 제외됐는지 확인: 아래 명령이 아무것도 출력하지 않아야 한다
Get-ChildItem -Recurse -Force -Filter .env | Select-Object FullName
# 4) .gitignore 확인(.env, outputs/, .venv/, node_modules/, *.log 포함)
# 5) 첫 커밋 전에 스테이징 목록 확인
git init; git add .; git status
git commit -m "init: SS01 공통 코드에서 시작(출처: README 참조)"
git branch -M main; git remote add origin https://github.com/<내 계정>/<저장소>.git; git push -u origin main
```

- 첫 커밋을 "공통 코드 그대로" 상태로 남기면, 이후 커밋이 곧 "직접 구현"의 증거가 된다([07](07-assets-vs-own-work.md)).
- README 첫머리에 출처를 쓴다: "이 프로젝트는 SS01 강의 공통 코드(SafetyMate)에서 시작했다."
- Starter Kit 코드는 [MIT License](../starter-kit/LICENSE)다(Kit 폴더 한정, 범위는 Kit README §8). 복사한 `LICENSE` 파일을 지우지 말고 그대로 둔다. 개인 저장소를 공개해도 되고, 내가 새로 쓴 코드는 원하는 라이선스를 따로 밝혀도 된다. 공공기관 PDF와 제3자 패키지는 MIT 범위가 아니다.
- 키는 처음부터 `.env`에만. 한 번 커밋된 키는 이력을 지워도 노출된 것으로 보고 폐기한다.

## 2. 무엇을 바꾸나 — 모듈 지도

Starter Kit([../starter-kit/](../starter-kit/)) 파일 이름 기준이다.

| 층 | Starter Kit 파일 | 바꾸는 정도 |
|---|---|---|
| Data(근거 자료) | `backend/app/indexing/*`(corpus·loader·chunker·embedder·indexer), `data/corpus/manifest.json` | 자료 출처를 바꾼다. loader의 정규화·PII 마스킹 규칙 점검. chunker·embedder·indexer는 대개 그대로 |
| Retrieval | `backend/app/retrieval.py` | 그대로 쓰되 `MIN_SCORE`(0.45)는 내 자료로 다시 정한다(무관 질의가 걸러지는지 확인). 검색이 필요 없는 도메인이면 API 조회 도구로 대체 |
| Event | `backend/app/events.py`(`EventIn`, `MATERIAL_FIELDS`, `IDENTITY_FIELDS`, `pre_gate`), `data/events/*` | 필드를 내 도메인으로. **식별 필드 vs 내용 필드 구분**과 pre_gate 4규칙(중복·비실질 변경·이전 버전·해결)은 유지 |
| Profile | `data/profiles/profiles.json`(`profiles`·`assessments`), `backend/app/seed.py`(이 파일을 DB에 적재, `init-db.ps1`이 실행) | 대상·목표·선호, 기존 문서(assessments → 내 "기존 상태 문서") |
| Tools | `backend/app/agents/tools.py` | `get_case_context`(원문·이전 상태 조회)는 유지, `search_safety_documents`·`get_existing_assessment`를 도메인 도구로 교체. `submit_decision`·`send_review_request`는 유지하고 채널·메시지만 바꿈 |
| Prompts | `backend/app/agents/prompts.py`(`DECISION_RULES`, `OUTPUT_RULES`, `MAIN_PROMPT`, `RESEARCH_PROMPT`, `ANALYSIS_PROMPT`) | 전부 새로 쓴다. **판단 규칙을 모든 서브에이전트에 같이 준다**(참고 구현의 실제 오판 원인, [10](10-when-to-use-deep-agents.md)) |
| Agent 구성 | `backend/app/agents/builder.py`(서브에이전트 이름·도구, `MAIN_TOOLS`, `interrupt_on`), `limits.py` | 서브에이전트 역할 이름·허용 도구 변경. 필요 없으면 줄인다(서브에이전트 수에 가점 없음 [공식]) |
| Decision Rules | `backend/app/decisions.py`(`REASON_CODES`, `finalize`, `check_report`), `law_refs.py` | 사유 코드를 도메인 용어로. finalize의 "근거 없는 ACTION은 HOLD" 규칙은 유지. `law_refs.py`는 산업안전 법령 전용 → 대개 삭제하거나 내 도메인 검증(예: 마감일 형식)으로 대체 |
| Output | `backend/app/reports.py`(`compose`, `DISCLAIMER`), `approvals.py` | 보고서 절 구성을 내 결과물(회신 초안·일정표·요약 카드)로. approvals의 payload hash·1회 실행은 유지 |
| Evaluation | `cli/compare.py`(Deep Agent vs Single-call), `baseline.py`, `agents/fixture_model.py` — 평가 시나리오 파일(`data/eval/`)은 Starter Kit에 없으므로 직접 만든다 | 시나리오를 내 도메인으로 다시 쓰고([04](04-scenario-forms.md)), 오프라인 대본(`DEMO_SCRIPTS`)을 내 이벤트에 맞춤 |

### ACTION·SILENT·HOLD는 그대로, 뜻은 도메인마다

| 판단 | 공통 뜻 | 결정 주체 |
|---|---|---|
| ACTION | 사용자에게 의미 있는 변화 + **직접 근거**가 있음 → 결과물 + 승인 요청 | LLM 제안 → 서버 검증 |
| SILENT | 무관·중복·비실질 변경·이미 해결·이미 반영 | 중복 계열은 **코드**(모델 호출 0), 무관은 LLM 제안 → 서버 확정 |
| HOLD | 정보 부족·근거 부족·상충 → 확인할 것 목록 | LLM 제안 또는 서버 강제 |

## 3. 예시 7개

각 예시는 "무엇을 어디서 바꾸나"만 적었다. 데이터는 모두 합성으로 만든다.

### 3-1. 산업안전 Personal Agent(공통 프로젝트를 확장)

| 층 | 변경 |
|---|---|
| Data | 그대로(공공 PDF 코퍼스). 확장: 새 업종 자료 추가 → `manifest.json` |
| Event | 새 업종 사고사례·정정 이벤트 추가(`data/events`) |
| Profile | 새 업종 프로필 1개(예: 조선소 도장 담당) + 기존 문서 |
| Tools | 그대로. 확장: 사용자 피드백(거절 사유) 조회 도구 |
| Prompts | 거절 사유를 다음 판단 맥락에 넣는 지시 |
| Decision Rules | ACTION=기존 위험성평가의 공백을 직접 근거로 보완 / SILENT=무관·중복·해결 / HOLD=근거 부족·정보 부족 |
| Output | 보완 초안 + 바뀐 통제 항목만 표시한 비교표 |
| Evaluation | 기존 시나리오 + 새 업종 시나리오(기대값 사전 등록). 기존 자산 비중이 크므로 **새로 만든 부분을 분명히** 해야 한다 |

### 3-2. 취업 공고 모니터링

| 층 | 변경 |
|---|---|
| Data | 근거 코퍼스 대신 내 이력서·포트폴리오 요약, 직무 기술서 사례(검색 대상) |
| Event | 새 공고 도착·공고 수정(마감일 변경)·공고 마감. `event_id`=공고 ID, `version`=수정 차수, 내용 필드=직무·자격·마감 |
| Profile | 희망 직무·지역·연봉 하한·보유 기술·지원 이력 |
| Tools | `search_safety_documents` → `match_resume_sections`, `get_existing_assessment` → `get_application_history` |
| Prompts | "자격 요건 중 필수 항목이 이력서 근거로 확인될 때만 추천" |
| Decision Rules | ACTION=필수 자격 충족 근거 + 마감 전 → 지원 체크리스트·자기소개 초안 / SILENT=이미 지원·자격 불일치·재게시 / HOLD=자격 요건이 모호하거나 근거 부족 |
| Output | 지원 체크리스트 + 맞춤 자기소개 문단(근거 문장 인용) |
| Evaluation | "자격이 맞지 않으면 마감이 임박해도 추천하지 않는다" 시나리오 필수(공식 예시와 같은 유형) |

### 3-3. 학습 관리

| 층 | 변경 |
|---|---|
| Data | 강의 노트·교재 요약(검색 대상) |
| Event | 퀴즈 결과 파일 도착, 과제 마감 변경, 예약 시각(주간 복습) |
| Profile | 학습 목표·선호 설명 방식(예시 먼저/개념 먼저)·오답 이력 |
| Tools | `search_course_notes`, `get_mistake_history` |
| Prompts | "같은 개념에서 다시 틀리면 지난번과 다른 설명 방식을 쓴다" |
| Decision Rules | ACTION=같은 개념 반복 오답 → 맞춤 복습 자료 / SILENT=이미 복습 완료·한 번 실수 / HOLD=어떤 개념인지 판별 불가 |
| Output | 복습 노트(교재 쪽 인용) + 연습 문제 3개 |
| Evaluation | 개인화 한 쌍: 선호 설명 방식만 바꿨을 때 자료가 달라지는지 |

### 3-4. 신규 논문 조사

| 층 | 변경 |
|---|---|
| Data | 내가 읽은 논문 요약·연구 노트(색인). 원문 PDF는 라이선스 확인 후, 불명확하면 메타데이터·초록만 |
| Event | 새 논문 알림(공개 API·RSS에서 받은 결과를 JSON으로 재생), 논문 개정판(v2) |
| Profile | 연구 주제·제외 키워드·이미 읽은 목록 |
| Tools | `search_my_notes`, `get_reading_history`, (선택) 공개 메타데이터 조회 |
| Prompts | "내 연구 질문과 직접 관련된 기여가 초록에서 확인될 때만 요약" |
| Decision Rules | ACTION=직접 관련 + 새 기여 → 요약 카드 / SILENT=이미 읽음·같은 논문 재게시·주변 주제 / HOLD=초록만으로 판단 불가 |
| Output | 1쪽 요약 카드(내 노트와의 차이점 표시) |
| Evaluation | 같은 논문 v1→v2 개정(비실질/실질) 시나리오 |

### 3-5. GitHub Issue 관리

| 층 | 변경 |
|---|---|
| Data | 저장소 README·기여 가이드·과거 해결 이슈 요약 |
| Event | 새 이슈·이슈 수정·이슈 종료(웹훅 페이로드를 JSON으로 저장해 재생) |
| Profile | 담당 모듈·라벨 규칙·응답 선호 |
| Tools | `search_repo_docs`, `get_issue_history`(중복 이슈 찾기). 쓰기(코멘트·라벨)는 `send_review_request`처럼 승인 뒤에만 |
| Prompts | "재현 절차가 없으면 추측으로 원인을 쓰지 말고 질문 목록을 만든다" |
| Decision Rules | ACTION=내 담당 + 재현 정보 충분 → 답변·라벨 초안 / SILENT=중복 이슈·이미 닫힘·담당 밖 / HOLD=재현 정보 부족 |
| Output | 이슈 답변 초안 + 라벨 제안(근거 문서 링크) |
| Evaluation | 중복 이슈(다른 번호, 같은 내용)를 `content_hash`로 침묵하는지. 토큰을 쓰는 실제 API 호출은 테스트용 저장소에서만 |

### 3-6. 사내 문서 변경 감지

| 층 | 변경 |
|---|---|
| Data | 내 업무 매뉴얼·체크리스트(합성) |
| Event | 문서 새 버전 도착(폴더 감시: Starter Kit `main.watch_inbox`와 같은 방식) |
| Profile | 담당 업무·관련 문서 목록 |
| Tools | `get_case_context`(이전 버전과의 차이), `search_my_procedures` |
| Prompts | "바뀐 조항이 내 절차의 어느 단계에 영향을 주는지만 쓴다" |
| Decision Rules | ACTION=내 절차에 영향 주는 실질 변경 → 수정 제안 / SILENT=서식·오탈자만 변경(`NON_MATERIAL_CHANGE`)·무관 부서 / HOLD=변경 의도가 불명확 |
| Output | 변경점 표시 비교표 + 내 체크리스트 수정안 |
| Evaluation | 실제 사내 문서는 쓰지 않는다. 합성 문서로 v1·v2(실질)·v3(비실질) 세트 |

### 3-7. 공고문·지원사업 관리

| 층 | 변경 |
|---|---|
| Data | 공개 공고문(이용 조건 확인 후) 또는 합성 공고, 내 사업 소개서 요약 |
| Event | 새 공고, 공고 정정(마감·자격 변경), 마감 임박 예약 시각 |
| Profile | 사업자 유형·업력·지역·관심 분야·제출 이력 |
| Tools | `search_notices`, `check_eligibility`(규칙 기반 자격 검사 — 코드로), `get_submission_history` |
| Prompts | "자격 판단은 `check_eligibility` 결과를 따르고, 모델이 자격을 추정하지 않는다" |
| Decision Rules | ACTION=자격 충족 + 마감 전 → 제출 준비 목록 / SILENT=자격 불일치·이미 제출·재공고 / HOLD=자격 조건 해석 불가·공고 상충 |
| Output | 제출 서류 체크리스트 + 일정표(변경점 표시) |
| Evaluation | 자격 경계(업력 딱 기준선) 시나리오, 정정 공고로 이전 승인 요청 무효화 |

## 4. 바꿀 때 지킬 것

1. **결정론 게이트를 먼저.** 중복·비실질 변경·해결은 코드로 판정한다. 참고 구현에서 이 경로는 모델 호출 0회였다.
2. **판단 규칙은 한 곳에, 모든 에이전트에.** 참고 구현은 분석 서브에이전트가 판단 기준을 받지 않아 오판했다(교수자 검증 기록(비공개)).
3. **근거 없는 ACTION은 서버가 HOLD로.** `decisions.finalize` 구조를 유지한다.
4. **외부 행동은 승인 뒤 1회.** `interrupt_on` + payload hash.
5. **기대값을 먼저 쓰고 돌린다.** [04](04-scenario-forms.md)
6. **줄일 수 있으면 줄인다.** 서브에이전트·도구·화면 수에는 가점이 없다. [공식]
