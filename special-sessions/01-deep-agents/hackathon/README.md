# SS01 해커톤·포트폴리오 전환 자료

SS01 특별 세션(SafetyMate, LangChain Deep Agents 기반 산업안전 Personal Agent)에서 만든 공통 프로젝트를 **나만의 해커톤 제출작·포트폴리오**로 바꾸기 위한 자료 모음이다.

> 이 자료는 강의 보조 자료다. 대회 규칙은 주최 측 공식 페이지가 기준이며, 이 자료와 다르면 공식 페이지를 따른다.

## 표기 규칙

| 표기 | 뜻 |
|---|---|
| **[공식]** | 주최 측 공개 페이지에서 확인한 내용(2026-12-13 확인). 출처는 [01](01-official-requirements-and-scoring.md) §0 |
| **[교수자 안내]** | 교수자가 강의에서 제공한 해커톤 안내 |
| **[권장]** | 교수자 권장사항. 대회 규칙이 아니다. 지키지 않아도 감점 규정은 없다 |
| **[재확인]** | 공식 페이지끼리 표기가 다르거나 페이지에 없는 항목. 제출 전에 주최 측 공지를 다시 확인한다 |

## 일정 주의 [공식][재확인]

- 제출 마감: **2026-12-21(월) 20:00 (KST)**. 강의(12-14) 뒤 약 1주일이다.
- 팀 병합·팀명 변경 기간: 12-14(월) 20:00까지(AIFactory 대회 페이지 기준). **강의 당일 저녁에 마감된다.**
- 참가 신청은 AIFactory 페이지와 Luma 페이지 **두 곳 모두** 등록해야 완료된다.
- 접수 마감일·개회 시각은 페이지마다 다르게 적혀 있다. 자세한 내용은 [01](01-official-requirements-and-scoring.md) §0.

## 파일 목록과 쓰는 순서

| 순서 | 파일 | 언제 쓰나 |
|---|---|---|
| 1 | [01-official-requirements-and-scoring.md](01-official-requirements-and-scoring.md) | 공식 요건·심사 기준 확인, SafetyMate가 이미 보여 주는 것과 내가 더해야 할 것 |
| 2 | [10-when-to-use-deep-agents.md](10-when-to-use-deep-agents.md) | 주제를 정하기 전에: Deep Agents가 맞는 문제인가 |
| 3 | [09-domain-transition-guide.md](09-domain-transition-guide.md) | 공통 프로젝트를 내 도메인으로 바꾸기(예시 7개, 개인 저장소 만들기) |
| 4 | [04-scenario-forms.md](04-scenario-forms.md) | 정상·예외 시나리오를 먼저 적고 기대 판단을 고정 |
| 5 | [05-source-code-readme-data-guide.md](05-source-code-readme-data-guide.md) | 실행 가능한 코드, README 템플릿, 예제 데이터 |
| 6 | [06-execution-records-template.md](06-execution-records-template.md) | 핵심 실행 기록 5건 이상 |
| 7 | [07-assets-vs-own-work.md](07-assets-vs-own-work.md) | 기존 자산 vs 직접 구현, 구현 범위·한계 |
| 8 | [02-10page-document-template.md](02-10page-document-template.md) | 10쪽 설명서 |
| 9 | [03-demo-video-3min.md](03-demo-video-3min.md) | 3분 시연 영상 |
| 10 | [08-submission-checklist.md](08-submission-checklist.md) | 제출 직전 점검(보안·재현성·증거) |

## 공식 요건과 교육용 실습 프로젝트 확장을 나눠 읽기

| 구분 | 무엇인가 | 기준 |
|---|---|---|
| 공식 대회 요건 | 최소 구현 요건, 심사 기준(100점), 제출물, 일정 | **[공식]** 표시 항목만. 출처·확인일(2026-12-13)은 [01](01-official-requirements-and-scoring.md) §0. 제출 전 원문 재확인 |
| 교육용 실습 프로젝트 확장 | 강의에서 Live로 완성한 SafetyMate를 내 포트폴리오 프로젝트로 키우는 방법 | **[권장]**. 대회 규칙이 아니다. 대회에 내지 않아도 포트폴리오로 쓸 수 있다 |

## 실습 프로젝트 확장(포트폴리오) [권장]

출발점은 Starter Kit의 **Live 기본 경로를 끝낸 상태**다(Kit `README.md` §2·§3: 실제 임베딩 색인, Live ask와 LangSmith Trace, Live E01 재생, 브라우저 승인·거절, Live 비교).
Offline(대본) 결과(`OFFLINE_PASS`)는 흐름 확인용이므로 확장 프로젝트의 판단 결과·실행 기록으로 쓰지 않는다.

| 순서 | 확장 항목 | 바꿀 곳(Kit 기준) | 참고 자료 |
|---|---|---|---|
| 1 | 사용자 프로필 바꾸기(목표·선호·이력 중 하나만 바꿔 판단이 달라지는지) | `data/profiles/` | [09](09-domain-transition-guide.md), [04](04-scenario-forms.md) S08 |
| 2 | 새 이벤트 만들기(정상·중복·정정·해결·무관·근거 부족) | `data/events/`, `replay_order.json` | [04](04-scenario-forms.md), [05](05-source-code-readme-data-guide.md) §3 |
| 3 | 새 근거 문서(코퍼스) 넣기와 Live 색인 | `data/corpus/manifest.json`(문서 목록)과 색인 | [05](05-source-code-readme-data-guide.md) §3(이용 조건 확인) |
| 4 | 판단 기준(ACTION/SILENT/HOLD) 다시 쓰기 | `backend/app/agents/prompts.py`, `backend/app/decisions.py` | [09](09-domain-transition-guide.md), [10](10-when-to-use-deep-agents.md) §4 |
| 5 | 새 Tool 추가(내 도메인 읽기 도구) | `backend/app/agents/tools.py` | [09](09-domain-transition-guide.md) |
| 6 | Subagent 역할 다시 나누기(필요한 만큼만) | `backend/app/agents/builder.py` | [10](10-when-to-use-deep-agents.md) §3·§4 |
| 7 | 승인 정책 정하기(무엇을 승인 후에만 실행하나) | `builder.py`의 HITL 설정, 승인 대상 행동 | [01](01-official-requirements-and-scoring.md) §1 "통제" |
| 8 | 실행 기록 수집(행동·침묵·보류·거절, Trace 링크) | LangSmith 본인 프로젝트, DB `runs`·`evidence`·`outbox` | [06](06-execution-records-template.md) |
| 9 | 3분 시연 영상 | Live 화면(판단 장면), Offline 화면은 표시 | [03](03-demo-video-3min.md) |
| 10 | README(설치·실행·예제 데이터·한계) | 내 저장소 루트 | [05](05-source-code-readme-data-guide.md) §2 |
| 11 | 아키텍처 설명(이벤트 → 결정론 게이트 → Deep Agent → 판단 확정 → 산출물 → 승인 → 실행) | 설명서·README | [02](02-10page-document-template.md), [07](07-assets-vs-own-work.md) |
| 12 | 비용·성능 분석(토큰·모델 호출·Tool 호출·시간, Deep Agent vs Single-call) | `compare.ps1`, LangSmith, DB `runs.usage` | [10](10-when-to-use-deep-agents.md), [07](07-assets-vs-own-work.md) |
| 13 | 알려진 한계(표본 크기, 합성 데이터, Live 판단 변동, 인증 없음 등) | 설명서·README | [07](07-assets-vs-own-work.md), [02](02-10page-document-template.md) 10쪽 |

- 비용은 **토큰·호출 수**로 적는다. 금액을 적으려면 사용한 모델의 단가 출처와 확인 날짜를 함께 적는다.
- 실행 기록에는 실행 모드를 꼭 적는다(Live / Offline). Live를 아직 못 한 항목은 `LIVE_PENDING`으로 남기고 결과처럼 쓰지 않는다.
- 강의에서 받은 코드·데이터는 "기존 자산", 내가 바꾸거나 새로 만든 것은 "직접 구현"으로 나눠 적는다([07](07-assets-vs-own-work.md)).

## 1주일 진행 예시 [권장]

| 날짜 | 할 일 |
|---|---|
| 12-14(월) | 강의. 팀 확정(팀 병합 마감 20:00 확인). 주제 1문장 정하기 |
| 12-15(화) | 개인 저장소 만들기, 프로필·이벤트 합성 데이터 작성, 시나리오 양식(04) 채우기 |
| 12-16(수)~17(목) | 도구·프롬프트·판단 규칙 교체, 결정론 게이트(중복·정정) 동작 확인 |
| 12-18(금) | 시나리오 실행, 실행 기록 5건 이상 수집(06) |
| 12-19(토) | 설명서(02)·구분표(07) 작성, README 정리 |
| 12-20(일) | 영상 촬영·편집(03), 새 폴더에서 설치 재현 |
| 12-21(월) | 체크리스트(08) 후 오전 중 제출. 마감 직전 제출은 피한다 |

## 연결 자료

- 학생용 Starter Kit: [../starter-kit/](../starter-kit/) — 강의 실습 코드(TODO 18개, 체크포인트 cp00~cp04). 설치·실행은 Kit의 `README.md`와 `STEPS.md`를 따른다.
- 이 자료에서 말하는 파일 이름(`backend/app/events.py` 등)은 Starter Kit(`special-sessions/01-deep-agents/starter-kit/`) 기준이다. 실측 수치(정확도·토큰·시간)는 강의 참고 구현으로 잰 값이다.
