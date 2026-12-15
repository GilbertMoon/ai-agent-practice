"""승인 대기 알림(선택 확장). 알림은 '알리기'만 한다 — 승인·거절은 본인 PC의 웹 화면에서 서버가 확인한 뒤에만 된다.

경계
- 승인 대기 알림: 승인 요청과 체크포인트 저장이 커밋된 뒤 자동으로 1회 만든다(SILENT·HOLD·실패에는 없음).
- 승인 대상인 '검토 요청 발송'(send_review_request)은 계속 사람의 결정 이후에만 Mock Outbox로 처리한다.
- 알림 상태(notifications)와 승인 상태(approvals)는 분리한다. 알림 실패·중계 장애가 나도 승인 대기는 그대로이며
  웹 화면(승인함·요청 ID 조회)에서 처리할 수 있다.

모드(SS01_NOTIFY_MODE)
- preview(기본): 외부 발송 없음. outputs/notifications/<user>/<요청번호>.json·.txt에 Slack에 보일 문구를 남긴다.
- relay: 강사 중계 서버(SS01_RELAY_URL)로 최소 요약만 보낸다. Slack 웹훅 URL은 중계 서버에만 있고 학생 PC에는 없다.
  학생은 자기 중계 토큰(SS01_RELAY_TOKEN)만 갖는다. 멘션할 Slack 멤버 ID는 중계 서버가 토큰으로 찾는다
  (학생이 임의 멘션·메시지·URL을 보낼 수 없다).
- off: 알림을 만들지 않는다(SKIPPED 기록).

채널에 보내지 않는 것: 개인정보, 원문, 보고서 본문, 승인 토큰·PIN, 비공개 Trace 링크.
"""
from __future__ import annotations

import json
import logging
import re
import uuid

import httpx

from app import db
from app.approvals import request_ref
from app.config import get_settings

log = logging.getLogger("safetymate.notify")
_LINK = re.compile(r"^http://(localhost|127\.0\.0\.1):\d{2,5}/approvals/[0-9a-f\-]{36}$")
RELAY_TIMEOUT = 5.0
RELAY_ATTEMPTS = 2

_transport: httpx.BaseTransport | None = None     # 시험에서 httpx.MockTransport를 끼운다


def set_transport(transport: httpx.BaseTransport | None) -> None:
    global _transport
    _transport = transport


def _summary(approval_id: str) -> dict | None:
    row = db.fetch_one("""SELECT a.approval_id, a.user_id, a.event_id, a.event_version, a.expires_at, a.status,
                                 r.decision, r.reason_code, e.payload->'hazard_types' AS hazards, e.event_type
                          FROM approvals a JOIN runs r USING (run_id)
                          JOIN events e ON e.event_id = a.event_id AND e.version = a.event_version
                          WHERE a.approval_id=%s""", (approval_id,))
    if not row:
        return None
    s = get_settings()
    hazards = row["hazards"] or []
    link = f"{s.app_public_url}/approvals/{row['approval_id']}"
    return {"request_ref": request_ref(str(row["approval_id"])), "approval_id": str(row["approval_id"]),
            "account": row["user_id"],                       # 합성 실습 계정 ID(개인정보 아님)
            "risk": (str(hazards[0])[:40] if hazards else str(row["event_type"])[:40]),
            "decision": row["decision"], "reason_code": row["reason_code"],
            "event": f"{row['event_id']} v{row['event_version']}",
            "expires_at": row["expires_at"].isoformat() if row["expires_at"] else None,
            "link": link}


def expires_label(expires_at: str | None) -> str:
    """만료 시각(ISO 문자열) → 'YYYY-MM-DD HH:MM (UTC+09:00)' 형식의 이 PC 시간대 표기. 없거나 읽을 수 없으면 '만료 시각 미정'."""
    from datetime import datetime
    if not expires_at:
        return "만료 시각 미정"
    try:
        dt = datetime.fromisoformat(str(expires_at)).astimezone()
    except (TypeError, ValueError):
        return f"만료 {expires_at}"
    off = dt.strftime("%z")
    return f"{dt:%Y-%m-%d %H:%M} 만료 (UTC{off[:3]}:{off[3:]})" if off else f"{dt:%Y-%m-%d %H:%M} 만료"


def preview_text(p: dict, mention: str = "<@담당자-멤버ID>") -> str:
    """Slack mrkdwn 미리보기 문구. 실제 멘션은 중계 서버가 등록된 멤버 ID로 채운다.
    만료 시각은 승인 요청을 만들 때 한 번 정해진 값이다(이 시각이 지나면 승인할 수 없다)."""
    return (f"[SafetyMate 실습] 승인 대기 · 담당자 {mention} · 계정 {p['account']}\n"
            f"요청 {p['request_ref']} · {p['risk']} · {p['decision']}({p['reason_code']}) · "
            f"{expires_label(p.get('expires_at'))} · "
            f"<{p['link']}|상세 검토 열기> (본인 PC에서만 열림)")


def approval_pending(approval_id: str) -> dict:
    """승인 대기 알림 1건을 만든다. 같은 승인 요청에는 두 번 만들지 않는다(approval_id UNIQUE)."""
    s = get_settings()
    p = _summary(approval_id)
    if p is None:
        return {"status": "SKIPPED", "error": "NO_APPROVAL"}
    nid = str(uuid.uuid4())
    row = db.fetch_one("""INSERT INTO notifications (notification_id, approval_id, user_id, request_ref, mode, status, payload)
                          VALUES (%s,%s,%s,%s,%s,'PENDING',%s) ON CONFLICT (approval_id) DO NOTHING
                          RETURNING notification_id""",
                       (nid, approval_id, p["account"], p["request_ref"], s.notify_mode, db.json_param(p)))
    if row is None:                                   # 이미 만든 알림: 중복 발송하지 않는다
        cur = db.fetch_one("SELECT status FROM notifications WHERE approval_id=%s", (approval_id,))
        return {"status": cur["status"] if cur else "UNKNOWN", "duplicate": True}
    return deliver(nid)


def deliver(notification_id: str) -> dict:
    """PENDING·FAILED 알림을 보낸다(재시도 포함). SENT·PREVIEW·UNKNOWN은 다시 보내지 않는다(UNKNOWN은 확인 후 retry)."""
    s = get_settings()
    n = db.fetch_one("SELECT * FROM notifications WHERE notification_id=%s", (notification_id,))
    if not n or n["status"] not in ("PENDING", "FAILED"):
        return {"status": n["status"] if n else "NOT_FOUND"}
    p = n["payload"]
    mode = n["mode"]
    if mode == "off":
        return _set(notification_id, "SKIPPED", None)
    if mode == "preview":
        folder = s.notifications_dir / n["user_id"]
        folder.mkdir(parents=True, exist_ok=True)
        (folder / f"{p['request_ref']}.json").write_text(json.dumps(p, ensure_ascii=False, indent=2), encoding="utf-8")
        (folder / f"{p['request_ref']}.txt").write_text(preview_text(p), encoding="utf-8")
        return _set(notification_id, "PREVIEW", None, sent=True)
    # relay
    if not s.relay_url or not s.relay_token:
        return _set(notification_id, "FAILED", "RELAY_NOT_CONFIGURED")
    if not _LINK.match(p["link"]):
        return _set(notification_id, "FAILED", "LINK_NOT_LOCAL")
    body = {"request_ref": p["request_ref"], "risk": p["risk"], "decision": p["decision"],
            "reason_code": p["reason_code"], "link": p["link"]}
    last = None
    for attempt in range(RELAY_ATTEMPTS):
        db.execute("UPDATE notifications SET attempts = attempts + 1, updated_at=now() WHERE notification_id=%s",
                   (notification_id,))
        try:
            with httpx.Client(timeout=RELAY_TIMEOUT, transport=_transport) as client:
                r = client.post(s.relay_url.rstrip("/") + "/notify", json=body,
                                headers={"Authorization": f"Bearer {s.relay_token}",
                                         "Idempotency-Key": notification_id})
        except httpx.TimeoutException:
            # 요청이 중계 서버에 닿았는지 알 수 없다 → 자동 재전송하지 않는다(중계 서버가 같은 키를 중복 제거하지만
            # 학생이 채널을 확인한 뒤 notify-retry로 다시 보내게 한다).
            return _set(notification_id, "UNKNOWN", "RELAY_TIMEOUT")
        except httpx.HTTPError as exc:
            last = f"RELAY_UNREACHABLE:{type(exc).__name__}"
            continue
        if r.status_code in (200, 201, 202):
            dup = r.headers.get("X-Relay-Duplicate") == "1"
            return _set(notification_id, "SENT", "RELAY_DUPLICATE_IGNORED" if dup else None, sent=True)
        if r.status_code == 504:
            # 중계 서버가 Slack 응답을 받지 못했다: 게시 여부를 모른다 → 자동 재전송하지 않는다
            return _set(notification_id, "UNKNOWN", "RELAY_UPSTREAM_TIMEOUT")
        if r.status_code in (400, 401, 403, 404, 409, 422, 429):
            return _set(notification_id, "FAILED", f"RELAY_HTTP_{r.status_code}")     # 재시도해도 같은 결과
        last = f"RELAY_HTTP_{r.status_code}"
    return _set(notification_id, "FAILED", last or "RELAY_FAILED")


def retry(approval_id: str, user_id: str, confirm_unknown: bool = False) -> dict:
    """실패(FAILED) 알림 재전송. UNKNOWN은 채널을 확인한 뒤 confirm_unknown=True일 때만 다시 보낸다."""
    n = db.fetch_one("SELECT notification_id, status FROM notifications WHERE approval_id=%s AND user_id=%s",
                     (approval_id, user_id))
    if not n:
        return {"status": "NOT_FOUND"}
    from app import approvals
    try:
        v = approvals.validity(approval_id, user_id)
    except approvals.ApprovalError:
        return {"status": "NOT_FOUND"}
    if not v["ok"]:
        # 이미 결정·만료·무효가 된 요청을 '승인 대기'로 다시 알리지 않는다
        return {"status": n["status"], "error": "NOT_PENDING", "message": v["message"]}
    if n["status"] == "UNKNOWN" and confirm_unknown:
        db.execute("UPDATE notifications SET status='FAILED' WHERE notification_id=%s AND status='UNKNOWN'",
                   (n["notification_id"],))
    return deliver(str(n["notification_id"]))


def _set(notification_id: str, status: str, error: str | None, sent: bool = False) -> dict:
    db.execute("UPDATE notifications SET status=%s, last_error=%s, updated_at=now(), "
               "sent_at = CASE WHEN %s THEN now() ELSE sent_at END WHERE notification_id=%s",
               (status, error, sent, notification_id))
    if error:
        log.info("notification %s %s %s", notification_id, status, error)
    return {"status": status, "error": error}


def for_approval(approval_id: str, user_id: str) -> dict | None:
    return db.fetch_one("""SELECT request_ref, mode, status, attempts, last_error, created_at, sent_at
                           FROM notifications WHERE approval_id=%s AND user_id=%s""", (approval_id, user_id))
