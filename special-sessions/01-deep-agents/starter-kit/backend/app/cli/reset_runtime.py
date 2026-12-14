"""데모 초기화: SS01 전용 스키마의 '실행 데이터'만 비운다(코퍼스·임베딩·프로필은 유지). 다른 스키마는 건드리지 않는다.

    python -m app.cli.reset_runtime --yes
"""
from __future__ import annotations

import argparse
import shutil
import sys

from app import db
from app.config import OUTPUTS_DIR, get_settings

RUNTIME_TABLES = ("outbox", "notifications", "approvals", "reports", "evidence", "run_events", "user_event_state", "runs", "events")
FEED_TABLES = ("feed_items", "feed_sources")


def reset() -> dict:
    s = get_settings()
    counts = {}
    with db.transaction() as c:
        for t in RUNTIME_TABLES:   # 고정 목록(사용자 입력 아님)
            counts[t] = c.execute(f"DELETE FROM {s.schema}.{t}").rowcount
        # (선택 심화) 외부 공지 수집 상태: 이벤트를 비우면 수집 기준선도 함께 비워야 다음 수집이 처음부터 다시 맞는다.
        for t in FEED_TABLES:
            if c.execute("SELECT to_regclass(%s) AS r", (f"{s.schema}.{t}",)).fetchone()["r"]:
                counts[t] = c.execute(f"DELETE FROM {s.schema}.{t}").rowcount
        for t in ("checkpoint_writes", "checkpoint_blobs", "checkpoints"):
            exists = c.execute("SELECT to_regclass(%s) AS r", (f"ss01_checkpoints.{t}",)).fetchone()["r"]
            if exists:
                counts[f"ss01_checkpoints.{t}"] = c.execute(f"DELETE FROM ss01_checkpoints.{t}").rowcount
    # 파일 삭제는 starter-kit/outputs 아래의 하위 폴더일 때만 한다. 설정으로 다른 경로를 가리키면
    # 지우지 않고 건너뛴다(잘못된 설정으로 엉뚱한 폴더를 지우는 사고 방지).
    root = OUTPUTS_DIR.resolve()
    for d in (s.workspace_root, s.outbox_dir, s.notifications_dir):
        if not d.exists():
            continue
        rd = d.resolve()
        if rd != root and rd.is_relative_to(root) and not d.is_symlink():
            shutil.rmtree(rd)
        else:
            counts[f"skipped_dir:{d.name}"] = "outputs/ 밖이라 지우지 않음"
    return counts


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--yes", action="store_true", help="확인 없이 실행")
    a = ap.parse_args()
    if not a.yes:
        print("--yes 없이 실행하지 않습니다.")
        return 2
    print(reset())
    return 0


if __name__ == "__main__":
    sys.exit(main())
