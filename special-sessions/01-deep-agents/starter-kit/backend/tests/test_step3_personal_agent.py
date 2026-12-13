"""3교시 Build the Personal Agent — TODO 3-1 ~ 3-4 (대본 모델 + 합성 코퍼스, 외부 호출 없음)."""
from __future__ import annotations

import json

import pytest

from app import db
from tests.conftest import event
from tests.helpers import processed, raise_if_todo, running_run

pytestmark = pytest.mark.step3
U = "u-construction"


def _gate(user_id, e):
    from app.events import pre_gate, register
    reg = register(e)
    with db.transaction() as c:
        return pre_gate(c, user_id, reg)


# ---------------------------------------------------------------- TODO 3-1
def test_todo_3_1_first_time_goes_to_agent(clean):
    g = _gate(U, event("E02_food_mixer_unrelated.json"))
    assert g.path == "agent" and g.previous is None, "처음 받은 이벤트는 Agent가 판단해야 합니다."


def test_todo_3_1_duplicate_repost_is_silent(clean):
    processed(U, event("E01_scaffold_fall_v1.json"))
    g = _gate(U, event("E03_scaffold_fall_duplicate_post.json"))
    assert (g.path, g.decision, g.reason_code) == ("deterministic", "SILENT", "DUPLICATE_EVENT")
    assert g.duplicate_of == "EVT-SCF-001"


def test_todo_3_1_material_correction_goes_to_agent(clean):
    processed(U, event("E01_scaffold_fall_v1.json"))
    g = _gate(U, event("E08_scaffold_fall_v2_material_correction.json"))
    assert g.path == "agent" and g.previous["last_version"] == 1, "실질 정정(v2)은 이전 상태와 함께 Agent로 가야 합니다."


def test_todo_3_1_non_material_change_is_silent(clean):
    processed(U, event("E08_scaffold_fall_v2_material_correction.json"))
    g = _gate(U, event("E09_scaffold_fall_v3_nonmaterial.json"))
    assert (g.path, g.reason_code) == ("deterministic", "NON_MATERIAL_CHANGE")


def test_todo_3_1_stale_version_is_silent(clean):
    processed(U, event("E08_scaffold_fall_v2_material_correction.json"))
    g = _gate(U, event("E01_scaffold_fall_v1.json"))
    assert (g.path, g.reason_code) == ("deterministic", "STALE_VERSION")


def test_todo_3_1_resolved_depends_on_user_assessment(clean):
    g = _gate(U, event("E04_deckplate_resolved.json"))
    assert (g.path, g.reason_code) == ("deterministic", "ALREADY_RESOLVED"), "u-construction은 관련 평가가 RESOLVED입니다."
    g2 = _gate("u-logistics", event("E04_deckplate_resolved.json"))
    assert g2.path == "agent", "관련 평가가 없는 사용자(u-logistics)는 Agent가 판단합니다(개인화)."


# ---------------------------------------------------------------- TODO 3-2
def test_todo_3_2_user_profile_without_identifier(clean):
    from app.agents.offline import KeywordRetriever
    from app.agents.tools import RunContext, build_tools
    e = event("E01_scaffold_fall_v1.json")
    run_id = running_run(U, e)
    ctx = RunContext(run_id=run_id, user_id=U, event_id=e.event_id, event_version=e.version,
                     emit=lambda t, p: None, retriever=KeywordRetriever())
    tools = build_tools(ctx, lambda *a: {})
    prof = json.loads(tools["get_user_profile"].invoke({}))
    assert prof.get("industry") == "construction", "현재 실행 사용자(ctx.user_id)의 프로필을 반환하세요."
    assert "user_id" not in prof, "user_id는 모델에 주지 않습니다(Trace 노출 방지)."
    case = json.loads(tools["get_case_context"].invoke({}))
    assert case["user_profile"].get("industry") == "construction"


# ---------------------------------------------------------------- TODO 3-3
def test_todo_3_3_subagent_specs():
    from app.agents.builder import make_subagents
    from app.agents.limits import AgentLimits, Budget
    from app.agents.offline import KeywordRetriever
    from app.agents.tools import RunContext, build_tools
    ctx = RunContext(run_id="r", user_id=U, event_id="e", event_version=1, emit=lambda t, p: None,
                     retriever=KeywordRetriever())
    specs = make_subagents("model", build_tools(ctx, lambda *a: {}), Budget(AgentLimits()), ctx)
    by_name = {s["name"]: s for s in specs}
    assert set(by_name) == {"research-analyst", "safety-analyst"}
    assert [t.name for t in by_name["research-analyst"]["tools"]] == ["search_safety_documents"]
    assert [t.name for t in by_name["safety-analyst"]["tools"]] == ["get_existing_assessment"]
    assert all(s["description"] and s["system_prompt"] and s["middleware"] for s in specs)


def test_todo_3_3_delegation_and_files_in_full_run(fixture_agent):
    from app import runs
    from app.config import get_settings
    fixture_agent("hold")
    res = runs.submit_event("u-logistics", event("E05_rack_collapse_weak_evidence.json"), run_async=False)
    raise_if_todo(res["run_id"])                      # 앞 TODO 미구현으로 멈췄으면 FAIL이 아니라 TODO로
    run = db.fetch_one("SELECT * FROM runs WHERE run_id=%s", (res["run_id"],))
    assert run["status"] == "COMPLETED", f"실행 실패: {(run.get('error') or {}).get('message')}"
    assert run["decision"] == "HOLD"
    types = [r["type"] for r in db.fetch_all("SELECT type FROM run_events WHERE run_id=%s ORDER BY seq", (res["run_id"],))]
    agents = [r["payload"].get("subagent") for r in db.fetch_all(
        "SELECT payload FROM run_events WHERE run_id=%s AND type='subagent_started' ORDER BY seq", (res["run_id"],))]
    assert "plan_updated" in types and agents == ["research-analyst", "safety-analyst"], f"위임 순서: {agents}"
    ws = get_settings().workspace_root / "u-logistics" / res["run_id"]
    assert (ws / "research.md").is_file() and (ws / "analysis.md").is_file(), "Subagent가 작업공간에 파일을 남겨야 합니다."


# ---------------------------------------------------------------- TODO 3-4
def _p(**kw):
    from app.decisions import DecisionProposal
    base = dict(decision="ACTION", reason_code="ASSESSMENT_GAP", reason_summary="기존 평가 보완이 필요합니다.",
                evidence_ids=["F01-p001-c00"], requires_approval=True)
    return DecisionProposal(**{**base, **kw})


def test_todo_3_4_action_rules():
    from app.decisions import finalize
    ok = finalize(_p(), {"F01-p001-c00"}, "## 4. 검색 근거\n난간 복구 [[F01-p001-c00]]")
    assert ok.decision == "ACTION" and ok.requires_approval and not ok.overrides
    r = finalize(_p(evidence_ids=[]), {"F01-p001-c00"}, "본문 [[F01-p001-c00]]")
    assert (r.decision, r.reason_code) == ("HOLD", "NO_EVIDENCE") and "ACTION_WITHOUT_EVIDENCE" in r.overrides
    r = finalize(_p(evidence_ids=["D99-p001-c00"]), {"F01-p001-c00"}, "본문 [[F01-p001-c00]]")
    assert (r.decision, r.reason_code) == ("HOLD", "CITATION_INVALID"), "검색되지 않은 근거 ID는 지어낸 출처입니다."
    r = finalize(_p(), {"F01-p001-c00"}, "본문 [[D99-p001-c00]]")
    assert r.reason_code == "CITATION_INVALID", "보고서 인용도 이번 검색 결과에 있어야 합니다."
    r = finalize(_p(), {"F01-p001-c00"}, "")
    assert (r.decision, r.reason_code) == ("HOLD", "AGENT_INCOMPLETE") and "ACTION_WITHOUT_REPORT" in r.overrides
    r = finalize(_p(), {"F01-p001-c00"}, "인용 없는 보고서")
    assert r.reason_code == "CITATION_INVALID" and "REPORT_WITHOUT_CITATIONS" in r.overrides
    s = finalize(_p(decision="SILENT", reason_code="NOT_RELEVANT", evidence_ids=[]), set(), None)
    assert s.decision == "SILENT" and not s.requires_approval


# ---------------------------------------------------------------- 통합: 이벤트 흐름(오프라인 대본)
def test_step3_event_flow_offline(fixture_agent):
    from app import runs
    fixture_agent("demo")
    order = ["E01_scaffold_fall_v1.json", "E03_scaffold_fall_duplicate_post.json", "E04_deckplate_resolved.json",
             "E08_scaffold_fall_v2_material_correction.json", "E09_scaffold_fall_v3_nonmaterial.json",
             "E02_food_mixer_unrelated.json", "E06_unknown_injury_missing_info.json"]
    ids = {f: runs.submit_event(U, event(f), run_async=False)["run_id"] for f in order}
    got = {}
    for f, rid in ids.items():                       # 모두 재생한 뒤의 최종 상태
        raise_if_todo(rid)                           # 앞 TODO 미구현으로 멈췄으면 FAIL이 아니라 TODO로
        r = db.fetch_one("SELECT path, decision, reason_code, status FROM runs WHERE run_id=%s", (rid,))
        got[f] = (r["path"], r["decision"], r["status"])
    assert got["E01_scaffold_fall_v1.json"] == ("agent", "ACTION", "COMPLETED"), \
        "E01(v1) 승인 요청은 v2(E08) 도착으로 무효화되어 COMPLETED가 됩니다."
    assert got["E03_scaffold_fall_duplicate_post.json"][:2] == ("deterministic", "SILENT")
    assert got["E04_deckplate_resolved.json"][:2] == ("deterministic", "SILENT")
    assert got["E08_scaffold_fall_v2_material_correction.json"] == ("agent", "ACTION", "WAITING_APPROVAL")
    assert got["E09_scaffold_fall_v3_nonmaterial.json"][:2] == ("deterministic", "SILENT")
    assert got["E02_food_mixer_unrelated.json"][:2] == ("agent", "SILENT")
    assert got["E06_unknown_injury_missing_info.json"][:2] == ("agent", "HOLD")
    sup = db.fetch_one("SELECT a.status FROM approvals a JOIN runs r USING (run_id) WHERE r.event_version=1 "
                       "AND r.event_id='EVT-SCF-001'")
    assert sup["status"] == "SUPERSEDED"
