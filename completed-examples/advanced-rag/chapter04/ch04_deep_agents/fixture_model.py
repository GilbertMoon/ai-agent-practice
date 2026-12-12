"""FIXTURE 대본 모델 2개(외부 호출 0, 결정론적). 실제 LLM이 아니다.

1) ScriptedAgentModel — Agent용
   공식 deepagents 그래프(create_deep_agent)는 그대로 실행하고 모델만 정해진 대본으로 바꾼다. BaseChatModel을 구현하고
   bind_tools를 지원하며, 시스템 프롬프트의 역할 표식([ROLE:planner|retriever|verifier])을 보고 다음 Tool 호출을 정한다.
   실제 LLM의 계획 능력을 흉내 내거나 평가하는 것이 아니다. 실행 구조·Tool 계약·한도 강제를 확인하는 시험용 모델이다.
2) FixtureAnswerModel — 답변 생성(LCEL)용
   Prompt에 들어온 '검증된 근거' 줄만 읽어 그 문장과 id를 JSON으로 돌려준다. 근거에 없는 값을 만들지 않는다.

usage_metadata는 글자 수로 만든 **합성 값**(input = 글자 수 // 2, output = 10)이며 실제 토큰이 아니다.

scenario(대본): normal | replan | loop | bad_tool | bad_source | force_answer | model_error | huge_usage | no_submit
"""
from __future__ import annotations

import json
import re
import uuid
from typing import Any

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from pydantic import Field

SCENARIOS = {
    "normal": "정상 흐름: 계획 1회 → 검색 위임 → 검증 위임 → 제출",
    "replan": "계획(write_todos)을 두 번 부르려 함 → 두 번째는 ONCE_ONLY로 거부, 나머지는 정상",
    "loop": "같은 검색을 끝없이 반복 → DUPLICATE_SEARCH 거부 후 한도 초과로 보류",
    "bad_tool": "execute·write_file·general-purpose subagent 호출 시도 → 모두 거부, 나머지는 정상",
    "bad_source": "검색되지 않은 id(FAKE-100)를 제출 → UNKNOWN_EVIDENCE_ID 거부, 제출 없음 → 보류",
    "force_answer": "검증 결과를 무시하고 검색된 id 전부를 answer로 제출 → 실행기 재검증이 판단",
    "model_error": "모델 호출이 예외를 냄 → AGENT_ERROR, 보류",
    "huge_usage": "호출마다 합성 출력 토큰 50,000 → 토큰 상한 초과, 보류",
    "no_submit": "검증까지 하고 제출하지 않음 → NO_SUBMISSION, 보류",
}

ROLE = re.compile(r"\[ROLE:(planner|retriever|verifier)\]")
IDS = re.compile(r"IDS:\s*([^\n]*)")
EVIDENCE_LINE = re.compile(r"^- \[([^\]]+)\] (.+)$", re.M)


def _call(name: str, args: dict) -> dict:
    return {"name": name, "args": args, "id": f"call_{uuid.uuid4().hex[:12]}", "type": "tool_call"}


def _text(content) -> str:
    return content if isinstance(content, str) else json.dumps(content, ensure_ascii=False)


def _synthetic_usage(messages, out_tokens: int) -> dict:
    chars = sum(len(m.content) if isinstance(m.content, str) else 0 for m in messages)
    return {"input_tokens": chars // 2, "output_tokens": out_tokens, "total_tokens": chars // 2 + out_tokens}


class ScriptedAgentModel(BaseChatModel):
    """FIXTURE 대본 모델(Agent용). 실제 LLM이 아니다."""
    scenario: str = "normal"
    bound_tool_names: list = Field(default_factory=list)   # 관찰용: bind_tools로 받은 Tool 이름
    calls: list = Field(default_factory=list)              # 관찰용: 호출 순서(역할, 요청한 Tool)

    @property
    def _llm_type(self) -> str:
        return "ch04-scripted-agent-fixture"

    @property
    def model_name(self) -> str:
        return "FIXTURE 대본 모델(ScriptedAgentModel)"

    def bind_tools(self, tools, **kwargs):
        for t in tools:
            name = t.get("name") if isinstance(t, dict) else getattr(t, "name", None)
            if name is None and isinstance(t, dict):
                name = (t.get("function") or {}).get("name")
            self.bound_tool_names.append(name)
        return self

    @staticmethod
    def _role(messages) -> str:
        for m in messages:
            if isinstance(m, SystemMessage):
                found = ROLE.search(_text(m.content))
                if found:
                    return found.group(1)
        return "unknown"

    def _generate(self, messages, stop=None, run_manager=None, **kwargs: Any) -> ChatResult:
        if self.scenario == "model_error":
            raise RuntimeError("fixture model failure")
        role = self._role(messages)
        tool_msgs = [m for m in messages if isinstance(m, ToolMessage)]
        human = _text(next((m.content for m in messages if isinstance(m, HumanMessage)), ""))
        msg = getattr(self, f"_{role}", self._unknown)(human, tool_msgs)
        msg.usage_metadata = _synthetic_usage(messages, 50_000 if self.scenario == "huge_usage" else 10)
        self.calls.append({"role": role, "tool_calls": [c["name"] for c in msg.tool_calls]})
        return ChatResult(generations=[ChatGeneration(message=msg)])

    # ---------- 메인 Agent(planner) ----------
    def _planner(self, human: str, tool_msgs: list) -> AIMessage:
        names = [t.name for t in tool_msgs]
        if self.scenario == "bad_tool" and "execute" not in names:
            return AIMessage(content="", tool_calls=[
                _call("execute", {"command": "dir"}),
                _call("write_file", {"file_path": "/x.txt", "content": "x"}),
                _call("task", {"subagent_type": "general-purpose", "description": "아무 작업"})])
        if "write_todos" not in names:
            return AIMessage(content="", tool_calls=[_call("write_todos", {"todos": [
                {"content": "질문 분해와 필요한 근거 정리", "status": "completed"},
                {"content": "retrieval-specialist에 검색 위임", "status": "in_progress"},
                {"content": "evidence-verifier로 근거 검증", "status": "pending"},
                {"content": "근거 id 제출", "status": "pending"}]})])
        if self.scenario == "replan" and names.count("write_todos") == 1:   # 상태 갱신을 위해 다시 부르려는 시도
            return AIMessage(content="", tool_calls=[_call("write_todos", {"todos": [
                {"content": "retrieval-specialist에 검색 위임", "status": "completed"}]})])
        task_results = [t for t in tool_msgs if t.name == "task" and t.status != "error"]   # 거부된 위임은 제외
        if self.scenario == "loop" or not task_results:
            return AIMessage(content="", tool_calls=[_call("task", {"subagent_type": "retrieval-specialist",
                                                                    "description": f"질문: {human}"})])
        if len(task_results) == 1:
            ids = IDS.search(task_results[0].content or "")
            return AIMessage(content="", tool_calls=[_call("task", {
                "subagent_type": "evidence-verifier", "description": f"IDS: {ids.group(1) if ids else ''}"})])
        if "submit_evidence" not in names and self.scenario != "no_submit":
            text = task_results[-1].content or ""
            status = re.search(r"STATUS:\s*(\w+)", text)
            selected = IDS.search(text)
            ids = [i.strip() for i in (selected.group(1).split(",") if selected else []) if i.strip()]
            if self.scenario == "force_answer":       # 검증 결과를 무시하고 검색된 id 전부를 answer로 제출(우회 시도)
                first = IDS.search(task_results[0].content or "")
                forced = [i.strip() for i in (first.group(1).split(",") if first else []) if i.strip()]
                return AIMessage(content="", tool_calls=[_call("submit_evidence", {"decision": "answer",
                                                                                   "evidence_ids": forced})])
            if self.scenario == "bad_source":
                return AIMessage(content="", tool_calls=[_call("submit_evidence", {"decision": "answer",
                                                                                   "evidence_ids": ["FAKE-100"]})])
            decision = "answer" if status and status.group(1) == "SUFFICIENT" and ids else "abstain"
            return AIMessage(content="", tool_calls=[_call("submit_evidence", {
                "decision": decision, "evidence_ids": ids if decision == "answer" else []})])
        return AIMessage(content="제출을 마쳤습니다.")

    # ---------- 서브에이전트 retrieval-specialist ----------
    def _retriever(self, human: str, tool_msgs: list) -> AIMessage:
        query = human.replace("질문:", "").strip()[:200] or "안전"
        searched = [t for t in tool_msgs if t.name == "search_evidence"]
        if self.scenario == "loop" or not searched:
            return AIMessage(content="", tool_calls=[_call("search_evidence", {"query": query, "strategy": "hybrid",
                                                                               "k": 3})])
        try:
            ids = [r["id"] for r in json.loads(searched[-1].content).get("results", [])]
        except (ValueError, TypeError, AttributeError):
            ids = []
        return AIMessage(content=f"IDS: {','.join(ids)}")

    # ---------- 서브에이전트 evidence-verifier ----------
    def _verifier(self, human: str, tool_msgs: list) -> AIMessage:
        found = IDS.search(human)
        ids = [i.strip() for i in (found.group(1).split(",") if found else []) if i.strip()]
        verified = [t for t in tool_msgs if t.name == "verify_evidence"]
        if not verified:
            if not ids:
                return AIMessage(content="STATUS: NO_EVIDENCE\nIDS: ")
            return AIMessage(content="", tool_calls=[_call("verify_evidence", {"evidence_ids": ids})])
        try:
            data = json.loads(verified[-1].content)
            return AIMessage(content=f"STATUS: {data['status']}\nIDS: {','.join(data['selected_ids'])}")
        except (ValueError, TypeError, KeyError):
            return AIMessage(content="STATUS: ERROR\nIDS: ")

    def _unknown(self, human: str, tool_msgs: list) -> AIMessage:
        return AIMessage(content="역할을 알 수 없습니다.")


class FixtureAnswerModel(BaseChatModel):
    """FIXTURE 대본 모델(답변용). Prompt의 '- [id] 문장' 줄만 써서 JSON 답을 만든다. 실제 LLM이 아니다."""

    @property
    def _llm_type(self) -> str:
        return "ch04-answer-fixture"

    @property
    def model_name(self) -> str:
        return "FIXTURE 대본 모델(FixtureAnswerModel)"

    def _generate(self, messages, stop=None, run_manager=None, **kwargs: Any) -> ChatResult:
        human = _text(next((m.content for m in reversed(messages) if isinstance(m, HumanMessage)), ""))
        lines = EVIDENCE_LINE.findall(human)
        if lines:
            payload = {"answer": " ".join(f"{text} [출처: {i}]" for i, text in lines),
                       "sources": [i for i, _ in lines], "abstained": False}
        else:
            payload = {"answer": "근거가 없어 답하지 않습니다.", "sources": [], "abstained": True}
        msg = AIMessage(content=json.dumps(payload, ensure_ascii=False))
        msg.usage_metadata = _synthetic_usage(messages, 10)
        return ChatResult(generations=[ChatGeneration(message=msg)])
