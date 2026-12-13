"""이벤트 재생 CLI: 이벤트 JSON 파일을 담당자에게 '도착'시킨다(사용자 질문 없이 처리 시작 = Event-driven).

    python -m app.cli.replay --user u-construction --event E01_scaffold_fall_v1.json [--approve|--reject]
    python -m app.cli.replay --user u-construction --all            # data/events/replay_order.json 순서
    python -m app.cli.replay --offline --all --approve              # 키 없이: 대본 모델 + 합성 코퍼스(격리 DB *_offline)

기본은 실제 LLM이다(비용 발생). --offline은 외부 호출이 없고, 이벤트별 정해진 대본으로 움직인다(판단 품질 시연 아님).
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time

from app import db, runs
from app.config import DATA_DIR, OUTPUTS_DIR, configure_tracing_env, get_settings
from app.events import load_event_file

EVENTS = DATA_DIR / "events"
# 오프라인 대본(demo)에서 기대하는 결과(u-construction, replay_order 순서로 처음부터 재생할 때)
OFFLINE_EXPECTED = {
    "E01_scaffold_fall_v1.json": ("agent", "ACTION"),
    "E03_scaffold_fall_duplicate_post.json": ("deterministic", "SILENT"),
    "E04_deckplate_resolved.json": ("deterministic", "SILENT"),
    "E08_scaffold_fall_v2_material_correction.json": ("agent", "ACTION"),
    "E09_scaffold_fall_v3_nonmaterial.json": ("deterministic", "SILENT"),
    "E02_food_mixer_unrelated.json": ("agent", "SILENT"),
    "E06_unknown_injury_missing_info.json": ("agent", "HOLD"),
    "E05_rack_collapse_weak_evidence.json": ("agent", "HOLD"),
}


def use_offline() -> None:
    """이 프로세스를 오프라인 모드로 바꾼다: 격리 DB(<메인>_offline), 대본 모델, 키워드 검색, Trace 끔."""
    os.environ.update({"SS01_DATABASE_SUFFIX": "_offline", "SS01_AGENT_MODE": "fixture",
                       "SS01_LANGSMITH_TRACING": "false", "LANGSMITH_TRACING": "false",
                       "SS01_WORKSPACE_ROOT": str(OUTPUTS_DIR / "offline" / "workspaces"),
                       "SS01_OUTBOX_DIR": str(OUTPUTS_DIR / "offline" / "outbox")})
    os.environ.pop("SS01_DATABASE_NAME", None)
    get_settings.cache_clear()
    db.close_pool()
    from app.agents import offline
    from app.cli.prepare_db import prepare
    prepare(fixture_corpus=True)
    offline.enable(get_settings().fixture_script)


def summarize(run_id: str) -> dict:
    r = db.fetch_one("""SELECT run_id, user_id, event_id, event_version, status, path, decision, reason_code,
                               decision_json->>'reason_summary' AS reason_summary, usage, error, todos,
                               extract(epoch FROM finished_at - started_at) AS seconds FROM runs WHERE run_id=%s""", (run_id,))
    a = db.fetch_one("SELECT approval_id, status FROM approvals WHERE run_id=%s", (run_id,))
    ev = db.fetch_all("SELECT type, count(*) AS n FROM run_events WHERE run_id=%s GROUP BY type ORDER BY type", (run_id,))
    rep = db.fetch_one("SELECT validation FROM reports WHERE run_id=%s", (run_id,))
    return {**{k: (str(v) if k == "run_id" else v) for k, v in r.items()}, "approval": a,
            "event_counts": {e["type"]: e["n"] for e in ev}, "report_validation": rep["validation"] if rep else None}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--user", default="u-construction")
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--event")
    g.add_argument("--all", action="store_true")
    ap.add_argument("--approve", action="store_true")
    ap.add_argument("--reject", action="store_true")
    ap.add_argument("--offline", action="store_true", help="외부 API 없이 대본 모델·합성 코퍼스·격리 DB로 실행")
    ap.add_argument("--json", action="store_true", help="요약 표 대신 전체 JSON 출력")
    a = ap.parse_args()
    if a.offline:
        use_offline()
    elif not get_settings().live_ready:
        print("REPLAY: FAIL — Live 실행에는 OPENAI_API_KEY·CHAT_MODEL·임베딩 모델 설정이 필요합니다. 키가 없으면 -Offline을 쓰세요.")
        return 1
    configure_tracing_env()
    db.migrate()
    files = [a.event] if a.event else json.loads((EVENTS / "replay_order.json").read_text(encoding="utf-8"))["order"]
    out, problems = [], []
    for name in files:
        t0 = time.perf_counter()
        res = runs.submit_event(a.user, load_event_file(EVENTS / name), source_file=name, run_async=False)
        run_id = res["run_id"]
        appr = db.fetch_one("SELECT approval_id, status FROM approvals WHERE run_id=%s", (run_id,))
        if appr and appr["status"] == "PENDING_APPROVAL" and (a.approve or a.reject):
            runs.decide_and_resume(str(appr["approval_id"]), a.user, approve=a.approve, run_async=False)
        s = summarize(run_id)
        s["file"], s["wall_s"], s["submit"] = name, round(time.perf_counter() - t0, 2), res
        out.append(s)
        if s["status"] == "FAILED":
            problems.append(f"{name}: FAILED {((s.get('error') or {}).get('message') or '')[:160]}")
        elif a.offline and name in OFFLINE_EXPECTED and res.get("path") != "existing":
            exp = OFFLINE_EXPECTED[name]
            if (s["path"], s["decision"]) != exp:
                problems.append(f"{name}: 기대 {exp}, 실제 ({s['path']}, {s['decision']})")
    if a.json:
        print(json.dumps(out, ensure_ascii=False, indent=1, default=str))
    else:
        print(f"{'이벤트 파일':<46} {'경로':<14} {'판단':<7} {'사유 코드':<26} {'상태':<17} {'승인':<17} {'초':>6}")
        for s in out:
            appr = (s.get("approval") or {}).get("status") or "-"
            print(f"{s['file']:<46} {s['path']:<14} {s['decision'] or '-':<7} {s['reason_code'] or '-':<26} "
                  f"{s['status']:<17} {appr:<17} {s['wall_s']:>6}")
            if s["path"] == "existing" or (s.get("submit") or {}).get("path") == "existing":
                print("    (이미 처리한 같은 버전 → 새 실행 없음. 처음부터 다시 보려면 -Reset)")
    for p in problems:
        print("  문제:", p)
    mode = "오프라인 대본(실제 판단 아님)" if a.offline else "Live LLM"
    print(f"REPLAY: {'PASS' if not problems else 'FAIL'} — {len(out)}건, 모드 {mode}, 사용자 {a.user}")
    runs.shutdown()
    return 0 if not problems else 1


if __name__ == "__main__":
    sys.exit(main())
