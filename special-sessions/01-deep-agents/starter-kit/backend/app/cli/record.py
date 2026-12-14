"""(선택 확장) RAG 품질 기록표 1행 만들기 — 앱(DB)에 남은 값을 모으고, 학생이 판정할 칸은 비워 둔다.

    python -m app.cli.record run --user u-construction --latest            # 내 최근 Agent 실행
    python -m app.cli.record run --user u-construction --run-id <run_id> --practice 14 --question-id Q01
    python -m app.cli.record template                                       # 빈 기록표(CSV) 만들기

값의 출처를 구분한다
- [앱 기록] DB의 runs.usage·trace·evidence·approvals·outbox(이 도구가 채움)
- [LangSmith] Trace 화면에서 읽는 값(최상위 실행·하위 실행 시간, 제공되는 경우 비용) — 이 도구는 Trace ID만 알려 준다
- [학생 판정] 기대 근거 적중, 주장·인용 판정, 실패 단계, 변경 변수 — 비워 둔다(N/A 아님)
없는 값은 0이 아니라 'N/A(사유)'로 적는다. 최상위 합계와 하위 호출을 중복 합산하지 않는다(단계별 합만 더한다).
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

from app import db
from app.config import OUTPUTS_DIR
from app.pricing import estimate

COLUMNS = ["실습·질문 ID", "실행 별칭·버전", "기대 근거", "실제 Top 3·최초 적중 순위", "주장·인용 판정",
           "모델/도구 횟수", "입력/출력 토큰", "처리 ms·비용", "실패 단계", "변경 변수·재검증"]
DETAIL = ["run_id", "thread_id", "langsmith_root_run_ids", "decision", "reason_code", "cited_ids", "approval_status",
          "outbox_count", "notification_status", "models", "subagent_calls", "search_calls", "cost_estimate"]
SHEET = OUTPUTS_DIR / "records" / "quality_sheet.csv"


def _sum_phases(usage: dict) -> dict:
    tot = {"model_calls": 0, "tool_calls": 0, "search_calls": 0, "subagent_calls": 0, "input_tokens": 0,
           "output_tokens": 0, "elapsed_s": 0.0, "by_model": {}}
    for phase in ("initial", "nudge", "policy_reject", "resume"):
        s = usage.get(phase)
        if not isinstance(s, dict):
            continue
        for k in ("model_calls", "tool_calls", "search_calls", "subagent_calls", "input_tokens", "output_tokens"):
            tot[k] += int(s.get(k) or 0)
        tot["elapsed_s"] += float(s.get("elapsed_s") or 0)
        for m, u in (s.get("by_model") or {}).items():
            acc = tot["by_model"].setdefault(m, {"calls": 0, "input_tokens": 0, "output_tokens": 0})
            for k in acc:
                acc[k] += int(u.get(k) or 0)
    return tot


def build_row(run_id: str, practice: str, question_id: str) -> dict:
    run = db.fetch_one("SELECT * FROM runs WHERE run_id=%s", (run_id,))
    if not run:
        raise SystemExit(f"RECORD: FAIL — 실행 {run_id}를 찾을 수 없습니다.")
    usage, trace = run.get("usage") or {}, run.get("trace") or {}
    tot = _sum_phases(usage)
    ev = db.fetch_all("""SELECT e.rank, e.chunk_id, e.score, c.document_id, c.page FROM evidence e JOIN chunks c USING (chunk_id)
                         WHERE e.run_id=%s ORDER BY e.rank, e.score DESC LIMIT 3""", (run_id,))
    appr = db.fetch_one("SELECT approval_id, status FROM approvals WHERE run_id=%s", (run_id,))
    outbox = db.fetch_one("SELECT count(*) AS n FROM outbox WHERE run_id=%s", (run_id,))["n"]
    notif = db.fetch_one("SELECT status FROM notifications WHERE approval_id=%s", (appr["approval_id"],)) if appr else None
    cost = estimate(tot["by_model"])
    roots = {k: v for k, v in trace.items() if k.endswith("_root_run_id")}
    mode = usage.get("agent_mode") or run["path"]
    top3 = ", ".join(f"{r['document_id']} {r['page']}쪽({float(r['score']):.2f})" for r in ev) or "N/A(검색 기록 없음)"
    row = {
        "실습·질문 ID": f"{practice}·{question_id}",
        "실행 별칭·버전": f"{run['event_id']} v{run['event_version']}·{mode}",
        "기대 근거": "",
        "실제 Top 3·최초 적중 순위": top3 + " · 최초 적중: (학생 판정)",
        "주장·인용 판정": "",
        "모델/도구 횟수": f"{tot['model_calls']}/{tot['tool_calls']}" if usage else "N/A(사용량 기록 없음)",
        "입력/출력 토큰": f"{tot['input_tokens']}/{tot['output_tokens']}" if usage else "N/A(사용량 기록 없음)",
        "처리 ms·비용": (f"{round(tot['elapsed_s'] * 1000)}·"
                     + (f"${cost['total_usd']}(추정)" if cost["total_usd"] != "N/A" else
                        f"N/A(단가 미등록 모델 {cost['unknown_models']})" if tot["by_model"] else "N/A(모델별 기록 없음)")),
        "실패 단계": "",
        "변경 변수·재검증": "",
    }
    detail = {"run_id": str(run_id), "thread_id": run.get("thread_id"), "langsmith_root_run_ids": roots or "N/A(추적 기록 없음)",
              "langsmith_project": trace.get("langsmith_project") if trace.get("langsmith_enabled") else "N/A(추적 꺼짐)",
              "decision": run["decision"], "reason_code": run["reason_code"],
              "cited_ids": (run.get("decision_json") or {}).get("evidence_ids") or [],
              "approval_status": appr["status"] if appr else "N/A(승인 요청 없음)", "outbox_count": outbox,
              "notification_status": notif["status"] if notif else "N/A", "models": usage.get("role_models") or usage.get("model"),
              "subagent_calls": tot["subagent_calls"], "search_calls": tot["search_calls"], "cost_estimate": cost,
              "sources": {"앱 기록": "모델/도구 횟수, 토큰, 처리 ms, Top 3, 판단, 인용, 승인·Outbox·알림",
                          "LangSmith": "최상위·하위 실행별 시간·오류(Trace ID로 찾기), 제공되는 경우 비용",
                          "학생 판정": "기대 근거, 최초 적중 순위, 주장·인용 판정, 실패 단계, 변경 변수"}}
    return {"row": row, "detail": detail}


def main() -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--user", default="u-construction")
    g = r.add_mutually_exclusive_group(required=True)
    g.add_argument("--run-id")
    g.add_argument("--latest", action="store_true")
    r.add_argument("--practice", default="N/A", help="실습 번호(예: 8, 14, 19, 20)")
    r.add_argument("--question-id", default="Q01")
    r.add_argument("--sheet", default=str(SHEET))
    sub.add_parser("template").add_argument("--sheet", default=str(SHEET))
    a = ap.parse_args()
    sheet = Path(a.sheet)
    sheet.parent.mkdir(parents=True, exist_ok=True)
    if a.cmd == "template":
        if not sheet.exists():
            with sheet.open("w", encoding="utf-8-sig", newline="") as f:
                csv.writer(f).writerow(COLUMNS + DETAIL)
        print(f"RECORD: PASS — 기록표 {sheet}")
        return 0
    try:
        run_id = a.run_id
        if a.latest:
            row = db.fetch_one("SELECT run_id FROM runs WHERE user_id=%s AND path='agent' ORDER BY created_at DESC LIMIT 1",
                               (a.user,))
            if not row:
                print("RECORD: FAIL — Agent 실행 기록이 없습니다.")
                return 1
            run_id = str(row["run_id"])
        else:
            own = db.fetch_one("SELECT 1 FROM runs WHERE run_id=%s::uuid AND user_id=%s", (run_id, a.user))
            if not own:
                print("RECORD: FAIL — 이 사용자의 실행이 아닙니다.")
                return 1
        out = build_row(run_id, a.practice, a.question_id)
    finally:
        db.close_pool()
    new = not sheet.exists()
    with sheet.open("a", encoding="utf-8-sig" if new else "utf-8", newline="") as f:
        w = csv.writer(f)
        if new:
            w.writerow(COLUMNS + DETAIL)
        w.writerow([out["row"][c] for c in COLUMNS] +
                   [json.dumps(out["detail"].get(c), ensure_ascii=False, default=str) for c in DETAIL])
    for c in COLUMNS:
        print(f"  {c}: {out['row'][c] or '(학생 작성)'}")
    print(f"  LangSmith에서 찾기: {out['detail']['langsmith_root_run_ids']} / thread_id {out['detail']['thread_id']}")
    print(f"RECORD: PASS — {sheet}에 1행 추가(빈 칸은 학생이 판정해 채움)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
