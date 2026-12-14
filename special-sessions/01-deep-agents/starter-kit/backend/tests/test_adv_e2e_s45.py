"""(선택 확장) 19번 통합 시연 시나리오 12종 — FastAPI + 대본 모델(오프라인). 실제 LLM·Slack 호출 없음.

흐름: 이벤트 → 사전 판단(중복·변경) → 프로필 → Deep Agent → 검색 → 하위 에이전트 → 보고서 → 서버 검증
      → 승인 대기 → 알림(미리보기/중계 Mock) → 상세 화면 → 승인·거절 → 재개 → Mock Outbox → 보고서 다운로드 → 기록표
각 사례는 독립된 실행 ID로 구분한다. 여기의 PASS는 '오프라인 자동 E2E' 통과이며 실제 Slack 수신·Live 판단 PASS가 아니다.
"""
from __future__ import annotations

import time

import httpx
import pytest
from fastapi.testclient import TestClient

from app import approvals, db, notify, runs
from app.config import get_settings
from app.events import register
from tests.conftest import event

U = "u-construction"
H = {"X-User-Id": U}
OTHER = {"X-User-Id": "u-logistics"}


@pytest.fixture()
def app_client(fixture_agent):
    fixture_agent("action")
    from app.main import app
    with TestClient(app) as c:
        yield c, fixture_agent


def _replay(c, name, headers=H):
    r = c.post("/api/events/replay", headers=headers, json={"file": name})
    assert r.status_code == 202, r.text
    runs.wait_idle(90)
    return r.json()


def _approval(run_id):
    return db.fetch_one("SELECT * FROM approvals WHERE run_id=%s", (run_id,))


def _outbox(run_id):
    return db.fetch_one("SELECT count(*) AS n FROM outbox WHERE run_id=%s", (run_id,))["n"]


def _types(run_id):
    return [r["type"] for r in db.fetch_all("SELECT type FROM run_events WHERE run_id=%s ORDER BY seq", (run_id,))]


def test_s01_normal_approve_full_flow(app_client):
    c, _ = app_client
    rid = _replay(c, "E01_scaffold_fall_v1.json")["run_id"]
    run = c.get(f"/api/runs/{rid}", headers=H).json()
    assert run["status"] == "WAITING_APPROVAL" and run["decision"] == "ACTION"
    t = _types(rid)
    for needed in ("run_started", "plan_updated", "decision_made", "report_saved", "approval_required", "notification"):
        assert needed in t, f"타임라인에 {needed} 없음: {t}"
    assert t.index("approval_required") < t.index("notification"), "알림은 승인 대기 저장 뒤에만"
    a = _approval(rid)
    detail = c.get(f"/api/approvals/{a['approval_id']}", headers=H).json()
    assert detail["validity"]["ok"] and detail["notification"]["status"] == "PREVIEW"
    assert c.post(f"/api/approvals/{a['approval_id']}/approve", headers=H, json={"comment": "현장 확인"}).status_code == 202
    runs.wait_idle(90)
    run = c.get(f"/api/runs/{rid}", headers=H).json()
    assert run["status"] == "COMPLETED" and run["approval"]["status"] == "EXECUTED"
    assert _outbox(rid) == 1
    assert "run_resumed" in _types(rid) and run["trace"].get("resume_root_run_id")
    md = c.get(f"/api/runs/{rid}/report/download", headers=H)
    assert md.status_code == 200 and "현장 확인" in md.text, "보고서에 승인 의견이 남는다"
    from app.cli.record import build_row
    row = build_row(rid, "19", "S01")["detail"]
    assert row["approval_status"] == "EXECUTED" and row["outbox_count"] == 1
    assert set(row["langsmith_root_run_ids"]) >= {"initial_root_run_id", "resume_root_run_id"}


def test_s02_reject_separate_run(app_client):
    c, _ = app_client
    first = _replay(c, "E01_scaffold_fall_v1.json")["run_id"]
    a1 = _approval(first)
    c.post(f"/api/approvals/{a1['approval_id']}/approve", headers=H)
    runs.wait_idle(90)
    rid = _replay(c, "E08_scaffold_fall_v2_material_correction.json")["run_id"]
    assert rid != first
    a = _approval(rid)
    assert c.post(f"/api/approvals/{a['approval_id']}/reject", headers=H, json={"comment": "이미 조치함"}).status_code == 202
    runs.wait_idle(90)
    assert _approval(rid)["status"] == "REJECTED" and _outbox(rid) == 0 and _outbox(first) == 1


def test_s03_expiry_blocks(app_client):
    c, _ = app_client
    rid = _replay(c, "E01_scaffold_fall_v1.json")["run_id"]
    a = _approval(rid)
    v = approvals.validity(str(a["approval_id"]), U, at=a["expires_at"])
    assert v["code"] == "EXPIRED"
    db.execute("UPDATE approvals SET expires_at = now() - interval '1 second' WHERE approval_id=%s", (a["approval_id"],))
    d = c.get(f"/api/approvals/{a['approval_id']}", headers=H).json()
    assert d["approval"]["status"] == "EXPIRED" and "유효시간" in (d["approval"]["comment"] or "")
    assert c.post(f"/api/approvals/{a['approval_id']}/approve", headers=H).status_code == 409
    assert _outbox(rid) == 0


def test_s04_material_correction_while_pending(app_client):
    c, _ = app_client
    rid = _replay(c, "E01_scaffold_fall_v1.json")["run_id"]
    a = _approval(rid)
    new = _replay(c, "E08_scaffold_fall_v2_material_correction.json")
    assert new["created"] and new["path"] == "agent"
    assert _approval(rid)["status"] == "SUPERSEDED"
    r = c.post(f"/api/approvals/{a['approval_id']}/approve", headers=H)          # 이전 링크로 승인 시도
    assert r.status_code == 409 and _outbox(rid) == 0
    assert _approval(new["run_id"])["status"] == "PENDING_APPROVAL", "재분석이 ACTION일 때만 새 요청"


def test_s05_minor_change_keeps_request(app_client):
    c, _ = app_client
    rid = _replay(c, "E01_scaffold_fall_v1.json")["run_id"]
    a = _approval(rid)
    e1 = event("E01_scaffold_fall_v1.json")
    before_runs = db.fetch_one("SELECT count(*) AS n FROM runs")["n"]
    r = runs.submit_event(U, e1.model_copy(update={"version": 2, "reporter_note": "표기 수정"}), run_async=False)
    assert r["path"] == "deterministic" and r["reason_code"] == "NON_MATERIAL_CHANGE"
    assert db.fetch_one("SELECT count(*) AS n FROM notifications")["n"] == 1, "중복 알림 없음"
    assert db.fetch_one("SELECT count(*) AS n FROM runs WHERE path='agent'")["n"] == 1, "재분석(모델 호출) 없음"
    assert db.fetch_one("SELECT count(*) AS n FROM runs")["n"] == before_runs + 1
    assert c.post(f"/api/approvals/{a['approval_id']}/approve", headers=H).status_code == 202
    runs.wait_idle(90)
    assert _outbox(rid) == 1


def test_s06_duplicate_click(app_client):
    c, _ = app_client
    rid = _replay(c, "E01_scaffold_fall_v1.json")["run_id"]
    aid = _approval(rid)["approval_id"]
    codes = [c.post(f"/api/approvals/{aid}/approve", headers=H).status_code for _ in range(3)]
    runs.wait_idle(90)
    assert codes.count(202) == 1 and codes.count(409) == 2 and _outbox(rid) == 1


def test_s07_other_user_access(app_client):
    c, _ = app_client
    rid = _replay(c, "E01_scaffold_fall_v1.json")["run_id"]
    aid = _approval(rid)["approval_id"]
    assert c.get(f"/api/approvals/{aid}", headers=OTHER).status_code == 404
    assert c.get(f"/api/runs/{rid}", headers=OTHER).status_code == 404
    assert c.post(f"/api/approvals/{aid}/approve", headers=OTHER).status_code == 404
    assert c.post(f"/api/approvals/{aid}/reject", headers=OTHER).status_code == 404
    assert _approval(rid)["status"] == "PENDING_APPROVAL"


def test_s08_restart_resume(app_client):
    c, _ = app_client
    rid = _replay(c, "E01_scaffold_fall_v1.json")["run_id"]
    aid = str(_approval(rid)["approval_id"])
    approvals.decide(aid, U, True)                       # 결정만 저장되고 재개 전에 서버가 꺼진 상황
    assert db.fetch_one("SELECT status FROM runs WHERE run_id=%s", (rid,))["status"] == "RUNNING"
    res = runs.recover_on_startup()                      # 재시작: 같은 결정으로 체크포인트에서 재개
    assert res["resumed_after_decision"] == 1
    runs.wait_idle(90)
    assert _approval(rid)["status"] == "EXECUTED" and _outbox(rid) == 1


def test_s09_relay_failure_falls_back_to_web(app_client, monkeypatch):
    c, _ = app_client
    monkeypatch.setenv("SS01_NOTIFY_MODE", "relay")
    monkeypatch.setenv("SS01_RELAY_URL", "http://relay.test")
    monkeypatch.setenv("SS01_RELAY_TOKEN", "t")
    get_settings.cache_clear()

    def down(req):
        raise httpx.ConnectError("refused", request=req)
    notify.set_transport(httpx.MockTransport(down))
    try:
        rid = _replay(c, "E01_scaffold_fall_v1.json")["run_id"]
        a = _approval(rid)
        n = db.fetch_one("SELECT status FROM notifications WHERE approval_id=%s", (a["approval_id"],))
        assert n["status"] == "FAILED" and a["status"] == "PENDING_APPROVAL"
        ref = approvals.request_ref(str(a["approval_id"]))
        found = c.get(f"/api/approvals/lookup/{ref}", headers=H).json()["approval_id"]   # 요청 번호로 찾기
        assert c.post(f"/api/approvals/{found}/approve", headers=H).status_code == 202
        runs.wait_idle(90)
        assert _outbox(rid) == 1
    finally:
        notify.set_transport(None)
        monkeypatch.undo()
        get_settings.cache_clear()


def test_s10_hold_insufficient_evidence_no_request(app_client):
    c, fixture_agent = app_client
    fixture_agent("hold")
    rid = _replay(c, "E05_rack_collapse_weak_evidence.json", headers={"X-User-Id": "u-logistics"})["run_id"]
    run = db.fetch_one("SELECT decision, status FROM runs WHERE run_id=%s", (rid,))
    assert run["decision"] == "HOLD" and run["status"] == "COMPLETED"
    assert _approval(rid) is None and db.fetch_one("SELECT count(*) AS n FROM notifications")["n"] == 0


def test_s11_silent_for_non_target(app_client):
    c, fixture_agent = app_client
    fixture_agent("silent")
    rid = _replay(c, "E02_food_mixer_unrelated.json")["run_id"]
    run = db.fetch_one("SELECT decision FROM runs WHERE run_id=%s", (rid,))
    assert run["decision"] == "SILENT" and _approval(rid) is None
    assert db.fetch_one("SELECT count(*) AS n FROM notifications")["n"] == 0


def test_s12_refresh_persistence(app_client):
    c, _ = app_client
    rid = _replay(c, "E01_scaffold_fall_v1.json")["run_id"]
    aid = _approval(rid)["approval_id"]
    snap = [c.get(f"/api/approvals/{aid}", headers=H).json() for _ in range(3)]       # 새로고침 3회
    assert all(s["approval"]["status"] == "PENDING_APPROVAL" for s in snap)
    assert snap[0]["approval"]["expires_at"] == snap[2]["approval"]["expires_at"], "새로고침으로 만료가 늘지 않음"
    ev1 = c.get(f"/api/runs/{rid}/events", headers=H).json()
    time.sleep(0.2)
    ev2 = c.get(f"/api/runs/{rid}/events", headers=H).json()
    assert [e["seq"] for e in ev1] == [e["seq"] for e in ev2], "조회만으로 기록이 늘지 않음"
