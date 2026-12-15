"""(선택 확장) 만료 후 새 사례(-Renew)에서 Agent가 보는 이전 상태. 외부 호출 없음(대본 모델).

만료로 닫힌 검토 요청은 발송되지 않았다. Live 재분석에서 모델이 이전 ACTION을 '이미 다룸(ALREADY_COVERED)'으로
읽지 않도록 get_previous_state가 그 사실(expired_unsent_versions·note)을 명시하는지 확인한다.
"""
from __future__ import annotations

import json

from app import db, runs
from app.agents.offline import KeywordRetriever
from app.agents.tools import RunContext, build_tools
from tests.conftest import event

U = "u-construction"


def _previous_state(run_id: str) -> dict:
    e = event("E01_scaffold_fall_v1.json")
    ctx = RunContext(run_id=run_id, user_id=U, event_id=e.event_id, event_version=e.version,
                     emit=lambda t, p: None, retriever=KeywordRetriever())
    return json.loads(build_tools(ctx, lambda *a: {})["get_previous_state"].invoke({}))


def _pending(fixture_agent) -> dict:
    fixture_agent("action")
    r = runs.submit_event(U, event("E01_scaffold_fall_v1.json"), run_async=False)
    a = db.fetch_one("SELECT * FROM approvals WHERE run_id=%s", (r["run_id"],))
    assert a and a["status"] == "PENDING_APPROVAL"
    return a


def test_renew_sees_expired_request_was_not_sent(fixture_agent):
    a = _pending(fixture_agent)
    db.execute("UPDATE approvals SET expires_at = now() - interval '1 second' WHERE approval_id=%s", (a["approval_id"],))
    runs.expire_due_approvals()
    renewed = runs.submit_event(U, event("E01_scaffold_fall_v1.json"), run_async=False, renew_expired=True)
    assert renewed["created"] is True
    prev = _previous_state(renewed["run_id"])
    assert prev["expired_unsent_versions"] == [1]
    assert "만료" in prev["note"] and "ALREADY_COVERED" in prev["note"]
    old = [h for h in prev["history"] if h["event_version"] == 1]
    assert old and old[0]["closed_reason"] == "APPROVAL_EXPIRED"
    assert any(x["status"] == "EXPIRED" and x["sent"] is False for x in prev["approvals"])


def test_no_note_when_request_was_sent(fixture_agent):
    a = _pending(fixture_agent)
    runs.decide_and_resume(str(a["approval_id"]), U, True, run_async=False)
    assert db.fetch_one("SELECT count(*) AS n FROM outbox WHERE run_id=%s", (a["run_id"],))["n"] == 1
    # 같은 이벤트의 새 버전(E08)을 처리하는 실행에서 보는 이전 상태
    r = runs.submit_event(U, event("E08_scaffold_fall_v2_material_correction.json"), run_async=False)
    prev = _previous_state(r["run_id"])
    assert "note" not in prev and "expired_unsent_versions" not in prev
    assert any(x["event_version"] == 1 and x["sent"] is True for x in prev["approvals"])


def test_no_note_when_expired_version_was_renewed_and_sent(fixture_agent):
    """v1 만료 → -Renew로 다시 요청 → 승인·발송. 그 뒤 v2(E08)를 볼 때 v1을 '미발송'이라 하지 않는다."""
    a = _pending(fixture_agent)
    db.execute("UPDATE approvals SET expires_at = now() - interval '1 second' WHERE approval_id=%s", (a["approval_id"],))
    runs.expire_due_approvals()
    renewed = runs.submit_event(U, event("E01_scaffold_fall_v1.json"), run_async=False, renew_expired=True)
    b = db.fetch_one("SELECT * FROM approvals WHERE run_id=%s", (renewed["run_id"],))
    assert b and b["status"] == "PENDING_APPROVAL"
    runs.decide_and_resume(str(b["approval_id"]), U, True, run_async=False)
    assert db.fetch_one("SELECT count(*) AS n FROM outbox WHERE run_id=%s", (renewed["run_id"],))["n"] == 1
    r = runs.submit_event(U, event("E08_scaffold_fall_v2_material_correction.json"), run_async=False)
    prev = _previous_state(r["run_id"])
    assert "note" not in prev and "expired_unsent_versions" not in prev
    v1 = [x for x in prev["approvals"] if x["event_version"] == 1]
    assert any(x["status"] == "EXPIRED" and x["sent"] is False for x in v1)
    assert any(x["sent"] is True for x in v1)
