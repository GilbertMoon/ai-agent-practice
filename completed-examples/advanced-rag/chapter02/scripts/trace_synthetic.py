"""B4: LangSmith Trace 실습 — 합성 입력 + FIXTURE 모델만 (LLM 호출 0, 실제 문서·질문 전송 없음).

메인 질의응답(api/index.py)은 항상 추적 OFF이고, 이 스크립트만 별도 관측 실습으로 Trace를 보낸다.
승인된 LangSmith 프로젝트가 있을 때만 실행한다. 이 프로세스의 with 블록 안에서만 추적을 켠다.
  .\\.venv\\Scripts\\python.exe scripts\\trace_synthetic.py --approved
목적지는 .env의 Agent 주소(LANGSMITH_AGENT_ID + LANGSMITH_AGENT_ENVIRONMENT)를 쓰며,
그것이 없을 때만 $env:LANGSMITH_PROJECT = '<승인된 프로젝트>' 를 지정한다(둘 다 있으면 중단).

보내는 Trace 두 개:
  1) 정상: build_prompt_input → ChatPromptTemplate → FixtureChatModel → PydanticOutputParser
  2) 오류: 같은 체인에 형식이 틀린 합성 출력 → PydanticOutputParser 단계에서 OUTPUT_INVALID
전송 후 LangSmith API로 다시 읽어 상위 Run과 자식 Run(이름·종류·상태·시간)이 실제로 저장됐는지 확인한다.
요약 Run 하나만 있는 경우는 FAIL로 본다.
"""
import argparse
import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from dotenv import load_dotenv  # noqa: E402

EXPECTED_CHILDREN = ["build_prompt_input", "ChatPromptTemplate", "FixtureChatModel", "PydanticOutputParser"]
SYNTHETIC_QUESTION = "안전대 고정장치는 D링보다 어디에 설치하나요?"  # 합성 근거(SYN-*)에 대한 질문


def read_back(client, run_id: str, wait_s: float = 30.0) -> dict:
    """저장된 상위 Run과 자식 Run을 읽는다(수집 지연이 있어 잠시 재조회, 읽기 전용)."""
    deadline = time.time() + wait_s
    while True:
        try:
            root = client.read_run(run_id)
            children = sorted(client.list_runs(trace_id=root.trace_id, is_root=False), key=lambda r: r.dotted_order)
            if len(children) >= len(EXPECTED_CHILDREN) or time.time() > deadline:
                break
        except Exception:  # 아직 수집 전
            if time.time() > deadline:
                raise
        time.sleep(2)

    def ms(r):
        return round((r.end_time - r.start_time).total_seconds() * 1000, 1) if r.end_time else None
    return {
        "project": client.read_project(project_id=root.session_id).name,
        "trace_id": str(root.trace_id), "root_run_id": str(root.id), "root_name": root.name,
        "root_status": root.status, "root_error": (root.error or "")[:80] or None, "root_ms": ms(root),
        "root_inputs_keys": sorted((root.inputs or {}).keys()), "root_outputs_keys": sorted((root.outputs or {}).keys()),
        "children": [{"name": c.name, "run_type": c.run_type, "status": c.status, "ms": ms(c),
                      "parent_is_root": str(c.parent_run_id) == str(root.id),
                      "error": (c.error or "")[:60] or None} for c in children],
        "url": client.get_run_url(run=root),
    }


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--approved", action="store_true")
    if not p.parse_args().approved:
        p.error("trace upload requires --approved")
    load_dotenv(ROOT / ".env")
    # .env의 LANGSMITH_TRACING 값과 관계없이 전역 자동 추적은 끄고, 아래 with 블록만 명시적으로 켠다.
    os.environ["LANGSMITH_TRACING"] = "false"
    os.environ["LANGCHAIN_TRACING_V2"] = "false"
    os.environ.pop("OPENAI_API_KEY", None)  # 이 실습은 실제 LLM을 쓰지 않는다(호출이 생기면 실패)
    # 목적지: 승인된 LANGSMITH_PROJECT 또는 .env의 Agent 주소(LANGSMITH_AGENT_ID + LANGSMITH_AGENT_ENVIRONMENT) 중 하나만
    project = os.getenv("LANGSMITH_PROJECT")
    agent = os.getenv("LANGSMITH_AGENT_ID") and os.getenv("LANGSMITH_AGENT_ENVIRONMENT")
    if not os.getenv("LANGSMITH_API_KEY") or not (project or agent):
        print(json.dumps({"status": "HOLD", "reason": "LANGSMITH_API_KEY and an approved destination required"}))
        return 2
    if project and agent:
        print(json.dumps({"status": "HOLD", "reason": "set either LANGSMITH_PROJECT or the agent address, not both"}))
        return 2
    from langchain_core.messages import AIMessage
    from langchain_core.runnables import RunnableLambda
    from langchain_core.tracers.context import collect_runs
    from langsmith import Client, tracing_context

    from chains.lab import chain_input
    from chains.models import FIXTURE_MODEL
    from chains.rag_chain import build_rag_chain

    client = Client()
    bad_model = RunnableLambda(lambda _: AIMessage(content='{"answer": "형식 오류 합성 응답", "sources": []}'),
                               name="FixtureChatModel")
    try:
        destination = {"project_name": project} if project else {}
        with tracing_context(enabled=True, client=client, **destination), collect_runs() as cb:
            answer = build_rag_chain(FIXTURE_MODEL).invoke(chain_input(SYNTHETIC_QUESTION),
                                                           config={"run_name": "ch02-synthetic-rag-chain"})
            try:
                build_rag_chain(bad_model).invoke(chain_input(SYNTHETIC_QUESTION),
                                                  config={"run_name": "ch02-synthetic-output-invalid"})
                invalid_raised = False
            except Exception as exc:
                invalid_raised = type(exc).__name__
        client.flush()
    finally:
        os.environ["LANGSMITH_TRACING"] = "false"
    roots = [r for r in cb.traced_runs if r.parent_run_id is None]
    traces = [read_back(client, str(r.id)) for r in roots]
    by_name = {t["root_name"]: t for t in traces}
    if set(by_name) != {"ch02-synthetic-rag-chain", "ch02-synthetic-output-invalid"}:
        print(json.dumps({"status": "FAIL", "reason": "traces not recorded", "found": sorted(by_name)}))
        return 1
    ok_trace, err_trace = by_name["ch02-synthetic-rag-chain"], by_name["ch02-synthetic-output-invalid"]
    checks = {
        "nested_children": [c["name"] for c in ok_trace["children"]] == EXPECTED_CHILDREN,
        "children_parented_to_root": all(c["parent_is_root"] for c in ok_trace["children"]),
        "ok_trace_success": ok_trace["root_status"] == "success",
        "error_trace_recorded": err_trace["root_status"] == "error" and any(
            c["name"] == "PydanticOutputParser" and c["status"] == "error" for c in err_trace["children"]),
        "invalid_raised": invalid_raised == "OutputParserException",
        "llm_calls": 0,
        "tracing_env_after": os.environ["LANGSMITH_TRACING"],
    }
    status = "PASS" if all(v for k, v in checks.items() if k not in ("llm_calls", "tracing_env_after")) else "FAIL"
    print(json.dumps({"status": status, "checks": checks, "answer_sources": answer.sources, "traces": traces},
                     ensure_ascii=False, indent=1))
    return 0 if status == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
