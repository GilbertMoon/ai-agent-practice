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
                       "SS01_OUTBOX_DIR": str(OUTPUTS_DIR / "offline" / "outbox"),
                       "SS01_NOTIFICATIONS_DIR": str(OUTPUTS_DIR / "offline" / "notifications")})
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


# 종료 코드: 0 = 새 실행 성공 또는 모두 이미 정상 처리됨(멱등) / 1 = 실패·복구 필요 / 2 = 색인 미준비(모델 호출 전 중단)
#            3 = 다른 프로세스에서 아직 실행 중(새 실행 없음, 잠시 뒤 확인)
EXIT_OK, EXIT_FAIL, EXIT_INDEX, EXIT_IN_PROGRESS = 0, 1, 2, 3
EXISTING_OK = {"EXISTING_COMPLETED", "EXISTING_WAITING_APPROVAL"}
EXISTING_BUSY = {"EXISTING_IN_PROGRESS", "EXISTING_RESUMING"}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--user", default="u-construction")
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--event")
    g.add_argument("--all", action="store_true")
    ap.add_argument("--approve", action="store_true")
    ap.add_argument("--reject", action="store_true")
    ap.add_argument("--retry-failed", action="store_true",
                    help="같은 버전의 실패(FAILED·중단) 실행을 새 실행으로 다시 시도(실패 기록은 남김, Live 비용 발생)")
    ap.add_argument("--renew", action="store_true",
                    help="승인 요청이 만료된 같은 버전을 새 사례로 다시 분석(만료 기록은 남김, Live 비용 발생)")
    ap.add_argument("--offline", action="store_true", help="외부 API 없이 대본 모델·합성 코퍼스·격리 DB로 실행")
    ap.add_argument("--json", action="store_true", help="요약 표 대신 전체 JSON 출력")
    a = ap.parse_args()
    if a.offline:
        use_offline()
    elif not get_settings().live_ready:
        print("REPLAY: FAIL — Live 실행에는 OPENAI_API_KEY·CHAT_MODEL·임베딩 모델 설정이 필요합니다. 키가 없으면 -Offline을 쓰세요.")
        return EXIT_FAIL
    configure_tracing_env()
    db.migrate()
    if not a.offline:
        from app.readiness import describe, index_status
        st = index_status()
        if not st["ready"]:
            print(f"REPLAY: INDEX_NOT_READY — {describe(st)}")
            print("  모델을 호출하지 않았습니다(비용 0). 색인을 마친 뒤 같은 명령을 다시 실행하세요.")
            return EXIT_INDEX
    files = [a.event] if a.event else json.loads((EVENTS / "replay_order.json").read_text(encoding="utf-8"))["order"]
    out, problems, notes = [], [], []
    created = busy = decided_n = 0
    for name in files:
        t0 = time.perf_counter()
        try:
            res = runs.submit_event(a.user, load_event_file(EVENTS / name), source_file=name, run_async=False,
                                    retry_failed=a.retry_failed, renew_expired=a.renew)
        except runs.IndexNotReady as exc:
            print(f"REPLAY: INDEX_NOT_READY — {exc}")
            runs.shutdown()
            return EXIT_INDEX
        run_id = res["run_id"]
        appr = db.fetch_one("SELECT approval_id, status FROM approvals WHERE run_id=%s", (run_id,))
        decided = False
        if appr and appr["status"] == "PENDING_APPROVAL" and (a.approve or a.reject):
            runs.decide_and_resume(str(appr["approval_id"]), a.user, approve=a.approve, run_async=False)
            decided = True
        s = summarize(run_id)
        s["file"], s["wall_s"], s["submit"] = name, round(time.perf_counter() - t0, 2), res
        s["outcome"] = res.get("outcome") or ("NEW_" + (s["status"] or "UNKNOWN"))
        if decided and not res.get("created"):
            # 기존 승인 대기 건을 이번 명령으로 승인·거절했다 → 재개 뒤 실제 상태로 판정한다
            s["outcome"] = "DECIDED_" + (s["status"] or "UNKNOWN")
            res = {**res, "outcome": s["outcome"], "message": f"기존 승인 대기 건을 {'승인' if a.approve else '거절'}하고 재개했습니다."}
            if s["status"] == "COMPLETED":
                decided_n += 1
                notes.append(f"{name}: {res['message']}")
                out.append(s)
                continue
            problems.append(f"{name}: 재개 후 상태 {s['status']} {((s.get('error') or {}).get('message') or '')[:160]}")
            out.append(s)
            continue
        out.append(s)
        if res.get("created"):
            created += 1
            if s["status"] == "FAILED":
                problems.append(f"{name}: 새 실행 FAILED {((s.get('error') or {}).get('message') or '')[:160]}")
            elif a.offline and name in OFFLINE_EXPECTED:
                exp = OFFLINE_EXPECTED[name]
                if (s["path"], s["decision"]) != exp:
                    problems.append(f"{name}: 기대 {exp}, 실제 ({s['path']}, {s['decision']})")
        elif s["outcome"] in EXISTING_BUSY:
            busy += 1
            notes.append(f"{name}: {res.get('message')}")
        elif s["outcome"] not in EXISTING_OK:
            problems.append(f"{name}: {s['outcome']} — {res.get('message')}")
        else:
            notes.append(f"{name}: {res.get('message')}")
    if a.json:
        print(json.dumps(out, ensure_ascii=False, indent=1, default=str))
    else:
        print(f"{'이벤트 파일':<46} {'결과':<26} {'판단':<7} {'사유 코드':<26} {'상태':<17} {'승인':<17} {'초':>6}")
        for s in out:
            appr = (s.get("approval") or {}).get("status") or "-"
            print(f"{s['file']:<46} {s['outcome']:<26} {s['decision'] or '-':<7} {s['reason_code'] or '-':<26} "
                  f"{s['status']:<17} {appr:<17} {s['wall_s']:>6}")
    for n in notes:
        print("  안내:", n)
    for p in problems:
        print("  문제:", p)
    mode = "오프라인 대본(실제 판단 아님)" if a.offline else "Live LLM"
    extra = f", 기존 승인 대기 결정 {decided_n}건" if decided_n else ""
    tail = f"{len(out)}건(새 실행 {created}건{extra}), 모드 {mode}, 사용자 {a.user}"
    runs.shutdown()
    if problems:
        print(f"REPLAY: FAIL — {tail}")
        if any(("FAILED" in p or "INTERRUPTED" in p) and "AFTER_SEND" not in p for p in problems):
            print("  복구: 원인을 고친 뒤 같은 명령에 -RetryFailed 를 붙이세요(초기화 불필요, 기존 승인·발송 기록 유지).")
        return EXIT_FAIL
    if busy:
        print(f"REPLAY: IN_PROGRESS — {tail}. 다른 프로세스가 처리 중입니다. 끝난 뒤 같은 명령으로 확인하세요.")
        return EXIT_IN_PROGRESS
    if created == 0 and decided_n == 0:
        print(f"REPLAY: EXISTING — {tail}. 새 실행 없이 이전 정상 결과를 보여 주었습니다(멱등)."
              + (" 처음부터 다시 보려면 -Reset" if a.offline else ""))
        return EXIT_OK
    print(f"REPLAY: PASS — {tail}")
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
