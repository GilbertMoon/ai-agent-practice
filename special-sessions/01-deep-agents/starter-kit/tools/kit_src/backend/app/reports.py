"""최종 보고서 조립. Agent 본문(1~8절) + 서버가 DB에서 만든 '9. 출처'·'10. 검토 및 승인 상태'.

출처 절은 이번 실행에서 실제 검색된 chunk만, DB 원문 발췌로 만든다(Agent가 출처를 지어낼 수 없음).
"""
from __future__ import annotations

from app import db
from app.config import get_settings
from app import law_refs
from app.decisions import LAW_REVIEW_NOTE, check_report, citations
from app.retrieval import get_chunks

DISCLAIMER = ("> 교육용 분석·담당자 검토용 **초안**입니다. 실제 안전관리 업무·법적 판단을 대체하지 않으며, "
              "산업안전 담당자의 최종 검토가 필요합니다. 이벤트·프로필은 교육용 합성 데이터입니다.")
MODE_LABEL = {"live": "Live LLM", "fixture": "오프라인 Fixture(스크립트 모델·키워드 검색 — 실제 판단 아님)"}
APPROVAL_LABEL = {"PENDING_APPROVAL": "승인 대기", "APPROVED": "승인됨(실행 전)", "REJECTED": "거절됨 — 발송 차단",
                  "EXECUTED": "승인 후 Mock Outbox 기록 완료", "FAILED": "실행 실패", "SUPERSEDED": "새 버전 도착으로 무효화",
                  "EXPIRED": "유효시간 만료 — 발송 차단"}


def _excerpt(text: str, n: int = 220) -> str:
    t = " ".join(text.split())
    return t if len(t) <= n else t[:n] + " …"


def compose(run: dict, decision: dict, agent_body: str | None, approval: dict | None) -> tuple[str, dict]:
    mode = (db.fetch_one("SELECT usage->>'agent_mode' AS m FROM runs WHERE run_id=%s", (run["run_id"],)) or {}).get("m") \
        or get_settings().agent_mode
    evidence_rows = db.fetch_all("SELECT chunk_id, score, query FROM evidence WHERE run_id=%s ORDER BY rank", (run["run_id"],))
    chunks = get_chunks([r["chunk_id"] for r in evidence_rows])
    # Agent 초안(/safety_report.md)은 ACTION 보고서 형식이다.
    # - Agent가 초안을 쓴 뒤 스스로 HOLD 등으로 제출: 초안을 싣지 않고 서버 본문을 쓴다(보류 보고서에 조치 초안이 실리지 않게).
    # - Agent는 ACTION을 냈는데 서버가 강등(인용 위반·법령 미확인 등): 감사를 위해 초안을 남기되 강등 사실을 표시한다.
    proposed = (decision.get("proposal") or {}).get("decision")
    demoted = decision["decision"] != "ACTION" and proposed == "ACTION"
    body = (agent_body or "").strip() if decision["decision"] == "ACTION" or demoted else ""
    if body and demoted:
        body = ("> 서버가 이 실행의 ACTION 제안을 확정하지 않았습니다. 아래 본문은 강등 전 Agent 초안이며 "
                "조치 권고로 쓰지 않습니다(감사용).\n\n" + body)
    if not body:
        body = _hold_body(decision) if decision["decision"] == "HOLD" else "_(Agent 보고서 본문 없음)_"
    validation = check_report(body, chunks, require_citations=decision["decision"] == "ACTION")
    if validation["law_review"] != "NEEDS_REVIEW":
        # 판단 요약·권고 조치에 확인된 법령 표기가 있어도 현행·적용 여부 확인 대상이다.
        core = "\n".join(x for x in (decision.get("reason_summary"), decision.get("proposed_action")) if x)
        if any(c.status == "VERIFIED" for c in law_refs.verify(law_refs.extract(core), chunks)):
            validation = {**validation, "law_review": "NEEDS_REVIEW", "law_review_note": LAW_REVIEW_NOTE}
    cited = set(citations(body))
    lines = [f"# SafetyMate 검토 보고서 — {run['event_id']} v{run['event_version']}", "", DISCLAIMER, "",
             f"- 실행 모드: {MODE_LABEL.get(mode, mode)}",
             f"- 판단: **{decision['decision']}** ({decision['reason_code']})",
             f"- 판단 요약: {decision['reason_summary']}",
             f"- 인용 검증: {validation['status']}" + (f" — {'; '.join(validation['problems'])}"
                                                    if validation["problems"] else ""),
             *([f"- 법령 검토: NEEDS_REVIEW — {validation['law_review_note']}"] if validation["law_review"] == "NEEDS_REVIEW" else []),
             *([f"- 법령 표기 정리: 근거에서 확인되지 않은 법령 표기 {validation['law_refs_removed']}건을 본문에서 삭제했습니다."]
               if validation["law_refs_removed"] else []),
             "", body, "", "## 9. 출처 (이번 실행에서 실제 검색된 근거, 서버 생성)", ""]
    lines += sources_section(evidence_rows, chunks, cited)                    # TODO 4-4
    lines += ["", "## 10. 검토 및 승인 상태", ""]
    if approval:
        lines.append(f"- 외부 행동: `{approval['action_name']}` — 상태 **{APPROVAL_LABEL.get(approval['status'], approval['status'])}**")
        if approval.get("comment"):
            lines.append(f"- 검토 의견: {approval['comment']}")
        if approval.get("decided_at"):
            lines.append(f"- 결정 시각: {approval['decided_at']}")
        if approval.get("status") == "PENDING_APPROVAL" and approval.get("expires_at"):
            lines.append(f"- 승인 유효시간: {approval['expires_at']}까지")
        if approval.get("closed_reason"):
            lines.append(f"- 종료 사유: {approval['closed_reason']}")
    elif decision.get("requires_approval"):
        lines.append("- 외부 행동 승인 요청이 생성되지 않았습니다(발송 없음).")
    else:
        lines.append("- 외부 행동 없음(문서 생성만 수행).")
    lines.append("- 이 보고서는 담당자 검토 전까지 확정되지 않습니다.")
    return "\n".join(lines) + "\n", validation


def sources_section(evidence_rows: list[dict], chunks: dict[str, dict], cited: set[str]) -> list[str]:
    """'9. 출처' 절의 Markdown 줄 목록. Agent가 아니라 서버가 DB 원문으로 만든다(출처를 지어낼 수 없게).

    evidence_rows: 이번 실행 evidence 행 [{chunk_id, score, query}, ...] (검색 순위 순)
    chunks: chunk_id → {title, publisher, page, text, source_url}
    cited: 보고서 본문에서 [[chunk_id]]로 인용된 chunk_id 집합
    """
#@@TODO 4-4
    # ─────────────────────────────────────────────────────────────────────────────
    # [TODO 4-4] 출처 절 만들기. 근거가 없으면 "_검색된 근거 없음_" 한 줄,
    # 있으면 근거마다 3줄: ① [인용]/[참고] 표시·chunk_id·제목·발행처·쪽·유사도 ② 근거 문장 발췌 ③ 원문 URL.
    #
    # 맨 아래 return 줄(자리표시 문구)을 지우고 다음 코드를 쓴다(들여쓰기 4칸).
    #
    #     if not evidence_rows:
    #         return ["_검색된 근거 없음_"]
    #     lines = []
    #     for r in evidence_rows:
    #         c = chunks.get(r["chunk_id"])
    #         if not c:
    #             continue
    #         mark = "인용" if r["chunk_id"] in cited else "참고"
    #         lines.append(f"- [{mark}] `{r['chunk_id']}` — {c['title']} ({c['publisher']}) p.{c['page']}, "
    #                      f"유사도 {r['score']:.3f}  ")
    #         lines.append(f"  근거 문장: \"{_excerpt(c['text'])}\"  ")
    #         lines.append(f"  원문: {c['source_url']}")
    #     return lines
    #
    # (미구현 상태에서도 서비스가 멈추지 않도록 지금은 자리표시 문구를 돌려준다.)
    # 확인: .\scripts\check-step.ps1 -Step 4 -Todo 4-4
    # ─────────────────────────────────────────────────────────────────────────────
    return ["_(TODO 4-4 미구현: reports.py의 sources_section을 완성하면 이곳에 출처 목록이 나옵니다)_"]
#@@SOLUTION
    # [TODO 4-4] 완료: 이번 실행에서 실제 검색된 근거만, DB 원문 발췌와 원문 URL로
    if not evidence_rows:
        return ["_검색된 근거 없음_"]
    lines = []
    for r in evidence_rows:
        c = chunks.get(r["chunk_id"])
        if not c:
            continue
        mark = "인용" if r["chunk_id"] in cited else "참고"
        lines.append(f"- [{mark}] `{r['chunk_id']}` — {c['title']} ({c['publisher']}) p.{c['page']}, "
                     f"유사도 {r['score']:.3f}  ")
        lines.append(f"  근거 문장: \"{_excerpt(c['text'])}\"  ")
        lines.append(f"  원문: {c['source_url']}")
    return lines
#@@END


def _hold_body(decision: dict) -> str:
    missing = decision.get("missing_information") or []
    return "\n".join(["## 1. 보류 사유", decision["reason_summary"], "", "## 8. 추가 확인 필요사항",
                      *(f"- {m}" for m in missing)] if missing else ["## 1. 보류 사유", decision["reason_summary"]])


def save(run_id: str, markdown: str, validation: dict, agent_body: str | None, conn=None) -> None:
    """conn이 주어지면 호출자의 트랜잭션 안에서 저장한다(상태 확인과 원자적으로)."""
    (conn.execute if conn is not None else db.execute)("""INSERT INTO reports (run_id, markdown, validation, agent_body) VALUES (%s,%s,%s,%s)
                  ON CONFLICT (run_id) DO UPDATE SET markdown=EXCLUDED.markdown, validation=EXCLUDED.validation,
                    agent_body=EXCLUDED.agent_body, updated_at=now()""",
               (run_id, markdown, db.json_param(validation), agent_body))
