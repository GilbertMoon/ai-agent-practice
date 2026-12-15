"""(선택 확장) 승인 요청 유효시간·승인 직전 재검증·승인 대기 알림. 외부 호출 없음(알림은 미리보기·MockTransport).

검증하는 것
- 만료 직전·정각·직후, 서버 재시작 후에도 만료 시각이 늘어나지 않음, 만료 후 새 사례(-Renew)
- 대기 중 도착한 실질 정정(재분석 → ACTION일 때만 새 요청)·오탈자 수정(유지)·해결 공지(종료)·옛 버전 재수신(영향 없음)
- 승인과 정정의 동시 도착, 승인 후 실행 직전 재확인
- 알림: 승인 대기에서만 1건, 중복 없음, 중계 성공·실패·결과 불명, 채널 문구에 비밀값·본문 없음
- 상세 화면 API: 조회 전용, 타인·없는 요청 404, 요청 번호 조회, 선택 PIN
"""
from __future__ import annotations

import threading
from datetime import timedelta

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


def _pending(fixture_agent) -> dict:
    fixture_agent("action")
    r = runs.submit_event(U, event("E01_scaffold_fall_v1.json"), run_async=False)
    a = db.fetch_one("SELECT * FROM approvals WHERE run_id=%s", (r["run_id"],))
    assert a and a["status"] == "PENDING_APPROVAL", "E01은 대본 모델로 승인 대기가 되어야 한다"
    return a


def _outbox(run_id) -> int:
    return db.fetch_one("SELECT count(*) AS n FROM outbox WHERE run_id=%s", (run_id,))["n"]


@pytest.fixture()
def settings_env(monkeypatch):
    """설정 값을 바꿔 보는 시험용. 끝나면 캐시를 비워 원래 설정으로 돌린다."""
    def setenv(**kv):
        for k, v in kv.items():
            monkeypatch.setenv(k, v)
        get_settings.cache_clear()
    yield setenv
    monkeypatch.undo()
    get_settings.cache_clear()
    notify.set_transport(None)


# ---------------------------------------------------------------- 1. 유효시간
def test_pending_records_expiry_and_material_hash(fixture_agent):
    a = _pending(fixture_agent)
    ttl = get_settings().approval_ttl_minutes
    assert a["expires_at"] is not None and a["event_material_hash"]
    delta = a["expires_at"] - a["created_at"]
    assert abs(delta - timedelta(minutes=ttl)) < timedelta(seconds=5)


def test_expiry_boundaries_block_without_sending(fixture_agent):
    a = _pending(fixture_agent)
    aid, exp = str(a["approval_id"]), a["expires_at"]
    assert approvals.validity(aid, U, at=exp - timedelta(seconds=1))["ok"] is True          # 직전: 가능
    v = approvals.validity(aid, U, at=exp)                                                   # 정각: 불가
    assert v["ok"] is False and v["code"] == "EXPIRED"
    assert approvals.validity(aid, U, at=exp + timedelta(minutes=1))["code"] == "EXPIRED"   # 직후: 불가
    # 조회(validity)는 상태를 바꾸지 않는다
    assert db.fetch_one("SELECT status FROM approvals WHERE approval_id=%s", (aid,))["status"] == "PENDING_APPROVAL"
    with pytest.raises(approvals.ApprovalError) as e:
        runs.decide_and_resume(aid, U, True, run_async=False, at=exp)
    assert e.value.code == "EXPIRED"
    row = db.fetch_one("SELECT a.status, a.closed_reason, r.status AS run_status, r.closed_reason AS run_closed "
                       "FROM approvals a JOIN runs r USING (run_id) WHERE a.approval_id=%s", (aid,))
    assert (row["status"], row["closed_reason"], row["run_status"], row["run_closed"]) == \
        ("EXPIRED", "EXPIRED", "COMPLETED", "APPROVAL_EXPIRED")
    assert _outbox(a["run_id"]) == 0
    types = [r["type"] for r in db.fetch_all("SELECT type FROM run_events WHERE run_id=%s ORDER BY seq", (a["run_id"],))]
    assert "approval_result" in types


def test_expired_reject_is_recorded_as_expired_not_rejected(fixture_agent):
    a = _pending(fixture_agent)
    with pytest.raises(approvals.ApprovalError) as e:
        runs.decide_and_resume(str(a["approval_id"]), U, False, run_async=False, at=a["expires_at"])
    assert e.value.code == "EXPIRED"
    assert db.fetch_one("SELECT status FROM approvals WHERE approval_id=%s", (a["approval_id"],))["status"] == "EXPIRED"


def test_restart_does_not_extend_expiry_and_sweeps_due(fixture_agent):
    a = _pending(fixture_agent)
    before = a["expires_at"]
    runs.recover_on_startup()
    after = db.fetch_one("SELECT expires_at, status FROM approvals WHERE approval_id=%s", (a["approval_id"],))
    assert after["expires_at"] == before and after["status"] == "PENDING_APPROVAL"
    db.execute("UPDATE approvals SET expires_at = now() - interval '1 minute' WHERE approval_id=%s", (a["approval_id"],))
    res = runs.recover_on_startup()
    assert res["expired_approvals"] == 1
    assert db.fetch_one("SELECT status FROM approvals WHERE approval_id=%s", (a["approval_id"],))["status"] == "EXPIRED"
    assert _outbox(a["run_id"]) == 0


def test_renew_after_expiry_creates_new_case(fixture_agent):
    a = _pending(fixture_agent)
    db.execute("UPDATE approvals SET expires_at = now() - interval '1 second' WHERE approval_id=%s", (a["approval_id"],))
    runs.expire_due_approvals()
    same = runs.submit_event(U, event("E01_scaffold_fall_v1.json"), run_async=False)
    assert same["created"] is False, "만료만으로는 새 실행을 만들지 않는다(멱등)"
    renewed = runs.submit_event(U, event("E01_scaffold_fall_v1.json"), run_async=False, renew_expired=True)
    assert renewed["created"] is True and renewed["run_id"] != str(a["run_id"])
    new = db.fetch_one("SELECT status FROM approvals WHERE run_id=%s", (renewed["run_id"],))
    assert new["status"] == "PENDING_APPROVAL"
    gate = db.fetch_one("SELECT gate FROM runs WHERE run_id=%s", (renewed["run_id"],))["gate"]
    assert gate["renew_of"] == str(a["run_id"])
    assert db.fetch_one("SELECT status FROM approvals WHERE approval_id=%s", (a["approval_id"],))["status"] == "EXPIRED"


# ---------------------------------------------------------------- 2. 대기 중 정정 재검증
def test_material_correction_received_blocks_and_reanalyzes(fixture_agent):
    a = _pending(fixture_agent)
    register(event("E08_scaffold_fall_v2_material_correction.json"))      # 도착만 함(이 사용자 처리 전)
    with pytest.raises(approvals.ApprovalError) as e:
        runs.decide_and_resume(str(a["approval_id"]), U, True, run_async=False)
    assert e.value.code == "STALE_VERSION" and e.value.reason == "MATERIAL_CHANGE"
    assert e.value.reanalysis and e.value.reanalysis["created"] is True
    old = db.fetch_one("SELECT status, closed_reason, superseded_by_version FROM approvals WHERE approval_id=%s",
                       (a["approval_id"],))
    assert (old["status"], old["closed_reason"], old["superseded_by_version"]) == ("SUPERSEDED", "MATERIAL_CHANGE", 2)
    assert _outbox(a["run_id"]) == 0
    new_run = db.fetch_one("SELECT run_id, decision FROM runs WHERE user_id=%s AND event_id='EVT-SCF-001' "
                           "AND event_version=2", (U,))
    assert new_run["decision"] == "ACTION"
    new_appr = db.fetch_one("SELECT status FROM approvals WHERE run_id=%s", (new_run["run_id"],))
    assert new_appr["status"] == "PENDING_APPROVAL", "재분석이 ACTION일 때만 새 승인 요청"


def test_reanalysis_hold_creates_no_new_request(fixture_agent):
    a = _pending(fixture_agent)
    register(event("E08_scaffold_fall_v2_material_correction.json"))
    fixture_agent("hold")                                  # 재분석 결과가 HOLD인 경우
    with pytest.raises(approvals.ApprovalError):
        runs.decide_and_resume(str(a["approval_id"]), U, True, run_async=False)
    new_run = db.fetch_one("SELECT run_id, decision FROM runs WHERE user_id=%s AND event_id='EVT-SCF-001' "
                           "AND event_version=2", (U,))
    assert new_run["decision"] != "ACTION"
    assert db.fetch_one("SELECT count(*) AS n FROM approvals WHERE run_id=%s", (new_run["run_id"],))["n"] == 0


def test_cosmetic_change_keeps_request_valid(fixture_agent):
    a = _pending(fixture_agent)
    e1 = event("E01_scaffold_fall_v1.json")
    register(e1.model_copy(update={"version": 2, "reporter_note": "오탈자 수정", "title": "  " + e1.title.upper() + " "}))
    out = runs.decide_and_resume(str(a["approval_id"]), U, True, run_async=False)
    assert out["status"] == "APPROVED"
    assert db.fetch_one("SELECT status FROM approvals WHERE approval_id=%s", (a["approval_id"],))["status"] == "EXECUTED"
    assert _outbox(a["run_id"]) == 1


def test_resolved_notice_closes_request(fixture_agent):
    a = _pending(fixture_agent)
    e1 = event("E01_scaffold_fall_v1.json")
    register(e1.model_copy(update={"version": 2, "status": "RESOLVED", "summary": e1.summary + " 조치 완료로 해제."}))
    with pytest.raises(approvals.ApprovalError) as e:
        runs.decide_and_resume(str(a["approval_id"]), U, True, run_async=False)
    assert e.value.code == "EVENT_RESOLVED"
    assert getattr(e.value, "reanalysis", None) is None, "해결 공지는 재분석하지 않고 종료한다"
    row = db.fetch_one("SELECT status, closed_reason FROM approvals WHERE approval_id=%s", (a["approval_id"],))
    assert (row["status"], row["closed_reason"]) == ("SUPERSEDED", "EVENT_RESOLVED")
    assert _outbox(a["run_id"]) == 0


def test_old_version_rereceived_has_no_effect(fixture_agent):
    a = _pending(fixture_agent)
    register(event("E01_scaffold_fall_v1.json"))              # 같은(옛) 버전 재수신
    assert approvals.validity(str(a["approval_id"]), U)["ok"] is True
    runs.decide_and_resume(str(a["approval_id"]), U, True, run_async=False)
    assert _outbox(a["run_id"]) == 1


def test_recheck_failure_keeps_pending(fixture_agent, monkeypatch):
    a = _pending(fixture_agent)

    def boom(*_a, **_k):
        raise RuntimeError("db unavailable")
    monkeypatch.setattr(approvals, "latest_received_change", boom)
    with pytest.raises(RuntimeError):
        approvals.decide(str(a["approval_id"]), U, True)
    row = db.fetch_one("SELECT a.status, r.status AS run_status FROM approvals a JOIN runs r USING (run_id) "
                       "WHERE a.approval_id=%s", (a["approval_id"],))
    assert (row["status"], row["run_status"]) == ("PENDING_APPROVAL", "WAITING_APPROVAL"), "확인 실패 시 재개 보류"


def test_execution_time_recheck_blocks_send(fixture_agent):
    a = _pending(fixture_agent)
    approvals.decide(str(a["approval_id"]), U, True)                        # 승인만(재개 전)
    register(event("E08_scaffold_fall_v2_material_correction.json"))       # 실행 직전 정정 도착
    res = approvals.execute_review_request(str(a["run_id"]), a["action_args"])
    assert res["executed"] is False and res["error"] == "STALE_AT_EXECUTION"
    assert db.fetch_one("SELECT status FROM approvals WHERE approval_id=%s", (a["approval_id"],))["status"] == "SUPERSEDED"
    assert _outbox(a["run_id"]) == 0


def test_approve_and_correction_concurrently(fixture_agent):
    a = _pending(fixture_agent)
    errors: list = []

    def approve():
        try:
            approvals.decide(str(a["approval_id"]), U, True)
        except approvals.ApprovalError as exc:
            errors.append(exc.code)

    def correct():
        fixture_agent("action")
        runs.submit_event(U, event("E08_scaffold_fall_v2_material_correction.json"), run_async=False)

    t1, t2 = threading.Thread(target=approve), threading.Thread(target=correct)
    t1.start(), t2.start()
    t1.join(30), t2.join(60)
    st = db.fetch_one("SELECT status FROM approvals WHERE approval_id=%s", (a["approval_id"],))["status"]
    # 어느 쪽이 먼저든: 승인이 먼저면 APPROVED(그 뒤 실행 직전 재확인이 발송을 막는다), 정정이 먼저면 무효화.
    assert st in ("APPROVED", "SUPERSEDED")
    if st == "APPROVED":
        res = approvals.execute_review_request(str(a["run_id"]), a["action_args"])
        assert res["executed"] is False and res["error"] == "STALE_AT_EXECUTION"
    else:
        assert errors in ([], ["STALE_VERSION"])
    assert _outbox(a["run_id"]) == 0


# ---------------------------------------------------------------- 3. 승인 대기 알림
def test_notification_preview_once_per_pending(fixture_agent):
    a = _pending(fixture_agent)
    rows = db.fetch_all("SELECT * FROM notifications WHERE approval_id=%s", (a["approval_id"],))
    assert len(rows) == 1 and rows[0]["mode"] == "preview" and rows[0]["status"] == "PREVIEW"
    p = rows[0]["payload"]
    assert p["link"].endswith(f"/approvals/{a['approval_id']}") and p["request_ref"].startswith("R-")
    text = (get_settings().notifications_dir / U / f"{p['request_ref']}.txt").read_text(encoding="utf-8")
    assert "승인 대기" in text and "상세 검토 열기" in text
    # 채널 문구에는 보고서 본문·검토 메시지·토큰이 들어가지 않는다
    assert a["action_args"]["message"][:30] not in text and "Bearer" not in text
    again = notify.approval_pending(str(a["approval_id"]))
    assert again.get("duplicate") is True
    assert db.fetch_one("SELECT count(*) AS n FROM notifications WHERE approval_id=%s", (a["approval_id"],))["n"] == 1
    events = [r["payload"] for r in db.fetch_all("SELECT payload FROM run_events WHERE run_id=%s AND type='notification'",
                                                 (a["run_id"],))]
    assert events and events[0]["status"] == "PREVIEW"


def test_no_notification_for_silent_or_duplicate(fixture_agent):
    _pending(fixture_agent)
    r = runs.submit_event(U, event("E03_scaffold_fall_duplicate_post.json"), run_async=False)
    assert r["path"] == "deterministic"
    assert db.fetch_one("SELECT count(*) AS n FROM notifications")["n"] == 1, "SILENT 재게시에는 알림 없음"


def test_relay_success_failure_unknown(fixture_agent, settings_env):
    settings_env(SS01_NOTIFY_MODE="relay", SS01_RELAY_URL="http://relay.test", SS01_RELAY_TOKEN="student-token-x")
    seen: list = []

    def ok(req: httpx.Request):
        seen.append(req)
        return httpx.Response(202, json={"ok": True})
    notify.set_transport(httpx.MockTransport(ok))
    a = _pending(fixture_agent)
    n = db.fetch_one("SELECT * FROM notifications WHERE approval_id=%s", (a["approval_id"],))
    assert n["status"] == "SENT" and n["mode"] == "relay"
    body = seen[0].read().decode()
    assert seen[0].headers["Idempotency-Key"] == str(n["notification_id"])
    assert "student-token-x" not in body and "student-token-x" not in str(n["payload"]), "토큰은 헤더로만, 기록에 없음"
    assert "<@" not in body, "멘션 대상은 학생이 보내지 않는다(중계 서버가 등록된 멤버 ID로 채운다)"

    # 5xx 두 번 → FAILED(승인 대기는 그대로)
    db.execute("UPDATE notifications SET status='FAILED' WHERE notification_id=%s", (n["notification_id"],))
    notify.set_transport(httpx.MockTransport(lambda r: httpx.Response(503)))
    assert notify.retry(str(a["approval_id"]), U)["status"] == "FAILED"
    assert db.fetch_one("SELECT status FROM approvals WHERE approval_id=%s", (a["approval_id"],))["status"] == "PENDING_APPROVAL"

    # 시간 초과 → UNKNOWN, 자동 재전송 없음. 채널 확인 후 confirm_unknown으로만 재전송
    def slow(req):
        raise httpx.ReadTimeout("timeout", request=req)
    notify.set_transport(httpx.MockTransport(slow))
    assert notify.retry(str(a["approval_id"]), U)["status"] == "UNKNOWN"
    notify.set_transport(httpx.MockTransport(ok))
    assert notify.retry(str(a["approval_id"]), U)["status"] == "UNKNOWN", "확인 없이 다시 보내지 않는다"
    assert notify.retry(str(a["approval_id"]), U, confirm_unknown=True)["status"] == "SENT"
    # 알림이 어떻게 되든 웹 승인은 정상 동작
    runs.decide_and_resume(str(a["approval_id"]), U, True, run_async=False)
    assert _outbox(a["run_id"]) == 1


def test_relay_unreachable_keeps_pending(fixture_agent, settings_env):
    settings_env(SS01_NOTIFY_MODE="relay", SS01_RELAY_URL="http://relay.test", SS01_RELAY_TOKEN="t")

    def down(req):
        raise httpx.ConnectError("refused", request=req)
    notify.set_transport(httpx.MockTransport(down))
    a = _pending(fixture_agent)
    n = db.fetch_one("SELECT status, attempts, last_error FROM notifications WHERE approval_id=%s", (a["approval_id"],))
    assert n["status"] == "FAILED" and n["attempts"] == notify.RELAY_ATTEMPTS and "RELAY_UNREACHABLE" in n["last_error"]
    assert db.fetch_one("SELECT status FROM approvals WHERE approval_id=%s", (a["approval_id"],))["status"] == "PENDING_APPROVAL"


def test_relay_not_configured_and_off_mode(fixture_agent, settings_env):
    settings_env(SS01_NOTIFY_MODE="relay", SS01_RELAY_URL="", SS01_RELAY_TOKEN="")
    a = _pending(fixture_agent)
    assert db.fetch_one("SELECT status, last_error FROM notifications WHERE approval_id=%s",
                        (a["approval_id"],))["last_error"] == "RELAY_NOT_CONFIGURED"


# ---------------------------------------------------------------- 4. 상세 화면 API
@pytest.fixture()
def client(fixture_agent):
    fixture_agent("action")
    from app.main import app
    with TestClient(app) as c:
        yield c


def test_detail_view_is_read_only_and_owner_only(client):
    rid = client.post("/api/events/replay", headers=H, json={"file": "E01_scaffold_fall_v1.json"}).json()["run_id"]
    runs.wait_idle(60)
    aid = str(db.fetch_one("SELECT approval_id FROM approvals WHERE run_id=%s", (rid,))["approval_id"])
    for _ in range(3):                                     # 링크 열기·새로고침·미리보기
        d = client.get(f"/api/approvals/{aid}", headers=H)
        assert d.status_code == 200
    body = d.json()
    assert body["approval"]["status"] == "PENDING_APPROVAL" and body["validity"]["ok"] is True
    assert body["approval"]["expires_at"] and body["notification"]["status"] == "PREVIEW"
    assert body["event"]["event_id"] == "EVT-SCF-001" and body["report"]["markdown"]
    assert client.get(f"/api/approvals/{aid}", headers=OTHER).status_code == 404, "타인 요청은 404"
    assert client.get("/api/approvals/00000000-0000-0000-0000-000000000000", headers=H).status_code == 404
    assert client.get("/api/approvals/not-a-uuid", headers=H).status_code == 404
    ref = body["approval"]["request_ref"]
    assert client.get(f"/api/approvals/lookup/{ref}", headers=H).json()["approval_id"] == aid
    assert client.get(f"/api/approvals/lookup/{ref}", headers=OTHER).status_code == 404
    assert db.fetch_one("SELECT status FROM approvals WHERE approval_id=%s", (aid,))["status"] == "PENDING_APPROVAL"
    lst = client.get("/api/approvals", headers=H).json()
    assert lst[0]["request_ref"] == ref and lst[0]["notification_status"] == "PREVIEW"
    # 다른 사용자의 POST는 404, 중복 클릭은 409
    assert client.post(f"/api/approvals/{aid}/approve", headers=OTHER).status_code == 404
    assert client.post(f"/api/approvals/{aid}/approve", headers=H, json={"comment": "확인"}).status_code == 202
    assert client.post(f"/api/approvals/{aid}/approve", headers=H).status_code == 409
    runs.wait_idle(60)
    assert client.get(f"/api/approvals/{aid}", headers=H).json()["approval"]["status"] == "EXECUTED"
    assert len(client.get("/api/outbox", headers=H).json()) == 1


def test_detail_expired_and_stale_codes_via_api(client):
    rid = client.post("/api/events/replay", headers=H, json={"file": "E01_scaffold_fall_v1.json"}).json()["run_id"]
    runs.wait_idle(60)
    aid = str(db.fetch_one("SELECT approval_id FROM approvals WHERE run_id=%s", (rid,))["approval_id"])
    db.execute("UPDATE approvals SET expires_at = now() - interval '1 second' WHERE approval_id=%s", (aid,))
    d = client.get(f"/api/approvals/{aid}", headers=H).json()
    assert d["approval"]["status"] == "EXPIRED"            # 조회 때 만료 처리(자동 승인·발송 없음)
    r = client.post(f"/api/approvals/{aid}/approve", headers=H)
    # 만료로 닫힌 요청은 상태별 코드 EXPIRED(#325). 메시지는 예전과 같다.
    assert r.status_code == 409 and r.json()["error"]["code"] == "EXPIRED"
    assert "현재 상태 EXPIRED에서는 결정할 수 없습니다." in r.json()["error"]["message"]
    assert client.get("/api/outbox", headers=H).json() == []


def test_approver_pin_optional(fixture_agent, settings_env):
    settings_env(SS01_APPROVER_PIN="4821")
    fixture_agent("action")
    from app.main import app
    with TestClient(app) as c:
        rid = c.post("/api/events/replay", headers=H, json={"file": "E01_scaffold_fall_v1.json"}).json()["run_id"]
        runs.wait_idle(60)
        aid = str(db.fetch_one("SELECT approval_id FROM approvals WHERE run_id=%s", (rid,))["approval_id"])
        assert c.get("/api/ready").json()["approver_pin_required"] is True
        r = c.post(f"/api/approvals/{aid}/approve", headers=H)
        assert r.status_code == 403 and r.json()["error"]["code"] == "APPROVER_PIN_REQUIRED"
        assert c.post(f"/api/approvals/{aid}/approve", headers={**H, "X-Approver-Pin": "0000"}).status_code == 403
        assert c.post(f"/api/approvals/{aid}/approve", headers={**H, "X-Approver-Pin": "4821"}).status_code == 202
        runs.wait_idle(60)


# ---------------------------------------------------------------- 5. 재검수 보강
def test_reject_with_material_change_skips_reanalysis(fixture_agent):
    a = _pending(fixture_agent)
    register(event("E08_scaffold_fall_v2_material_correction.json"))
    with pytest.raises(approvals.ApprovalError) as e:
        runs.decide_and_resume(str(a["approval_id"]), U, False, run_async=False)
    assert e.value.code == "STALE_VERSION" and e.value.reason == "MATERIAL_CHANGE"
    assert e.value.reanalysis["submitted"] is False and e.value.reanalysis["skipped"] == "REJECT_NO_REANALYSIS"
    assert db.fetch_one("SELECT count(*) AS n FROM runs WHERE user_id=%s AND event_id='EVT-SCF-001' AND event_version=2",
                        (U,))["n"] == 0, "거절은 유료 재분석을 시작하지 않는다"
    assert db.fetch_one("SELECT status FROM approvals WHERE approval_id=%s", (a["approval_id"],))["status"] == "SUPERSEDED"
    assert _outbox(a["run_id"]) == 0


def test_newer_version_before_approval_creation_supersedes_without_notice(fixture_agent, monkeypatch):
    orig = approvals.create_pending

    def create_then_correction_arrives(*args, **kwargs):
        aid = orig(*args, **kwargs)
        register(event("E08_scaffold_fall_v2_material_correction.json"))   # 승인 요청을 만드는 사이 정정 도착
        return aid
    monkeypatch.setattr(approvals, "create_pending", create_then_correction_arrives)
    fixture_agent("action")
    r = runs.submit_event(U, event("E01_scaffold_fall_v1.json"), run_async=False)
    a = db.fetch_one("SELECT approval_id, status, closed_reason FROM approvals WHERE run_id=%s", (r["run_id"],))
    assert (a["status"], a["closed_reason"]) == ("SUPERSEDED", "MATERIAL_CHANGE")
    assert db.fetch_one("SELECT count(*) AS n FROM notifications WHERE approval_id=%s", (a["approval_id"],))["n"] == 0
    assert _outbox(r["run_id"]) == 0


def test_notify_retry_on_decided_request_is_409(client):
    rid = client.post("/api/events/replay", headers=H, json={"file": "E01_scaffold_fall_v1.json"}).json()["run_id"]
    runs.wait_idle(60)
    aid = str(db.fetch_one("SELECT approval_id FROM approvals WHERE run_id=%s", (rid,))["approval_id"])
    assert client.post(f"/api/approvals/{aid}/reject", headers=H).status_code == 202
    runs.wait_idle(60)
    r = client.post(f"/api/approvals/{aid}/notify-retry", headers=H)
    assert r.status_code == 409 and r.json()["error"]["code"] == "NOT_PENDING"


def test_relay_upstream_timeout_is_unknown_without_resend(fixture_agent, settings_env):
    settings_env(SS01_NOTIFY_MODE="relay", SS01_RELAY_URL="http://relay.test", SS01_RELAY_TOKEN="t")
    calls: list = []

    def gateway_timeout(req):
        calls.append(req)
        return httpx.Response(504, json={"detail": "slack timeout: delivery unknown"})
    notify.set_transport(httpx.MockTransport(gateway_timeout))
    a = _pending(fixture_agent)
    n = db.fetch_one("SELECT status, last_error FROM notifications WHERE approval_id=%s", (a["approval_id"],))
    assert (n["status"], n["last_error"]) == ("UNKNOWN", "RELAY_UPSTREAM_TIMEOUT") and len(calls) == 1