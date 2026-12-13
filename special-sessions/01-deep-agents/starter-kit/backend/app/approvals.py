"""승인(Human-in-the-Loop) 상태 전이와 Mock Outbox.

상태: PENDING_APPROVAL → APPROVED → EXECUTED | FAILED
                       → REJECTED
                       → SUPERSEDED (같은 event_id의 더 새 버전 도착 시)
- 전이는 조건부 UPDATE(… WHERE status = 이전상태)로만 한다 → 중복 승인·경합 시 1건만 성공.
- Mock Outbox 기록은 approvals.status='APPROVED' 이고 실행 인자 해시가 승인 대상과 같을 때만 허용한다.
  outbox.approval_id UNIQUE → 같은 승인으로 두 번 기록 불가.
- 실제 이메일·Slack·SMS는 호출하지 않는다. outputs/outbox/<user_id>/<outbox_id>.json 파일과 DB 행만 남긴다.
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


def create_pending(conn, run: dict, action_name: str, args: dict) -> str:
    approval_id = str(uuid.uuid4())
    conn.execute("""INSERT INTO approvals (approval_id, run_id, user_id, event_id, event_version, action_name,
                                           action_args, payload_hash, status)
                    VALUES (%s,%s,%s,%s,%s,%s,%s,%s,'PENDING_APPROVAL')""",
                 (approval_id, run["run_id"], run["user_id"], run["event_id"], run["event_version"], action_name,
                  db.json_param(args), payload_hash(args)))
    return approval_id


def _close_runs(conn, run_ids: list) -> None:
    """무효화된 승인의 실행은 승인 대기에서 완료로 닫는다(D04 상태도: WAITING_APPROVAL → COMPLETED)."""
    if run_ids:
        conn.execute("UPDATE runs SET status='COMPLETED', finished_at=now() "
                     "WHERE run_id = ANY(%s::uuid[]) AND status='WAITING_APPROVAL'", ([str(r) for r in run_ids],))


def supersede_older(conn, user_id: str, event_id: str, new_version: int) -> list[str]:
    """이 사용자에게 같은 event_id의 실질적으로 새 버전이 Agent 경로로 들어올 때 호출된다(사용자별).
    무효화된 승인의 run_id 목록을 돌려준다(호출자가 커밋 후 이벤트·보고서를 갱신)."""
    rows = conn.execute("""UPDATE approvals SET status='SUPERSEDED', decided_at=now(),
                                  comment='같은 이벤트의 새 버전 도착으로 무효화'
                           WHERE user_id=%s AND event_id=%s AND event_version < %s
                             AND status IN ('PENDING_APPROVAL') RETURNING run_id""",
                        (user_id, event_id, new_version)).fetchall()
    run_ids = [str(r["run_id"]) for r in rows]
    _close_runs(conn, run_ids)
    return run_ids


def newer_agent_version(conn, user_id: str, event_id: str, version: int) -> int | None:
    """이 사용자에게 같은 event_id의 더 새 버전이 Agent 경로(=실질 변경)로 처리·대기 중이면 그 버전.
    비실질 변경(결정론 SILENT)이나 다른 사용자가 등록만 한 버전은 승인을 무효화하지 않는다."""
    row = conn.execute("""SELECT max(event_version) AS v FROM runs
                          WHERE user_id=%s AND event_id=%s AND path='agent' AND event_version > %s""",
                       (user_id, event_id, version)).fetchone()
    return row["v"] if row else None


def decide(approval_id: str, user_id: str, approve: bool, comment: str | None = None) -> dict:
    """승인/거절. 같은 승인 건에 대한 두 번째 결정은 409 성격의 ApprovalError.
    승인 상태와 실행 상태(WAITING_APPROVAL → RUNNING)를 한 트랜잭션에서 바꾼다(중간 중단 시 복구 가능)."""
    stale: int | None = None
    with db.transaction() as c:
        a = c.execute("SELECT * FROM approvals WHERE approval_id=%s AND user_id=%s FOR UPDATE",
                      (approval_id, user_id)).fetchone()
        if not a:
            raise ApprovalError("NOT_FOUND")
        if a["status"] != "PENDING_APPROVAL":
            raise ApprovalError("ALREADY_DECIDED", f"현재 상태 {a['status']}에서는 결정할 수 없습니다.")
        run = c.execute("SELECT status FROM runs WHERE run_id=%s FOR UPDATE", (a["run_id"],)).fetchone()
        if not run or run["status"] != "WAITING_APPROVAL":
            raise ApprovalError("RUN_NOT_WAITING", "실행이 승인 대기 상태가 아니어서 결정할 수 없습니다.")
        newer = newer_agent_version(c, user_id, a["event_id"], a["event_version"])
        if newer:
            # 제출 시점 무효화(supersede_older)를 놓친 경우의 안전장치. 무효화는 커밋하고 예외는 트랜잭션 밖에서 던진다.
            c.execute("UPDATE approvals SET status='SUPERSEDED', decided_at=now(), comment=%s WHERE approval_id=%s",
                      (f"v{newer}이 도착해 v{a['event_version']} 승인 대상이 무효화됨", approval_id))
            _close_runs(c, [a["run_id"]])
            stale = newer
        else:
            new_status = "APPROVED" if approve else "REJECTED"
            c.execute("UPDATE approvals SET status=%s, decided_at=now(), comment=%s "
                      "WHERE approval_id=%s AND status='PENDING_APPROVAL'", (new_status, comment, approval_id))
            c.execute("UPDATE runs SET status='RUNNING' WHERE run_id=%s AND status='WAITING_APPROVAL'", (a["run_id"],))
            a = dict(a, status=new_status)
    if stale is not None:
        err = ApprovalError("STALE_VERSION", f"이벤트가 v{stale}로 갱신되어 이 승인 요청은 무효입니다.")
        err.run_id = str(a["run_id"])
        err.new_version = stale
        raise err
    return a


def execute_review_request(run_id: str, args: dict) -> dict:
    """send_review_request Tool의 실제 실행부. 승인·인자 일치를 서버가 결정론적으로 확인한다."""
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
