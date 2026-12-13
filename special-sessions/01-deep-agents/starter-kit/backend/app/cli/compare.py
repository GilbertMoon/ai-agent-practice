"""4교시 결과 분석: 같은 이벤트·같은 사용자에 대해 Deep Agent 실행 기록과 Single-call 비교군(baseline)을 나란히 본다.

    python -m app.cli.compare --user u-construction --event E01_scaffold_fall_v1.json

- Deep Agent 쪽: 먼저 .\\scripts\\replay-event.ps1 로 Live 실행한 기록(DB)을 읽는다(새로 실행하지 않음).
- Single-call 쪽: 같은 판단 기준·같은 검색기·같은 서버 검증으로 '검색 1회 + 모델 1회'를 지금 실행한다(Live, 비용 발생).
"""
from __future__ import annotations

import argparse
import sys

from app import baseline, db
from app.config import DATA_DIR, configure_tracing_env, get_settings
from app.events import load_event_file, register


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--user", default="u-construction")
    ap.add_argument("--event", required=True)
    a = ap.parse_args()
    s = get_settings()
    if not s.live_ready:
        print("COMPARE: FAIL — Live 전용입니다(OPENAI_API_KEY 필요). 키가 없으면 README의 강사 측정값을 보고 분석하세요.")
        return 1
    configure_tracing_env()
    ev = load_event_file(DATA_DIR / "events" / a.event)
    register(ev, a.event)
    run = db.fetch_one("""SELECT run_id, decision, reason_code, usage, extract(epoch FROM finished_at - started_at) AS sec,
                                 (SELECT count(*) FROM evidence e WHERE e.run_id = r.run_id) AS evidence
                          FROM runs r WHERE user_id=%s AND event_id=%s AND event_version=%s AND path='agent'""",
                       (a.user, ev.event_id, ev.version))
    if not run:
        print(f"COMPARE: FAIL — 이 사용자의 Deep Agent 실행 기록이 없습니다. 먼저: .\\scripts\\replay-event.ps1 -Event {a.event}")
        return 1
    from app.runs import default_model
    b = baseline.run(a.user, ev.event_id, ev.version, default_model())          # TODO 4-5
    u = run["usage"] or {}
    phases = [v for k, v in u.items() if isinstance(v, dict) and "model_calls" in v]
    agent_calls = sum(p.get("model_calls", 0) for p in phases)
    agent_tools = sum(p.get("tool_calls", 0) for p in phases)
    agent_tokens = sum(p.get("total_tokens", 0) for p in phases)
    rows = [("판단", run["decision"], b["decision"]), ("사유 코드", run["reason_code"], b["reason_code"]),
            ("모델 호출", agent_calls, b["usage"]["model_calls"]), ("도구 호출", agent_tools, b["usage"]["tool_calls"]),
            ("검색 근거 수", run["evidence"], b["retrieved"]), ("총 토큰", agent_tokens, b["usage"]["total_tokens"]),
            ("시간(초, 승인 대기 제외 아님)", round(float(run["sec"] or 0), 1), b["latency_s"])]
    print(f"== {ev.event_id} v{ev.version} / 사용자 {a.user}")
    print(f"  {'항목':<26} {'Deep Agent':>14} {'Single-call':>14}")
    for name, x, y in rows:
        print(f"  {name:<26} {str(x):>14} {str(y):>14}")
    print("  해석 가이드: 같은 판단이면 Deep Agent의 추가 비용(토큰·시간)이 무엇을 사는지(계획·위임·중간 산출물·승인 대기·재개)를 본다.")
    ok = bool(run["decision"]) and bool(b["decision"])
    print(f"COMPARE: {'PASS' if ok else 'FAIL'}")
    db.close_pool()
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
