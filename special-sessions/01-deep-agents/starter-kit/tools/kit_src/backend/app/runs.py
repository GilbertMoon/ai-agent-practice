"""실행 오케스트레이터: 이벤트 수신 → 결정론적 pre-gate → Deep Agent 실행 → 서버 검증 → 승인 대기/재개.

- Agent 실행은 백그라운드 스레드풀에서 한다(API 요청을 막지 않음).
- 진행 이벤트는 run_events 테이블에 순번(seq)과 함께 저장한다. SSE는 이 테이블을 읽으므로 재연결·재시작 후에도 복구된다.
- LangGraph 상태는 PostgresSaver(ss01_checkpoints 스키마)에 저장한다(thread_id = run_id). 승인 대기 중 서버가 재시작돼도 재개 가능.
"""
from __future__ import annotations

import functools
import json
import logging
import re
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path
from typing import Callable

import psycopg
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
class _TrackingExecutor(ThreadPoolExecutor):
    """제출된 작업 중 아직 끝나지 않은 개수를 센다. DB 상태가 바뀐 뒤에도 같은 작업이 알림·기록을
    마무리하는 중일 수 있으므로, 시험용 wait_idle은 이 개수까지 0이 된 뒤에 돌아간다."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._inflight = 0
        self._inflight_lock = threading.Lock()

    def submit(self, fn, /, *args, **kwargs):
        with self._inflight_lock:
            self._inflight += 1
        try:
            fut = super().submit(fn, *args, **kwargs)
        except BaseException:
            with self._inflight_lock:
                self._inflight -= 1
            raise
        fut.add_done_callback(self._done)
        return fut

    def _done(self, _fut) -> None:
        with self._inflight_lock:
            self._inflight -= 1

    def busy(self) -> bool:
        with self._inflight_lock:
            return self._inflight > 0


_executor = _TrackingExecutor(max_workers=2, thread_name_prefix="agent")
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


def default_model(role: str | None = None):
    """역할(role)별 모델. SS01_<ROLE>_MODEL이 없으면 CHAT_MODEL(기본 GPT-6 Luna 단일 구성)을 쓴다.
    claude- 로 시작하는 모델은 (선택) Anthropic 경로: ANTHROPIC_API_KEY가 필요하다."""
    s = get_settings()
    name = s.role_model(role) if role else s.chat_model
    if name.startswith("claude-"):
        if not s.anthropic_api_key:
            raise RuntimeError(f"{role} 역할 모델 {name}에는 ANTHROPIC_API_KEY가 필요합니다(선택 실험). "
                               "기본 실습은 SS01_*_MODEL을 비워 CHAT_MODEL 하나로 실행합니다.")
        from langchain_anthropic import ChatAnthropic
        return ChatAnthropic(model=name, api_key=s.anthropic_api_key, timeout=180, max_retries=2, max_tokens=8000)
    return _sequential_tools_chat_cls()(model=name, api_key=s.openai_api_key, timeout=180, max_retries=2,
                                        reasoning_effort=s.reasoning_effort)


def role_models() -> dict | None:
    """역할별 모델 객체. 세 역할이 모두 CHAT_MODEL과 같으면 None(= 기존 단일 모델 경로 그대로)."""
    s = get_settings()
    if _model_factory is not None or all(s.role_model(r) == s.chat_model for r in ("coordinator", "research", "safety")):
        return None
    return {r: default_model(r) for r in ("coordinator", "research", "safety")}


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


class IndexNotReady(RuntimeError):
    """Live Agent 실행에 필요한 색인이 없음(API는 409). 모델을 부르기 전에 멈춰 비용을 쓰지 않는다."""

    def __init__(self, status: dict):
        from app.readiness import describe
        super().__init__(describe(status))
        self.status = status


def safe_error(exc: BaseException) -> dict:
    return {"type": type(exc).__name__, "message": SECRETISH.sub("[REDACTED]", str(exc))[:300]}


# ---------------------------------------------------------------- 실행 표지(살아 있는 실행 구분)
# 실행을 처리하는 프로세스는 실행하는 동안 전용 연결로 세션 advisory lock을 쥔다. 프로세스가 끝나거나
# Ctrl+C·창 닫기로 끊기면 연결이 닫히며 잠금이 자동으로 풀린다. 그래서 RUNNING으로 남은 실행이
# '다른 프로세스에서 지금 실행 중'인지 '중단되어 아무도 처리하지 않는지'를 다른 프로세스가 구분할 수 있다.
# (두 정수 키 공간을 써서 다른 advisory lock과 겹치지 않는다.)
_LEASE_CLASS = 53001
_QUEUED_ORPHAN_MINUTES = 2      # 재시작 복구: 이보다 오래된 표지 없는 QUEUED만 정리(막 제출된 실행 보호)


class LeaseUnavailable(RuntimeError):
    """실행 표지 연결을 만들 수 없음. 표지 없이 실행하면 다른 프로세스가 중단으로 오인할 수 있어 실행하지 않는다."""


def _lease_conn():
    return psycopg.connect(get_settings().database_url, autocommit=True, connect_timeout=10,
                           keepalives=1, keepalives_idle=30, keepalives_interval=10, keepalives_count=3)


@contextmanager
def run_lease(run_id: str):
    """이 프로세스가 run_id를 처리하는 동안 쥐는 표지. 다른 프로세스가 쥐고 있으면 풀릴 때까지 기다린다."""
    conn = None
    try:
        conn = _lease_conn()
        conn.execute("SELECT pg_advisory_lock(%s, hashtext(%s))", (_LEASE_CLASS, run_id))
    except Exception as exc:  # noqa: BLE001
        if conn is not None:
            try:
                conn.close()
            except Exception:  # noqa: BLE001
                pass
        raise LeaseUnavailable(f"LEASE_UNAVAILABLE: {type(exc).__name__}") from exc
    try:
        yield
    finally:
        try:
            conn.close()
        except Exception:  # noqa: BLE001
            pass


@contextmanager
def claim_if_idle(run_id: str):
    """아무 프로세스도 처리하지 않으면 표지를 잡아 True(잡은 동안 다른 프로세스가 처리를 시작하지 못함), 아니면 False.
    표지 연결을 만들 수 없으면 '처리 중'으로 간주해 False(안전한 쪽: 아무것도 FAILED로 바꾸지 않는다)."""
    try:
        conn = _lease_conn()
    except Exception as exc:  # noqa: BLE001
        log.warning("claim_if_idle: lease connection failed (%s); treating run %s as live", type(exc).__name__, run_id)
        yield False
        return
    try:
        yield bool(conn.execute("SELECT pg_try_advisory_lock(%s, hashtext(%s))",
                                (_LEASE_CLASS, run_id)).fetchone()[0])
    finally:
        conn.close()            # 연결을 닫으면 잡았던 표지도 풀린다(풀 연결에 남지 않음)


def run_is_live(run_id: str) -> bool:
    """어떤 프로세스가 지금 이 실행을 처리하고 있으면 True."""
    with claim_if_idle(run_id) as idle:
        return not idle


def _sent(run_id: str) -> bool:
    """이 실행의 검토 요청이 이미 Mock Outbox에 기록됐는가(재시도로 중복 발송 금지 판단)."""
    return db.fetch_one("SELECT 1 AS x FROM outbox WHERE run_id=%s", (run_id,)) is not None


def _reconcile_existing(user_id: str, event: EventIn) -> None:
    """같은 사용자·이벤트 버전의 실행이 RUNNING인데 처리 중인 프로세스가 없으면(Ctrl+C 등으로 중단) 재시작 복구와
    같은 결정표(_recovery_plan)로 닫는다: 승인 뒤 Tool까지 끝났으면 완료 기록만 마무리하고(모델·Tool 재호출 없음),
    아니면 FAILED(INTERRUPTED)로 닫는다. 표지를 잡은 상태에서 상태를 다시 확인하고 RUNNING일 때만 바꾸므로,
    그 사이 승인 대기·완료로 바뀐 실행은 건드리지 않는다. 승인·거절 후 재개 대기 실행과 QUEUED는 대상이 아니다
    (재개는 백엔드 시작 때 recover_on_startup이 한다)."""
    for r in db.fetch_all("""SELECT run_id FROM runs WHERE user_id=%s AND event_id=%s AND event_version=%s
                             AND status='RUNNING' AND path='agent'""", (user_id, event.event_id, event.version)):
        rid = str(r["run_id"])
        with claim_if_idle(rid) as idle:
            if not idle:
                continue
            action, facts = _recovery_plan(rid)
            if action in ("RESUME", "SKIP"):
                continue
            _apply_recovery(rid, action, facts, "INTERRUPTED: 처리하던 프로세스가 끝났습니다(Ctrl+C·창 닫기 등)")


def _existing_outcome(status: str | None, approval: str | None, live: bool) -> tuple[str, str]:
    """기존 실행을 돌려줄 때의 결과 구분과 안내 문구."""
    if status == "COMPLETED":
        return "EXISTING_COMPLETED", "이미 처리된 이벤트 버전입니다(멱등). 새 실행 없이 이전 결과를 보여 줍니다."
    if status == "WAITING_APPROVAL":
        return "EXISTING_WAITING_APPROVAL", "이미 실행되어 승인 대기 중입니다. 새 실행 없음 — 화면 승인함에서 승인·거절하세요."
    if status == "RUNNING" and approval in ("APPROVED", "REJECTED"):
        return "EXISTING_RESUMING", ("승인·거절이 결정되어 재개를 기다리는 실행입니다. 새 실행 없음 — 백엔드가 켜져 있으면 "
                                     "곧 끝나고, 꺼져 있으면 백엔드를 시작할 때 같은 결정으로 이어서 실행합니다.")
    if status == "QUEUED":
        return "EXISTING_IN_PROGRESS", ("실행 대기열(QUEUED)에 있습니다. 새 실행 없음 — 백엔드·다른 창이 처리할 때까지 기다리세요. "
                                        "그 프로세스가 이미 꺼졌다면 백엔드를 한 번 시작하면 FAILED로 정리되고, "
                                        "그 뒤 -RetryFailed 로 다시 실행할 수 있습니다.")
    if status == "RUNNING":
        return "EXISTING_IN_PROGRESS", ("다른 프로세스(백엔드·다른 창)에서 지금 실행 중입니다. 새 실행 없음 — 끝날 때까지 "
                                        "기다린 뒤 화면 처리 이력이나 같은 명령으로 결과를 확인하세요.")
    if status == "FAILED":
        return "EXISTING_FAILED", ("이전 실행이 실패(FAILED)한 이벤트 버전입니다. 같은 버전은 자동으로 다시 실행하지 않습니다. "
                                   "다시 실행하려면 터미널에서 같은 replay-event.ps1 명령에 -RetryFailed 를 붙이세요"
                                   "(실패 기록은 남기고 새 실행을 만듭니다. Live 비용이 다시 듭니다). 초기화는 필요 없습니다.")
    return "EXISTING_UNKNOWN", f"기존 실행 상태 {status}"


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
def submit_event(user_id: str, event: EventIn, source_file: str | None = None, run_async: bool = True,
                 retry_failed: bool = False, renew_expired: bool = False) -> dict:
    """반환값 created=False면 새 실행이 없다. outcome으로 기존 실행의 상태를 구분한다
    (EXISTING_COMPLETED / EXISTING_WAITING_APPROVAL / EXISTING_RESUMING / EXISTING_IN_PROGRESS / EXISTING_FAILED).
    중단된 실행(RUNNING인데 처리하는 프로세스 없음)은 먼저 FAILED(INTERRUPTED)로 닫아 정상 결과로 보이지 않게 한다."""
    reg = register(event, source_file)
    _reconcile_existing(user_id, event)
    with db.transaction() as c:
        c.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (f"{user_id}|{event.event_id}",))
        gate = pre_gate(c, user_id, reg, retry_failed=retry_failed, renew_expired=renew_expired)
        if gate.path == "existing":
            prev = c.execute("""SELECT r.status, r.error, a.status AS approval FROM runs r
                                LEFT JOIN approvals a USING (run_id) WHERE r.run_id=%s""",
                             (gate.existing_run_id,)).fetchone() or {}
            status = prev.get("status")
            live = status == "RUNNING" and run_is_live(gate.existing_run_id)
            outcome, msg = _existing_outcome(status, prev.get("approval"), live)
            err = prev.get("error") or {}
            if outcome == "EXISTING_FAILED" and str(err.get("message", "")).startswith(SEND_UNVERIFIED):
                outcome = "EXISTING_SEND_UNVERIFIED"
                msg = ("검토 요청의 Mock 발송 기록(Outbox)과 승인 상태가 서로 맞지 않아 발송 여부를 확정할 수 없습니다. "
                       "같은 알림이 두 번 나가지 않도록 자동으로 다시 보내거나 다시 실행하지 않습니다(-RetryFailed도 적용되지 "
                       "않음). 화면 처리 이력·Mock Outbox에서 기록을 확인하고 강사에게 알리세요.")
            elif outcome == "EXISTING_FAILED" and _sent(gate.existing_run_id):
                outcome = "EXISTING_FAILED_AFTER_SEND"
                msg = ("검토 요청은 이미 Mock Outbox에 기록됐지만 그 뒤 처리가 끊겼습니다. 같은 알림이 두 번 나가지 않도록 "
                       "다시 실행하지 않습니다(-RetryFailed도 적용되지 않음). 화면 처리 이력·Mock Outbox에서 기록을 확인하고 "
                       "강사에게 알리세요.")
            elif outcome == "EXISTING_FAILED" and str(err.get("message", "")).startswith("INTERRUPTED"):
                outcome = "EXISTING_INTERRUPTED"
                msg = "이전 실행이 중간에 끊겼습니다(Ctrl+C·창 닫기·재시작). " + msg
            return {"run_id": gate.existing_run_id, "created": False, "path": "existing", "status": status,
                    "approval_status": prev.get("approval"), "outcome": outcome, "message": msg,
                    "error": err or None}
        if gate.path == "agent" and get_settings().agent_mode == "live" and _retriever_factory is None:
            # Live Agent는 검색 근거가 필요하다. 색인이 비었으면 모델을 부르기 전에 멈춘다(비용 0, 실행 기록 없음).
            from app.readiness import index_status
            st = index_status()
            if not st["ready"]:
                raise IndexNotReady(st)
        run_id = str(uuid.uuid4())
        gate_info = {"path": gate.path, "reason_code": gate.reason_code, "duplicate_of": gate.duplicate_of,
                     "previous_version": (gate.previous or {}).get("last_version")}
        if gate.path == "agent" and gate_info["previous_version"] == event.version:
            gate_info["previous_version"] = None     # 실패 재시도: 자기 버전을 '이전 처리'로 안내하지 않는다
        if renew_expired:
            old = c.execute("""SELECT run_id FROM runs WHERE user_id=%s AND event_id=%s AND event_version=%s
                               AND closed_reason='APPROVAL_EXPIRED' ORDER BY created_at DESC LIMIT 1""",
                            (user_id, event.event_id, event.version)).fetchone()
            gate_info["renew_of"] = str(old["run_id"]) if old else None
        if retry_failed:
            failed = c.execute("""SELECT run_id FROM runs WHERE user_id=%s AND event_id=%s AND event_version=%s
                                  AND status='FAILED' AND path <> 'baseline' ORDER BY created_at DESC LIMIT 1""",
                               (user_id, event.event_id, event.version)).fetchone()
            gate_info["retry_of"] = str(failed["run_id"]) if failed else None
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
    ctx.retrieved.update(_stored_evidence(rid))
    return ctx


def _stored_evidence(run_id: str) -> dict:
    """이 실행이 저장한 검색 근거(chunk_id → 근거). 재개·복구가 같은 근거로 보고서를 정리한다."""
    return {r["chunk_id"]: dict(r) for r in db.fetch_all(
        """SELECT e.chunk_id, c.document_id, c.page, c.content AS text, e.score FROM evidence e
           JOIN chunks c USING (chunk_id) WHERE e.run_id=%s""", (run_id,))}


def _agent_for(run: dict, ctx: RunContext, budget: Budget, followup: bool = False):
    """followup=True: 재지시·정책 거절·승인 후 재개 단계. Coordinator는 send_review_request만 쓸 수 있다."""
    s = get_settings()
    roles = role_models()                     # 선택 확장: 역할별 모델(없으면 None → 단일 모델)
    model = roles["coordinator"] if roles else (_model_factory or default_model)()
    tools = build_tools(ctx, approvals.execute_review_request)
    ws = workspace_dir(s.workspace_root, run["user_id"], str(run["run_id"]))
    allowed = {HITL_TOOL} if followup else None
    return build_agent(model, ctx, tools, budget, ws, get_checkpointer(), coordinator_tools=allowed,
                       role_models=roles), ws, model


def _config(run: dict, budget: Budget, phase: str) -> tuple[dict, str]:
    root_id = str(uuid.uuid4())
    return {"configurable": {"thread_id": str(run["run_id"])}, "recursion_limit": budget.limits.max_steps,
            "callbacks": [BudgetCallback(budget)], "run_name": f"safetymate_{phase}", "run_id": root_id,
            "tags": ["ss01", "safetymate", phase],
            "metadata": {"ss01_run_id": str(run["run_id"]), "thread_id": str(run["run_id"]),
                         "event_id": run["event_id"], "event_version": run["event_version"], "phase": phase,
                         "user_alias": run["user_id"],     # 합성 실습 계정(개인정보 아님)
                         "role_models": {r: get_settings().role_model(r) for r in ("coordinator", "research", "safety")}
                         if _model_factory is None else "injected"}}, root_id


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
               (db.json_param({phase: budget.summary(),
                               "model": str(getattr(model, "model_name", None) or getattr(model, "model", None)
                                            or type(model).__name__),
                               "role_models": ({r: get_settings().role_model(r) for r in ("coordinator", "research", "safety")}
                                               if _model_factory is None else None),
                               "agent_mode": model_mode(model)}),
                db.json_param({f"{phase}_root_run_id": root_id, "langsmith_project": s.langsmith_project,
                               "langsmith_enabled": s.langsmith_tracing}), run_id))


def _safe_execute(run_id: str, reg: Registration | None = None) -> None:
    try:
        lease = run_lease(run_id)
        lease.__enter__()             # 실행하는 동안 '살아 있음' 표지를 쥔다(프로세스가 끊기면 자동 해제)
    except LeaseUnavailable as exc:
        # 표지 없이 돌리면 다른 프로세스가 중단으로 오인할 수 있다 → 모델을 부르기 전에 실패로 닫는다(-RetryFailed 가능)
        log.warning("run %s not started: %s", run_id, exc)
        _fail(run_id, exc, expected_status="QUEUED")
        return
    try:
        _execute(run_id, reg)
    except Exception as exc:  # noqa: BLE001 — 실행 실패는 기록하고 스레드는 계속 산다
        log.exception("run %s failed", run_id)
        _fail(run_id, exc)
    finally:
        lease.__exit__(None, None, None)


def _fail(run_id: str, exc: BaseException, expected_status: str | None = None) -> None:
    """expected_status를 주면 실행이 그 상태일 때만 FAILED로 바꾼다(중단 정리·재시작 복구용: 그 사이 승인 대기·완료로
    바뀐 실행과 그 승인 요청은 건드리지 않는다)."""
    err = safe_error(exc)
    if isinstance(exc, BudgetExceeded):
        err["limit"] = exc.code
    if expected_status is not None:
        row = db.fetch_one("UPDATE runs SET status='FAILED', error=%s, finished_at=now() "
                           "WHERE run_id=%s AND status=%s RETURNING run_id", (db.json_param(err), run_id, expected_status))
        if row is None:
            log.info("run %s is no longer %s; not failed", run_id, expected_status)
            return
        db.execute("UPDATE approvals SET status='FAILED', comment='실행 실패로 승인 요청 무효' "
                   "WHERE run_id=%s AND status='PENDING_APPROVAL'", (run_id,))
        emit(run_id, "run_failed", {"error": err})
        return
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
    # 판단 입력 스냅샷: Single-call 비교(compare)가 '이 실행 시작 시점'의 이전 처리 상태로 같은 조건을 재현한다.
    from app.baseline import decision_input_snapshot
    try:
        snap = decision_input_snapshot(run["user_id"], run["event_id"], run["event_version"], run_id)
        snap = json.loads(json.dumps(snap, ensure_ascii=False, default=str))      # 날짜 등도 안전하게 저장
    except Exception as exc:  # noqa: BLE001 — 스냅샷이 없어도 실행은 한다(비교는 '제한'으로 표시된다)
        snap = {"error": type(exc).__name__}
    db.execute("UPDATE runs SET gate = coalesce(gate,'{}'::jsonb) || %s WHERE run_id=%s",
               (db.json_param({"input_snapshot": snap}), run_id))
    run = _get_run(run_id)
    ctx = _context(run)
    budget = Budget(_limits())
    agent, ws, model = _agent_for(run, ctx, budget)
    # 실행 모드는 시작 시점에 기록한다(실행 중에도 화면 배지 표시). 사용량은 단계가 끝날 때 합친다.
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
            closed_reason = "NEWER_VERSION"
            if not newer:
                # 이 실행이 도는 사이 같은 사건의 실질 정정·해결 공지가 도착했으면(등록만 된 경우 포함) 결정할 수 없는
                # 요청이 생기지 않게 바로 무효화한다(알림도 보내지 않는다).
                pending = c.execute("SELECT * FROM approvals WHERE approval_id=%s", (approval_id,)).fetchone()
                change = approvals.latest_received_change(c, pending)
                if change:
                    newer, closed_reason = change["version"], change["reason"]
            if newer:
                # 이 실행이 도는 사이 새 버전이 들어왔다 → 만들자마자 무효화하고 완료로 닫는다.
                c.execute("UPDATE approvals SET status='SUPERSEDED', decided_at=now(), closed_reason=%s, "
                          "superseded_by_version=%s, comment=%s WHERE approval_id=%s",
                          (closed_reason, newer, f"v{newer}이 먼저 도착해 v{run['event_version']} 승인 요청은 무효",
                           approval_id))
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
            # 보고서를 Agent 본문과 함께 먼저 저장한다. finish_superseded는 저장된 본문으로 10절만 다시 쓴다.
            approval = db.fetch_one("SELECT * FROM approvals WHERE approval_id=%s", (approval_id,))
            md, validation = reports.compose(run, final, agent_body, approval)
            reports.save(run_id, md, validation, agent_body)
            finish_superseded([run_id], newer)
            return
        cur = db.fetch_one("SELECT status FROM approvals WHERE approval_id=%s", (approval_id,))
        if not cur or cur["status"] in ("FAILED", "SUPERSEDED"):
            # 커밋 직후 복구 실패 처리 등으로 승인 요청이 무효가 됐다 → 결정할 수 없는 승인 알림을 보내지 않는다.
            # 빠르게 승인·거절된 경우에도 요청 이벤트는 남긴다. 다만 이벤트는 커밋 뒤에 기록하므로, 커밋과 이
            # 기록 사이에 결정이 들어오면 타임라인에서 요청이 결정 뒤에 보일 수 있다(표시 순서만의 한계, 승인 가능 여부는
            # DB 상태로 판단하고 decide가 PENDING이 아닌 승인을 거부한다)
            log.warning("approval %s is %s after commit; events not emitted", approval_id, cur and cur["status"])
            return
        emit(run_id, "report_saved", {"agent": "server", "validation": validation["status"]})
        emit(run_id, "approval_required", {"approval_id": approval_id, "action": HITL_TOOL,
                                           "args": req.get("args"), "allowed": ["approve", "reject"],
                                           "extra_requests_rejected": n_requests - 1})
        if cur["status"] == "PENDING_APPROVAL":     # 그 사이 이미 결정된 요청은 '승인 대기' 알림을 보내지 않는다
            _notify_pending(run_id, approval_id)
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


def _complete(run: dict, final: dict, agent_body: str | None) -> bool:
    """RUNNING → COMPLETED(보고서 저장과 한 트랜잭션). 이번 호출이 완료로 바꿨으면 True."""
    run_id = str(run["run_id"])
    cur = db.fetch_one("SELECT status FROM runs WHERE run_id=%s", (run_id,))
    if not cur or cur["status"] != "RUNNING":
        log.warning("run %s is %s at completion; report and status unchanged", run_id, cur and cur["status"])
        return False
    md = validation = None
    if final["decision"] in ("ACTION", "HOLD"):
        approval = db.fetch_one("SELECT * FROM approvals WHERE run_id=%s", (run_id,))
        md, validation = reports.compose(run, final, agent_body, approval)
    # 보고서 저장과 완료 전이를 실행 행 잠금 아래 한 트랜잭션으로 묶는다. 그 사이 다른 프로세스가 실패 처리했다면
    # 보고서도 쓰지 않는다.
    with db.transaction() as c:
        cur = c.execute("SELECT status FROM runs WHERE run_id=%s FOR UPDATE", (run_id,)).fetchone()
        if not cur or cur["status"] != "RUNNING":
            log.warning("run %s was %s at completion; report and status unchanged", run_id, cur and cur["status"])
            return False
        if md is not None:
            reports.save(run_id, md, validation, agent_body, conn=c)
        c.execute("UPDATE runs SET status='COMPLETED', finished_at=now() WHERE run_id=%s", (run_id,))
    if md is not None:
        emit(run_id, "report_saved", {"agent": "server", "validation": validation["status"]})
    emit(run_id, "run_completed", {"status": "COMPLETED", "decision": final["decision"]})
    return True


def _notify_pending(run_id: str, approval_id: str) -> None:
    """승인 대기 알림(선택 확장). 승인 요청·체크포인트가 커밋된 뒤에만 부른다. 알림 실패는 승인 대기에 영향이 없다."""
    try:
        from app import notify
        r = notify.approval_pending(approval_id)
        emit(run_id, "notification", {"kind": "approval_pending", "mode": get_settings().notify_mode,
                                      "status": r.get("status"), "error": r.get("error")})
    except Exception as exc:  # noqa: BLE001 — 알림은 부가 기능: 승인 대기·재개를 막지 않는다
        log.warning("approval notification failed for %s: %s", run_id, type(exc).__name__)


_CLOSE_NOTES = {"SUPERSEDED": "새 버전 도착으로 승인 요청 무효화", "EXPIRED": "승인 요청 유효시간 경과(발송 없음)",
                "EVENT_RESOLVED": "해결 공지 도착으로 승인 요청 종료(발송 없음)"}


def finish_superseded(run_ids: list[str], new_version: int | None = None, status: str = "SUPERSEDED") -> None:
    """승인이 무효화(SUPERSEDED·EXPIRED)된 실행: 상태는 approvals._close_runs가 같은 트랜잭션에서 COMPLETED로 닫았다.
    여기서는 커밋 후 타임라인 이벤트와 보고서 10절(승인 상태)을 갱신한다."""
    for rid in run_ids:
        run = _get_run(rid)
        approval = db.fetch_one("SELECT * FROM approvals WHERE run_id=%s", (rid,))
        rep = db.fetch_one("SELECT agent_body FROM reports WHERE run_id=%s", (rid,))
        if run and run.get("decision_json"):
            md, validation = reports.compose(run, run["decision_json"], rep["agent_body"] if rep else None, approval)
            reports.save(rid, md, validation, rep["agent_body"] if rep else None)
        shown = "SUPERSEDED" if status == "EVENT_RESOLVED" else status
        emit(rid, "approval_result", {"status": shown, "new_version": new_version,
                                      "closed_reason": (approval or {}).get("closed_reason")})
        emit(rid, "run_completed", {"status": "COMPLETED", "decision": run["decision"] if run else None,
                                    "note": _CLOSE_NOTES.get(status, _CLOSE_NOTES["SUPERSEDED"])})


def expire_due_approvals() -> int:
    """유효시간이 지난 승인 대기를 만료 처리(자동 승인·발송 없음)하고 화면 기록을 갱신한다."""
    run_ids = approvals.expire_due()
    finish_superseded(run_ids, None, "EXPIRED")
    return len(run_ids)


def _read_workspace(ws: Path, name: str) -> str | None:
    p = (ws / name).resolve()
    if not p.is_relative_to(ws.resolve()) or not p.is_file():
        return None
    return p.read_text(encoding="utf-8")


# ---------------------------------------------------------------- 승인 후 재개
def decide_and_resume(approval_id: str, user_id: str, approve: bool, comment: str | None = None,
                      run_async: bool = True, at=None) -> dict:
    try:
        a = approvals.decide(approval_id, user_id, approve, comment, at=at)   # 승인 상태와 run RUNNING 전환을 한 트랜잭션에서
    except approvals.ApprovalError as exc:
        if exc.code in ("STALE_VERSION", "EVENT_RESOLVED", "EXPIRED") and getattr(exc, "run_id", None):
            finish_superseded([exc.run_id], getattr(exc, "new_version", None), exc.code if exc.code != "STALE_VERSION"
                              else "SUPERSEDED")
            if getattr(exc, "reason", None) == "MATERIAL_CHANGE":
                if approve:
                    # 승인하려던 사건에 실질 정정이 도착: 이 사용자에게 최신 버전을 다시 분석한다(새 판단이 ACTION일 때만
                    # 새 승인 요청). Live에서는 모델 호출(비용)이 생긴다 — 정정 공지를 받아 처리할 때와 같은 한 번이다.
                    exc.reanalysis = _reanalyze_latest(user_id, exc.event_id, run_async)
                else:
                    # 거절하려던 경우: 요청은 무효로 닫되 자동 재분석(모델 호출)은 하지 않는다. 필요하면 정정 이벤트를 직접 수신.
                    exc.reanalysis = {"submitted": False, "skipped": "REJECT_NO_REANALYSIS",
                                      "message": "거절 요청이라 자동 재분석은 하지 않았습니다. 필요하면 최신 버전을 직접 수신하세요."}
        raise
    run_id = str(a["run_id"])
    emit(run_id, "approval_decided", {"approval_id": approval_id, "status": a["status"]})
    if run_async:
        _executor.submit(_safe_resume, run_id, approve, comment)
    else:
        _safe_resume(run_id, approve, comment)
    return {"approval_id": approval_id, "status": a["status"], "run_id": run_id}


def _reanalyze_latest(user_id: str, event_id: str, run_async: bool = True) -> dict | None:
    """같은 사건의 최신 수신 버전을 이 사용자에게 다시 제출한다. pre-gate가 중복·비실질 변경을 걸러 내므로
    이미 처리한 버전이면 새 실행·모델 호출이 없다."""
    row = db.fetch_one("SELECT payload FROM events WHERE event_id=%s ORDER BY version DESC LIMIT 1", (event_id,))
    if not row:
        return None
    try:
        r = submit_event(user_id, EventIn.model_validate(row["payload"]), run_async=run_async)
    except (QueueFull, IndexNotReady, ValueError) as exc:
        return {"submitted": False, "error": type(exc).__name__, "message": str(exc)[:200]}
    except Exception as exc:  # noqa: BLE001 — 재분석 실패가 원래 결과(409 무효 안내)를 500으로 바꾸지 않게 한다
        log.warning("reanalysis for %s failed: %s", event_id, type(exc).__name__)
        return {"submitted": False, "error": type(exc).__name__,
                "message": "재분석을 시작하지 못했습니다. 최신 버전 이벤트를 직접 수신하세요."}
    return {"submitted": True, "run_id": r.get("run_id"), "created": r.get("created"), "path": r.get("path")}


def _safe_resume(run_id: str, approve: bool, comment: str | None) -> None:
    try:
        lease = run_lease(run_id)
        lease.__enter__()             # 다른 프로세스가 같은 실행을 재개 중이면 끝날 때까지 기다린다
    except LeaseUnavailable as exc:
        # 실행은 RUNNING + 결정(APPROVED/REJECTED)으로 남는다 → 백엔드를 다시 시작하면 같은 결정으로 재개된다.
        log.warning("resume %s not started: %s", run_id, exc)
        return
    try:
        # 표지를 잡은 뒤 다시 확인: 그 사이 다른 프로세스가 재개를 끝냈거나 실패 처리했으면 다시 실행하지 않는다
        # (모델 중복 호출·보고서 덮어쓰기 방지). 재개 그래프·Tool은 끝났고 완료 기록만 남았으면 그것만 마무리한다.
        action, facts = _recovery_plan(run_id)
        if action == "TAIL":
            _apply_recovery(run_id, action, facts)
            return
        if action != "RESUME":
            log.info("resume %s skipped: %s %s", run_id, action, facts)
            return
        approve = facts["approval"] == "APPROVED"      # DB에 저장된 결정이 기준
        try:
            _resume(run_id, approve, comment)
        except Exception as exc:  # noqa: BLE001
            log.exception("resume %s failed", run_id)
            # 이미 Mock 발송이 기록됐다면(예: 발송 뒤 모델 429·DB 오류) '승인 대기' 보고서로 FAILED 처리하지 않는다.
            # 재시작 복구와 같은 결정표로 다시 보고, 다시 보내지 않고 완료 기록만 마무리한다(TAIL).
            after, after_facts = _recovery_plan(run_id)
            if after_facts.get("outbox"):
                if after in ("TAIL", SEND_UNVERIFIED):
                    result = _apply_recovery(run_id, after, after_facts)
                    if result in ("FINALIZED", SEND_UNVERIFIED, "SKIP"):
                        return
                _fail(run_id, RuntimeError(f"INTERRUPTED_AFTER_SEND: 검토 요청 발송(Mock) 뒤 처리가 끊겼습니다"
                                           f"({type(exc).__name__}). 다시 보내지 않습니다."), expected_status="RUNNING")
                return
            db.execute("UPDATE approvals SET status='FAILED', comment=%s WHERE run_id=%s AND status='APPROVED'",
                       (f"{_RESUME_FAILED}: {type(exc).__name__}", run_id))
            _fail(run_id, exc)
    finally:
        lease.__exit__(None, None, None)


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
        # 재개 그래프가 끝났다는 표시. 이 뒤(완료 기록 전)에 프로세스가 끊기면 복구는 모델을 다시 부르지 않고
        # 완료 기록만 마무리한다(_recovery_plan).
        db.execute("UPDATE runs SET trace = coalesce(trace,'{}'::jsonb) || %s WHERE run_id=%s",
                   (db.json_param({_RESUME_RETURNED: True}), run_id))
    finally:
        _record_usage(run_id, "resume", budget, root_id, model)
    _finish_resume(run, approve, ws, ctx.retrieved)


def _finish_resume(run: dict, approve: bool, ws: Path, retrieved: dict, recovered: bool = False) -> bool:
    """재개 그래프가 끝난 뒤의 꼬리: 승인 결과 정리 → 보고서 10절 갱신 + COMPLETED(_complete) → approval_result.
    모델·Tool을 부르지 않는다. 재시작 복구도 같은 함수로 꼬리만 다시 한다. 이번 호출이 완료로 바꿨으면 True."""
    run_id = str(run["run_id"])
    a = db.fetch_one("SELECT * FROM approvals WHERE run_id=%s", (run_id,))
    if approve and a and a["status"] == "APPROVED":  # 승인됐는데 Tool이 실행되지 않음(한도 등) → 실패로 기록
        db.execute("UPDATE approvals SET status='FAILED', comment='승인 후 실행되지 않음' "
                   "WHERE approval_id=%s AND status='APPROVED'", (a["approval_id"],))
    final = run["decision_json"]
    # 승인 시점에 저장된 정리본(sanitize 후)을 그대로 쓴다. 작업공간 원본을 다시 읽으면 지운 미확인 법령 표기가
    # 되살아난다. 저장본이 없으면 원본을 같은 규칙으로 다시 정리한다.
    rep = db.fetch_one("SELECT agent_body FROM reports WHERE run_id=%s", (run_id,))
    body = rep["agent_body"] if rep and rep.get("agent_body") is not None else \
        sanitize_body(_read_workspace(ws, "safety_report.md"), retrieved)[0]
    done = _complete(run, final, body)
    if done or not recovered:                        # 복구는 실제로 완료로 바꾼 경우에만 기록(반복 재시작에도 1번)
        a = db.fetch_one("SELECT status FROM approvals WHERE run_id=%s", (run_id,))
        emit(run_id, "approval_result", {"status": a["status"] if a else None,
                                         **({"recovered": True} if recovered else {})})
    return done


# ---------------------------------------------------------------- 재시작 복구
# 처리하던 프로세스가 사라진 RUNNING 실행(승인 뒤 재개 중 끊김 포함)을 어떻게 닫을지 정하는 결정표.
# 근거: Mock 발송 증거는 outbox 행이며, execute_review_request가 outbox 행과 approvals.status='EXECUTED'를
# 한 트랜잭션에서 함께 커밋한다. 둘이 어긋나면 발송 여부를 확정할 수 없다고 본다.
#
#   승인 상태              Outbox  재개 그래프 끝남*  조치
#   ---------------------  ------  ----------------  -------------------------------------------------------
#   EXECUTED               0       -                 SEND_UNVERIFIED: FAILED(SEND_UNVERIFIED), 재발송·재시도 없음
#   EXECUTED 아님           1 이상   -                 SEND_UNVERIFIED (위와 같음)
#   APPROVED·REJECTED      0       아니오             RESUME: 같은 결정으로 재개(Tool은 APPROVED일 때만 1회 기록)
#   APPROVED·REJECTED      0       예                 TAIL: 완료 기록만(APPROVED면 '승인 후 실행되지 않음')
#   EXECUTED               1       -                 TAIL: 완료 기록만 → COMPLETED, 보고서 10절 '실행됨'
#   SUPERSEDED             0       -                 TAIL (실행 직전 재확인으로 발송하지 않은 경우)
#   FAILED                 0       -                 TAIL, 단 '재개 실패'(재개 중 예외)면 FAIL
#   없음·PENDING 등         0       -                 FAIL: FAILED(INTERRUPTED…) — 첫 실행 중 중단(기존 동작)
#   TAIL인데 저장된 판단(decision_json)이 없음        FAIL (발송 기록이 있으면 INTERRUPTED_AFTER_SEND)
#   * 재개 그래프 끝남 = trace.resume_returned(_resume이 agent.invoke 반환 직후 기록)
# TAIL은 모델·Tool을 다시 부르지 않는다. 모든 조치는 실행 표지(lease)를 잡은 상태에서, 상태를 다시 읽고 조건부로만
# 바꾸므로 재시작 반복·여러 프로세스 동시 복구에도 한 번만 적용된다.
SEND_UNVERIFIED = "SEND_UNVERIFIED"
_RESUME_RETURNED = "resume_returned"
_RESUME_FAILED = "재개 실패"


def _recovery_plan(run_id: str) -> tuple[str, dict]:
    """(조치, 근거). 조치: SKIP | RESUME | TAIL | FAIL | SEND_UNVERIFIED. 실행 표지를 잡은 상태에서 부른다."""
    cur = db.fetch_one("""SELECT r.status, r.decision_json IS NOT NULL AS decided, r.trace,
                                 a.status AS approval, a.comment,
                                 (SELECT count(*) FROM outbox o WHERE o.run_id = r.run_id) AS outbox
                          FROM runs r LEFT JOIN approvals a USING (run_id) WHERE r.run_id=%s""", (run_id,))
    if not cur or cur["status"] != "RUNNING":
        return "SKIP", {"status": cur and cur["status"]}
    approval, sent = cur["approval"], int(cur["outbox"])
    returned = bool((cur["trace"] or {}).get(_RESUME_RETURNED))
    facts = {"approval": approval, "outbox": sent, "resume_returned": returned}
    if (approval == "EXECUTED") != (sent > 0):
        return SEND_UNVERIFIED, facts
    if approval in ("APPROVED", "REJECTED") and not returned:
        return "RESUME", facts
    if approval == "FAILED" and str(cur["comment"] or "").startswith(_RESUME_FAILED):
        return "FAIL", facts
    if approval in ("APPROVED", "REJECTED", "EXECUTED", "SUPERSEDED", "FAILED") and cur["decided"]:
        return "TAIL", facts
    return "FAIL", facts


def _restore_outbox_file(run_id: str) -> None:
    """DB에 기록된 Mock 발송의 파일 사본(outputs/outbox)이 없으면 같은 내용으로 다시 쓴다(새 발송 아님).
    execute_review_request는 커밋 뒤에 파일을 쓰므로, 그 사이에 끊기면 파일만 없을 수 있다."""
    for r in db.fetch_all("SELECT outbox_id, user_id, payload FROM outbox WHERE run_id=%s", (run_id,)):
        path = get_settings().outbox_dir / r["user_id"] / f"{r['outbox_id']}.json"
        if not path.is_file():
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(r["payload"], ensure_ascii=False, indent=2), encoding="utf-8")


def _finish_recovered(run_id: str) -> bool:
    """TAIL: 저장된 판단·보고서 본문으로 _resume의 꼬리만 다시 한다(모델·Tool 호출 없음)."""
    run = _get_run(run_id)
    if not run or run["status"] != "RUNNING":
        return False
    _restore_outbox_file(run_id)
    a = db.fetch_one("SELECT status FROM approvals WHERE run_id=%s", (run_id,))
    ws = workspace_dir(get_settings().workspace_root, run["user_id"], run_id)
    return _finish_resume(run, bool(a and a["status"] == "APPROVED"), ws, _stored_evidence(run_id), recovered=True)


def _apply_recovery(run_id: str, action: str, facts: dict, fail_message: str = "INTERRUPTED_BY_RESTART") -> str:
    """결정표의 조치를 적용한다. 반환: FINALIZED | PENDING | FAILED | SEND_UNVERIFIED | SKIP."""
    if action == "TAIL":
        try:
            return "FINALIZED" if _finish_recovered(run_id) else "SKIP"
        except Exception as exc:  # noqa: BLE001 — RUNNING으로 남긴다: 다음 재시작·재수신이 다시 꼬리만 시도한다
            log.warning("recovery of %s could not finish (%s); left RUNNING for the next attempt",
                        run_id, type(exc).__name__)
            return "PENDING"
    if action == SEND_UNVERIFIED:
        log.error("run %s: send state unverified %s; not resent, not completed", run_id, facts)
        _fail(run_id, RuntimeError(f"{SEND_UNVERIFIED}: 승인 상태({facts.get('approval')})와 Mock Outbox 기록"
                                   f"({facts.get('outbox')}건)이 맞지 않아 발송 여부를 확정할 수 없습니다. "
                                   "자동으로 다시 보내지 않습니다. 강사에게 알리세요."), expected_status="RUNNING")
        return SEND_UNVERIFIED
    if action == "FAIL":
        msg = "INTERRUPTED_AFTER_SEND: 검토 요청 기록 뒤 처리가 끊겼습니다" if facts.get("outbox") else fail_message
        _fail(run_id, RuntimeError(msg), expected_status="RUNNING")
        return "FAILED"
    return "SKIP"


def recover_on_startup() -> dict:
    """프로세스 재시작 시
    - RUNNING: 위 결정표대로 재개(RESUME) · 완료 기록만 마무리(TAIL) · FAILED(INTERRUPTED_BY_RESTART) ·
      FAILED(SEND_UNVERIFIED)
    - 오래된 QUEUED → FAILED(INTERRUPTED_BY_RESTART)
    - 승인 대기(WAITING_APPROVAL)는 그대로 둔다(checkpoint로 재개 가능)
    같은 DB를 쓰는 다른 프로세스(CLI 등)가 지금 처리 중인 실행(실행 표지가 살아 있음)은 건드리지 않는다.
    표지를 잡은 상태에서 상태를 다시 읽고 조건부로만 바꾼다. 막 제출된 QUEUED(아직 표지 전)는 잠시 보호한다."""
    rows = db.fetch_all("SELECT run_id FROM runs WHERE status IN ('QUEUED','RUNNING')")
    resumed = failed = live = 0
    applied = {"FINALIZED": 0, "PENDING": 0, SEND_UNVERIFIED: 0}
    for r in rows:
        rid = str(r["run_id"])
        with claim_if_idle(rid) as idle:
            if not idle:
                live += 1
                continue
            cur = db.fetch_one("""SELECT status, created_at < now() - make_interval(mins => %s) AS old
                                  FROM runs WHERE run_id=%s""", (_QUEUED_ORPHAN_MINUTES, rid))
            if not cur or cur["status"] not in ("QUEUED", "RUNNING"):
                continue
            if cur["status"] == "QUEUED":
                if not cur["old"]:
                    live += 1                   # 다른 프로세스가 방금 제출: 곧 표지를 잡는다
                    continue
                _fail(rid, RuntimeError("INTERRUPTED_BY_RESTART"), expected_status="QUEUED")
                failed += 1
                continue
            action, facts = _recovery_plan(rid)
            if action != "RESUME":
                done = _apply_recovery(rid, action, facts)
                if done == "FAILED":
                    failed += 1
                elif done in applied:
                    applied[done] += 1
                continue
            resume = facts["approval"] == "APPROVED"
        # 표지를 놓은 뒤 재개를 맡긴다(_safe_resume이 표지를 다시 잡고 상태를 재확인한다)
        _executor.submit(_safe_resume, rid, resume, None)
        resumed += 1
    try:
        expired = expire_due_approvals()   # 재시작으로 유효시간이 늘어나지 않는다: 지난 요청은 여기서 만료 처리
    except Exception as exc:  # noqa: BLE001 — 만료 정리는 다음 조회·결정 때 다시 시도된다
        log.warning("approval expiry sweep failed: %s", type(exc).__name__)
        expired = 0
    waiting = db.fetch_one("SELECT count(*) AS n FROM runs WHERE status='WAITING_APPROVAL'")["n"]
    return {"failed_interrupted": failed, "resumed_after_decision": resumed, "waiting_approval": waiting,
            "running_elsewhere": live, "expired_approvals": expired,
            "finalized_after_resume": applied["FINALIZED"], "finalize_pending": applied["PENDING"],
            "send_unverified": applied[SEND_UNVERIFIED]}


def drain(timeout: float = 120) -> bool:
    """시험용: 이 프로세스의 작업 스레드가 모두 끝날 때까지 기다린다(DB 상태는 보지 않음).
    시험 사이 초기화 전에 불러, 앞 시험의 백그라운드 작업이 초기화 도중 기록하지 않게 한다."""
    import time
    end = time.time() + timeout
    while _executor.busy():
        if time.time() >= end:
            return False
        time.sleep(0.05)
    return True


def wait_idle(timeout: float = 600) -> None:
    """시험용: 큐에 들어간 작업이 끝날 때까지 기다린다(DB 상태와 이 프로세스의 작업 스레드를 함께 본다)."""
    import time
    end = time.time() + timeout
    while time.time() < end:
        busy = db.fetch_one("SELECT count(*) AS n FROM runs WHERE status IN ('QUEUED','RUNNING')")["n"]
        if not busy and not _executor.busy():
            return
        time.sleep(0.5)
    raise TimeoutError("runs still busy")
