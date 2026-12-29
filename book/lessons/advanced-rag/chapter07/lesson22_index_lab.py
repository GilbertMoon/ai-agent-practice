import json
from typing import TypedDict, Literal
from pydantic import BaseModel, ConfigDict, ValidationError
from langchain_core.tools import StructuredTool
from langchain_core.messages import AIMessage, ToolMessage
from langgraph.graph import StateGraph, START, END

class Args(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    artifact_id: Literal["SYN-PDF-01"]

def pypdf_probe(artifact_id: str):
    """Simulated primary parser diagnostic."""
    return {"artifact_id": artifact_id, "parser": "pypdf"}

def pypdfium2_probe(artifact_id: str):
    """Simulated fallback parser diagnostic."""
    return {"artifact_id": artifact_id, "parser": "pypdfium2"}

tools = {t.name: t for t in (
    StructuredTool.from_function(pypdf_probe, args_schema=Args),
    StructuredTool.from_function(pypdfium2_probe, args_schema=Args))}

def dispatch(name, args, call_id, case):
    if name not in tools:
        result = {"error": "UNKNOWN_TOOL"}
    else:
        try:
            validated = Args.model_validate(args)
            result = tools[name].invoke(validated.model_dump())
            result["quality_ok"] = (
                case == "normal" or
                (case == "fallback" and name == "pypdfium2_probe"))
        except ValidationError:
            result = {"error": "INVALID_ARGS"}
        except Exception:
            result = {"error": "TOOL_ERROR"}
    return ToolMessage(content=json.dumps(result), tool_call_id=call_id)

class State(TypedDict, total=False):
    case: str
    budget: int
    calls: int
    used: list[str]
    selected: str
    trace: list[dict]
    status: str

def plan(s):
    if s["calls"] >= s["budget"]:
        return {"selected": "", "status": "BUDGET_EXHAUSTED"}
    for name in tools:
        if name not in s["used"]:
            return {"selected": name}
    return {"selected": "", "status": "NO_MORE_TOOLS"}

def execute(s):
    name = s["selected"]
    n = s["calls"] + 1
    call = AIMessage(content="", tool_calls=[{
        "name": name, "args": {"artifact_id": "SYN-PDF-01"},
        "id": f"parse-{n}"}]).tool_calls[0]
    msg = dispatch(call["name"], call["args"], call["id"], s["case"])
    r = json.loads(msg.content)
    status = ("ERROR" if r.get("error") else
              "WAITING_APPROVAL" if r.get("quality_ok") is True
              else "NEED_FALLBACK")
    return {"calls": n, "used": [*s["used"], name],
            "status": status, "trace": [*s["trace"], {
                "call_id": msg.tool_call_id, "tool": name,
                "status": status}]}

g = StateGraph(State)
g.add_node("plan", plan)
g.add_node("execute", execute)
g.add_edge(START, "plan")
g.add_conditional_edges("plan",
    lambda s: "execute" if s["selected"] else END,
    {"execute": "execute", END: END})
g.add_conditional_edges("execute",
    lambda s: "plan" if s["status"] == "NEED_FALLBACK" else END,
    {"plan": "plan", END: END})
graph = g.compile()
print(graph.get_graph().draw_mermaid())

for case, budget, status, calls in [
    ("normal", 2, "WAITING_APPROVAL", 1),
    ("fallback", 2, "WAITING_APPROVAL", 2),
    ("scan", 2, "BUDGET_EXHAUSTED", 2),
    ("fallback", 1, "BUDGET_EXHAUSTED", 1)]:
    r = graph.invoke({"case": case, "budget": budget,
                      "calls": 0, "used": [], "trace": []},
                     config={"recursion_limit": 12})
    assert r["status"] == status and r["calls"] == calls
    assert len(set(r["used"])) == calls
    print(case, status, calls, r["trace"])
assert json.loads(dispatch("delete_document", {}, "bad",
                           "normal").content)["error"] == "UNKNOWN_TOOL"
assert json.loads(dispatch("pypdf_probe", {"artifact_id": "other"},
                           "bad", "normal").content)["error"] == "INVALID_ARGS"
