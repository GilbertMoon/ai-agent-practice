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


class RunContextEvidenceStore:
    """Read the server-owned Phase 1 RunContext.retrieved for one bound run."""
    def __init__(self, context):
        self.context = context

    def load(self, owner, run_id):
        if self.context.user_id != owner or str(self.context.run_id) != str(run_id):
            raise PermissionError('run scope mismatch')
        return [dict(value, user_id=owner, run_id=str(run_id), chunk_id=key)
                for key, value in self.context.retrieved.items()]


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
    raw_code = getattr(route, 'reason_code', None)
    candidate = raw_code.strip().upper() if isinstance(raw_code, str) else ''
    if raw_code is not None and candidate not in decisions.REASON_CODES[decision]:
        decision, candidate = 'HOLD', 'INSUFFICIENT_INFORMATION'
    elif raw_code is None:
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


def run_scoped_retrieval(router, event, *, owner, run_id, evidence_store, report_text, decisions=None):
    """Only trusted server code supplies owner/run_id and a run-bound evidence store.

    The store must return rows carrying user_id, run_id, chunk_id and text. Caller
    authentication and the store's own access control are required boundaries.
    """
    import copy
    from model_adapter import ServiceRoute
    if not owner or not run_id:
        raise ValueError('authenticated owner and server run_id required')
    try:
        rows = list(evidence_store.load(owner, run_id))
        evidence = {}
        for row in rows:
            if row.get('user_id') != owner or str(row.get('run_id')) != str(run_id):
                raise ValueError('evidence scope mismatch')
            chunk_id, content = row.get('chunk_id'), row.get('text')
            if not isinstance(chunk_id, str) or not chunk_id.strip() or chunk_id != chunk_id.strip() or not isinstance(content, str) or not content.strip():
                raise ValueError('invalid evidence')
            item = copy.deepcopy({k: v for k, v in row.items() if k not in ('user_id', 'run_id', 'chunk_id')})
            if chunk_id in evidence and evidence[chunk_id] != item:
                raise ValueError('conflicting evidence')
            evidence[chunk_id] = item
        return route_and_finalize(router, event, evidence, report_text, decisions=decisions)
    except Exception:
        route = ServiceRoute('HOLD', 'no evidence', (), [])
        return route, finalize_route(route, {}, None, decisions=decisions)
