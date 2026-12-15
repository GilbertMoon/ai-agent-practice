"""4교시 결과 분석: 같은 이벤트·같은 사용자에 대해 Deep Agent 실행 기록과 Single-call 비교군(baseline)을 나란히 본다.

    python -m app.cli.compare --user u-construction --event E01_scaffold_fall_v1.json

- Deep Agent 쪽: 먼저 .\\scripts\\replay-event.ps1 로 Live 실행한 기록(DB)을 읽는다(새로 실행하지 않음).
- Single-call 쪽: 같은 판단 기준·같은 검색기·같은 서버 검증으로 '검색 1회 + 모델 1회'를 지금 실행한다(Live, 비용 발생).

같은 입력 조건: Agent 실행은 시작할 때 판단 입력(이전 처리 상태·이전 버전·프로필·기존 문서·색인·모델)을
runs.gate.input_snapshot에 기록한다. Single-call은 '지금' DB의 이전 처리 상태(비교 대상 실행 자신의 판단이 이미
들어가 있을 수 있음)가 아니라 이 기록을 쓴다. 기록이 없거나 그 뒤 입력이 바뀌었으면 결과는 LIMITED(제한)다.

마지막 줄과 종료 코드:
    COMPARE: PASS             0  두 쪽 판단이 나왔고 입력 조건이 같음(검색 방식 차이는 설계상 차이)
    COMPARE: FAIL             1  Agent 기록 없음·실패, 또는 Single-call 실행 실패
    COMPARE: INDEX_NOT_READY  2  색인이 비어 모델을 부르지 않음
    COMPARE: LIMITED          3  두 쪽 판단은 나왔지만 같은 입력 조건을 확인할 수 없음(표의 '다름' 행 참고)
"""
from __future__ import annotations

import argparse
import sys

from app import baseline, db
from app.config import DATA_DIR, configure_tracing_env, get_settings
from app.events import load_event_file, register

EXIT_PASS, EXIT_FAIL, EXIT_INDEX, EXIT_LIMITED = 0, 1, 2, 3


def _fmt_state(st) -> str:
    if not st:
        return "처음 처리(이전 상태 없음)"
    return f"v{st.get('last_version')} {st.get('last_decision')}"


def equivalence(snapshot: dict | None, now: dict, agent_model: str | None) -> list[tuple[str, str, str, bool | None]]:
    """(항목, Agent 실행 시점, 비교 시점, 같음 여부) 목록. 같음 여부 None은 '정보'(판정에 쓰지 않음)."""
    if not snapshot or snapshot.get("error"):
        return [("판단 입력 기록", "없음(이전 Kit 실행 또는 기록 실패)", "-", False)]
    snap_corpus, now_corpus = snapshot.get("corpus") or {}, now.get("corpus") or {}
    rows = [
        ("이벤트 본문", str(snapshot.get("event_content_hash"))[:16], str(now.get("event_content_hash"))[:16],
         snapshot.get("event_content_hash") == now.get("event_content_hash")),
        ("담당자 프로필", snapshot.get("profile_sha"), now.get("profile_sha"),
         snapshot.get("profile_sha") == now.get("profile_sha")),
        ("기존 안전관리 문서", snapshot.get("assessments_sha"), now.get("assessments_sha"),
         snapshot.get("assessments_sha") == now.get("assessments_sha")),
        ("검색 대상 색인", f"{snap_corpus.get('chunks')}개/{snap_corpus.get('hash')}",
         f"{now_corpus.get('chunks')}개/{now_corpus.get('hash')}", snap_corpus.get("hash") == now_corpus.get("hash")),
        ("Chat 모델", agent_model or snapshot.get("chat_model"), now.get("chat_model"),
         (agent_model or snapshot.get("chat_model")) == now.get("chat_model")),
        ("추론 강도·임베딩 모델·검색 하한",
         f"{snapshot.get('reasoning_effort')}/{snapshot.get('embedding_model')}/{snapshot.get('min_score')}",
         f"{now.get('reasoning_effort')}/{now.get('embedding_model')}/{now.get('min_score')}",
         all(snapshot.get(k) == now.get(k) for k in ("reasoning_effort", "embedding_model", "min_score"))),
        ("이전 처리 상태(비교에 쓰는 값)", _fmt_state(snapshot.get("state")), _fmt_state(snapshot.get("state")), True),
        ("처리 이력·승인 결과(비교에 쓰는 값)",
         f"이력 {len(snapshot.get('history') or [])}건·승인 {len(snapshot.get('approvals') or [])}건"
         if "history" in snapshot else "기록 없음",
         f"이력 {len(snapshot.get('history') or [])}건·승인 {len(snapshot.get('approvals') or [])}건"
         if "history" in snapshot else "-", "history" in snapshot and "approvals" in snapshot),
        ("참고: 지금 DB의 이전 처리 상태", "-", _fmt_state(now.get("state")), None),
    ]
    return rows


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--user", default="u-construction")
    ap.add_argument("--event", required=True)
    a = ap.parse_args()
    s = get_settings()
    if not s.live_ready:
        print("COMPARE: FAIL — Live 전용입니다(OPENAI_API_KEY 필요). 키가 없으면 README의 강사 측정값을 보고 분석하세요.")
        return EXIT_FAIL
    configure_tracing_env()
    from app.readiness import describe, index_status
    st = index_status()
    if not st["ready"]:
        print(f"COMPARE: INDEX_NOT_READY — {describe(st)}")
        print("  모델을 호출하지 않았습니다(비용 0).")
        return EXIT_INDEX
    ev = load_event_file(DATA_DIR / "events" / a.event)
    register(ev, a.event)
    run = db.fetch_one("""SELECT run_id, status, decision, reason_code, usage, gate, decision_json,
                                 (SELECT count(*) FROM evidence e WHERE e.run_id = r.run_id) AS evidence
                          FROM runs r WHERE user_id=%s AND event_id=%s AND event_version=%s AND path='agent'
                          ORDER BY (status = 'FAILED'), created_at DESC LIMIT 1""",
                       (a.user, ev.event_id, ev.version))
    if not run:
        print(f"COMPARE: FAIL — 이 사용자의 Deep Agent 실행 기록이 없습니다. 먼저: .\\scripts\\replay-event.ps1 -Event {a.event}")
        return EXIT_FAIL
    if run["status"] not in ("COMPLETED", "WAITING_APPROVAL") or not run["decision"]:
        print(f"COMPARE: FAIL — Deep Agent 실행이 {run['status']} 상태라 판단이 확정되지 않았습니다. "
              f"replay-event.ps1 안내(예: -RetryFailed)대로 실행을 먼저 끝내세요.")
        return EXIT_FAIL
    snapshot = (run["gate"] or {}).get("input_snapshot")
    u = run["usage"] or {}
    now = baseline.current_inputs(a.user, ev.event_id, ev.version, exclude_run_id=str(run["run_id"]))
    eq = equivalence(snapshot, now, u.get("model"))
    usable = bool(snapshot) and not snapshot.get("error")
    from app.runs import default_model
    try:
        b = baseline.run(a.user, ev.event_id, ev.version, default_model(),          # TODO 4-5
                         snapshot=snapshot if usable else None,
                         trace_metadata={"ss01_run_id": str(run["run_id"]), "compare_with": "deep_agent"})
    except Exception as exc:  # noqa: BLE001
        print(f"COMPARE: FAIL — Single-call 실행 실패: {type(exc).__name__}: {str(exc)[:200]}")
        return EXIT_FAIL
    from app.agents.limits import total_usage
    tot = total_usage(u)        # initial·nudge·policy_reject는 누적값 → 하나만, resume은 더한다(중복 합산 방지)
    agent_calls, agent_tools, agent_tokens = tot["model_calls"], tot["tool_calls"], tot["total_tokens"]
    rows = [("판단", run["decision"], b["decision"]), ("사유 코드", run["reason_code"], b["reason_code"]),
            ("모델 호출", agent_calls, b["usage"]["model_calls"]), ("도구 호출", agent_tools, b["usage"]["tool_calls"]),
            ("검색 근거 수", run["evidence"], b["retrieved"]), ("총 토큰", agent_tokens, b["usage"]["total_tokens"]),
            ("처리 시간(초, 승인 대기 제외)", round(tot["elapsed_s"], 1),
             b["latency_s"])]
    print(f"== {ev.event_id} v{ev.version} / 사용자 {a.user}")
    print("[1] 입력 조건(같아야 공정한 비교)")
    print(f"  {'항목':<30} {'Agent 실행 시점':>24} {'비교 시점':>24}  판정")
    for name, x, y, same in eq:
        mark = "정보" if same is None else ("같음" if same else "다름")
        print(f"  {name:<30} {str(x):>24} {str(y):>24}  {mark}")
    print("  설계상 차이(불공정 아님): Deep Agent는 계획·여러 번 검색·하위 Agent·승인 대기를 쓰고, "
          "Single-call은 검색 1회 + 모델 1회다(검색어와 근거 수가 달라질 수 있다).")
    agent_cited = set((run["decision_json"] or {}).get("evidence_ids") or [])
    base_cited = set(b.get("evidence_ids") or [])
    print("[2] 결과")
    print(f"  {'항목':<26} {'Deep Agent':>14} {'Single-call':>14}")
    for name, x, y in rows:
        print(f"  {name:<26} {str(x):>14} {str(y):>14}")
    print(f"  인용 근거 겹침(정보): {len(agent_cited & base_cited)}개 공통 / Agent {len(agent_cited)}개 / "
          f"Single-call {len(base_cited)}개")
    print("  해석 가이드: 같은 판단이면 Deep Agent의 추가 비용(토큰·시간)이 무엇을 사는지(계획·위임·중간 산출물·승인 대기·재개)를 본다.")
    if s.langsmith_tracing:
        print(f"  LangSmith: Single-call Trace 이름 {baseline.TRACE_NAME}, 메타데이터 ss01_run_id {run['run_id']} "
              f"(프로젝트 {s.langsmith_project})")
        try:
            from langsmith.run_trees import get_cached_client
            get_cached_client().flush()                  # 짧은 CLI: 끝나기 전에 전송 대기열을 비운다
        except Exception:  # noqa: BLE001
            pass
    db.close_pool()
    ok = bool(run["decision"]) and bool(b["decision"])
    if not ok:
        print("COMPARE: FAIL — 판단이 나오지 않았습니다.")
        return EXIT_FAIL
    diffs = [name for name, _, _, same in eq if same is False]
    if diffs:
        print(f"COMPARE: LIMITED — 두 쪽 판단은 나왔지만 같은 입력 조건이 아닙니다({', '.join(diffs)}). "
              "판단 차이를 구조 차이로 해석하지 마세요.")
        return EXIT_LIMITED
    print("COMPARE: PASS — 같은 입력 조건(Agent 실행 시작 시점 기록)으로 비교했습니다.")
    return EXIT_PASS


if __name__ == "__main__":
    sys.exit(main())
