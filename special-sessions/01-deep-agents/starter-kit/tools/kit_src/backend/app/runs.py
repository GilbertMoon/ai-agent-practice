"""실행 오케스트레이터: 이벤트 수신 → 결정론적 pre-gate → Deep Agent 실행 → 서버 검증 → 승인 대기/재개.

- Agent 실행은 백그라운드 스레드풀에서 한다(API 요청을 막지 않음).
- 진행 이벤트는 run_events 테이블에 순번(seq)과 함께 저장한다. SSE는 이 테이블을 읽으므로 재연결·재시작 후에도 복구된다.
- LangGraph 상태는 PostgresSaver(ss01_checkpoints 스키마)에 저장한다(thread_id = run_id). 승인 대기 중 서버가 재시작돼도 재개 가능.
"""
from __future__ import annotations

import functools
import logging
import re
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Callable

from langchain_core.messages import HumanMessage
from langgraph.types import Command
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from app import approvals, db, reports
from app.agents.builder import HITL_TOOL, build_agent, workspace_dir
from app.agents.limits import AgentLimits, Budget, BudgetCallback, BudgetExceeded
from app.agents.tools import RunContext, build_tools
from app.config import get_settings
from app.decisions import DecisionProposal, finalize, law_unverified, sanitize_body
from app.events import EventIn, Registration, pre_gate, register
from app.retrieval import Retriever

log = logging.getLogger("safetymate.runs")
SECRETISH = re.compile(r"(sk-[A-Za-z0-9_\-]{6,}|lsv2_[A-Za-z0-9_\-]+|Bearer\s+\S+|postgres(?:ql)?://\S+)")

# ---------------------------------------------------------------- 주입 지점(시험에서 교체)
_model_factory: Callable[[], object] | None = None
_retriever_factory: Callable[[], Retriever] | None = None
_executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="agent")
_checkpointer = None
_ckpt_pool: ConnectionPool | None = None
_seq_lock = threading.Lock()


def set_factories(model_factory=None, retriever_factory=None) -> None:
    global _model_factory, _retriever_factory
    _model_factory, _retriever_factory = model_factory, retriever_factory


@functools.cache
def _sequential_tools_chat_cls():
    """도구를 바인딩할 때만 parallel_tool_calls=False를 넣는 ChatOpenAI.
    판단 제출과 검토 요청(HITL)이 한 응답에 섞이면 HITL이 도구 실행 전에 멈춰 판단이 기록되지 않는다.
    도구 없는 호출(Baseline 구조화 출력, 요약 등)에 이 값을 넣으면 API가 400을 돌려주므로 bind_tools에서만 넣는다."""
    from langchain_openai import ChatOpenAI

    class SequentialToolsChatOpenAI(ChatOpenAI):
        def bind_tools(self, tools, **kwargs):
            kwargs.setdefault("parallel_tool_calls", False)
            return super().bind_tools(tools, **kwargs)

    return SequentialToolsChatOpenAI


def default_model():
    s = get_settings()
    return _sequential_tools_chat_cls()(model=s.chat_model, api_key=s.openai_api_key, timeout=180, max_retries=2,
                                        reasoning_effort=s.reasoning_effort)


def get_checkpointer():
    global _checkpointer, _ckpt_pool
    if _checkpointer is None:
        from langgraph.checkpoint.postgres import PostgresSaver
        s = get_settings()
        _ckpt_pool = ConnectionPool(s.database_url, min_size=1, max_size=5, open=True,
                                    kwargs={"autocommit": True, "prepare_threshold": 0, "row_factory": dict_row,
                                            "options": "-c search_path=ss01_checkpoints"})
        _checkpointer = PostgresSaver(_ckpt_pool)
        _checkpointer.setup()
    return _checkpointer


def shutdown() -> None:
    global _checkpointer, _ckpt_pool
    if _ckpt_pool is not None:
        _ckpt_pool.close()
    _checkpointer, _ckpt_pool = None, None


class QueueFull(RuntimeError):
    """전역 대기 큐 상한 초과(API는 429). 실행 단위 예산과 별도로 비용 폭주를 막는다."""


def safe_error(exc: BaseException) -> dict:
    return {"type": type(exc).__name__, "message": SECRETISH.sub("[REDACTED]", str(exc))[:300]}


# ---------------------------------------------------------------- 진행 이벤트
def emit(run_id: str, type_: str, payload: dict) -> int:
    """run_events에 순번을 붙여 저장한다(실제 실행 지점에서만 호출)."""
    with _seq_lock, db.transaction() as c:
        c.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (run_id,))
        seq = c.execute("SELECT coalesce(max(seq), 0) + 1 AS s FROM run_events WHERE run_id=%s", (run_id,)).fetchone()["s"]
        c.execute("INSERT INTO run_events (run_id, seq, type, payload) VALUES (%s,%s,%s,%s)",
                  (run_id, seq, type_, db.json_param(payload)))
    return seq


# ---------------------------------------------------------------- 이벤트 수신
def submit_event(user_id: str, event: EventIn, source_file: str | None = None, run_async: bool = True) -> dict:
    reg = register(event, source_file)
    with db.transaction() as c:
        c.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (f"{user_id}|{event.event_id}",))
        gate = pre_gate(c, user_id, reg)
        if gate.path == "existing":
            prev = c.execute("SELECT status FROM runs WHERE run_id=%s", (gate.existing_run_id,)).fetchone()
            status = prev["status"] if prev else None
            msg = ("이전 처리가 실패(FAILED)한 이벤트 버전입니다. 같은 버전은 다시 실행하지 않습니다(멱등). "
                   "다시 처리하려면 version을 올려 보내거나 실행 데이터를 초기화하세요."
                   if status == "FAILED" else "이미 처리된 이벤트 버전입니다(멱등).")
            return {"run_id": gate.existing_run_id, "created": False, "path": "existing", "status": status,
                    "message": msg}
        run_id = str(uuid.uuid4())
        gate_info = {"path": gate.path, "reason_code": gate.reason_code, "duplicate_of": gate.duplicate_of,
                     "previous_version": (gate.previous or {}).get("last_version")}
        if gate.path == "deterministic":
            decision = {"decision": gate.decision, "reason_code": gate.reason_code, "reason_summary": gate.reason_summary,
                        "evidence_ids": [], "missing_information": [], "proposed_action": None,
                        "requires_approval": False, "validated": True, "overrides": []}
            c.execute("""INSERT INTO runs (run_id, user_id, event_id, event_version, status, path, decision, reason_code,
                                           decision_json, gate, started_at, finished_at, usage)
                         VALUES (%s,%s,%s,%s,'COMPLETED','deterministic',%s,%s,%s,%s,now(),now(),%s)""",
                      (run_id, user_id, event.event_id, event.version, gate.decision, gate.reason_code,
                       db.json_param(decision), db.json_param(gate_info), db.json_param({"model_calls": 0, "tool_calls": 0})))
            if gate.reason_code != "STALE_VERSION":
                _upsert_state(c, user_id, event.event_id, event.version, reg.material_hash, gate.decision, run_id)
        else:
            # 전역 상한은 사용자·이벤트별 잠금과 별개로 전역 잠금 안에서 세고 넣는다(동시 제출로 상한을 넘지 않게).
            c.execute("SELECT pg_advisory_xact_lock(hashtext('ss01:queue'))")
            queued = c.execute("SELECT count(*) AS n FROM runs WHERE status='QUEUED'").fetchone()["n"]
            if queued >= get_settings().max_queued_runs:
                raise QueueFull(f"대기 중인 실행이 {queued}건으로 상한에 도달했습니다. 잠시 후 다시 시도하세요.")
            superseded = approvals.supersede_older(c, user_id, event.event_id, event.version)
            gate_info["superseded_approvals"] = len(superseded)
            c.execute("""INSERT INTO runs (run_id, user_id, event_id, event_version, status, path, thread_id, gate)
                         VALUES (%s,%s,%s,%s,'QUEUED','agent',%s,%s)""",
                      (run_id, user_id, event.event_id, event.version, run_id, db.json_param(gate_info)))
    if gate.path == "deterministic":
        emit(run_id, "run_started", {"path": "deterministic", "event_id": event.event_id, "version": event.version})
        emit(run_id, "decision_made", {"decision": gate.decision, "reason_code": gate.reason_code,
                                       "reason_summary": gate.reason_summary, "llm_calls": 0})
        emit(run_id, "run_completed", {"status": "COMPLETED", "decision": gate.decision})
        return {"run_id": run_id, "created": True, "path": "deterministic", "decision": gate.decision,
                "reason_code": gate.reason_code}
    finish_superseded(superseded, event.version)
    emit(run_id, "run_queued", {"event_id": event.event_id, "version": event.version,
                                "superseded_approvals": gate_info["superseded_approvals"]})
    if run_async:
        _executor.submit(_safe_execute, run_id, reg)
    else:
        _safe_execute(run_id, reg)
    return {"run_id": run_id, "created": True, "path": "agent"}


def _upsert_state(c, user_id, event_id, version, material_hash, decision, run_id) -> None:
    c.execute("""INSERT INTO user_event_state (user_id, event_id, last_version, material_hash, last_decision, last_run_id)
                 VALUES (%s,%s,%s,%s,%s,%s)
                 ON CONFLICT (user_id, event_id) DO UPDATE SET last_version=EXCLUDED.last_version,
                   material_hash=EXCLUDED.material_hash, last_decision=EXCLUDED.last_decision,
                   last_run_id=EXCLUDED.last_run_id, updated_at=now()
                 WHERE user_event_state.last_version <= EXCLUDED.last_version""",
              (user_id, event_id, version, material_hash, decision, run_id))


# ---------------------------------------------------------------- Agent 실행
def _limits() -> AgentLimits:
    s = get_settings()
    return AgentLimits(max_model_calls=s.agent_max_model_calls, max_tool_calls=s.agent_max_tool_calls,
                       max_wall_seconds=s.agent_max_wall_seconds, max_total_tokens=s.agent_max_total_tokens)


def _context(run: dict) -> RunContext:
    rid = str(run["run_id"])
    ctx = RunContext(run_id=rid, user_id=run["user_id"], event_id=run["event_id"], event_version=run["event_version"],
                     emit=lambda t, p: emit(rid, t, p),
                     retriever=(_retriever_factory or Retriever)())
    for r in db.fetch_all("""SELECT e.chunk_id, c.document_id, c.page, c.content AS text, e.score FROM evidence e
                             JOIN chunks c USING (chunk_id) WHERE e.run_id=%s""", (rid,)):
        ctx.retrieved[r["chunk_id"]] = dict(r)
    return ctx


def _agent_for(run: dict, ctx: RunContext, budget: Budget, followup: bool = False):
    """followup=True: 재지시·정책 거절·승인 후 재개 단계. Coordinator는 send_review_request만 쓸 수 있다."""
    s = get_settings()
    model = (_model_factory or default_model)()
    tools = build_tools(ctx, approvals.execute_review_request)
    ws = workspace_dir(s.workspace_root, run["user_id"], str(run["run_id"]))
    allowed = {HITL_TOOL} if followup else None
    return build_agent(model, ctx, tools, budget, ws, get_checkpointer(), coordinator_tools=allowed), ws, model


def _config(run: dict, budget: Budget, phase: str) -> tuple[dict, str]:
    root_id = str(uuid.uuid4())
    return {"configurable": {"thread_id": str(run["run_id"])}, "recursion_limit": budget.limits.max_steps,
            "callbacks": [BudgetCallback(budget)], "run_name": f"safetymate_{phase}", "run_id": root_id,
            "tags": ["ss01", "safetymate", phase],
            "metadata": {"ss01_run_id": str(run["run_id"]), "event_id": run["event_id"],
                         "event_version": run["event_version"], "phase": phase}}, root_id


def _get_run(run_id: str) -> dict:
    return db.fetch_one("SELECT * FROM runs WHERE run_id=%s", (run_id,))


def model_mode(model) -> str:
    """실제로 쓴 모델로 실행 모드를 정한다(설정값이 아니라 실행 사실 기준 — 시험·CLI에서 모델을 바꿔 끼워도 정확)."""
    from app.agents.fixture_model import ScriptedAgentModel
    return "fixture" if isinstance(model, ScriptedAgentModel) else "live"


def _record_usage(run_id: str, phase: str, budget: Budget, root_id: str, model) -> None:
    s = get_settings()
    db.execute("""UPDATE runs SET usage = coalesce(usage,'{}'::jsonb) || %s,
                                  trace = coalesce(trace,'{}'::jsonb) || %s WHERE run_id=%s""",
               (db.json_param({phase: budget.summary(), "model": getattr(model, "model_name", type(model).__name__),
                               "agent_mode": model_mode(model)}),
                db.json_param({f"{phase}_root_run_id": root_id, "langsmith_project": s.langsmith_project,
                               "langsmith_enabled": s.langsmith_tracing}), run_id))


def _safe_execute(run_id: str, reg: Registration | None = None) -> None:
    try:
        _execute(run_id, reg)
    except Exception as exc:  # noqa: BLE001 — 실행 실패는 기록하고 스레드는 계속 산다
        log.exception("run %s failed", run_id)
        _fail(run_id, exc)


def _fail(run_id: str, exc: BaseException) -> None:
    err = safe_error(exc)
    if isinstance(exc, BudgetExceeded):
        err["limit"] = exc.code
    with db.transaction() as c:
        # 잠금 순서는 decide·supersede_older와 같게 approvals → runs(교착 방지).
        # 실패한 실행의 승인 대기 건은 결정할 수 없게 닫는다(FAILED 실행에서 발송 방지).
        c.execute("UPDATE approvals SET status='FAILED', comment='실행 실패로 승인 요청 무효' "
                  "WHERE run_id=%s AND status='PENDING_APPROVAL'", (run_id,))
        row = c.execute("UPDATE runs SET status='FAILED', error=%s, finished_at=now() "
                        "WHERE run_id=%s AND status NOT IN ('COMPLETED','FAILED') RETURNING run_id",
                        (db.json_param(err), run_id)).fetchone()
    if row is None:
        log.warning("run %s already terminal; failure not recorded (%s)", run_id, err.get("type"))
        return
    # 첫 UPDATE 시점에 아직 커밋 전이던 승인 요청(_handle_interrupt)이 그 뒤 커밋됐을 수 있다. 커밋 후 별도 문장으로
    # 다시 닫는다(runs 잠금을 쥔 채 approvals를 잠그면 decide와 교착 가능하므로 분리).
    db.execute("UPDATE approvals SET status='FAILED', comment='실행 실패로 승인 요청 무효' "
               "WHERE run_id=%s AND status='PENDING_APPROVAL' "
               "AND EXISTS (SELECT 1 FROM runs WHERE run_id=%s AND status='FAILED')", (run_id, run_id))
    emit(run_id, "run_failed", {"error": err})


def _execute(run_id: str, reg: Registration | None) -> None:
    run = _get_run(run_id)
    if db.fetch_one("UPDATE runs SET status='RUNNING', started_at=now(), workspace=%s "
                    "WHERE run_id=%s AND status='QUEUED' RETURNING run_id",
                    (f"{run['user_id']}/{run_id}", run_id)) is None:
        log.warning("run %s is not QUEUED; skip", run_id)
        return
    ctx = _context(run)
    budget = Budget(_limits())
    agent, ws, model = _agent_for(run, ctx, budget)
    # 실행 모드는 시작 시점에 기록한다(실행 중에도 화면 배지 표시, R03 D2-01). 사용량은 단계가 끝날 때 합친다.
    db.execute("UPDATE runs SET usage = coalesce(usage,'{}'::jsonb) || %s WHERE run_id=%s",
               (db.json_param({"agent_mode": model_mode(model)}), run_id))
    emit(run_id, "run_started", {"path": "agent", "event_id": run["event_id"], "version": run["event_version"]})
    config, root_id = _config(run, budget, "initial")
    prev = (run.get("gate") or {}).get("previous_version")
    trigger = (f"새 산업안전 이벤트 도착: event_id={run['event_id']}, version={run['event_version']}. "
               + (f"이 담당자는 같은 event_id의 v{prev}를 이전에 처리했다. " if prev else "")
               + "작업 순서에 따라 처리하라.")
    try:
        result = agent.invoke({"messages": [HumanMessage(content=trigger)]}, config)
    finally:
        _record_usage(run_id, "initial", budget, root_id, model)
    todos = result.get("todos") or []
    db.execute("UPDATE runs SET todos=%s WHERE run_id=%s", (db.json_param(todos), run_id))
    # 부가 서술의 미확인 법령 표기는 지우고(작업공간 원본은 그대로) 정리된 본문으로 판단·보고서를 확정한다.
    agent_body, law_removed = sanitize_body(_read_workspace(ws, "safety_report.md"), ctx.retrieved)
    final = finalize(ctx.proposal, set(ctx.retrieved), agent_body, evidence=ctx.retrieved).model_dump()
    if law_removed:
        final["overrides"].append(f"LAW_REFS_REMOVED_FROM_REPORT:{[r['reference'] for r in law_removed]}")
    final["proposal"] = ctx.proposal.model_dump() if ctx.proposal else None   # LLM 제안 원본(서버 확정과 비교용)
    _store_decision(run, final, reg)
    emit(run_id, "decision_made", {k: final[k] for k in ("decision", "reason_code", "reason_summary", "evidence_ids",
                                                         "missing_information", "requires_approval", "overrides")})
    interrupts = result.get("__interrupt__") or []
    if not interrupts and final["decision"] == "ACTION":
        # 확정 ACTION인데 승인 요청을 만들지 않음 → 서버가 1회만 재지시(기록 남김). 그래도 없으면 발송 없이 종료.
        emit(run_id, "server_nudge", {"reason": "ACTION_WITHOUT_REVIEW_REQUEST"})
        config, root_id = _config(run, budget, "nudge")
        agent = _agent_for(run, ctx, budget, followup=True)[0]
        try:
            result = agent.invoke({"messages": [HumanMessage(content=(
                "서버 확인: 확정 판단이 ACTION이다. send_review_request를 한 번 호출해 담당자 검토 요청을 보내라. "
                "다른 도구는 호출하지 마라."))]}, config)
        finally:
            _record_usage(run_id, "nudge", budget, root_id, model)
        interrupts = result.get("__interrupt__") or []
    if interrupts:
        followup = _agent_for(run, ctx, budget, followup=True)[0]
        _handle_interrupt(run, final, interrupts, agent_body, followup, budget, model, ctx.retrieved)
        return
    _complete(run, final, agent_body)


def _demote_for_law(run: dict, final: dict, bad_law: list[dict]) -> dict:
    """발송 메시지(외부 행동 = 핵심 주장)에 근거 미확인 법령 표기 → 승인 요청을 만들지 않고 HOLD로 다시 확정한다."""
    labels = [b["reference"] for b in bad_law]
    final = {**final, "decision": "HOLD", "reason_code": "LAW_REFERENCE_UNVERIFIED", "requires_approval": False,
             "reason_summary": "검토 요청 메시지의 법령 조항이 이번 실행 근거에서 확인되지 않아 발송하지 않고 보류합니다"
                               f"({', '.join(labels)}). 담당자 확인이 필요합니다.",
             "overrides": [*final["overrides"], f"REVIEW_REQUEST_LAW_UNVERIFIED:{labels}"]}
    _store_decision(run, final, None)
    emit(str(run["run_id"]), "decision_made", {**{k: final[k] for k in ("decision", "reason_code", "reason_summary",
                                                                         "evidence_ids", "missing_information",
                                                                         "requires_approval", "overrides")},
                                               "revised": "REVIEW_REQUEST_LAW_UNVERIFIED"})   # 재확정 표시
    return final


def _handle_interrupt(run: dict, final: dict, interrupts, agent_body, agent, budget, model,
                      evidence: dict | None = None) -> None:
    run_id = str(run["run_id"])
    requests = interrupts[0].value.get("action_requests") or [{}]
    req = requests[0]
    n_requests = max(1, len(requests))
    if final["decision"] == "ACTION" and req.get("name") == HITL_TOOL and evidence is not None:
        msg = "\n".join(str(v) for v in (req.get("args") or {}).values() if isinstance(v, str))
        bad_law = law_unverified(msg, evidence)
        if bad_law:
            final = _demote_for_law(run, final, bad_law)   # 아래 정책 거절 경로로 재개(승인 요청 없음)
    if final["decision"] == "ACTION" and req.get("name") == HITL_TOOL:
        newer = None
        with db.transaction() as c:
            # submit_event와 같은 사용자·이벤트 잠금: 새 버전 제출(supersede_older)과 승인 생성이 엇갈리지 않게 한다.
            c.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (f"{run['user_id']}|{run['event_id']}",))
            cur = c.execute("SELECT status FROM runs WHERE run_id=%s FOR UPDATE", (run_id,)).fetchone()
            if not cur or cur["status"] != "RUNNING":
                # 다른 프로세스의 복구 등으로 이미 닫힌 실행: 승인 요청을 만들지 않는다.
                log.warning("run %s is %s at approval time; approval not created", run_id, cur and cur["status"])
                return
            approval_id = approvals.create_pending(c, run, HITL_TOOL, req.get("args") or {})
            newer = approvals.newer_agent_version(c, run["user_id"], run["event_id"], run["event_version"])
            if newer:
                # 이 실행이 도는 사이 같은 사용자에게 실질적으로 새 버전이 들어왔다 → 만들자마자 무효화하고 완료로 닫는다.
                c.execute("UPDATE approvals SET status='SUPERSEDED', decided_at=now(), comment=%s WHERE approval_id=%s",
                          (f"v{newer}이 먼저 도착해 v{run['event_version']} 승인 요청은 무효", approval_id))
                c.execute("UPDATE runs SET status='COMPLETED', finished_at=now() WHERE run_id=%s AND status='RUNNING'",
                          (run_id,))
            else:
                c.execute("UPDATE runs SET status='WAITING_APPROVAL', trace=coalesce(trace,'{}'::jsonb) || %s "
                          "WHERE run_id=%s AND status='RUNNING'", (db.json_param({"hitl_requests": n_requests}), run_id))
                # 승인 대기 보고서를 같은 트랜잭션에서 저장한다. 승인 요청이 보이는(결정 가능한) 순간 보고서도 이미
                # 있으므로, 빠른 결정 → 재개 완료 보고서를 늦은 '승인 대기' 보고서가 덮어쓰지 않는다.
                approval = c.execute("SELECT * FROM approvals WHERE approval_id=%s", (approval_id,)).fetchone()
                md, validation = reports.compose(run, final, agent_body, approval)
                reports.save(run_id, md, validation, agent_body, conn=c)
        if newer:
            # 보고서를 Agent 본문과 함께 먼저 저장한다. finish_superseded는 저장된 본문으로 10절만 다시 쓴다(R03 V-01).
            approval = db.fetch_one("SELECT * FROM approvals WHERE approval_id=%s", (approval_id,))
            md, validation = reports.compose(run, final, agent_body, approval)
            reports.save(run_id, md, validation, agent_body)
            finish_superseded([run_id], newer)
            return
        cur = db.fetch_one("SELECT status FROM approvals WHERE approval_id=%s", (approval_id,))
        if not cur or cur["status"] in ("FAILED", "SUPERSEDED"):
            # 커밋 직후 복구 실패 처리 등으로 승인 요청이 무효가 됐다 → 결정할 수 없는 승인 알림을 보내지 않는다.
            # 빠르게 승인·거절된 경우에도 요청 이벤트는 남긴다(R05 R5C-04). 다만 이벤트는 커밋 뒤에 기록하므로, 커밋과 이
            # 기록 사이에 결정이 들어오면 타임라인에서 요청이 결정 뒤에 보일 수 있다(표시 순서만의 한계, 승인 가능 여부는
            # DB 상태로 판단하고 decide가 PENDING이 아닌 승인을 거부한다. R05b #4)
            log.warning("approval %s is %s after commit; events not emitted", approval_id, cur and cur["status"])
            return
        emit(run_id, "report_saved", {"agent": "server", "validation": validation["status"]})
        emit(run_id, "approval_required", {"approval_id": approval_id, "action": HITL_TOOL,
                                           "args": req.get("args"), "allowed": ["approve", "reject"],
                                           "extra_requests_rejected": n_requests - 1})
        return
    # 확정 판단이 ACTION이 아닌데 발송을 시도한 경우: 서버 정책으로 거절하고 재개(승인 요청을 만들지 않음).
    emit(run_id, "tool_blocked", {"agent": "server", "tool": req.get("name"),
                                  "code": "LAW_REFERENCE_UNVERIFIED" if final["reason_code"] == "LAW_REFERENCE_UNVERIFIED"
                                  else "DECISION_NOT_ACTION"})
    config, root_id = _config(run, budget, "policy_reject")
    try:
        result = agent.invoke(Command(resume={"decisions": [{"type": "reject", "message":
                                      "서버 정책: 확정 판단이 ACTION이 아니므로 발송할 수 없다. 추가 도구 호출 없이 종료하라."}]
                                      * n_requests}), config)
    finally:
        _record_usage(run_id, "policy_reject", budget, root_id, model)
    if result.get("__interrupt__"):
        emit(run_id, "tool_blocked", {"agent": "server", "tool": HITL_TOOL, "code": "REPEATED_REQUEST_STOPPED"})
    _complete(run, final, agent_body)


def _store_decision(run: dict, final: dict, reg: Registration | None) -> None:
    run_id = str(run["run_id"])
    ev = db.fetch_one("SELECT material_hash FROM events WHERE event_id=%s AND version=%s", (run["event_id"], run["event_version"]))
    with db.transaction() as c:
        # 이미 닫힌 실행(복구로 FAILED 등)의 판단·처리 상태를 늦게 덮어쓰지 않는다.
        if c.execute("UPDATE runs SET decision=%s, reason_code=%s, decision_json=%s WHERE run_id=%s AND status='RUNNING' "
                     "RETURNING run_id", (final["decision"], final["reason_code"], db.json_param(final), run_id)).fetchone() is None:
            raise RuntimeError("RUN_NOT_RUNNING_AT_DECISION")
        _upsert_state(c, run["user_id"], run["event_id"], run["event_version"], ev["material_hash"], final["decision"], run_id)


def _complete(run: dict, final: dict, agent_body: str | None) -> None:
    run_id = str(run["run_id"])
    cur = db.fetch_one("SELECT status FROM runs WHERE run_id=%s", (run_id,))
    if not cur or cur["status"] != "RUNNING":
        log.warning("run %s is %s at completion; report and status unchanged", run_id, cur and cur["status"])
        return
    md = validation = None
    if final["decision"] in ("ACTION", "HOLD"):
        approval = db.fetch_one("SELECT * FROM approvals WHERE run_id=%s", (run_id,))
        md, validation = reports.compose(run, final, agent_body, approval)
    # 보고서 저장과 완료 전이를 실행 행 잠금 아래 한 트랜잭션으로 묶는다. 그 사이 다른 프로세스가 실패 처리했다면
    # 보고서도 쓰지 않는다(R03 V-05).
    with db.transaction() as c:
        cur = c.execute("SELECT status FROM runs WHERE run_id=%s FOR UPDATE", (run_id,)).fetchone()
        if not cur or cur["status"] != "RUNNING":
            log.warning("run %s was %s at completion; report and status unchanged", run_id, cur and cur["status"])
            return
        if md is not None:
            reports.save(run_id, md, validation, agent_body, conn=c)
        c.execute("UPDATE runs SET status='COMPLETED', finished_at=now() WHERE run_id=%s", (run_id,))
    if md is not None:
        emit(run_id, "report_saved", {"agent": "server", "validation": validation["status"]})
    emit(run_id, "run_completed", {"status": "COMPLETED", "decision": final["decision"]})


def finish_superseded(run_ids: list[str], new_version: int | None = None) -> None:
    """승인이 무효화(SUPERSEDED)된 실행: 상태는 approvals._close_runs가 같은 트랜잭션에서 COMPLETED로 닫았다.
    여기서는 커밋 후 타임라인 이벤트와 보고서 10절(승인 상태)을 갱신한다."""
    for rid in run_ids:
        run = _get_run(rid)
        approval = db.fetch_one("SELECT * FROM approvals WHERE run_id=%s", (rid,))
        rep = db.fetch_one("SELECT agent_body FROM reports WHERE run_id=%s", (rid,))
        if run and run.get("decision_json"):
            md, validation = reports.compose(run, run["decision_json"], rep["agent_body"] if rep else None, approval)
            reports.save(rid, md, validation, rep["agent_body"] if rep else None)
        emit(rid, "approval_result", {"status": "SUPERSEDED", "new_version": new_version})
        emit(rid, "run_completed", {"status": "COMPLETED", "decision": run["decision"] if run else None,
                                    "note": "새 버전 도착으로 승인 요청 무효화"})


def _read_workspace(ws: Path, name: str) -> str | None:
    p = (ws / name).resolve()
    if not p.is_relative_to(ws.resolve()) or not p.is_file():
        return None
    return p.read_text(encoding="utf-8")


# ---------------------------------------------------------------- 승인 후 재개
def decide_and_resume(approval_id: str, user_id: str, approve: bool, comment: str | None = None,
                      run_async: bool = True) -> dict:
    try:
        a = approvals.decide(approval_id, user_id, approve, comment)   # 승인 상태와 run RUNNING 전환을 한 트랜잭션에서
    except approvals.ApprovalError as exc:
        if exc.code == "STALE_VERSION" and getattr(exc, "run_id", None):
            finish_superseded([exc.run_id], getattr(exc, "new_version", None))
        raise
    run_id = str(a["run_id"])
    emit(run_id, "approval_decided", {"approval_id": approval_id, "status": a["status"]})
    if run_async:
        _executor.submit(_safe_resume, run_id, approve, comment)
    else:
        _safe_resume(run_id, approve, comment)
    return {"approval_id": approval_id, "status": a["status"], "run_id": run_id}


def _safe_resume(run_id: str, approve: bool, comment: str | None) -> None:
    try:
        _resume(run_id, approve, comment)
    except Exception as exc:  # noqa: BLE001
        log.exception("resume %s failed", run_id)
        db.execute("UPDATE approvals SET status='FAILED', comment=%s WHERE run_id=%s AND status='APPROVED'",
                   (f"재개 실패: {type(exc).__name__}", run_id))
        _fail(run_id, exc)


def build_resume_payload(approve: bool, comment: str | None, n_requests: int = 1) -> dict:
    """사람의 승인/거절을 Deep Agents HITL 재개 값으로 바꾼다. Command(resume=<이 값>)으로 그래프에 전달된다.

    형식: {"decisions": [결정1, 결정2, ...]} — 멈춘 Tool 호출(검토 요청) 수(n_requests)만큼 결정이 있어야 한다.
    결정: {"type": "approve"} 또는 {"type": "reject", "message": "<모델에게 전할 거절 사유>"}
    """
#@@TODO 4-1
    # ─────────────────────────────────────────────────────────────────────────────
    # [TODO 4-1] HITL 재개 값 만들기
    #
    # - 첫 번째 결정: 승인이면 {"type": "approve"}, 거절이면 reject + 메시지(사유가 있으면 덧붙임)
    # - 같은 응답에서 검토 요청이 2개 이상 왔다면(n_requests > 1) 나머지는 승인 대상이 아니므로 모두 reject
    #
    # 아래 raise 줄을 지우고 다음 코드를 쓴다(들여쓰기 4칸).
    #
    #     first = {"type": "approve"} if approve else {
    #         "type": "reject", "message": "사용자가 발송을 거절했다. 발송하지 말고 추가 도구 호출 없이 종료하라."
    #                                      + (f" 사유: {comment}" if comment else "")}
    #     extra = {"type": "reject", "message": "중복 검토 요청은 실행하지 않는다."}
    #     return {"decisions": [first] + [extra] * (max(1, n_requests) - 1)}
    #
    # 확인: .\scripts\check-step.ps1 -Step 4 -Todo 4-1
    # ─────────────────────────────────────────────────────────────────────────────
    raise NotImplementedError("[TODO 4-1] runs.py의 build_resume_payload에서 승인/거절 재개 값을 만드세요.")
#@@SOLUTION
    # [TODO 4-1] 완료: 첫 요청은 사람의 결정, 같은 응답의 추가 요청은 거절(결정 수 = 요청 수)
    first = {"type": "approve"} if approve else {
        "type": "reject", "message": "사용자가 발송을 거절했다. 발송하지 말고 추가 도구 호출 없이 종료하라."
                                     + (f" 사유: {comment}" if comment else "")}
    extra = {"type": "reject", "message": "중복 검토 요청은 실행하지 않는다."}
    return {"decisions": [first] + [extra] * (max(1, n_requests) - 1)}
#@@END


def _resume(run_id: str, approve: bool, comment: str | None) -> None:
    run = _get_run(run_id)
    ctx = _context(run)
    budget = Budget(_limits())
    agent, ws, model = _agent_for(run, ctx, budget, followup=True)
    config, root_id = _config(run, budget, "resume")
    n_requests = int((run.get("trace") or {}).get("hitl_requests") or 1)
    payload = build_resume_payload(approve, comment, n_requests)            # TODO 4-1
    emit(run_id, "run_resumed", {"decision": payload["decisions"][0]["type"]})
    try:
        # 멈춰 있던 그래프(thread_id=run_id)를 체크포인트에서 꺼내 사람의 결정으로 이어서 실행한다.
        agent.invoke(Command(resume=payload), config)
    finally:
        _record_usage(run_id, "resume", budget, root_id, model)
    a = db.fetch_one("SELECT * FROM approvals WHERE run_id=%s", (run_id,))
    if approve and a["status"] == "APPROVED":       # 승인됐는데 Tool이 실행되지 않음(한도 등) → 실패로 기록
        db.execute("UPDATE approvals SET status='FAILED', comment='승인 후 실행되지 않음' WHERE approval_id=%s",
                   (a["approval_id"],))
    final = run["decision_json"]
    # 승인 시점에 저장된 정리본(sanitize 후)을 그대로 쓴다. 작업공간 원본을 다시 읽으면 지운 미확인 법령 표기가
    # 되살아난다. 저장본이 없으면 원본을 같은 규칙으로 다시 정리한다.
    rep = db.fetch_one("SELECT agent_body FROM reports WHERE run_id=%s", (run_id,))
    body = rep["agent_body"] if rep and rep.get("agent_body") is not None else \
        sanitize_body(_read_workspace(ws, "safety_report.md"), ctx.retrieved)[0]
    _complete(run, final, body)
    a = db.fetch_one("SELECT status FROM approvals WHERE run_id=%s", (run_id,))
    emit(run_id, "approval_result", {"status": a["status"]})


# ---------------------------------------------------------------- 재시작 복구
def recover_on_startup() -> dict:
    """프로세스 재시작 시
    - 승인·거절이 결정된 뒤 재개 중이던 실행(run RUNNING + approval APPROVED/REJECTED) → 같은 결정으로 다시 재개
    - 그 밖에 실행 중이던 실행(QUEUED·RUNNING) → FAILED(INTERRUPTED_BY_RESTART)
    - 승인 대기(WAITING_APPROVAL)는 그대로 둔다(checkpoint로 재개 가능)
    주의: 같은 DB를 쓰는 다른 프로세스(CLI 등)가 실행 중인 건도 실패로 표시된다. 그 프로세스의 완료 기록은
    조건부 전이로 무시된다(상태를 덮어쓰지 않음)."""
    rows = db.fetch_all("SELECT run_id, status FROM runs WHERE status IN ('QUEUED','RUNNING')")
    resumed = failed = 0
    for r in rows:
        approval = db.fetch_one("SELECT status FROM approvals WHERE run_id=%s", (r["run_id"],))
        if r["status"] == "RUNNING" and approval and approval["status"] in ("APPROVED", "REJECTED"):
            _executor.submit(_safe_resume, str(r["run_id"]), approval["status"] == "APPROVED", None)
            resumed += 1
            continue
        _fail(str(r["run_id"]), RuntimeError("INTERRUPTED_BY_RESTART"))
        failed += 1
    waiting = db.fetch_one("SELECT count(*) AS n FROM runs WHERE status='WAITING_APPROVAL'")["n"]
    return {"failed_interrupted": failed, "resumed_after_decision": resumed, "waiting_approval": waiting}


def wait_idle(timeout: float = 600) -> None:
    """시험용: 큐에 들어간 작업이 끝날 때까지 기다린다."""
    import time
    end = time.time() + timeout
    while time.time() < end:
        busy = db.fetch_one("SELECT count(*) AS n FROM runs WHERE status IN ('QUEUED','RUNNING')")["n"]
        if not busy:
            return
        time.sleep(0.5)
    raise TimeoutError("runs still busy")
