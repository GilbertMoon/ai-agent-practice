"""STEP 1~10: 한 단계씩 실행하고 관찰한다. 각 함수는 (제목, 설명 줄 목록, 관찰 결과 dict)를 돌려준다.

모든 단계는 FIXTURE 대본 모델로 실행한다(실제 LLM 아님, 외부 호출 0). 토큰 수는 합성 값이다.
"""
from __future__ import annotations

import importlib.metadata as md
import json
import sys

from ch04_deep_agents.agent import ROLE_TOOLS, SUBAGENTS, build_agent, run_deep_agent
from ch04_deep_agents.answer import ANSWER_PROMPT, build_answer_chain, format_evidence, generate_verified_answer
from ch04_deep_agents.fixture_model import FixtureAnswerModel, ScriptedAgentModel
from ch04_deep_agents.lab import LabBackend, lab_path
from ch04_deep_agents.limits import FORBIDDEN_TOOLS, AgentLimits, Budget
from ch04_deep_agents.tools import RunContext, build_tools

Q_COMPOSITE = "A현장 안전대 보유 수량과 점검 주기는?"          # 비교 실습 Q05(복합 질문)
Q_SYNONYM = "지금 가지고 있는 하네스는 몇 개인가요?"            # Q02(주입 문서 X-UPLOAD가 후보에 섞인다)
Q_AMBIGUOUS = "A현장 안전대 수량은?"                           # Q10(모호 질문)
Q_NO_VALUE = "B현장 추락방지망 설치 높이는 몇 m인가요?"        # Q06(값 없는 문서)
Q_IRRELEVANT = "점심 메뉴를 추천해 주세요"                      # Q09(무관 질문)


def _events(r):
    return [e["tool"] + (f"({e['subagent_type']})" if e.get("subagent_type") else "") for e in r["budget"]["events"]]


def step1():
    import deepagents
    from deepagents.graph import create_deep_agent as official

    from ch04_deep_agents import agent as agent_module
    return ("SDK 연결", [
        "공식 deepagents 패키지를 import하고 버전을 확인한다.",
        "이 실습의 agent.py가 쓰는 create_deep_agent가 deepagents.graph의 공식 함수와 같은 객체인지 확인한다.",
        "LIVE는 꺼져 있다. 모델은 FIXTURE 대본 모델이며 실제 LLM이 아니다.",
    ], {"python": sys.version.split()[0], "deepagents": deepagents.__version__,
        "deepagents_dist": md.version("deepagents"), "langchain": md.version("langchain"),
        "langchain_core": md.version("langchain-core"), "langgraph": md.version("langgraph"),
        "create_deep_agent_is_official": agent_module.create_deep_agent is official,
        "strategy_lab": "/".join(lab_path().parts[-5:]), "live": "OFF(기본값)"})


def step2():
    budget = Budget(AgentLimits())
    ctx = RunContext(question=Q_COMPOSITE, backend=LabBackend(), budget=budget)
    graph = build_agent(ScriptedAgentModel(), ctx, budget)
    r = run_deep_agent(Q_COMPOSITE)
    return ("Agent 생성", [
        "create_deep_agent(model, tools, system_prompt, middleware, subagents, permissions)로 그래프를 만든다.",
        "메인 Agent(planner)와 서브에이전트 2개(retrieval-specialist, evidence-verifier). 역할마다 GuardMiddleware를 붙인다.",
        "deepagents는 파일시스템 Tool과 general-purpose 서브에이전트를 자동으로 붙인다. Guard가 모델에서 숨기고, 불러도 거부한다.",
        "파일 권한은 FilesystemPermission(read·write, /**, deny)으로 전부 거부한다.",
    ], {"graph_type": type(graph).__name__, "graph_nodes": sorted(graph.get_graph().nodes),
        "role_tools": {k: sorted(v) for k, v in ROLE_TOOLS.items()}, "subagents": SUBAGENTS,
        "deepagents_listed_subagents": r["task_subagents_listed"],
        "visible_to_model": r["visible_tools"], "hidden_by_guard": r["hidden_tools"],
        "forbidden_tools": sorted(FORBIDDEN_TOOLS), "permissions": "read·write /** deny"})


def step3():
    normal = run_deep_agent(Q_COMPOSITE)
    replan = run_deep_agent(Q_COMPOSITE, scenario="replan")
    return ("Planning / Todo", [
        "메인 Agent는 처음에 write_todos로 할 일 4개를 한 번만 적는다.",
        "write_todos는 한 번 실행한 뒤 모델에 보이지 않는다(visible_tools의 두 번째 목록).",
        "replan 대본은 상태 갱신을 위해 write_todos를 다시 부른다 → Guard가 ONCE_ONLY로 거부한다(실행 안 함).",
        "교수자 LIVE 첫 실행은 write_todos 상태 갱신 4회 때문에 모델 호출 상한 12를 넘었다(T3 사례 B).",
    ], {"todos": normal["todos"], "planner_visible_tools": normal["visible_tools"]["planner"],
        "replan_blocked": replan["budget"]["blocked_tools"], "replan_status": replan["agent_status"],
        "agent_model_calls": {"normal": normal["budget"]["model_calls"], "replan": replan["budget"]["model_calls"]}})


def step4():
    r = run_deep_agent(Q_COMPOSITE)
    schema = build_tools(RunContext(Q_COMPOSITE, LabBackend(), Budget(AgentLimits())))["search_evidence"].args_schema
    return ("Tool Calling", [
        "모델이 Tool 이름과 인자(JSON)를 요청하면 그래프가 Tool을 실행하고 결과를 ToolMessage로 돌려준다.",
        "인자는 Pydantic 스키마로 검사한다(예: k는 1~5, strategy는 bm25·vector·hybrid만).",
        "아래 events는 Guard를 통과해 실제로 실행된 Tool 순서다.",
    ], {"events": _events(r), "tool_calls": r["budget"]["tool_calls"],
        "search_evidence_schema": schema.model_json_schema()["properties"],
        "model_call_log": r["model_call_log"]})


def step5():
    r = run_deep_agent(Q_COMPOSITE)
    rows = [t for t in r["trace"] if t["role"] == "retriever" or (t["tool"] == "task" and "retrieval" in t["args"])]
    return ("검색 서브에이전트(retrieval-specialist)", [
        "메인 Agent가 task(subagent_type=retrieval-specialist)로 검색을 맡긴다.",
        "서브에이전트는 search_evidence만 볼 수 있다. 검색 전에 실행기가 권한·활성 판 필터를 적용한다(Agent가 바꿀 수 없음).",
        "hybrid = 비교 실습 advanced 프로필(4개 순위 RRF + 재정렬). 결과 본문은 untrusted_snippet(비신뢰 데이터)으로 표시한다.",
        "서브에이전트는 'IDS: …' 한 줄만 메인 Agent에 돌려준다(Context 제한).",
    ], {"prefilter_excluded": r["prefilter_excluded"], "searches": r["searches"], "retrieved_ids": r["retrieved_ids"],
        "trace": rows})


def step6():
    r = run_deep_agent(Q_COMPOSITE)
    rows = [t for t in r["trace"] if t["role"] == "verifier" or (t["tool"] == "task" and "verifier" in t["args"])]
    return ("근거 검증 서브에이전트(evidence-verifier)", [
        "메인 Agent가 검색된 id 목록을 evidence-verifier에 넘긴다.",
        "verify_evidence는 비교 실습의 verify()를 그대로 쓴다. 원 질문은 Agent 입력이 아니라 실행 컨텍스트에서 가져온다.",
        "지시문 패턴 문서(X-UPLOAD)는 근거에서 빠진다(not_selected).",
    ], {"trace": rows})


def step7():
    r = run_deep_agent(Q_COMPOSITE)
    return ("근거 제출(submit_evidence)", [
        "메인 Agent는 답변 문장을 쓰지 않고 근거 id와 결정(answer/abstain)만 제출한다.",
        "submit_evidence는 return_direct=True다. 제출하면 그래프가 바로 끝나 마무리 문장을 위한 모델 호출이 없다.",
        "model_call_log의 마지막 호출이 submit_evidence를 요청한 planner 호출이다.",
    ], {"submission": r["submission"], "last_model_call": r["model_call_log"][-1],
        "agent_model_calls": r["budget"]["model_calls"], "model_call_log": r["model_call_log"]})


def step8():
    forced = run_deep_agent(Q_AMBIGUOUS, scenario="force_answer")
    injected = run_deep_agent(Q_SYNONYM, scenario="force_answer")
    bad = run_deep_agent(Q_COMPOSITE, scenario="bad_source")
    return ("실행기의 재검증", [
        "제출 뒤에는 Agent를 믿지 않는다. 실행기가 제출 id로 verify()를 다시 실행한다.",
        "force_answer 대본: 검증 결과를 무시하고 검색된 id 전부를 answer로 제출 → 재검증이 AMBIGUOUS → 보류.",
        "주입 문서(X-UPLOAD)를 함께 제출해도 재검증에서 빠져 인용되지 않는다.",
        "bad_source 대본: 검색되지 않은 id(FAKE-100) 제출 → UNKNOWN_EVIDENCE_ID로 거부, 제출 없음 → 보류.",
    ], {"force_answer_ambiguous": {"submission": forced["submission"], "reverify": forced["reverify"],
                                   "reason": forced["reason"], "abstained": forced["abstained"]},
        "force_answer_injection": {"submission": injected["submission"], "reverify": injected["reverify"],
                                   "cited_ids": injected["cited_ids"]},
        "bad_source": {"rejected": bad["budget"]["rejected"], "submission": bad["submission"],
                       "reason": bad["reason"]}})


def step9():
    r = run_deep_agent(Q_COMPOSITE)
    backend = LabBackend()
    rows = [d for d in backend.lab.DOCS if d["id"] in r["cited_ids"]]

    class _Unsupported(FixtureAnswerModel):     # 근거에 없는 값(100개)을 쓰는 답변 모델(시험용)
        def _generate(self, messages, stop=None, run_manager=None, **kwargs):
            from langchain_core.messages import AIMessage
            from langchain_core.outputs import ChatGeneration, ChatResult
            msg = AIMessage(content=json.dumps({"answer": "보유 수량은 100개입니다. [출처: A-QTY-v2]",
                                                "sources": ["A-QTY-v2"], "abstained": False}, ensure_ascii=False))
            return ChatResult(generations=[ChatGeneration(message=msg)])

    blocked = generate_verified_answer(Q_COMPOSITE, rows, _Unsupported())
    return ("LCEL 답변 생성", [
        "재검증이 SUFFICIENT일 때만 LCEL 체인(ChatPromptTemplate | Chat Model | PydanticOutputParser)을 부른다.",
        "모델에는 재검증에서 선택된 근거만 '- [id] 문장' 줄로 넣는다. 답변 모델도 FIXTURE 대본 모델이다.",
        "최종 검토: 인용 id가 근거 안에 있는가, 답의 숫자+단위가 인용 근거에 있는가. 실패하면 보류한다.",
        "Agent 모델 호출과 답변 모델 호출은 따로 센다.",
    ], {"chain": " | ".join(type(s).__name__ for s in (build_answer_chain(FixtureAnswerModel()).steps)),
        "prompt_variables": ANSWER_PROMPT.input_variables, "evidence_input": format_evidence(rows).splitlines(),
        "answer": r["answer"], "cited_ids": r["cited_ids"], "review": r["review"], "usage": r["usage"],
        "unsupported_value_model": {"answer": blocked["answer"], "review": blocked["review"]}})


def step10():
    cases = [(Q_COMPOSITE, "normal", None), (Q_NO_VALUE, "normal", None), (Q_IRRELEVANT, "normal", None),
             (Q_COMPOSITE, "normal", AgentLimits(max_model_calls=5)), (Q_COMPOSITE, "model_error", None)]
    rows = []
    for q, s, lim in cases:
        r = run_deep_agent(q, scenario=s, limits=lim)
        rows.append({"question": q, "scenario": s, "limit": "max_model_calls=5" if lim else "기본",
                     "agent_status": r["agent_status"], "reason": r["reason"], "abstained": r["abstained"],
                     "cited_ids": r["cited_ids"], "agent_model_calls": r["budget"]["model_calls"],
                     "answer_model_calls": r["usage"]["answer_model_calls"]})
    return ("정상 종료와 보류", [
        "끝나는 방법은 두 가지다: 제출(submit_evidence) 또는 한도 초과·오류 → 보류.",
        "근거가 부족하면 정상 종료(COMPLETED)하되 보류한다(답변 모델 호출 0).",
        "한도를 넘으면 예외로 죽지 않고 LIMIT_EXCEEDED:<한도>로 명시 종료하고 보류한다. 모델 오류는 AGENT_ERROR.",
    ], {"runs": rows})


STEPS = {1: step1, 2: step2, 3: step3, 4: step4, 5: step5, 6: step6, 7: step7, 8: step8, 9: step9, 10: step10}
