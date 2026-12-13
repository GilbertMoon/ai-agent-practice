"""2교시 Build the Deep Agent — TODO 2-1 ~ 2-4 (대본 모델 + 합성 코퍼스, 외부 호출 없음)."""
from __future__ import annotations

import json

import pytest
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

from app import db
from tests.conftest import event
from tests.helpers import running_run

pytestmark = pytest.mark.step2


def _tool_names(messages) -> list[str]:
    return [tc["name"] for m in messages if isinstance(m, AIMessage) for tc in (m.tool_calls or [])]


# ---------------------------------------------------------------- TODO 2-1
def test_todo_2_1_rag_tool_schema_and_result():
    from app.agents.basic_agent import make_rag_tool
    from app.agents.offline import KeywordRetriever
    t = make_rag_tool(KeywordRetriever())
    assert t.name == "search_documents", "@tool 함수 이름은 search_documents여야 합니다."
    assert t.description and "근거" in t.description, "docstring(Tool 설명)을 넣으세요. LLM은 이 설명을 보고 호출합니다."
    assert set(t.args) >= {"query", "k"}
    out = json.loads(t.invoke({"query": "비계 추락", "k": 2}))
    assert len(out["results"]) == 2 and all("chunk_id" in r for r in out["results"]), \
        "결과 JSON의 results에 chunk_id가 있는 근거가 k개 들어가야 합니다."


# ---------------------------------------------------------------- TODO 2-2
def test_todo_2_2_basic_deep_agent_plans_searches_and_answers():
    from app.agents.basic_agent import build_basic_agent
    from app.agents.fixture_model import ScriptedAgentModel
    from app.agents.offline import KeywordRetriever
    agent = build_basic_agent(ScriptedAgentModel(script="basic"), KeywordRetriever())
    result = agent.invoke({"messages": [HumanMessage(content="비계 작업발판 추락을 막으려면?")]}, {"recursion_limit": 30})
    names = _tool_names(result["messages"])
    assert result.get("todos"), "TodoListMiddleware를 넣어야 write_todos 계획이 상태(todos)에 남습니다."
    assert names[:2] == ["write_todos", "search_documents"], f"도구 호출 순서가 다릅니다: {names}"
    final = result["messages"][-1]
    assert isinstance(final, AIMessage) and "[[F0" in final.content, "검색 근거를 [[chunk_id]]로 인용한 답이 나와야 합니다."


# ---------------------------------------------------------------- TODO 2-3
def test_todo_2_3_search_tool_records_evidence_once(clean):
    from app.agents.offline import EmptyRetriever, KeywordRetriever
    from app.agents.tools import RunContext, build_tools
    e = event("E01_scaffold_fall_v1.json")
    run_id = running_run("u-construction", e)
    emitted = []
    ctx = RunContext(run_id=run_id, user_id="u-construction", event_id=e.event_id, event_version=e.version,
                     emit=lambda t, p: emitted.append((t, p)), retriever=KeywordRetriever())
    tool = build_tools(ctx, lambda *a: {})["search_safety_documents"]
    out = json.loads(tool.invoke({"query": "비계 작업발판 추락", "k": 3}))
    assert len(out["results"]) == 3 and out.get("untrusted_content") is True
    assert len(ctx.retrieved) == 3, "처음 본 chunk를 ctx.retrieved에 넣으세요(서버 인용 검증의 기준)."
    n = db.fetch_one("SELECT count(*) AS n FROM evidence WHERE run_id=%s", (run_id,))["n"]
    assert n == 3, "evidence 테이블에 근거를 저장하세요."
    assert [t for t, _ in emitted] == ["evidence_retrieved"] and emitted[0][1]["count"] == 3, \
        "ctx.emit('evidence_retrieved', {...})로 진행 이벤트를 남기세요."
    tool.invoke({"query": "비계 작업발판 추락", "k": 3})
    assert db.fetch_one("SELECT count(*) AS n FROM evidence WHERE run_id=%s", (run_id,))["n"] == 3, \
        "같은 chunk는 다시 저장하지 않아야 합니다."
    ctx.retriever = EmptyRetriever()
    empty = json.loads(tool.invoke({"query": "관계없는 질의", "k": 3}))
    assert empty["results"] == [] and "근거 없음" in empty["message"]


# ---------------------------------------------------------------- TODO 2-4
def test_todo_2_4_build_agent_runs_coordinator(clean, monkeypatch, tmp_path):
    from langgraph.checkpoint.memory import InMemorySaver

    from app import approvals
    from app.agents import builder
    from app.agents.fixture_model import ScriptedAgentModel
    from app.agents.limits import AgentLimits, Budget
    from app.agents.offline import KeywordRetriever
    from app.agents.tools import RunContext, build_tools
    monkeypatch.setattr(builder, "make_subagents", lambda *a, **k: [])   # Subagent는 3교시(TODO 3-3)에서 확인
    e = event("E02_food_mixer_unrelated.json")
    run_id = running_run("u-construction", e)
    ctx = RunContext(run_id=run_id, user_id="u-construction", event_id=e.event_id, event_version=e.version,
                     emit=lambda t, p: None, retriever=KeywordRetriever())
    tools = build_tools(ctx, approvals.execute_review_request)
    agent = builder.build_agent(ScriptedAgentModel(script="silent"), ctx, tools, Budget(AgentLimits()), tmp_path,
                                InMemorySaver())
    result = agent.invoke({"messages": [HumanMessage(content=f"새 산업안전 이벤트 도착: event_id={e.event_id}, "
                                                             f"version={e.version}. 작업 순서에 따라 처리하라.")]},
                          {"configurable": {"thread_id": run_id}, "recursion_limit": 40})
    names = _tool_names(result["messages"])
    assert names[:2] == ["get_case_context", "submit_decision"], f"도구 호출 순서가 다릅니다: {names}"
    assert ctx.proposal is not None and ctx.proposal.decision == "SILENT"
    ctx_msg = next(m for m in result["messages"] if isinstance(m, ToolMessage) and m.name == "get_case_context")
    assert "event_details" in ctx_msg.content
