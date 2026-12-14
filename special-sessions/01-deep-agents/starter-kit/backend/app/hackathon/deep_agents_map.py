"""기존 Deep Agents 구성(app/agents/builder.py)이 경로 B 구조에서 어디에 해당하는지 설명한다.

새 Deep Agent를 만들지 않는다. 경로 B의 LangGraph 그래프(ingest_graph·query_graph)는 '정해진 순서의 파이프라인'이고,
기존 SafetyMate Coordinator는 '모델이 순서를 정하는 에이전트'다. 둘 다 LangGraph 위에서 돈다
(create_deep_agent가 돌려주는 것도 컴파일된 LangGraph 그래프다).

| 경로 B 구성요소                         | 기존 Deep Agents 구성(builder.py·runs.py)                                  |
|----------------------------------------|---------------------------------------------------------------------------|
| 그래프 노드 순서(load→…→index)          | write_todos(TodoListMiddleware) 계획 — 모델이 순서를 정하고 진행 상태를 남김 |
| query_graph의 retrieve 노드             | research-analyst Subagent의 search_safety_documents Tool                   |
| 노드 사이 상태(State)                   | 작업공간 파일시스템(FilesystemBackend: /research.md, /evidence.json, /analysis.md) |
| 노드 분리                               | task Tool → Subagent 위임(research-analyst, safety-analyst)               |
| verify_evidence·validate_citations      | 서버 확정 규칙 decisions.finalize(모델이 우회 불가)                         |
| interrupt_before=["human_review"]        | interrupt_on={send_review_request: approve/reject}(HITL)                  |
| checkpointer(InMemorySaver/PostgresSaver)| PostgresSaver(ss01_checkpoints 스키마, thread_id=run_id) — 재시작 후 재개   |

제출용으로 경로 B를 붙일 때는 Deep Agent의 Tool 안에서 경로 B 그래프를 부르는 방식(예: 검색 Tool이 query_graph의
retrieve·verify를 사용)이 가장 변경이 적다. Coordinator·Subagent·HITL·Checkpointer는 그대로 둔다.
"""
from __future__ import annotations

MAPPING = [
    ("그래프 노드 순서", "write_todos 계획(TodoListMiddleware)"),
    ("retrieve 노드", "research-analyst의 search_safety_documents"),
    ("노드 사이 State", "FilesystemBackend 작업공간 파일(/research.md 등)"),
    ("노드 분리", "task Tool → Subagent 위임"),
    ("verify_evidence·validate_citations", "decisions.finalize 서버 확정 규칙"),
    ("interrupt_before human_review", "interrupt_on send_review_request(HITL)"),
    ("checkpointer", "PostgresSaver(ss01_checkpoints, thread_id=run_id)"),
]


def describe_existing_agent() -> dict:
    """builder.py의 상수를 읽어 현재 Coordinator·Subagent·HITL 구성을 돌려준다(모델·DB 호출 없음)."""
    from app.agents import builder as b
    return {
        "coordinator": {"tools": sorted(b.MAIN_TOOLS), "planning": "write_todos" in b.MAIN_TOOLS,
                        "delegation": "task" in b.MAIN_TOOLS},
        "subagents": {"research-analyst": sorted(b.RESEARCH_TOOLS), "safety-analyst": sorted(b.ANALYSIS_TOOLS)},
        "subagent_names": sorted(b.SUBAGENTS),
        "filesystem": {"read": sorted(b.FS_READ), "write": sorted(b.FS_WRITE),
                       "backend": "FilesystemBackend(root_dir=<workspace>/<user>/<run>, virtual_mode=True)"},
        "hitl_tool": b.HITL_TOOL,
        "hitl_in_coordinator": b.HITL_TOOL in b.MAIN_TOOLS,
        "excluded_builtins": sorted(b.EXCLUDED_BUILTINS),
        "checkpointer": "PostgresSaver(schema ss01_checkpoints, thread_id=run_id) — app.runs.get_checkpointer",
        "mapping": [{"path_b": a, "deep_agents": d} for a, d in MAPPING],
    }
