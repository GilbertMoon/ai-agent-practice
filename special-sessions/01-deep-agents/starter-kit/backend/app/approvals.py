"""승인(Human-in-the-Loop) 상태 전이와 Mock Outbox.

상태: PENDING_APPROVAL → APPROVED → EXECUTED | FAILED
                       → REJECTED
                       → SUPERSEDED (같은 event_id의 판단에 영향을 주는 새 버전·해결 공지 도착 시)
                       → EXPIRED    (유효시간 경과: 자동 승인·발송 없이 종료)
- 전이는 조건부 UPDATE(… WHERE status = 이전상태)로만 한다 → 중복 승인·경합 시 1건만 성공.
- Mock Outbox 기록은 approvals.status='APPROVED' 이고 실행 인자 해시가 승인 대상과 같을 때만 허용한다.
  outbox.approval_id UNIQUE → 같은 승인으로 두 번 기록 불가.
- 실제 이메일·Slack·SMS는 호출하지 않는다. outputs/outbox/<user_id>/<outbox_id>.json 파일과 DB 행만 남긴다.

승인 직전 재검증(check_validity) — 서버가 결정론적으로 판단한다(모델 판단 아님)
1. 유효시간: 서버 시각 ≥ 만료 시각이면 승인 불가(EXPIRED). 만료 시각은 요청 생성 때 한 번 정해지고
   서버 재시작·알림 재전송으로 늘어나지 않는다.
2. 최신 수신 상태: 사용자별 처리 기록이 아니라 events 테이블에 '도착한' 같은 사건의 최신 버전과 비교한다.
   - 판단 필드 해시(material_hash)가 같다(오탈자·비고 수정) → 기존 요청 유지
   - 다르고 해결 공지(status=RESOLVED)다 → 기존 요청 종료(EVENT_RESOLVED), 이전 내용으로 발송하지 않음
   - 다르다(실질 정정) → 기존 요청 차단(STALE_VERSION), 최신 버전을 다시 분석해 ACTION일 때만 새 요청
   - 늦게 도착한 옛 버전·다른 ID 재게시는 최신 버전을 바꾸지 않으므로 영향 없음
3. 최신 상태를 확인하지 못하면(조회 오류) 결정을 저장하지 않는다(트랜잭션 전체 취소 → 재개 보류).
4. 실행 직전(execute_review_request)에도 2번을 한 번 더 확인한다.
"""
from __future__ import annotations

import hashlib
import json
import uuid
from datetime import datetime, timezone

from app import db
from app.config import get_settings


class ApprovalError(RuntimeError):
    def __init__(self, code: str, message: str = ""):
        super().__init__(message or code)
        self.code = code


def payload_hash(args: dict) -> str:
    return hashlib.sha256(json.dumps(args, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()


def request_ref(approval_id: str) -> str:
    """화면·알림에 보이는 짧은 요청 번호. 승인 권한과 무관하다(알아도 다른 사용자는 조회·처리할 수 없다)."""
    return "R-" + str(approval_id).replace("-", "")[:6].upper()


def create_pending(conn, run: dict, action_name: str, args: dict) -> str:
    approval_id = str(uuid.uuid4())
    ttl = get_settings().approval_ttl_minutes
    conn.execute("""INSERT INTO approvals (approval_id, run_id, user_id, event_id, event_version, action_name,
                                           action_args, payload_hash, status, expires_at, event_material_hash)
                    VALUES (%s,%s,%s,%s,%s,%s,%s,%s,'PENDING_APPROVAL', now() + make_interval(mins => %s),
                            (SELECT material_hash FROM events WHERE event_id=%s AND version=%s))""",
                 (approval_id, run["run_id"], run["user_id"], run["event_id"], run["event_version"], action_name,
                  db.json_param(args), payload_hash(args), ttl, run["event_id"], run["event_version"]))
    return approval_id


def _close_runs(conn, run_ids: list, reason: str | None = None) -> None:
    """무효화된 승인의 실행은 승인 대기에서 완료로 닫는다(실행 상태: WAITING_APPROVAL → COMPLETED)."""
    if run_ids:
        conn.execute("UPDATE runs SET status='COMPLETED', finished_at=now(), closed_reason=coalesce(%s, closed_reason) "
                     "WHERE run_id = ANY(%s::uuid[]) AND status='WAITING_APPROVAL'",
                     (reason, [str(r) for r in run_ids]))


def supersede_older(conn, user_id: str, event_id: str, new_version: int) -> list[str]:
    """이 사용자에게 같은 event_id의 실질적으로 새 버전이 Agent 경로로 들어올 때 호출된다(사용자별).
    무효화된 승인의 run_id 목록을 돌려준다(호출자가 커밋 후 이벤트·보고서를 갱신)."""
    rows = conn.execute("""UPDATE approvals SET status='SUPERSEDED', decided_at=now(), closed_reason='NEWER_VERSION',
                                  superseded_by_version=%s, comment='같은 이벤트의 새 버전 도착으로 무효화'
                           WHERE user_id=%s AND event_id=%s AND event_version < %s
                             AND status IN ('PENDING_APPROVAL') RETURNING run_id""",
                        (new_version, user_id, event_id, new_version)).fetchall()
    run_ids = [str(r["run_id"]) for r in rows]
    _close_runs(conn, run_ids)
    return run_ids


def newer_agent_version(conn, user_id: str, event_id: str, version: int) -> int | None:
    """이 사용자에게 같은 event_id의 더 새 버전이 Agent 경로(=실질 변경)로 처리·대기 중이면 그 버전.
    비실질 변경(결정론 SILENT)이나 다른 사용자가 등록만 한 버전은 여기서 보지 않는다(→ latest_received_change)."""
    row = conn.execute("""SELECT max(event_version) AS v FROM runs
                          WHERE user_id=%s AND event_id=%s AND path='agent' AND event_version > %s""",
                       (user_id, event_id, version)).fetchone()
    return row["v"] if row else None


def latest_received_change(conn, a: dict) -> dict | None:
    """승인 요청 이후 '도착한' 같은 사건의 최신 버전이 판단 필드를 바꿨는지 본다(사용자 처리 여부와 무관).
    반환: None(변경 없음·오탈자 수정) 또는 {"reason": MATERIAL_CHANGE|EVENT_RESOLVED, "version": n}."""
    latest = conn.execute("""SELECT version, material_hash, payload->>'status' AS status FROM events
                             WHERE event_id=%s ORDER BY version DESC LIMIT 1""", (a["event_id"],)).fetchone()
    if not latest or latest["version"] <= a["event_version"]:
        return None
    base = a.get("event_material_hash") or (conn.execute(
        "SELECT material_hash FROM events WHERE event_id=%s AND version=%s",
        (a["event_id"], a["event_version"])).fetchone() or {}).get("material_hash")
    if base and latest["material_hash"] == base:
        return None                                   # 표기·비고만 바뀐 새 버전: 기존 요청 유지
    reason = "EVENT_RESOLVED" if latest["status"] == "RESOLVED" else "MATERIAL_CHANGE"
    return {"reason": reason, "version": latest["version"]}


def _expired(conn, a: dict, at: datetime | None) -> bool:
    row = conn.execute("""SELECT coalesce(%s::timestamptz, now()) >=
                                 coalesce(%s::timestamptz, %s::timestamptz + make_interval(mins => %s)) AS expired""",
                       (at, a.get("expires_at"), a["created_at"], get_settings().approval_ttl_minutes)).fetchone()
    return bool(row["expired"])


def expires_at(a: dict) -> datetime | None:
    """저장된 만료 시각(과거 데이터는 생성 시각 + 현재 유효시간)."""
    if a.get("expires_at"):
        return a["expires_at"]
    created = a.get("created_at")
    if not created:
        return None
    from datetime import timedelta
    return created + timedelta(minutes=get_settings().approval_ttl_minutes)


# 이미 닫힌 요청의 오류 코드(#325). 대체·만료로 닫힌 요청은 상태별 코드, 사람이 결정한 요청은 ALREADY_DECIDED.
# 메시지는 예전과 같다("현재 상태 X에서는 결정할 수 없습니다."). EXPIRED는 '지금 막 만료를 확인한 경우'와 같은 코드다.
CLOSED_CODES = {"SUPERSEDED": "SUPERSEDED", "EXPIRED": "EXPIRED"}


def closed_code(status: str) -> str:
    return CLOSED_CODES.get(status, "ALREADY_DECIDED")


def check_validity(conn, a: dict, at: datetime | None = None) -> dict:
    """승인 가능 여부(조회 전용 — 상태를 바꾸지 않는다). at: 시험·실습용 기준 시각(없으면 DB 서버 시각)."""
    if a["status"] != "PENDING_APPROVAL":
        return {"ok": False, "code": closed_code(a["status"]),
                "message": f"현재 상태 {a['status']}에서는 결정할 수 없습니다."}
    if _expired(conn, a, at):
        return {"ok": False, "code": "EXPIRED", "reason": "EXPIRED",
                "message": "승인 요청 유효시간이 지났습니다. 이전 요청으로는 발송하지 않습니다. 최신 상태로 새 사례를 만드세요."}
    change = latest_received_change(conn, a)
    if change and change["reason"] == "EVENT_RESOLVED":
        return {"ok": False, "code": "EVENT_RESOLVED", "reason": "EVENT_RESOLVED", "new_version": change["version"],
                "message": f"v{change['version']} 해결 공지가 도착해 이 요청을 종료합니다. 이전 내용으로 발송하지 않습니다."}
    if change:
        return {"ok": False, "code": "STALE_VERSION", "reason": "MATERIAL_CHANGE", "new_version": change["version"],
                "message": f"판단에 영향을 주는 정정(v{change['version']})이 도착해 이 요청은 무효입니다. 최신 버전을 다시 분석합니다."}
    newer = newer_agent_version(conn, a["user_id"], a["event_id"], a["event_version"])
    if newer:
        return {"ok": False, "code": "STALE_VERSION", "reason": "NEWER_VERSION", "new_version": newer,
                "message": f"이벤트가 v{newer}로 갱신되어 이 승인 요청은 무효입니다."}
    return {"ok": True, "code": "OK", "message": "승인할 수 있습니다."}


def validity(approval_id: str, user_id: str, at: datetime | None = None) -> dict:
    """조회 전용 유효성 확인(화면·CLI). 링크 열기·미리보기는 이 함수만 부르므로 상태가 바뀌지 않는다."""
    with db.connection() as c:
        a = c.execute("SELECT * FROM approvals WHERE approval_id=%s AND user_id=%s", (approval_id, user_id)).fetchone()
        if not a:
            raise ApprovalError("NOT_FOUND")
        v = check_validity(c, a, at)
    return {**v, "expires_at": expires_at(a), "status": a["status"]}


def decide(approval_id: str, user_id: str, approve: bool, comment: str | None = None,
           at: datetime | None = None) -> dict:
    """승인/거절. 같은 승인 건에 대한 두 번째 결정은 409 성격의 ApprovalError.
    승인 상태와 실행 상태(WAITING_APPROVAL → RUNNING)를 한 트랜잭션에서 바꾼다(중간 중단 시 복구 가능).
    거절도 같은 재검증을 거친다: 만료·정정된 요청은 '거절'이 아니라 만료·무효로 기록한다(기록이 실제 사유와 맞게)."""
    invalid: dict | None = None
    with db.transaction() as c:
        head = c.execute("SELECT event_id FROM approvals WHERE approval_id=%s AND user_id=%s",
                         (approval_id, user_id)).fetchone()
        if not head:
            raise ApprovalError("NOT_FOUND")
        # 새 버전 제출(submit_event)과 같은 사용자·사건 잠금 → 같은 사용자의 승인과 정정 처리가 한 순서로만 일어난다.
        # 사건 등록 자체(events.register)와의 순서는 실행 직전 재확인(execute_review_request)이 사건 단위 잠금으로 보장한다.
        c.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (f"{user_id}|{head['event_id']}",))
        a = c.execute("SELECT * FROM approvals WHERE approval_id=%s AND user_id=%s FOR UPDATE",
                      (approval_id, user_id)).fetchone()
        if a["status"] != "PENDING_APPROVAL":
            # run_id를 붙이지 않는다: 이미 닫힌 요청이라 실행 마무리(runs.finish_superseded)를 다시 하지 않는다.
            raise ApprovalError(closed_code(a["status"]), f"현재 상태 {a['status']}에서는 결정할 수 없습니다.")
        run = c.execute("SELECT status FROM runs WHERE run_id=%s FOR UPDATE", (a["run_id"],)).fetchone()
        if not run or run["status"] != "WAITING_APPROVAL":
            raise ApprovalError("RUN_NOT_WAITING", "실행이 승인 대기 상태가 아니어서 결정할 수 없습니다.")
        v = check_validity(c, a, at)          # 조회 오류는 예외 → 트랜잭션 취소(결정 저장 안 함)
        if not v["ok"]:
            invalid = v
            if v["code"] == "EXPIRED":
                c.execute("UPDATE approvals SET status='EXPIRED', decided_at=now(), closed_reason='EXPIRED', comment=%s "
                          "WHERE approval_id=%s AND status='PENDING_APPROVAL'", (v["message"], approval_id))
                _close_runs(c, [a["run_id"]], "APPROVAL_EXPIRED")
            else:
                c.execute("UPDATE approvals SET status='SUPERSEDED', decided_at=now(), closed_reason=%s, "
                          "superseded_by_version=%s, comment=%s WHERE approval_id=%s AND status='PENDING_APPROVAL'",
                          (v["reason"], v.get("new_version"), v["message"], approval_id))
                _close_runs(c, [a["run_id"]])
        else:
            new_status = "APPROVED" if approve else "REJECTED"
            c.execute("UPDATE approvals SET status=%s, decided_at=now(), comment=%s "
                      "WHERE approval_id=%s AND status='PENDING_APPROVAL'", (new_status, comment, approval_id))
            c.execute("UPDATE runs SET status='RUNNING' WHERE run_id=%s AND status='WAITING_APPROVAL'", (a["run_id"],))
            a = dict(a, status=new_status)
    if invalid is not None:                   # 무효화는 커밋하고 예외는 트랜잭션 밖에서 던진다
        err = ApprovalError(invalid["code"], invalid["message"])
        err.run_id = str(a["run_id"])
        err.new_version = invalid.get("new_version")
        err.reason = invalid.get("reason")
        err.event_id = a["event_id"]
        raise err
    return a


def expire_due() -> list[str]:
    """유효시간이 지난 승인 대기를 EXPIRED로 닫는다(자동 승인·발송 없음). 닫은 run_id 목록을 돌려준다."""
    ttl = get_settings().approval_ttl_minutes
    with db.transaction() as c:
        rows = c.execute("""UPDATE approvals SET status='EXPIRED', decided_at=now(), closed_reason='EXPIRED',
                                   comment='유효시간 경과로 만료(자동 승인·발송 없음)'
                            WHERE status='PENDING_APPROVAL'
                              AND now() >= coalesce(expires_at, created_at + make_interval(mins => %s))
                            RETURNING run_id""", (ttl,)).fetchall()
        run_ids = [str(r["run_id"]) for r in rows]
        _close_runs(c, run_ids, "APPROVAL_EXPIRED")
    return run_ids


def execute_review_request(run_id: str, args: dict) -> dict:
    """send_review_request Tool의 실제 실행부. 승인·인자 일치·최신 사건 상태를 서버가 결정론적으로 확인한다."""
    s = get_settings()
    with db.transaction() as c:
        a = c.execute("SELECT * FROM approvals WHERE run_id=%s FOR UPDATE", (run_id,)).fetchone()
        if not a:
            return {"executed": False, "error": "NO_APPROVAL", "message": "승인 요청 없이 실행할 수 없습니다."}
        if a["status"] != "APPROVED":
            return {"executed": False, "error": "NOT_APPROVED", "status": a["status"]}
        if payload_hash(args) != a["payload_hash"]:
            c.execute("UPDATE approvals SET status='FAILED', executed_at=now(), comment='승인 대상과 실행 인자가 다름' "
                      "WHERE approval_id=%s", (a["approval_id"],))
            return {"executed": False, "error": "PAYLOAD_MISMATCH"}
        # 사건 단위 잠금(events.register와 같은 키): 재확인과 Outbox 기록 사이에 새 버전이 끼어들지 못한다.
        c.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (f"event|{a['event_id']}",))
        change = latest_received_change(c, a)            # 실행 직전 재확인(승인 뒤 도착한 정정·해결 공지)
        if change:
            c.execute("UPDATE approvals SET status='SUPERSEDED', closed_reason=%s, superseded_by_version=%s, "
                      "comment=%s WHERE approval_id=%s AND status='APPROVED'",
                      (change["reason"], change["version"],
                       f"승인 후 실행 직전에 v{change['version']}({change['reason']})이 확인되어 발송하지 않음",
                       a["approval_id"]))
            return {"executed": False, "error": "STALE_AT_EXECUTION", "reason": change["reason"],
                    "new_version": change["version"]}
        outbox_id = str(uuid.uuid4())
        record = {"outbox_id": outbox_id, "approval_id": str(a["approval_id"]), "run_id": str(run_id),
                  "user_id": a["user_id"], "channel": args["channel"], "subject": args["subject"],
                  "message": args["message"], "mock": True, "created_at": datetime.now(timezone.utc).isoformat()}
        c.execute("""INSERT INTO outbox (outbox_id, approval_id, run_id, user_id, channel, payload)
                     VALUES (%s,%s,%s,%s,%s,%s)""",
                  (outbox_id, a["approval_id"], run_id, a["user_id"], args["channel"], db.json_param(record)))
        c.execute("UPDATE approvals SET status='EXECUTED', executed_at=now() WHERE approval_id=%s AND status='APPROVED'",
                  (a["approval_id"],))
    folder = s.outbox_dir / a["user_id"]
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{outbox_id}.json").write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"executed": True, "outbox_id": outbox_id, "channel": args["channel"], "mock": True}
