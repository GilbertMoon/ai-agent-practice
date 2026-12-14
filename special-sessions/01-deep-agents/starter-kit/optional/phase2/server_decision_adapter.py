"""Translate a routing proposal into the existing server decision contract.

The caller must supply retrieved evidence from this run's trusted retriever;
event fields supplied by the requester do not establish evidence provenance.
"""
from dataclasses import dataclass


@dataclass(frozen=True)
class ServerDecision:
    proposed_decision: str
    final_decision: str
    reason_code: str
    overrides: tuple[str, ...]
    requires_approval: bool
    evidence_ids: tuple[str, ...]
    model_calls: int
    total_cost: float | None


def finalize_route(route, retrieved_evidence, report_text, *, decisions=None,
                   reason_summary=None, proposed_action=None, missing_information=()):
    """Run Phase 1 sanitation and finalization; performs no approval or dispatch."""
    if decisions is None:
        from app import decisions
    if not isinstance(retrieved_evidence, dict):
        raise TypeError("retrieved_evidence must be a trusted ID-to-document mapping")
    evidence = {key: value for key, value in retrieved_evidence.items()
                if isinstance(key, str) and key.strip() and isinstance(value, dict)
                and isinstance(value.get("text"), str) and value["text"].strip()}
    codes = {"ACTION": "RELEVANT_NEW_RISK", "SILENT": "NOT_RELEVANT", "HOLD": "INSUFFICIENT_EVIDENCE"}
    decision = route.decision if route.decision in codes else "HOLD"
    candidate = str(getattr(route, 'reason_code', '') or '').upper()
    if candidate not in decisions.REASON_CODES[decision]:
        candidate = {"no evidence": "NO_EVIDENCE", "conflict": "CONFLICTING_EVIDENCE",
                     "unretrieved_evidence": "CITATION_INVALID"}.get(route.reason, codes[decision])
    if candidate not in decisions.REASON_CODES[decision]:
        candidate = codes[decision]
    summary = reason_summary if isinstance(reason_summary, str) and len(reason_summary.strip()) >= 5 else "담당자의 검토가 필요한 판단 제안입니다."
    proposal = decisions.DecisionProposal(decision=decision, reason_code=candidate,
        reason_summary=summary, evidence_ids=list(route.evidence), missing_information=list(missing_information),
        proposed_action=proposed_action, requires_approval=False)
    cleaned, _ = decisions.sanitize_body(report_text, evidence)
    final = decisions.finalize(proposal, set(evidence), cleaned, evidence=evidence)
    return ServerDecision(route.decision, final.decision, final.reason_code, tuple(final.overrides),
                          final.requires_approval, tuple(final.evidence_ids), sum(c.attempted for c in route.calls), route.total_cost)


def route_and_finalize(router, event, retrieved_evidence, report_text, *, decisions=None):
    """Use caller-supplied, per-run retriever results for both model and server."""
    if not isinstance(retrieved_evidence, dict):
        raise TypeError("retrieved_evidence must be a mapping")
    trusted = {k: dict(v) for k, v in retrieved_evidence.items()
               if isinstance(k, str) and k.strip() == k and k and isinstance(v, dict)
               and isinstance(v.get('text'), str) and v['text'].strip()}
    route = router.route(event, list(trusted), trusted_evidence=trusted)
    return route, finalize_route(route, trusted, report_text, decisions=decisions)
