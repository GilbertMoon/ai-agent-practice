"""판단(ACTION/SILENT/HOLD) 스키마와 서버 측 결정론적 검증.

LLM은 판단을 '제안'한다. 서버는 다음 규칙으로 최종 판단을 확정한다(LLM이 우회할 수 없음).
- ACTION에는 이번 실행에서 실제 검색된 근거 chunk가 1개 이상 필요하다. 없으면 HOLD(NO_EVIDENCE).
- 제안의 evidence_ids와 보고서 인용 [[chunk_id]]는 모두 이번 실행 검색 결과에 있어야 한다. 아니면 HOLD(CITATION_INVALID).
- ACTION은 보고서가 있고 본문 인용이 1개 이상이어야 한다. 보고서가 없으면 HOLD(AGENT_INCOMPLETE), 인용이 없으면 HOLD(CITATION_INVALID).
- ACTION은 항상 requires_approval=True (외부 영향 행동은 승인 전 실행 불가).
- 법령 조항 표기(app/law_refs.py): 법령명·조·항·호를 구조화해 이번 실행 검색 근거 원문과 대조한다.
  · 핵심 판단(ACTION의 판단 요약·권고 조치, 발송 메시지)에 미확인 표기 → HOLD(LAW_REFERENCE_UNVERIFIED).
  · 부가 서술(보고서 본문)의 미확인 표기 → 표기만 삭제하고 재검증(sanitize_body). 삭제 뒤 인용이 남지 않으면 기존 규칙으로 HOLD.
  · HOLD·SILENT의 요약에 있는 미확인 표기는 삭제(판단은 유지: 불필요한 HOLD 최소화).
  · 확인된 표기가 있으면 law_review=NEEDS_REVIEW(법령 최신성·적용 가능성은 근거 문서 발행 시점 기준, 담당자 확인).
"""
from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel, Field

from app import law_refs

Decision = Literal["ACTION", "SILENT", "HOLD"]

REASON_CODES = {
    "ACTION": {"RELEVANT_NEW_RISK", "ASSESSMENT_GAP", "MATERIAL_CORRECTION"},
    "SILENT": {"NOT_RELEVANT", "DUPLICATE_EVENT", "NON_MATERIAL_CHANGE", "ALREADY_RESOLVED", "STALE_VERSION",
               "ALREADY_COVERED"},
    "HOLD": {"INSUFFICIENT_EVIDENCE", "INSUFFICIENT_INFORMATION", "CONFLICTING_EVIDENCE", "NO_EVIDENCE",
             "CITATION_INVALID", "AGENT_INCOMPLETE", "LAW_REFERENCE_UNVERIFIED"},
}
LAW_REVIEW_NOTE = "법령 최신성·적용 가능성은 근거 문서 발행 시점 기준입니다. 현행 법령 확인이 필요합니다."
CITATION = re.compile(r"\[\[([A-Za-z0-9_\-]+)\]\]")
# 모델이 [[ ]] 없이 chunk_id만 쓰는 경우(live에서 관찰됨)도 인용으로 인식한다. 형식이 고유해 오인식 위험이 낮고,
# 인식된 id는 동일하게 '이번 실행 검색 결과' 대조를 거친다(없는 id면 FAIL/HOLD).
# 본문(-cNN) 외에 선택 심화의 표 행(-tNNrNN[sN])·그림(-fNN)·경로 B(-lNN) 청크 형식도 인식한다.
BARE_CHUNK_ID = re.compile(
    r"(?<![A-Za-z0-9_\-])(D\d{2}-p\d{3}-(?:c\d{2,}|l\d{2,}|t\d{2,}r\d{2,}(?:s\d+)?|f\d{2,}))(?![A-Za-z0-9_\-])")


def citations(text: str | None) -> list[str]:
    """보고서 본문에서 인용 chunk_id 목록(등장 순, 중복 포함)."""
    t = text or ""
    found = [(m.start(), m.group(1)) for m in CITATION.finditer(t)]
    spans = [m.span() for m in CITATION.finditer(t)]
    for m in BARE_CHUNK_ID.finditer(t):
        if not any(s <= m.start() < e for s, e in spans):
            found.append((m.start(), m.group(1)))
    return [c for _, c in sorted(found)]


def law_unverified(text: str | None, evidence: dict[str, dict]) -> list[dict]:
    """텍스트의 법령 표기 중 이번 실행 근거로 확인되지 않은 것."""
    return law_refs.summary(law_refs.verify(law_refs.extract(text), evidence))["unverified"]


def sanitize_body(body: str | None, evidence: dict[str, dict]) -> tuple[str | None, list[dict]]:
    """보고서 본문(부가 서술)의 미확인 법령 표기를 지운다. 지운 뒤 다시 검증해 남은 미확인이 없음을 보장한다."""
    if not body:
        return body, []
    out, removed = law_refs.sanitize_until_clean(body, evidence)   # 삭제 후 재검증 반복
    if law_unverified(out, evidence):        # 방어: 반복 삭제는 반드시 끝나므로 발생하지 않아야 한다
        raise RuntimeError("LAW_SANITIZE_INCOMPLETE")
    return out, removed


def _clean_limited(text: str | None, evidence: dict[str, dict], limit: int) -> str | None:
    """요약 필드: 미확인 법령 표기를 지우고 길이 상한을 맞춘다. 자른 뒤에도 다시 검증한다(잘린 '제38조의2'가
    '제38조'로 바뀌어 새 미확인 표기가 되는 경우)."""
    if not text:
        return text
    out = law_refs.sanitize_until_clean(text, evidence)[0]
    while len(out) > limit:
        out = law_refs.sanitize_until_clean(out[: limit - 20].rstrip() + "…", evidence)[0]
    return out


class DecisionProposal(BaseModel):
    """Agent가 submit_decision으로 제출하는 구조화된 판단."""
    decision: Decision
    reason_code: str = Field(description="REASON_CODES 중 하나")
    reason_summary: str = Field(min_length=5, max_length=800, description="사용자가 이해할 수 있는 판단 요약(내부 추론 과정 아님)")
    evidence_ids: list[str] = Field(default_factory=list, max_length=12, description="근거로 사용한 chunk_id")
    missing_information: list[str] = Field(default_factory=list, max_length=10)
    proposed_action: str | None = Field(default=None, max_length=300)
    requires_approval: bool = False


class FinalDecision(DecisionProposal):
    validated: bool = True
    overrides: list[str] = Field(default_factory=list)


def finalize(proposal: DecisionProposal | None, retrieved_ids: set[str], report_text: str | None,
             evidence: dict[str, dict] | None = None) -> FinalDecision:
    """서버 규칙 적용. 반환값은 저장·표시되는 최종 판단.
    evidence(chunk_id → {'text': ...})가 주어지면 판단 요약·권고 조치의 법령 표기를 근거와 대조한다.
    report_text는 sanitize_body를 거친 본문이어야 한다(호출자 책임)."""
    if proposal is None:
        return FinalDecision(decision="HOLD", reason_code="AGENT_INCOMPLETE",
                             reason_summary="Agent가 판단을 제출하지 않아 보류합니다. 담당자 확인이 필요합니다.",
                             validated=True, overrides=["NO_SUBMISSION"])
    p = proposal.model_dump()
    overrides: list[str] = []
    if p["reason_code"] not in REASON_CODES[p["decision"]]:
        overrides.append(f"REASON_CODE_NORMALIZED:{p['reason_code']}")
        p["reason_code"] = sorted(REASON_CODES[p["decision"]])[0] if p["decision"] != "HOLD" else "INSUFFICIENT_EVIDENCE"
    bad_ids = [i for i in p["evidence_ids"] if i not in retrieved_ids]
    cited = set(citations(report_text))
    bad_cites = sorted(c for c in cited if c not in retrieved_ids)
    if p["decision"] == "ACTION":
        apply_action_rules(p, overrides, retrieved_ids, bad_ids, bad_cites, cited, report_text)   # TODO 3-4
    if evidence is not None:
        core = "\n".join(x for x in (p["reason_summary"], p["proposed_action"]) if x)
        bad_law = law_unverified(core, evidence)
        if bad_law and p["decision"] == "ACTION":
            # 핵심 판단의 법령 근거가 확인되지 않음 → 승인 단계로 보내지 않는다(정책 1·5).
            labels = [b["reference"] for b in bad_law]
            overrides.append(f"LAW_REFERENCE_UNVERIFIED:{labels}")
            shown = ", ".join(labels[:5]) + (f" 외 {len(labels) - 5}건" if len(labels) > 5 else "")
            p.update(decision="HOLD", reason_code="LAW_REFERENCE_UNVERIFIED",
                     reason_summary="판단 요약 또는 권고 조치의 법령 조항이 이번 실행 근거에서 확인되지 않아 보류합니다"
                                    f"({shown}). 담당자 확인이 필요합니다.")
        elif bad_law:
            # HOLD·SILENT: 판단은 유지하고 미확인 표기만 지운다(정책 2·6).
            for key, limit in (("reason_summary", 800), ("proposed_action", 300)):
                p[key] = _clean_limited(p[key], evidence, limit)
            overrides.append(f"LAW_REFS_REMOVED_FROM_SUMMARY:{[b['reference'] for b in bad_law]}")
        # 추가 확인 필요사항도 보고서(8절)에 그대로 나가므로 같은 규칙으로 정리한다.
        if any(law_unverified(x, evidence) for x in p["missing_information"]):
            p["missing_information"] = [_clean_limited(x, evidence, 300) for x in p["missing_information"]]
            overrides.append("LAW_REFS_REMOVED_FROM_MISSING_INFORMATION")
    # 서버 문구를 앞에 붙인 요약이 길이 상한(800)을 넘어 검증 오류로 실행이 실패하지 않게 한다.
    if len(p["reason_summary"]) > 800:
        p["reason_summary"] = (_clean_limited(p["reason_summary"], evidence, 800) if evidence is not None
                               else p["reason_summary"][:799] + "…")
    if bad_ids:
        p["evidence_ids"] = [i for i in p["evidence_ids"] if i in retrieved_ids]
    p["requires_approval"] = p["decision"] == "ACTION"
    if p["decision"] != "ACTION":
        p["proposed_action"] = p["proposed_action"] if p["decision"] == "HOLD" else None
    return FinalDecision(**p, validated=True, overrides=overrides)


def apply_action_rules(p: dict, overrides: list[str], retrieved_ids: set[str], bad_ids: list[str],
                       bad_cites: list[str], cited: set[str], report_text: str | None) -> None:
    """LLM이 ACTION을 제안했을 때 서버가 확정 전에 검사한다. 규칙을 어기면 p(판단 dict)를 HOLD로 바꾸고
    overrides에 이유 코드를 남긴다(반환값 없음, p와 overrides를 직접 수정).

    p: {"decision", "reason_code", "reason_summary", "evidence_ids", ...}
    retrieved_ids: 이번 실행에서 실제 검색된 chunk_id 집합
    bad_ids: 제안의 evidence_ids 중 검색되지 않은 것 / bad_cites: 보고서 인용 중 검색되지 않은 것
    cited: 보고서 본문 인용 chunk_id 집합 / report_text: Agent 보고서 본문(없으면 None)
    """
#@@TODO 3-4
    # ─────────────────────────────────────────────────────────────────────────────
    # [TODO 3-4] ACTION 확정 규칙(LLM이 우회할 수 없는 서버 규칙). 위에서부터 첫 번째로 걸리는 규칙 하나만 적용한다.
    #
    #   ① 검색된 근거가 없거나 제안에 근거 ID가 없음   → HOLD / NO_EVIDENCE        (override "ACTION_WITHOUT_EVIDENCE")
    #   ② 검색되지 않은 ID를 근거·인용으로 씀(지어낸 출처) → HOLD / CITATION_INVALID  (override "INVALID_CITATIONS:[...]")
    #   ③ 보고서 본문이 비어 있음                       → HOLD / AGENT_INCOMPLETE  (override "ACTION_WITHOUT_REPORT")
    #   ④ 보고서에 인용이 하나도 없음                   → HOLD / CITATION_INVALID  (override "REPORT_WITHOUT_CITATIONS")
    #
    # 아래 raise 줄을 지우고 다음 코드를 쓴다(들여쓰기 4칸).
    #
    #     if not retrieved_ids or not p["evidence_ids"]:
    #         overrides.append("ACTION_WITHOUT_EVIDENCE")
    #         p.update(decision="HOLD", reason_code="NO_EVIDENCE",
    #                  reason_summary="검색된 근거가 없어 조치 권고를 확정할 수 없습니다. " + p["reason_summary"])
    #     elif bad_ids or bad_cites:
    #         overrides.append(f"INVALID_CITATIONS:{sorted(set(bad_ids) | set(bad_cites))}")
    #         p.update(decision="HOLD", reason_code="CITATION_INVALID",
    #                  reason_summary="이번 검색 결과에 없는 출처가 인용되어 보고서를 확정하지 않았습니다. 담당자 검토가 필요합니다.")
    #     elif not (report_text or "").strip():
    #         overrides.append("ACTION_WITHOUT_REPORT")
    #         p.update(decision="HOLD", reason_code="AGENT_INCOMPLETE",
    #                  reason_summary="조치 권고 보고서가 작성되지 않아 보류합니다. " + p["reason_summary"])
    #     elif not cited:
    #         overrides.append("REPORT_WITHOUT_CITATIONS")
    #         p.update(decision="HOLD", reason_code="CITATION_INVALID",
    #                  reason_summary="보고서에 근거 인용이 없어 조치 권고를 확정하지 않았습니다. " + p["reason_summary"])
    #
    # 확인: .\scripts\check-step.ps1 -Step 3 -Todo 3-4
    # ─────────────────────────────────────────────────────────────────────────────
    raise NotImplementedError("[TODO 3-4] decisions.py의 apply_action_rules에서 ACTION 확정 규칙을 구현하세요.")
#@@SOLUTION
    # [TODO 3-4] 완료: 근거 없음 → 지어낸 출처 → 보고서 없음 → 인용 없음 순으로 첫 위반만 HOLD 강등
    if not retrieved_ids or not p["evidence_ids"]:
        overrides.append("ACTION_WITHOUT_EVIDENCE")
        p.update(decision="HOLD", reason_code="NO_EVIDENCE",
                 reason_summary="검색된 근거가 없어 조치 권고를 확정할 수 없습니다. " + p["reason_summary"])
    elif bad_ids or bad_cites:
        overrides.append(f"INVALID_CITATIONS:{sorted(set(bad_ids) | set(bad_cites))}")
        p.update(decision="HOLD", reason_code="CITATION_INVALID",
                 reason_summary="이번 검색 결과에 없는 출처가 인용되어 보고서를 확정하지 않았습니다. 담당자 검토가 필요합니다.")
    elif not (report_text or "").strip():
        # 근거 인용이 있는 보고서 없이 외부 검토 요청(승인 대상)을 만들지 않는다.
        overrides.append("ACTION_WITHOUT_REPORT")
        p.update(decision="HOLD", reason_code="AGENT_INCOMPLETE",
                 reason_summary="조치 권고 보고서가 작성되지 않아 보류합니다. " + p["reason_summary"])
    elif not cited:
        overrides.append("REPORT_WITHOUT_CITATIONS")
        p.update(decision="HOLD", reason_code="CITATION_INVALID",
                 reason_summary="보고서에 근거 인용이 없어 조치 권고를 확정하지 않았습니다. " + p["reason_summary"])
#@@END


def check_report(report_text: str, chunks: dict[str, dict], require_citations: bool = False) -> dict:
    """보고서 인용·법령 조항 검증 결과(보고서에 그대로 표시).
    require_citations=True(ACTION 보고서)인데 본문 인용이 하나도 없으면 PASS가 아니라 NEEDS_REVIEW."""
    cited = citations(report_text)
    unknown = sorted({c for c in cited if c not in chunks})
    # 법령 표기는 이번 실행에서 검색된 근거 전체(chunks)와 구조 단위로 대조한다(법령명·조·항·호, law_refs.verify).
    law = law_refs.summary(law_refs.verify(law_refs.extract(report_text), chunks))
    articles = sorted({u for u in (r.label for r in law_refs.extract(report_text))})
    unverified_articles = [u["reference"] for u in law["unverified"]]
    removed = (report_text or "").count(law_refs.REMOVED) + (report_text or "").count(law_refs.DETAIL_REMOVED)
    problems = []
    if unknown:
        problems.append(f"검색 결과에 없는 인용: {', '.join(unknown)}")
    if unverified_articles:
        problems.append(f"근거 원문에서 확인되지 않은 조항: {', '.join(unverified_articles)}")
    no_cites = require_citations and not cited
    if no_cites:
        problems.append("본문에 근거 인용이 없음")
    return {
        "citations": len(cited), "unique_citations": len(set(cited)), "unknown_citations": unknown,
        "law_articles": articles, "law_articles_unverified": unverified_articles,
        "law_unverified_detail": law["unverified"], "law_refs_removed": removed,
        # 확인된 법령 표기가 있어도 현행·적용 여부는 서버가 판정할 수 없다 → 항상 담당자 확인 대상(승인을 막지는 않음)
        "law_review": "NEEDS_REVIEW" if law["verified"] else "NONE",
        "law_review_note": LAW_REVIEW_NOTE if law["verified"] else "",
        "problems": problems,
        "status": "FAIL" if unknown else ("NEEDS_REVIEW" if unverified_articles or no_cites else "PASS"),
    }
