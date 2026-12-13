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
