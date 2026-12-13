"""승인 대기 건을 승인/거절하고 Agent를 재개한다(다른 프로세스에서 실행해도 PostgresSaver로 재개).

    python -m app.cli.decide --user u-construction --approval <approval_id> --approve
    python -m app.cli.decide --user u-construction --latest --reject --comment "현장 확인 후 재검토"
"""
from __future__ import annotations

import argparse
import json
import sys

from app import db, runs
from app.approvals import ApprovalError
from app.cli.replay import summarize
from app.config import configure_tracing_env


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--user", required=True)
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--approval")
    g.add_argument("--latest", action="store_true")
    d = ap.add_mutually_exclusive_group(required=True)
    d.add_argument("--approve", action="store_true")
    d.add_argument("--reject", action="store_true")
    ap.add_argument("--comment")
    a = ap.parse_args()
    configure_tracing_env()
    approval_id = a.approval
    if a.latest:
        row = db.fetch_one("SELECT approval_id FROM approvals WHERE user_id=%s AND status='PENDING_APPROVAL' "
                           "ORDER BY created_at DESC LIMIT 1", (a.user,))
        if not row:
            print(json.dumps({"error": "NO_PENDING_APPROVAL"}))
            return 1
        approval_id = str(row["approval_id"])
    try:
        res = runs.decide_and_resume(approval_id, a.user, approve=a.approve, comment=a.comment, run_async=False)
    except ApprovalError as exc:
        print(json.dumps({"error": exc.code, "message": str(exc)}, ensure_ascii=False))
        return 1
    print(json.dumps(summarize(res["run_id"]), ensure_ascii=False, indent=1, default=str))
    runs.shutdown()
    return 0


if __name__ == "__main__":
    sys.exit(main())
