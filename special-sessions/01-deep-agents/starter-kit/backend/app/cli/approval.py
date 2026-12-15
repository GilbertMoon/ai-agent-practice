"""(선택 확장) 승인 요청 확인 도구 — 상태를 바꾸지 않는 조회와 알림 재전송.

    python -m app.cli.approval list    --user u-construction
    python -m app.cli.approval check   --user u-construction --ref R-1A2B3C [--at 2026-12-15T09:00:00+09:00]
    python -m app.cli.approval notify-retry --user u-construction --ref R-1A2B3C [--confirm-unknown]

check: 지정한 시각(없으면 DB 서버 시각)에 승인할 수 있는지 서버 규칙(만료·최신 정정·해결 공지)으로 확인만 한다.
       승인·거절·발송은 하지 않는다(실습: 만료 직전·정각·직후를 같은 요청으로 비교).
"""
from __future__ import annotations

import argparse
import sys
from datetime import datetime

from app import approvals, db, notify, runs
from app.config import get_settings


def _find(user: str, ref: str) -> str | None:
    rows = db.fetch_all("SELECT approval_id FROM approvals WHERE user_id=%s AND "
                        "upper(replace(approval_id::text,'-','')) LIKE %s", (user, ref.upper().removeprefix("R-") + "%"))
    return str(rows[0]["approval_id"]) if len(rows) == 1 else None


def main() -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("list", "check", "notify-retry"):
        p = sub.add_parser(name)
        p.add_argument("--user", default="u-construction")
        if name != "list":
            p.add_argument("--ref", required=True, help="요청 번호 R-XXXXXX(화면·알림에 표시)")
        if name == "check":
            p.add_argument("--at", help="기준 시각(ISO 8601, 예: 2026-12-15T09:00:00+09:00). 없으면 DB 서버 시각")
        if name == "notify-retry":
            p.add_argument("--confirm-unknown", action="store_true", help="결과 불명(UNKNOWN)을 채널에서 확인한 뒤 다시 보낼 때")
    a = ap.parse_args()
    db.migrate()
    if a.cmd == "list":
        expired = runs.expire_due_approvals()
        rows = db.fetch_all("""SELECT a.approval_id, a.event_id, a.event_version, a.status, a.created_at, a.expires_at,
                                      a.closed_reason, n.status AS notify FROM approvals a
                               LEFT JOIN notifications n USING (approval_id) WHERE a.user_id=%s ORDER BY a.created_at""",
                            (a.user,))
        print(f"{'요청':<10} {'사건':<22} {'상태':<17} {'만료 시각':<26} {'종료 사유':<16} 알림")
        for r in rows:
            print(f"{approvals.request_ref(str(r['approval_id'])):<10} {r['event_id'] + ' v' + str(r['event_version']):<22} "
                  f"{r['status']:<17} {str(r['expires_at'] or '-'):<26} {r['closed_reason'] or '-':<16} {r['notify'] or '-'}")
        from app.config import _load_env, notify_mode_check
        note = notify_mode_check(_load_env().get("SS01_NOTIFY_MODE"))[1]
        if note:
            print(f"주의: SS01_NOTIFY_MODE: {note}")
        print(f"APPROVAL: PASS — {len(rows)}건(이번 조회에서 만료 처리 {expired}건), 알림 모드 {get_settings().notify_mode}")
        return 0
    aid = _find(a.user, a.ref)
    if not aid:
        print(f"APPROVAL: FAIL — {a.user} 계정에서 요청 번호 {a.ref}를 찾을 수 없습니다(다른 사용자의 요청은 보이지 않습니다).")
        return 1
    if a.cmd == "check":
        at = datetime.fromisoformat(a.at) if a.at else None
        if at is not None and at.tzinfo is None:
            print("APPROVAL: FAIL — --at에는 시간대를 붙이세요(예: +09:00).")
            return 1
        v = approvals.validity(aid, a.user, at=at)
        print(f"요청 {a.ref} · 현재 상태 {v['status']} · 만료 시각 {v['expires_at']} · 기준 시각 {a.at or 'DB 서버 시각'}")
        print(f"판정: {v['code']} — {v['message']}")
        print(f"APPROVAL: {'APPROVABLE' if v['ok'] else 'NOT_APPROVABLE'} — 조회만 했습니다(상태 변경·발송 없음).")
        return 0
    r = notify.retry(aid, a.user, a.confirm_unknown)
    print(f"APPROVAL: {'PASS' if r.get('status') in ('SENT', 'PREVIEW') else 'FAIL'} — 알림 상태 {r.get('status')} "
          f"{r.get('error') or ''}(승인 상태는 바뀌지 않습니다)")
    return 0 if r.get("status") in ("SENT", "PREVIEW") else 1


if __name__ == "__main__":
    sys.exit(main())
