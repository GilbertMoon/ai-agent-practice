"""실행 한도와 Guard(코드로 강제). 교수자 Reference의 deep_agent/limits.py와 같은 값·같은 규칙이다.

강제 지점
- BudgetCallback(LangChain 콜백, raise_error=True): 모든 Chat Model 호출(메인·서브에이전트 포함)을 호출 시작 때 세고,
  상한을 넘으면 BudgetExceeded로 실행을 멈춘다. 호출이 끝나면 usage 토큰을 더해 토큰 상한을 검사한다.
  전체 실행 시간도 모델 호출 시작 때 검사한다.
- GuardMiddleware(AgentMiddleware): 역할별 허용 Tool만 모델에 보여 주고(wrap_model_call), 허용되지 않은 Tool 호출은
  실행하지 않고 오류 ToolMessage로 돌려준다(wrap_tool_call). 한 번만 쓰는 Tool(write_todos)은 실행 뒤 숨기고,
  다시 부르면 ONCE_ONLY로 거부한다. task(서브에이전트 위임)는 허용된 subagent_type만 통과한다.
  Tool·서브에이전트·재검색 라운드 상한을 넘으면 Tool을 실행하지 않고 budget.exceeded를 기록한다
  → 다음 모델 호출 시작 때 BudgetExceeded로 멈춘다.
- 그래프 단계 상한: invoke config의 recursion_limit(max_steps). 넘으면 LangGraph가 GraphRecursionError를 낸다.
파일시스템·Shell(execute) Tool은 어떤 역할에도 허용하지 않는다.
"""
from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field

from langchain.agents.middleware import AgentMiddleware
from langchain_core.callbacks import BaseCallbackHandler
from langchain_core.messages import ToolMessage

# deepagents가 기본으로 붙이는 파일시스템·Shell Tool. 어떤 역할의 허용 목록에 넣어도 Guard가 빼 버린다.
FORBIDDEN_TOOLS = frozenset({"ls", "read_file", "write_file", "edit_file", "delete", "glob", "grep", "execute"})


@dataclass(frozen=True)
class AgentLimits:
    max_steps: int = 60               # LangGraph recursion_limit(메인 그래프 단계 수)
    max_model_calls: int = 12         # 메인 + 서브에이전트 Chat Model 호출 합계(답변 모델은 따로 센다)
    max_tool_calls: int = 12          # 허용 Tool 실행 합계(write_todos·task 포함)
    max_search_calls: int = 4         # search_evidence 실행 수
    max_subagent_calls: int = 4       # task 위임 수
    max_research_rounds: int = 2      # retrieval-specialist 위임 수(재검색 라운드)
    max_total_tokens: int = 60_000    # usage(입력 + 출력) 합계. FIXTURE에서는 합성 값
    max_wall_seconds: float = 180.0   # 전체 실행 시간(초)

    def as_dict(self) -> dict:
        return dict(self.__dict__)


class BudgetExceeded(RuntimeError):
    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


@dataclass
class Budget:
    """실행 상태: 호출 수·토큰·시간·거부 기록. 메인 Agent와 서브에이전트가 같은 Budget을 함께 쓴다."""
    limits: AgentLimits
    started: float = field(default_factory=time.monotonic)
    model_calls: int = 0
    tool_calls: int = 0
    search_calls: int = 0
    subagent_calls: int = 0
    research_rounds: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    blocked_tools: list = field(default_factory=list)    # Guard가 실행하지 않은 Tool 호출
    rejected: list = field(default_factory=list)         # Tool 안에서 거부한 입력(중복 검색, 모르는 id)
    exceeded: str | None = None
    events: list = field(default_factory=list)           # 실제로 실행한 Tool 순서
    trace: list = field(default_factory=list)            # 역할별 Tool 입력·결과 요약(관찰용)
    visible_tools: dict = field(default_factory=dict)    # 역할별로 모델에 보인 Tool
    hidden_tools: dict = field(default_factory=dict)     # 역할별로 Guard가 숨긴 Tool
    notes: dict = field(default_factory=dict)            # 관찰용 메모(task Tool 설명 등)
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    @property
    def total_tokens(self) -> int:
        return self.input_tokens + self.output_tokens

    def elapsed(self) -> float:
        return time.monotonic() - self.started

    def _fail(self, code: str) -> None:
        self.exceeded = self.exceeded or code
        raise BudgetExceeded(code)

    def before_model(self) -> None:
        with self._lock:
            if self.exceeded:
                self._fail(self.exceeded)
            if self.elapsed() > self.limits.max_wall_seconds:
                self._fail("MAX_WALL_TIME")
            if self.model_calls >= self.limits.max_model_calls:
                self._fail("MAX_MODEL_CALLS")
            self.model_calls += 1

    def add_usage(self, usage: dict | None) -> None:
        if not usage:
            return
        with self._lock:
            self.input_tokens += int(usage.get("input_tokens") or 0)
            self.output_tokens += int(usage.get("output_tokens") or 0)
            if self.total_tokens > self.limits.max_total_tokens:
                self._fail("MAX_TOTAL_TOKENS")

    def charge_tool(self, name: str, subagent_type: str | None = None) -> str | None:
        """허용된 Tool 1회 실행 비용을 센다. 상한을 넘으면 코드를 돌려준다(그 Tool은 실행하지 않는다)."""
        with self._lock:
            if self.exceeded:
                return self.exceeded
            if self.elapsed() > self.limits.max_wall_seconds:
                self.exceeded = "MAX_WALL_TIME"
                return self.exceeded
            if self.tool_calls >= self.limits.max_tool_calls:
                self.exceeded = "MAX_TOOL_CALLS"
                return self.exceeded
            if name == "task":
                if self.subagent_calls >= self.limits.max_subagent_calls:
                    self.exceeded = "MAX_SUBAGENT_CALLS"
                    return self.exceeded
                if subagent_type == "retrieval-specialist" and self.research_rounds >= self.limits.max_research_rounds:
                    self.exceeded = "MAX_RESEARCH_ROUNDS"
                    return self.exceeded
                self.subagent_calls += 1
                if subagent_type == "retrieval-specialist":
                    self.research_rounds += 1
            self.tool_calls += 1
            self.events.append({"tool": name, **({"subagent_type": subagent_type} if subagent_type else {})})
            return None

    def charge_search(self) -> str | None:
        with self._lock:
            if self.search_calls >= self.limits.max_search_calls:
                self.exceeded = self.exceeded or "MAX_SEARCH_CALLS"
                return "MAX_SEARCH_CALLS"
            self.search_calls += 1
            return None

    def summary(self) -> dict:
        return {"limits": self.limits.as_dict(), "model_calls": self.model_calls, "tool_calls": self.tool_calls,
                "search_calls": self.search_calls, "subagent_calls": self.subagent_calls,
                "research_rounds": self.research_rounds, "input_tokens": self.input_tokens,
                "output_tokens": self.output_tokens, "total_tokens": self.total_tokens,
                "elapsed_s": round(self.elapsed(), 3), "blocked_tools": list(self.blocked_tools),
                "rejected": list(self.rejected), "exceeded": self.exceeded, "events": list(self.events)}


class BudgetCallback(BaseCallbackHandler):
    """모든 Chat Model 호출을 세고 상한을 강제한다. raise_error=True라서 예외가 실행을 멈춘다."""
    raise_error = True

    def __init__(self, budget: Budget):
        self.budget = budget

    def on_chat_model_start(self, serialized, messages, **kwargs):
        self.budget.before_model()

    def on_llm_end(self, response, **kwargs):
        try:
            message = response.generations[0][0].message
        except (AttributeError, IndexError):
            return
        self.budget.add_usage(getattr(message, "usage_metadata", None))


def _short(value, n: int = 160) -> str:
    text = value if isinstance(value, str) else str(value)
    return text if len(text) <= n else text[:n] + "…"


def _result_text(result) -> str:
    """Tool 결과(ToolMessage 또는 task의 Command)에서 본문을 꺼낸다(관찰 기록용)."""
    if isinstance(result, ToolMessage):
        return result.content if isinstance(result.content, str) else str(result.content)
    update = getattr(result, "update", None)
    if isinstance(update, dict) and update.get("messages"):
        last = update["messages"][-1]
        return last.content if isinstance(getattr(last, "content", None), str) else str(last)
    return str(result)


class GuardMiddleware(AgentMiddleware):
    """역할별 Tool 허용 목록 강제. 같은 Budget을 메인·서브에이전트가 함께 쓴다."""

    def __init__(self, budget: Budget, role: str, allowed_tools: set[str], allowed_subagents: set[str] = frozenset(),
                 once_tools: set[str] = frozenset()):
        super().__init__()
        self.budget = budget
        self.role = role
        self.allowed_tools = frozenset(allowed_tools) - FORBIDDEN_TOOLS
        self.allowed_subagents = frozenset(allowed_subagents)
        self.once_tools = frozenset(once_tools)        # 한 번 실행한 뒤에는 모델에 보이지 않는 Tool(계획 write_todos)
        self.used_once: set[str] = set()

    @property
    def name(self) -> str:
        return f"Ch04Guard[{self.role}]"

    @staticmethod
    def _tool_name(tool) -> str:
        return tool.get("name") if isinstance(tool, dict) else getattr(tool, "name", "")

    def wrap_model_call(self, request, handler):
        names = [self._tool_name(t) for t in request.tools]
        visible = [t for t in request.tools if self._tool_name(t) in self.allowed_tools
                   and self._tool_name(t) not in self.used_once]
        shown = sorted(self._tool_name(t) for t in visible)
        snapshots = self.budget.visible_tools.setdefault(self.role, [])
        if shown not in snapshots:                       # 호출마다 달라진 경우만 기록(write_todos는 1회 뒤 사라진다)
            snapshots.append(shown)
        hidden = self.budget.hidden_tools.setdefault(self.role, [])
        hidden.extend(n for n in sorted(set(names) - self.allowed_tools) if n not in hidden)   # 허용 목록 밖이라 숨긴 Tool
        for t in request.tools:                          # 관찰용: deepagents가 task 설명에 넣은 서브에이전트 목록
            if self._tool_name(t) == "task" and "task_description" not in self.budget.notes:
                self.budget.notes["task_description"] = getattr(t, "description", "") or ""
        return handler(request.override(tools=visible))

    def _reject(self, request, code: str) -> ToolMessage:
        call = request.tool_call
        self.budget.blocked_tools.append({"role": self.role, "tool": call.get("name"), "code": code})
        return ToolMessage(content=f"ERROR {code}: tool call was not executed.", tool_call_id=call["id"],
                           name=call.get("name"), status="error")

    def wrap_tool_call(self, request, handler):
        call = request.tool_call
        name = call.get("name", "")
        if name not in self.allowed_tools:
            return self._reject(request, "TOOL_NOT_ALLOWED")
        if name in self.used_once:
            return self._reject(request, "ONCE_ONLY")
        subagent_type = None
        if name == "task":
            subagent_type = (call.get("args") or {}).get("subagent_type")
            if subagent_type not in self.allowed_subagents:
                return self._reject(request, "SUBAGENT_NOT_ALLOWED")
        code = self.budget.charge_tool(name, subagent_type)
        if code:
            return self._reject(request, code)
        if name in self.once_tools:
            self.used_once.add(name)
        result = handler(request)
        self.budget.trace.append({"role": self.role, "tool": name, "args": _short(call.get("args")),
                                  "result": _short(_result_text(result))})
        return result
