# 07. 기존 자산 vs 직접 구현 구분표, 구현 범위·제한사항 양식

**[공식]** 제출물에 "Deep Agents가 수행한 단계, 기존 자산과 새로 구현한 범위, 알려진 한계"가 있다. 표기 형식은 공식 페이지에 없다.
**[권장]** 아래 양식은 교수자 권장안이다. 강의 공통 코드를 내 것처럼 쓰지 않는 것이 가장 중요하다. 재현 검증 때 심사자가 코드를 직접 볼 수 있다.

## 1. 공통 제공 코드(기존 자산)

강의 Starter Kit(SafetyMate)에서 온 것이다. 그대로 쓰거나 조금 고쳤다면 "기존 자산"으로 적는다. 파일 이름은 Starter Kit([../starter-kit/](../starter-kit/)) 기준이다.

| 영역 | Starter Kit 파일 | 내용 |
|---|---|---|
| 문서 수집·색인 | `backend/app/indexing/*`(corpus·loader·chunker·embedder·indexer) | PDF 정규화·청크·임베딩·pgvector 색인 |
| 검색 | `backend/app/retrieval.py` | Top-K 검색, 하한 점수(MIN_SCORE 0.45) |
| 에이전트 골격 | `backend/app/agents/builder.py`, `limits.py` | `create_deep_agent`, 서브에이전트 2개, `interrupt_on`, GuardMiddleware(허용 도구·순서·예산) |
| 도구 | `backend/app/agents/tools.py` | get_case_context, search_safety_documents, get_existing_assessment, submit_decision, send_review_request |
| 프롬프트 | `backend/app/agents/prompts.py` | DECISION_RULES, OUTPUT_RULES, MAIN/RESEARCH/ANALYSIS_PROMPT |
| 이벤트·결정론 게이트 | `backend/app/events.py` | content_hash·material_hash, pre_gate(중복·비실질 변경·이전 버전·해결) |
| 판단 확정 | `backend/app/decisions.py`, `law_refs.py` | REASON_CODES, finalize(근거·인용 검증), 법령 조항 대조 |
| 보고서·승인 | `backend/app/reports.py`, `approvals.py` | 보고서 조립, payload hash, 1회 실행, Mock Outbox |
| 실행·API·화면 | `runs.py`, `api.py`, `main.py`, `frontend/` | 실행 조정·재개, REST·SSE, React 대시보드 |
| 오프라인 모드·비교 | `agents/fixture_model.py`, `agents/offline.py`, `baseline.py`, `cli/compare.py` | 대본 모델, 단일 호출 비교군, 비교 CLI |
| 데이터 | `data/events`, `data/profiles`(`backend/app/seed.py`가 DB에 적재), `data/fixtures`, `data/corpus/manifest.json` | 합성 이벤트·프로필·기존 문서, 오프라인 교육용 텍스트, 공공 자료 목록 |

Starter Kit은 위 중 일부를 빈칸(TODO 18개)으로 바꿔 제공한다. Starter Kit의 TODO를 채운 부분은 "직접 구현"으로 적되, "Starter Kit TODO를 채움"이라고 함께 쓴다. 강의 정답(체크포인트 cp01~cp04)을 복구해 쓴 부분은 "기존 자산"이다.

## 2. 구분표 양식

모든 주요 파일·모듈을 한 줄씩 적는다.

| 파일·모듈 | 구분 | 내가 한 일 | 근거(커밋·시험) |
|---|---|---|---|
| `backend/app/indexing/*` | 기존 자산(그대로) | 없음 | – |
| `backend/app/agents/tools.py` | 기존 자산 + 수정 | `search_safety_documents`를 `search_job_posts`로 교체, 입력 필드 변경 | 커밋 `abc1234`, `test_tools.py` |
| `backend/app/agents/prompts.py` | 직접 작성 | 내 도메인 판단 규칙 전체 새로 작성 | 커밋 … |
| `data/events/*` | 직접 작성 | 합성 이벤트 9개 | – |
| `backend/app/connectors/rss.py` | 신규 | RSS 폴링 → 이벤트 변환 | `test_rss.py` |
| (외부 라이브러리) | 외부 | deepagents, langchain, FastAPI 등 — 버전 | `requirements.txt` |

구분 값: **기존 자산(그대로)** / **기존 자산 + 수정** / **Starter Kit TODO 채움** / **직접 작성(신규)** / **외부 라이브러리·서비스** / **AI 코딩 도구 도움**(쓴 경우, 어느 부분인지).

## 3. 구현 범위·제한사항 양식

```markdown
## 구현 범위
| 영역 | 구현함 | 구현하지 않음(범위 밖) |
|---|---|---|
| 이벤트 입력 | 로컬 파일 재생, 폴더 감시 | 실제 외부 서비스 실시간 연동 |
| 외부 행동 | Mock 발송 기록 | 실제 메일·메신저 발송 |
| 인증 | 없음(로컬 1인용) | 로그인·권한 |

## Deep Agents가 수행한 단계
1. get_case_context로 이벤트 원문·이전 상태 확인
2. write_todos로 계획
3. 조사 서브에이전트에 위임 → 검색 N회 → research.md
4. ...

## 알려진 한계
| 한계 | 영향 | 근거 |
|---|---|---|
| 시나리오 N개 × 3회로 표본이 작다 | 정확도 수치를 일반화할 수 없다 | 결과표 |
| 기대값을 본 뒤 규칙을 고쳤다(했다면) | 같은 시나리오 재측정은 독립 검증이 아니다 | 변경 이력 |
| 합성 데이터 | 실제 사용 품질을 대표하지 않는다 | data/ |
| 근거가 "있는지"만 확인하고 "맞는지"는 확인하지 않는다(해당 시) | 부적합한 인용을 못 거른다 | decisions 로직 |
| 비용: 실행 1건 평균 N 토큰·N초 | | 실행 기록 |
```

참고 구현의 정직한 표기 예: "같은 22회로 다시 잰 정확도는 독립 검증이 아니다", "인증 없음(로컬 교육용)", "근거 적합성은 검증하지 않음", "비용 금액 미산정(토큰·호출 수만 보고)".
