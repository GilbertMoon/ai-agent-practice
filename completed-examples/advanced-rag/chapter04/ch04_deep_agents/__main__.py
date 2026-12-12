"""python -m ch04_deep_agents <명령> — Chapter 04 Deep Agents 학생 실습 CLI(FIXTURE 대본 모델, 외부 호출 0).

명령
  step N                       STEP N(1~10)을 실행하고 설명과 관찰 결과를 출력한다.
  run --question "..." [--scenario 이름] [--max-model-calls N ...]
                               질문 하나를 Deep Agent로 실행한다.
  scenarios                    FIXTURE 대본(시나리오) 목록과 대표 결과를 출력한다.
  limits                       기본 실행 한도를 출력한다.
LIVE(실제 모델)는 --live 플래그와 환경변수가 모두 있어야만 만든다(live.py). 학생 실습에서는 쓰지 않는다.
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import sys
from dataclasses import replace

os.environ["LANGSMITH_TRACING"] = "false"
os.environ["LANGCHAIN_TRACING_V2"] = "false"

from ch04_deep_agents import live  # noqa: E402
from ch04_deep_agents.agent import run_deep_agent  # noqa: E402
from ch04_deep_agents.fixture_model import SCENARIOS  # noqa: E402
from ch04_deep_agents.limits import AgentLimits  # noqa: E402
from ch04_deep_agents.steps import Q_COMPOSITE, STEPS  # noqa: E402

LIMIT_ARGS = ("max_steps", "max_model_calls", "max_tool_calls", "max_search_calls", "max_subagent_calls",
              "max_research_rounds", "max_total_tokens", "max_wall_seconds")
RUN_KEYS = ("question", "scenario", "agent_model", "agent_status", "agent_error_type", "reason", "todos",
            "searches", "retrieved_ids", "prefilter_excluded", "submission", "reverify", "answer", "abstained",
            "cited_ids", "chain", "review", "tool_errors", "usage")


def _dump(obj) -> None:
    sys.stdout.write(json.dumps(obj, ensure_ascii=False, indent=1) + "\n")


def _pretty(data: dict) -> None:
    """한 항목을 한 줄로 출력한다. dict 목록은 항목마다 한 줄씩."""
    for key, value in data.items():
        if isinstance(value, list) and value and all(isinstance(v, dict) for v in value):
            print(f" {key}:")
            for v in value:
                print("   " + json.dumps(v, ensure_ascii=False))
        elif isinstance(value, dict) and value and all(isinstance(v, (list, dict)) for v in value.values()):
            print(f" {key}:")
            for k, v in value.items():
                print(f"   {k}: " + json.dumps(v, ensure_ascii=False))
        else:
            print(f" {key}: " + json.dumps(value, ensure_ascii=False))


def _limits(args) -> AgentLimits:
    changes = {k: getattr(args, k) for k in LIMIT_ARGS if getattr(args, k) is not None}
    return replace(AgentLimits(), **changes)


def _run_summary(r: dict) -> dict:
    b = r["budget"]
    return {**{k: r[k] for k in RUN_KEYS},
            "budget": {k: b[k] for k in ("model_calls", "tool_calls", "search_calls", "subagent_calls",
                                         "research_rounds", "total_tokens", "exceeded", "blocked_tools", "rejected")},
            "events": [e["tool"] + (f"({e['subagent_type']})" if e.get("subagent_type") else "") for e in b["events"]]}


def main(argv=None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    logging.getLogger("langchain_core.callbacks.manager").setLevel(logging.CRITICAL)   # 한도 초과 콜백 경고 줄 숨김
    p = argparse.ArgumentParser(prog="python -m ch04_deep_agents", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("command", choices=["step", "run", "scenarios", "limits"])
    p.add_argument("n", nargs="?", type=int, choices=sorted(STEPS))
    p.add_argument("--question", default=Q_COMPOSITE)
    p.add_argument("--scenario", default="normal", choices=sorted(SCENARIOS))
    p.add_argument("--live", action="store_true", help="LIVE 요청(환경변수 조건도 필요). 학생 실습에서는 쓰지 않는다.")
    p.add_argument("--full", action="store_true", help="run 결과 전체(trace 포함)를 출력한다.")
    for name in LIMIT_ARGS:
        p.add_argument("--" + name.replace("_", "-"), dest=name, type=float if name == "max_wall_seconds" else int)
    args = p.parse_args(argv)

    if args.command == "step":
        if args.n is None:
            p.error("step 번호(1~10)가 필요합니다. 예: python -m ch04_deep_agents step 1")
        title, lines, data = STEPS[args.n]()
        print(f"[STEP {args.n}] {title}  (FIXTURE 대본 모델 · 외부 호출 0 · 토큰은 합성 값)")
        for line in lines:
            print("  - " + line)
        print("관찰 결과:")
        _pretty(data)
        return 0
    if args.command == "limits":
        _dump(AgentLimits().as_dict())
        return 0
    if args.command == "scenarios":
        rows = []
        for name, desc in SCENARIOS.items():
            r = run_deep_agent(Q_COMPOSITE, scenario=name)
            rows.append({"scenario": name, "설명": desc, "agent_status": r["agent_status"], "reason": r["reason"],
                         "abstained": r["abstained"], "cited_ids": r["cited_ids"],
                         "agent_model_calls": r["budget"]["model_calls"],
                         "blocked": [f"{b['tool']}:{b['code']}" for b in r["budget"]["blocked_tools"]],
                         "rejected": sorted({x["code"] for x in r["budget"]["rejected"]})})
        print(f"질문: {Q_COMPOSITE}  (FIXTURE 대본 모델 · 외부 호출 0)")
        _pretty({"scenarios": rows})
        return 0
    # run
    agent_model = answer_model = None
    if args.live:
        try:
            agent_model = answer_model = live.build_live_model(cli_flag=True)
        except live.LiveDisabled as exc:
            _dump({"live": "OFF", "reason": str(exc), "status": live.live_status(True)})
            return 2
    r = run_deep_agent(args.question, scenario=args.scenario, limits=_limits(args), agent_model=agent_model,
                       answer_model=answer_model)
    _dump(r if args.full else _run_summary(r))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
