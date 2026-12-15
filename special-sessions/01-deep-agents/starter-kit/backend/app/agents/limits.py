"""실행 한도(코드로 강제)와 역할별 Tool 허용 목록 Middleware.

- BudgetCallback(raise_error=True): 메인·서브에이전트의 모든 Chat Model 호출 수, 실제 usage 토큰, 전체 실행 시간 상한.
- GuardMiddleware(AgentMiddleware): 역할별 허용 Tool만 모델에 노출하고, 허용되지 않은 호출은 실행하지 않는다.
  task(위임)는 허용된 subagent_type만 통과. 실제 Tool 실행 전후에 tool_started/tool_completed 등 이벤트를 기록한다
  (스트리밍 이벤트는 이 실제 실행 지점에서만 생성되므로 가짜 진행 이벤트가 없다).
- 그래프 단계 상한은 invoke config의 recursion_limit.
Shell(execute)·glob·grep·delete Tool은 어떤 역할에도 허용하지 않는다.
"""
from __future__ import annotations

import json
import threading
import time
from dataclasses import dataclass, field
from typing import Callable

from langchain.agents.middleware import AgentMiddleware
from langchain_core.callbacks import BaseCallbackHandler
from langchain_core.messages import ToolMessage

FORBIDDEN_TOOLS = frozenset({"execute", "glob", "grep", "delete"})
FILE_WRITE_TOOLS = frozenset({"write_file", "edit_file"})


@dataclass(frozen=True)
class AgentLimits:
    max_steps: int = 120
    max_model_calls: int = 40
    max_tool_calls: int = 40
    max_subagent_calls: int = 4
    max_search_calls: int = 6
    max_total_tokens: int = 400_000
    max_wall_seconds: float = 420.0

    def as_dict(self) -> dict:
        return dict(self.__dict__)


class BudgetExceeded(RuntimeError):
    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


@dataclass
class Budget:
    limits: AgentLimits
    started: float = field(default_factory=time.monotonic)
    model_calls: int = 0
    tool_calls: int = 0
    search_calls: int = 0
    subagent_calls: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    reasoning_tokens: int = 0
    first_model_output_s: float | None = None
    blocked_tools: list = field(default_factory=list)
    exceeded: str | None = None
    by_model: dict = field(default_factory=dict)     # 모델별 호출 수·입출력 토큰(역할별 모델 비용 계산용)
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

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

    def add_usage(self, usage: dict | None, model: str | None = None) -> None:
        with self._lock:
            if self.first_model_output_s is None:
                self.first_model_output_s = round(self.elapsed(), 3)
            m = self.by_model.setdefault(model or "unknown", {"calls": 0, "input_tokens": 0, "output_tokens": 0})
            m["calls"] += 1
            if not usage:
                return
            m["input_tokens"] += int(usage.get("input_tokens") or 0)
            m["output_tokens"] += int(usage.get("output_tokens") or 0)
            self.input_tokens += int(usage.get("input_tokens") or 0)
            self.output_tokens += int(usage.get("output_tokens") or 0)
            self.reasoning_tokens += int((usage.get("output_token_details") or {}).get("reasoning") or 0)
            if self.input_tokens + self.output_tokens > self.limits.max_total_tokens:
                self._fail("MAX_TOTAL_TOKENS")

    def charge_tool(self, name: str) -> str | None:
        with self._lock:
            if self.exceeded:
                return self.exceeded
            if self.elapsed() > self.limits.max_wall_seconds:
                self.exceeded = "MAX_WALL_TIME"
            elif self.tool_calls >= self.limits.max_tool_calls:
                self.exceeded = "MAX_TOOL_CALLS"
            elif name == "task" and self.subagent_calls >= self.limits.max_subagent_calls:
                self.exceeded = "MAX_SUBAGENT_CALLS"
            elif name == "search_safety_documents" and self.search_calls >= self.limits.max_search_calls:
                return "MAX_SEARCH_CALLS"          # 검색만 거절하고 실행은 계속(Agent가 보유 근거로 판단)
            if self.exceeded:
                return self.exceeded
            self.tool_calls += 1
            self.subagent_calls += name == "task"
            self.search_calls += name == "search_safety_documents"
            return None

    def summary(self) -> dict:
        return {"limits": self.limits.as_dict(), "model_calls": self.model_calls, "tool_calls": self.tool_calls,
                "search_calls": self.search_calls, "subagent_calls": self.subagent_calls,
                "input_tokens": self.input_tokens, "output_tokens": self.output_tokens,
                "reasoning_tokens": self.reasoning_tokens, "total_tokens": self.input_tokens + self.output_tokens,
                "first_model_output_s": self.first_model_output_s, "elapsed_s": round(self.elapsed(), 3),
                "blocked_tools": list(self.blocked_tools), "exceeded": self.exceeded,
                "by_model": {k: dict(v) for k, v in self.by_model.items()}}


CUMULATIVE_PHASES = ("initial", "nudge", "policy_reject")   # 같은 Budget을 공유 → 각 값은 그 시점까지의 누적
SEPARATE_PHASES = ("resume",)                                # 새 Budget → 그 단계만의 증분


def total_usage(usage: dict | None) -> dict:
    """runs.usage의 단계별 기록을 한 번씩만 센 합계로 만든다.

    initial·nudge·policy_reject는 같은 Budget의 누적 스냅샷이므로 가장 큰 값 하나만 쓰고,
    resume은 별도 Budget이므로 더한다. 화면(usageTotal)과 같은 규칙이다.
    """
    usage = usage or {}
    keys = ("model_calls", "tool_calls", "search_calls", "subagent_calls", "input_tokens", "output_tokens",
            "total_tokens")
    tot = {k: 0 for k in keys} | {"elapsed_s": 0.0, "by_model": {}}
    cum = [usage[p] for p in CUMULATIVE_PHASES if isinstance(usage.get(p), dict)]
    picked = ([max(cum, key=lambda s: (int(s.get("model_calls") or 0), int(s.get("total_tokens") or 0)))] if cum else []) \
        + [usage[p] for p in SEPARATE_PHASES if isinstance(usage.get(p), dict)]
    for s in picked:
        for k in keys:
            tot[k] += int(s.get(k) or 0)
        tot["elapsed_s"] += float(s.get("elapsed_s") or 0)
        for m, u in (s.get("by_model") or {}).items():
            acc = tot["by_model"].setdefault(m, {"calls": 0, "input_tokens": 0, "output_tokens": 0})
            for k in acc:
                acc[k] += int(u.get(k) or 0)
    return tot


class BudgetCallback(BaseCallbackHandler):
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
        meta = getattr(message, "response_metadata", None) or {}
        self.budget.add_usage(getattr(message, "usage_metadata", None), meta.get("model_name") or meta.get("model"))


Emit = Callable[[str, dict], None]


def _short(value, limit: int = 300) -> str:
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, default=str)
    return text if len(text) <= limit else text[:limit] + " …"


class GuardMiddleware(AgentMiddleware):
    """역할별 Tool 허용 목록 강제 + 실제 실행 이벤트 기록. 같은 Budget을 메인·서브에이전트가 공유한다."""

    def __init__(self, budget: Budget, role: str, allowed_tools: set[str], emit: Emit,
                 allowed_subagents: frozenset[str] = frozenset(), requires: dict[str, str] | None = None):
        super().__init__()
        self.budget = budget
        self.role = role
        self.allowed_tools = frozenset(allowed_tools) - FORBIDDEN_TOOLS
        self.allowed_subagents = frozenset(allowed_subagents)
        self.emit = emit
        # 위임 순서 제약: {'safety-analyst': 'research-analyst'} → research 완료 전 analysis 위임 거절
        self.requires = requires or {}
        self.completed_subagents: set[str] = set()

    @property
    def name(self) -> str:
        return f"SafetyMateGuard[{self.role}]"

    @staticmethod
    def _tool_name(tool) -> str:
        return tool.get("name") if isinstance(tool, dict) else getattr(tool, "name", "")

    def wrap_model_call(self, request, handler):
        visible = [t for t in request.tools if self._tool_name(t) in self.allowed_tools]
        return handler(request.override(tools=visible))

    def _reject(self, request, code: str) -> ToolMessage:
        call = request.tool_call
        self.budget.blocked_tools.append({"role": self.role, "tool": call.get("name"), "code": code})
        self.emit("tool_blocked", {"agent": self.role, "tool": call.get("name"), "code": code})
        return ToolMessage(content=f"ERROR {code}: tool call was not executed.", tool_call_id=call["id"],
                           name=call.get("name"), status="error")

    def wrap_tool_call(self, request, handler):
        call = request.tool_call
        name = call.get("name", "")
        args = call.get("args") or {}
        if name not in self.allowed_tools:
            return self._reject(request, "TOOL_NOT_ALLOWED")
        if name == "task" and args.get("subagent_type") not in self.allowed_subagents:
            return self._reject(request, "SUBAGENT_NOT_ALLOWED")
        needed = self.requires.get(args.get("subagent_type", "")) if name == "task" else None
        if needed and needed not in self.completed_subagents:
            return self._reject(request, f"WAIT_FOR_{needed.upper().replace('-', '_')}")
        code = self.budget.charge_tool(name)
        if code:
            return self._reject(request, code)
        if name == "task":
            self.emit("subagent_started", {"agent": self.role, "subagent": args.get("subagent_type"),
                                           "description": _short(args.get("description", ""), 400)})
        elif name == "write_todos":
            self.emit("plan_updated", {"agent": self.role, "todos": args.get("todos", [])})
        else:
            self.emit("tool_started", {"agent": self.role, "tool": name, "args": _short(args)})
        t0 = time.perf_counter()
        result = handler(request)
        ms = round((time.perf_counter() - t0) * 1000)
        msg = result
        if not isinstance(result, ToolMessage):          # task·write_todos 등은 Command(update={'messages': [...]})를 반환
            msgs = (getattr(result, "update", None) or {}).get("messages") or []
            msg = msgs[-1] if msgs else None
        status = getattr(msg, "status", "success") if isinstance(msg, ToolMessage) else "success"
        content = getattr(msg, "content", "") if isinstance(msg, ToolMessage) else ""
        if name == "task":
            if status != "error":
                self.completed_subagents.add(args.get("subagent_type"))
            self.emit("subagent_completed", {"agent": self.role, "subagent": args.get("subagent_type"), "ms": ms,
                                             "status": status, "result_preview": _short(content, 500)})
        elif name != "write_todos":
            self.emit("tool_completed", {"agent": self.role, "tool": name, "ms": ms, "status": status,
                                         "result_preview": _short(content, 300)})
            if name in FILE_WRITE_TOOLS and status != "error" and not str(content).lower().startswith("error"):
                self.emit("file_created" if name == "write_file" else "file_updated",
                          {"agent": self.role, "path": args.get("file_path")})
        return result
