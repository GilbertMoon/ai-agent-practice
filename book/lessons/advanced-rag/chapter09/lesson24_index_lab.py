from typing import TypedDict, Literal
from pydantic import BaseModel, ConfigDict, ValidationError
from langgraph.graph import StateGraph, START, END

class Args(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    artifact_id: Literal["SYN-PDF-01"]
    digest: Literal["synthetic-v1"]

permissions = {"parser": "inspect_pdf", "quality": "verify_quality"}

def dispatch(role, tool, args, fault):
    if permissions.get(role) != tool or role not in permissions:
        return {"status": "FORBIDDEN_TOOL"}
    try:
        a = Args.model_validate(args)
    except ValidationError:
        return {"status": "INVALID_ARGS"}
    if fault == role:
        return {"status": "ERROR"}
    return {"status": "OK", "artifact_id": a.artifact_id,
            "digest": a.digest}

class WorkerState(TypedDict, total=False):
    task: dict
    fault: str
    result: dict

def worker_graph(role):
    def work(s):
        t = s["task"]
        r = (dispatch(role, permissions[role], t["args"], s["fault"])
             if t["role"] == role else {"status": "ROLE_MISMATCH"})
        return {"result": {"task_id": t["task_id"],
                           "role": role, **r}}
    g = StateGraph(WorkerState)
    g.add_node("work", work)
    g.add_edge(START, "work")
    g.add_edge("work", END)
    return g.compile()

workers = {role: worker_graph(role) for role in permissions}

class State(TypedDict, total=False):
    budget: int
    fault: str
    status: str
    calls: int
    results: list[dict]

def supervisor(s):
    return {"status": "PLANNED" if s["budget"] >= 2
            else "BUDGET_EXHAUSTED"}

def execute(s):
    rows = []
    args = {"artifact_id": "SYN-PDF-01", "digest": "synthetic-v1"}
    for role in ("parser", "quality"):
        task = {"task_id": role + "-1", "role": role,
                "args": dict(args)}
        r = workers[role].invoke(
            {"task": task, "fault": s["fault"]})["result"]
        rows.append(r)
        if r["status"] != "OK":
            break
        # Pass only validated artifact references to the next role.
        if (r["task_id"] != task["task_id"] or r["role"] != role
                or r["artifact_id"] != args["artifact_id"]
                or r["digest"] != args["digest"]):
            break
        args = {"artifact_id": r["artifact_id"], "digest": r["digest"]}
    return {"results": rows, "calls": len(rows)}

def merge(s):
    rows = s["results"]
    expected = {"parser-1": "parser", "quality-1": "quality"}
    ok = (len(rows) == 2 and
          {r["task_id"]: r["role"] for r in rows} == expected and
          all(r["status"] == "OK" and
              r.get("artifact_id") == "SYN-PDF-01" and
              r.get("digest") == "synthetic-v1" for r in rows))
    return {"status": "WAITING_APPROVAL" if ok else "HOLD"}

g = StateGraph(State)
for name, fn in [("supervisor", supervisor), ("execute", execute),
                 ("merge", merge)]:
    g.add_node(name, fn)
g.add_edge(START, "supervisor")
g.add_conditional_edges("supervisor",
    lambda s: "execute" if s["status"] == "PLANNED" else END,
    {"execute": "execute", END: END})
g.add_edge("execute", "merge")
g.add_edge("merge", END)
graph = g.compile()

for budget, fault, status, calls in [
    (2, "none", "WAITING_APPROVAL", 2),
    (1, "none", "BUDGET_EXHAUSTED", 0),
    (2, "parser", "HOLD", 1),
    (2, "quality", "HOLD", 2)]:
    r = graph.invoke({"budget": budget, "fault": fault,
                      "calls": 0, "results": []})
    assert r["status"] == status and r["calls"] == calls
    print(budget, fault, r)
assert dispatch("parser", "verify_quality", {}, "none")["status"] == "FORBIDDEN_TOOL"
assert dispatch("parser", "store_document", {}, "none")["status"] == "FORBIDDEN_TOOL"
assert dispatch("quality", "verify_quality", {"artifact_id": "other"},
                "none")["status"] == "INVALID_ARGS"
print(graph.get_graph().draw_mermaid())
