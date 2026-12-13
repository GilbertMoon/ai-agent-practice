"""2교시 첫 Deep Agent 실행: 질문 1개 → 계획(write_todos) → 검색 Tool 호출 → 근거 인용 답변.

    python -m app.cli.ask --question "비계 작업발판 추락을 막으려면?"            # Live: 실제 LLM + 1교시 pgvector 색인
    python -m app.cli.ask --offline --question "비계 작업발판 추락을 막으려면?"  # 오프라인: 대본 모델 + 합성 코퍼스

Live에서 LANGSMITH_API_KEY가 있고 LANGSMITH_TRACING=true이면 Trace가 SS01_LANGSMITH_PROJECT(기본 ss01-starter-kit)에 남는다.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
import uuid

from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

from app import db
from app.config import configure_tracing_env, get_settings


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--question", required=True)
    ap.add_argument("--offline", action="store_true")
    a = ap.parse_args()
    if a.offline:
        from app.cli.replay import use_offline
        use_offline()
        from app.agents.fixture_model import ScriptedAgentModel
        from app.agents.offline import KeywordRetriever
        model, retriever = ScriptedAgentModel(script="basic"), KeywordRetriever()
    else:
        s = get_settings()
        if not s.live_ready:
            print("ASK: FAIL — Live 실행에는 OPENAI_API_KEY·CHAT_MODEL·임베딩 모델 설정이 필요합니다. 키가 없으면 -Offline을 쓰세요.")
            return 1
        from app.readiness import describe, index_status
        st = index_status()
        if not st["ready"]:
            # 색인이 비어 있으면 모델을 부르지 않는다. (색인은 있는데 질문 관련 근거가 0건인 경우는 아래에서 정상 진행)
            print(f"ASK: INDEX_NOT_READY — {describe(st)}")
            print("  모델을 호출하지 않았습니다(비용 0).")
            return 2
        from app.runs import default_model
        from app.retrieval import Retriever
        model, retriever = default_model(), Retriever()
    configure_tracing_env()
    from app.agents.basic_agent import build_basic_agent
    agent = build_basic_agent(model, retriever)                                   # TODO 2-1, 2-2
    root_id = str(uuid.uuid4())
    t0 = time.perf_counter()
    result = agent.invoke({"messages": [HumanMessage(content=a.question)]},
                          {"run_name": "ss01_basic_agent", "run_id": root_id, "tags": ["ss01", "basic-agent"],
                           "recursion_limit": 30})
    elapsed = round(time.perf_counter() - t0, 1)
    msgs = result.get("messages", [])
    calls = [tc for m in msgs if isinstance(m, AIMessage) for tc in (m.tool_calls or [])]
    tool_msgs = [m for m in msgs if isinstance(m, ToolMessage)]
    # 모델에 따라 content가 문자열 또는 블록 목록이다. .text는 둘 다 글자만 모아 준다.
    answer = next((m.text for m in reversed(msgs) if isinstance(m, AIMessage) and m.text), "")
    if not isinstance(answer, str):
        answer = json.dumps(answer, ensure_ascii=False)
    print("== 계획(todos)")
    for t in result.get("todos") or []:
        print(f"  [{t.get('status')}] {t.get('content')}")
    print("== 도구 호출(순서)")
    for i, tc in enumerate(calls, 1):
        print(f"  {i}. {tc['name']} {json.dumps(tc.get('args'), ensure_ascii=False)[:120]}")
    print("== 답변")
    print(answer)
    s = get_settings()
    print("== 실행 정보")
    print(f"  모드: {'오프라인 대본(실제 LLM 아님)' if a.offline else 'Live ' + s.chat_model}, 모델 메시지 {len(msgs)}개, "
          f"도구 결과 {len(tool_msgs)}개, {elapsed}초")
    if s.langsmith_tracing and not a.offline:
        print(f"  LangSmith: project '{s.langsmith_project}' 의 run 'ss01_basic_agent'(run_id {root_id})를 여세요.")
    else:
        print("  LangSmith: 꺼짐(오프라인이거나 LANGSMITH_API_KEY·LANGSMITH_TRACING=true 미설정)")
    ok = bool(result.get("todos")) and any(tc["name"] == "search_documents" for tc in calls) and bool(answer.strip())
    print(f"ASK: {'PASS' if ok else 'FAIL'} — 계획 {'있음' if result.get('todos') else '없음'}, "
          f"검색 호출 {sum(tc['name'] == 'search_documents' for tc in calls)}회, 답변 {'있음' if answer.strip() else '없음'}")
    db.close_pool()
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
