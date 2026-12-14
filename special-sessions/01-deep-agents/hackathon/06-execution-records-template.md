# 06. 핵심 실행 기록 작성 양식(5건 이상)

**[공식]** 핵심 실행 기록 5건 이상. **행동한 사례와 침묵·보류·승인 거절 사례**를 포함한다. 기록 요건: 입력, 참조 근거, 도구 호출, 최종 행동 또는 보류 사유를 추적할 수 있어야 한다(LangSmith trace 등).
**[권장]** 아래 필드와 5건 구성은 교수자 권장안이다.

## 1. 권장 5건 구성

| 번호 | 사례 | 연결 시나리오([04](04-scenario-forms.md)) |
|---|---|---|
| R1 | ACTION → 승인 → 실행 | S01 |
| R2 | 중복 → SILENT(모델 호출 0) | S03 |
| R3 | 정보·근거 부족 → HOLD | S05 |
| R4 | ACTION → 사용자 거절 → 실행 없음 | S09 |
| R5 | 실질 정정 → 이전 승인 요청 무효화 → 새 ACTION | S06 |
| R6(선택) | 같은 이벤트, 다른 프로필 → 다른 판단 | S08 |

## 2. 실행 기록 1건 양식

```markdown
### R0N — (한 줄 요약: 예 "E03 중복 재게시 → SILENT")

| 필드 | 값 |
|---|---|
| 실행 ID / 일시 | run-xxxx / 2026-12-1X 14:05 KST |
| 실행 모드 | Live / 오프라인(대본) — 오프라인이면 판단 기록이 아님을 표시(Starter Kit 표기로는 `OFFLINE_PASS`이며 Live 완료가 아니다) |
| 이벤트 | 파일명, event_id, version, 한 줄 요약 |
| 프로필 | user_id, 판단에 쓰인 항목(목표·선호·이력) |
| 이전 상태 | 이 사용자가 이전에 처리한 버전·판단·승인 상태(없으면 "없음") |
| 판단 경로 | 결정론 게이트 / Deep Agent |
| 판단 | ACTION / SILENT / HOLD |
| 사유 코드 | 예: DUPLICATE_EVENT |
| 판단 이유(요약) | 1~3문장 |
| 근거(evidence) | 근거 ID·출처·쪽·점수. 없으면 "없음" |
| 계획(todos) | write_todos 항목(있으면) |
| 도구 / 서브에이전트 | 호출 순서: get_case_context → task(research) → 검색 ×3 → task(analysis) → submit_decision → send_review_request |
| 산출물 | 파일명·화면 캡처 링크 |
| 서버 개입 | 예: 미검색 인용 제거, 근거 없는 ACTION을 HOLD로 변경 / 없음 |
| 모델 호출 수 / 토큰 / 시간 | 예: 18회 / 120,345 토큰 / 64.2초 |
| 승인 결과 | 승인 → 실행됨 / 거절 → 실행 없음 / 무효화(새 버전) / 해당 없음 |
| 실행 결과 증거 | Outbox·발송 기록 변화(전/후) |
| Trace 링크 | LangSmith 공유 링크(공개 설정 확인) 또는 trace JSON 파일 경로 |
| 기대 판단과 일치? | 일치 / 불일치(이유) |
```

## 3. 채운 예시(참고 구현 SafetyMate)

아래 값은 참고 구현의 교수자 검증 기록(비공개)에 적힌 관측값이다. **내 기록에는 내 실행의 실제 값을 쓴다.**

| 필드 | R2 예시: 중복 → SILENT | R1 예시: ACTION(승인 전까지) |
|---|---|---|
| 이벤트 | E03 `EVT-SCF-001-REPOST`(E01과 같은 내용 재게시) | E01 `EVT-SCF-001` v1(비계 작업발판 단부 추락) |
| 프로필 | `u-construction` | `u-construction`(설비에 시스템 비계, 관심 위험 추락) |
| 이전 상태 | E01 처리 완료(같은 content_hash) | 없음 |
| 판단 경로 | 결정론 게이트(`events.pre_gate`) | Deep Agent |
| 판단 / 사유 코드 | SILENT / DUPLICATE_EVENT | ACTION / ASSESSMENT_GAP 또는 RELEVANT_NEW_RISK |
| 근거 | 없음 | 이번 실행에서 검색된 공공 자료 chunk(인용 검증 PASS) |
| 도구 / 서브에이전트 | 없음 | get_case_context → write_todos → research-analyst(search_safety_documents) → safety-analyst(get_existing_assessment) → submit_decision → send_review_request |
| 모델 호출 / 토큰 / 시간 | 0회 / 0 / 수 초 이내 | 참고 구현(Reference App) E01 실측: 토큰 143,130~155,978(강의안 1교시 비용표의 Reference App E01 측정값). 같은 앱의 벤치마크 묶음(여러 이벤트의 ACTION 실행 12건)은 모델 호출 19~23회, 토큰 96,979~154,872, 58.1~74.7초다. 이 묶음의 하한 96,979는 E01이 아닌 다른 이벤트의 값이다. Starter Kit E01 실측(22~23회, 약 12.1만~12.7만 토큰)은 또 다른 앱의 측정값이다 |
| 승인 결과 | 해당 없음 | 승인 대기(평가에서는 승인하지 않음) |

## 4. 기록 수집 요령 [권장]

- 실행마다 **trace 링크**를 바로 복사해 둔다. 나중에 찾기 어렵다. LangSmith 링크를 공개 공유하기 전에 trace 안에 키·개인정보가 없는지 본다.
- 공유 링크를 쓰지 않는다면 trace를 JSON으로 내보내 저장소의 `evidence/` 폴더에 넣는다(비밀정보 확인 후).
- 토큰·시간은 측정 조건(모델, 순차/병렬, 날짜)을 같이 적는다.
- 틀린 실행도 기록한다. "기대와 불일치"인 기록은 설명서 7쪽의 재료다.
- 영상에 나온 실행은 같은 번호로 연결한다.
