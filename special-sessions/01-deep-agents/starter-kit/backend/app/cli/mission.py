"""목표만 입력하면 계획 → 검색 Tool 선택 → Subagent 위임 → 근거 검증 → 보고서 작성을 스스로 수행하는
Autonomous Mission 실행기(S2-6, S4-6).

    python -m app.cli.mission --goal "A동 비계 작업의 안전 상태를 조사하고 관련 기준과 점검 기록을 비교해 개선대책을 보고해 줘."
    python -m app.cli.mission --goal "..." --user u-construction

Coordinator는 research-analyst·safety-analyst(builder.make_subagents)와 app.agents.student_subagent.STUDENT_SUBAGENT를
함께 위임 대상으로 쓴다. S2-4/S4-6에서 STUDENT_SUBAGENT의 설정을 바꾸면 다음 실행의 위임 결과가 달라진다.

실행 예산(상한이며 기대 사용량이 아니다): 모델 호출 12회, Tool 호출 24회, 검색 4회, Subagent 위임 4회,
총 토큰 60,000, 실행 시간 180초. MISSION_LIMITS로 강제한다(BudgetCallback이 초과 시 BudgetExceeded를 낸다).

LangSmith에서 Coordinator(run_name ss01_mission)와 Subagent task 실행의 부모·자식 Trace를 확인할 수 있다.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
import uuid
from pathlib import Path

from langchain.agents.middleware import TodoListMiddleware
from langchain_core.messages import AIMessage, HumanMessage
from langgraph.checkpoint.memory import InMemorySaver

from app import approvals, db
from app.agents import builder
from app.agents.limits import AgentLimits, Budget, BudgetCallback, BudgetExceeded, GuardMiddleware
from app.agents.prompts import MISSION_PROMPT
from app.agents.student_subagent import STUDENT_SUBAGENT
from app.agents.tools import RunContext, build_tools
from app.config import configure_tracing_env, get_settings

MISSION_LIMITS = AgentLimits(max_model_calls=12, max_tool_calls=24, max_subagent_calls=4,
                             max_search_calls=4, max_total_tokens=60_000, max_wall_seconds=180.0)
MISSION_TOOLS = {"write_todos", "task"} | builder.FS_READ | builder.FS_WRITE
STUDENT_ALLOWED_TOOLS = {"search_safety_documents", "get_existing_assessment"}


def _create_mission_run(user_id: str, goal: str) -> str:
    """목표 Mission 전용 합성 event 1건 + runs 행 1건을 만들고 run_id를 반환한다(event_id=version은 run_id에서 만든다)."""
    run_id = str(uuid.uuid4())
    event_id = f"MISSION-{run_id[:8]}"
    content_hash = hashlib.sha256(goal.encode("utf-8")).hexdigest()
    with db.transaction() as c:
        c.execute("""INSERT INTO events (event_id, version, content_hash, material_hash, event_type, payload)
                     VALUES (%s,1,%s,%s,'goal_mission',%s)""",
                  (event_id, content_hash, content_hash, db.json_param({"goal": goal})))
        c.execute("""INSERT INTO runs (run_id, user_id, event_id, event_version, status, path, thread_id, started_at)
                     VALUES (%s,%s,%s,1,'RUNNING','agent',%s, now())""", (run_id, user_id, event_id, run_id))
    return run_id, event_id


def _finish_mission_run(run_id: str, status: str, error: dict | None = None) -> None:
    if error is not None:
        db.execute("UPDATE runs SET status=%s, error=%s, finished_at=now() WHERE run_id=%s",
                   (status, db.json_param(error), run_id))
    else:
        db.execute("UPDATE runs SET status=%s, finished_at=now() WHERE run_id=%s", (status, run_id))


def make_emit(run_id: str):
    """run_events에 기록하면서 터미널에도 실시간으로 보여 준다(실제 실행 지점에서만 호출되는 ctx.emit)."""
    from app.runs import emit as db_emit

    def emit(type_: str, payload: dict) -> None:
        db_emit(run_id, type_, payload)
        print(f"  [{type_}] {json.dumps(payload, ensure_ascii=False, default=str)[:220]}")
    return emit


def build_student_subagent(student_subagent: dict, tools: dict, budget: Budget, ctx: RunContext, model) -> dict:
    """STUDENT_SUBAGENT dict(tool_names=문자열 목록)를 Subagent 정의(tools=실제 Tool 객체)로 바꾼다."""
    names = [n for n in student_subagent.get("tool_names", []) if n in STUDENT_ALLOWED_TOOLS]
    allowed = set(names) | builder.FS_READ | builder.FS_WRITE
    return {"name": student_subagent["name"], "description": student_subagent["description"],
            "system_prompt": student_subagent["system_prompt"], "tools": [tools[n] for n in names], "model": model,
            "middleware": [GuardMiddleware(budget, student_subagent["name"], allowed, ctx.emit)]}


def build_mission_agent(model, ctx: RunContext, tools: dict, budget: Budget, workspace: Path, checkpointer):
    """SafetyMate의 research-analyst·safety-analyst에 학생 Subagent(student-specialist)를 더해 목표 중심
    Coordinator를 만든다. 이벤트 판단용 Tool(get_case_context·submit_decision·send_review_request)은 주지 않는다."""
    from deepagents import create_deep_agent
    from deepagents.backends import FilesystemBackend
    builder.register_profile(model)
    backend = FilesystemBackend(root_dir=str(workspace), virtual_mode=True)
    subagents = builder.make_subagents(model, tools, budget, ctx)                       # research-analyst, safety-analyst
    subagents.append(build_student_subagent(STUDENT_SUBAGENT, tools, budget, ctx, model))  # student-specialist
    allowed_subagents = frozenset(sa["name"] for sa in subagents)
    guard = GuardMiddleware(budget, "mission-coordinator", MISSION_TOOLS, ctx.emit, allowed_subagents,
                            requires={"safety-analyst": "research-analyst"})
    return create_deep_agent(model=model, tools=[], system_prompt=MISSION_PROMPT,
                             middleware=[TodoListMiddleware(), guard], subagents=subagents, backend=backend,
                             permissions=builder.PERMISSIONS, checkpointer=checkpointer, name="ss01_mission_agent")


def run_mission(goal: str, user_id: str = "u-construction") -> int:
    s = get_settings()
    if not s.live_ready:
        print("MISSION: FAIL — Live 실행에는 OPENAI_API_KEY·CHAT_MODEL·임베딩 모델 설정이 필요합니다.")
        return 1
    from app.readiness import describe, index_status
    st = index_status()
    if not st["ready"]:
        print(f"MISSION: INDEX_NOT_READY — {describe(st)}")
        print("  모델을 호출하지 않았습니다(비용 0).")
        return 2
    configure_tracing_env()
    from app.retrieval import Retriever
    from app.runs import default_model
    model = default_model()
    run_id, event_id = _create_mission_run(user_id, goal)
    emit = make_emit(run_id)
    ctx = RunContext(run_id=run_id, user_id=user_id, event_id=event_id, event_version=1, emit=emit,
                     retriever=Retriever())
    tools = build_tools(ctx, approvals.execute_review_request)
    budget = Budget(MISSION_LIMITS)
    workspace = builder.workspace_dir(s.workspace_root, user_id, run_id)
    db.execute("UPDATE runs SET workspace=%s WHERE run_id=%s", (str(workspace), run_id))
    agent = build_mission_agent(model, ctx, tools, budget, workspace, InMemorySaver())
    lim = MISSION_LIMITS
    print(f"MISSION 시작 — run_id={run_id}, workspace={workspace}")
    print(f"  예산 상한: 모델 호출 {lim.max_model_calls}회, Tool {lim.max_tool_calls}회, 검색 {lim.max_search_calls}회, "
          f"Subagent {lim.max_subagent_calls}회, 토큰 {lim.max_total_tokens}, 시간 {lim.max_wall_seconds}초")
    config = {"configurable": {"thread_id": run_id}, "recursion_limit": lim.max_steps,
             "callbacks": [BudgetCallback(budget)], "run_name": "ss01_mission", "run_id": run_id,
             "tags": ["ss01", "mission"]}
    t0 = time.perf_counter()
    try:
        result = agent.invoke({"messages": [HumanMessage(content=goal)]}, config)
    except BudgetExceeded as exc:
        elapsed = round(time.perf_counter() - t0, 1)
        _finish_mission_run(run_id, "FAILED", {"type": "BudgetExceeded", "limit": exc.code})
        emit("run_failed", {"error": {"limit": exc.code}})
        print(f"MISSION: FAIL — 예산 초과({exc.code}), {elapsed}초")
        print(json.dumps(budget.summary(), ensure_ascii=False, default=str, indent=2))
        db.close_pool()
        return 1
    except Exception as exc:  # noqa: BLE001 — 실행 실패는 FAILED로 기록하고 원인을 보여 준다
        _finish_mission_run(run_id, "FAILED", {"type": type(exc).__name__, "message": str(exc)[:300]})
        emit("run_failed", {"error": {"type": type(exc).__name__}})
        print(f"MISSION: FAIL — {type(exc).__name__}: {exc}")
        db.close_pool()
        return 1
    elapsed = round(time.perf_counter() - t0, 1)
    msgs = result.get("messages", [])
    answer = next((m.text for m in reversed(msgs) if isinstance(m, AIMessage) and m.text), "")
    if not isinstance(answer, str):
        answer = json.dumps(answer, ensure_ascii=False)
    report_path = workspace / "final_report.md"
    db.execute("UPDATE runs SET usage=coalesce(usage,'{}'::jsonb) || %s WHERE run_id=%s",
               (db.json_param({"mission": budget.summary()}), run_id))
    print("== 계획(todos)")
    for t in result.get("todos") or []:
        print(f"  [{t.get('status')}] {t.get('content')}")
    print("== 최종 보고서 요약")
    print(answer[:1500])
    print("== 실행 정보")
    print(f"  {elapsed}초, 모델 호출 {budget.model_calls}회, Tool 호출 {budget.tool_calls}회, "
          f"검색 {budget.search_calls}회, Subagent 위임 {budget.subagent_calls}회, 총 토큰 {budget.input_tokens + budget.output_tokens}")
    if s.langsmith_tracing:
        print(f"  LangSmith: project '{s.langsmith_project}' 의 run 'ss01_mission'(run_id {run_id})를 여세요.")
    ok = (budget.exceeded is None and budget.subagent_calls >= 1 and budget.search_calls >= 1
          and report_path.exists() and bool(answer.strip()))
    _finish_mission_run(run_id, "COMPLETED" if ok else "FAILED",
                       None if ok else {"type": "MISSION_INCOMPLETE", "summary": budget.summary()})
    emit("run_completed" if ok else "run_failed", {"status": "COMPLETED" if ok else "FAILED"})
    print(f"MISSION: {'PASS' if ok else 'FAIL'} — Subagent 위임 {budget.subagent_calls}회, 검색 {budget.search_calls}회, "
          f"final_report.md {'있음' if report_path.exists() else '없음'}, 예산 초과 {budget.exceeded or '없음'}")
    db.close_pool()
    return 0 if ok else 1


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--goal", required=True)
    ap.add_argument("--user", default="u-construction")
    a = ap.parse_args()
    return run_mission(a.goal, a.user)


if __name__ == "__main__":
    sys.exit(main())
