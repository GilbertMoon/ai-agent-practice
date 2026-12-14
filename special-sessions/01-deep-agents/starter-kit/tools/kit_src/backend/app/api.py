"""FastAPI 라우트. 모든 사용자 데이터 API는 X-User-Id 헤더의 사용자 소유 데이터만 반환한다.

교육용 로컬 앱의 한계: X-User-Id는 인증이 아니라 '프로필 선택'이다. 실제 서비스에는 인증이 필요하다.
"""
from __future__ import annotations

import asyncio
import re
from collections.abc import AsyncIterable
from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request
from fastapi.responses import PlainTextResponse
from fastapi.sse import EventSourceResponse, ServerSentEvent
from pydantic import BaseModel, Field

from app import approvals, db, runs
from app.approvals import ApprovalError
from app.config import DATA_DIR, get_settings
from app.events import EventIn, load_event_file

router = APIRouter(prefix="/api")
EVENTS_DIR = DATA_DIR / "events"
WORKSPACE_FILES = ("research.md", "evidence.json", "analysis.md", "safety_report.md")
GRACE_POLLS = 6          # 상태 변경 후 종료 이벤트를 기다리는 최대 폴링 횟수(0.5초 간격)
USER_ID = re.compile(r"^[a-z0-9\-]{3,40}$")


class ApiError(HTTPException):
    def __init__(self, status: int, code: str, message: str):
        super().__init__(status_code=status, detail={"code": code, "message": message})


def current_user(x_user_id: Annotated[str | None, Header()] = None) -> str:
    if not x_user_id or not USER_ID.match(x_user_id):
        raise ApiError(401, "USER_REQUIRED", "X-User-Id 헤더로 사용자 프로필을 선택하세요.")
    if not db.fetch_one("SELECT 1 FROM user_profiles WHERE user_id=%s", (x_user_id,)):
        raise ApiError(401, "UNKNOWN_USER", "등록되지 않은 사용자입니다.")
    return x_user_id


def _own_run(run_id: str, user_id: str) -> dict:
    try:
        row = db.fetch_one("SELECT * FROM runs WHERE run_id=%s::uuid AND user_id=%s", (run_id, user_id))
    except Exception:  # noqa: BLE001 — 잘못된 UUID
        row = None
    if not row:
        raise ApiError(404, "RUN_NOT_FOUND", "실행을 찾을 수 없습니다.")   # 다른 사용자 실행도 404(존재 여부 비노출)
    return row


# ------------------------------------------------------------------ 상태
@router.get("/health")
def health() -> dict:
    return {"status": "ok", "service": "safetymate", "session": "SS01"}


@router.get("/ready")
def ready() -> dict:
    s = get_settings()
    try:
        row = db.fetch_one("""SELECT (SELECT extversion FROM pg_extension WHERE extname='vector') AS pgvector,
                                     (SELECT count(*) FROM chunks) AS chunks,
                                     (SELECT count(*) FROM chunks WHERE embedding IS NULL AND retired_at IS NULL) AS missing_embeddings,
                                     (SELECT count(*) FROM documents WHERE status='INDEXED') AS documents""")
        db_ok = True
    except Exception as exc:  # noqa: BLE001
        row, db_ok = {"error": type(exc).__name__}, False
    ok = db_ok and row.get("chunks", 0) > 0
    mode = s.agent_mode
    return {"status": "ready" if ok else "not_ready", "database": row, "agent_mode": mode, "llm_configured": s.live_ready,
            "chat_model": s.chat_model, "embedding_model": s.embedding_model,
            "langsmith_tracing": s.langsmith_tracing, "langsmith_project": s.langsmith_project if s.langsmith_tracing else None,
            "notify_mode": s.notify_mode, "approval_ttl_minutes": s.approval_ttl_minutes,
            "approver_pin_required": bool(s.approver_pin)}


# ------------------------------------------------------------------ 프로필
@router.get("/profiles")
def profiles() -> list[dict]:
    return db.fetch_all("SELECT user_id, display_name, profile->>'industry' AS industry FROM user_profiles ORDER BY user_id")


@router.get("/me")
def me(x_user_id: Annotated[str | None, Header()] = None) -> dict:
    uid = current_user(x_user_id)
    p = db.fetch_one("SELECT profile FROM user_profiles WHERE user_id=%s", (uid,))["profile"]
    assessments = db.fetch_all("SELECT assessment_id, issue_key, title, status, body, updated_at FROM assessments "
                               "WHERE user_id=%s ORDER BY issue_key", (uid,))
    return {"profile": p, "assessments": assessments}


# ------------------------------------------------------------------ 이벤트
@router.get("/events/catalog")
def catalog() -> list[dict]:
    """Replay 가능한 예제 이벤트 파일 목록."""
    out = []
    for f in sorted(EVENTS_DIR.glob("E*.json")):
        e = load_event_file(f)
        out.append({"file": f.name, "event_id": e.event_id, "version": e.version, "title": e.title,
                    "event_type": e.event_type, "industry": e.industry, "status": e.status})
    return out


class ReplayIn(BaseModel):
    file: str = Field(pattern=r"^E\d{2}_[a-z0-9_]+\.json$")


@router.post("/events/replay", status_code=202)
def replay(body: ReplayIn, x_user_id: Annotated[str | None, Header()] = None) -> dict:
    uid = current_user(x_user_id)
    path = (EVENTS_DIR / body.file).resolve()
    if not path.is_relative_to(EVENTS_DIR.resolve()) or not path.is_file():
        raise ApiError(404, "EVENT_FILE_NOT_FOUND", "예제 이벤트 파일이 없습니다.")
    return _submit(uid, load_event_file(path), body.file)


@router.post("/events", status_code=202)
def post_event(event: EventIn, x_user_id: Annotated[str | None, Header()] = None) -> dict:
    return _submit(current_user(x_user_id), event, None)


def _submit(uid: str, event: EventIn, source: str | None) -> dict:
    try:
        return runs.submit_event(uid, event, source_file=source)
    except runs.QueueFull as exc:
        raise ApiError(429, "QUEUE_FULL", str(exc)) from exc
    except runs.IndexNotReady as exc:
        raise ApiError(409, "INDEX_NOT_READY", str(exc)) from exc
    except ValueError as exc:
        raise ApiError(409, "EVENT_VERSION_CONFLICT", str(exc)) from exc


@router.get("/events")
def list_events(x_user_id: Annotated[str | None, Header()] = None) -> list[dict]:
    current_user(x_user_id)
    return db.fetch_all("""SELECT event_id, version, event_type, payload->>'title' AS title, payload->>'industry' AS industry,
                                  payload->>'status' AS status, received_at FROM events ORDER BY received_at DESC LIMIT 200""")


# ------------------------------------------------------------------ 실행
RUN_FIELDS = """run_id, event_id, event_version, status, path, decision, reason_code, decision_json, todos, gate,
                usage, error, trace, created_at, started_at, finished_at"""


@router.get("/runs")
def list_runs(x_user_id: Annotated[str | None, Header()] = None, limit: int = Query(50, ge=1, le=200)) -> list[dict]:
    uid = current_user(x_user_id)
    return db.fetch_all(f"""SELECT r.run_id, r.event_id, r.event_version, r.status, r.path, r.decision, r.reason_code,
                                   r.created_at, r.finished_at, e.payload->>'title' AS title, a.status AS approval_status,
                                   r.usage->>'agent_mode' AS agent_mode
                            FROM runs r JOIN events e ON e.event_id=r.event_id AND e.version=r.event_version
                            LEFT JOIN approvals a ON a.run_id=r.run_id
                            WHERE r.user_id=%s AND r.path <> 'baseline' ORDER BY r.created_at DESC LIMIT %s""", (uid, limit))


@router.get("/runs/{run_id}")
def get_run(run_id: str, x_user_id: Annotated[str | None, Header()] = None) -> dict:
    uid = current_user(x_user_id)
    _own_run(run_id, uid)
    run = db.fetch_one(f"SELECT {RUN_FIELDS} FROM runs WHERE run_id=%s", (run_id,))
    event = db.fetch_one("SELECT payload FROM events WHERE event_id=%s AND version=%s", (run["event_id"], run["event_version"]))
    approval = db.fetch_one("SELECT approval_id, action_name, action_args, status, comment, created_at, decided_at, executed_at "
                            "FROM approvals WHERE run_id=%s", (run_id,))
    has_report = db.fetch_one("SELECT 1 FROM reports WHERE run_id=%s", (run_id,)) is not None
    return {**run, "event": event["payload"] if event else None, "approval": approval, "has_report": has_report}


@router.get("/runs/{run_id}/events")
def run_events(run_id: str, x_user_id: Annotated[str | None, Header()] = None, after: int = Query(0, ge=0)) -> list[dict]:
    _own_run(run_id, current_user(x_user_id))
    return db.fetch_all("SELECT seq, type, payload, created_at FROM run_events WHERE run_id=%s AND seq > %s ORDER BY seq",
                        (run_id, after))


def stream_owner(run_id: str, user: str | None = Query(None, pattern=r"^[a-z0-9\-]{3,40}$")) -> str:
    """스트림 시작 전(응답 헤더 전송 전)에 사용자·소유권을 확인한다 → 401/404를 정상 응답으로 돌려줄 수 있다."""
    _own_run(run_id, current_user(user))
    return run_id


def to_sse(row: dict) -> ServerSentEvent:
    """run_events 한 행({seq, type, payload, created_at})을 브라우저로 보낼 SSE 메시지 1개로 바꾼다."""
#@@TODO 4-2
    # ─────────────────────────────────────────────────────────────────────────────
    # [TODO 4-2] SSE 메시지 만들기
    #
    # - id    = 순번(seq)의 문자열 → 연결이 끊기면 브라우저가 마지막 id 다음부터 다시 받는다(재연결·중복 제거)
    # - event = 이벤트 종류(type) → React(useRunStream.ts)가 addEventListener(type)로 종류별로 받는다
    # - data  = JSON으로 보낼 내용(dict) → FastAPI가 JSON 문자열로 바꿔 보낸다
    #
    # 아래 raise 줄을 지우고 다음 코드를 쓴다(들여쓰기 4칸).
    #
    #     return ServerSentEvent(id=str(row["seq"]), event=row["type"],
    #                            data={"seq": row["seq"], "type": row["type"], "payload": row["payload"],
    #                                  "created_at": row["created_at"].isoformat()})
    #
    # 확인: .\scripts\check-step.ps1 -Step 4 -Todo 4-2
    # ─────────────────────────────────────────────────────────────────────────────
    raise NotImplementedError("[TODO 4-2] api.py의 to_sse에서 ServerSentEvent를 만드세요.")
#@@SOLUTION
    # [TODO 4-2] 완료: id=seq(재연결 기준), event=type(종류별 구독), data=JSON
    return ServerSentEvent(id=str(row["seq"]), event=row["type"],
                           data={"seq": row["seq"], "type": row["type"], "payload": row["payload"],
                                 "created_at": row["created_at"].isoformat()})
#@@END


@router.get("/runs/{run_id}/stream", response_class=EventSourceResponse)
async def stream(request: Request, run_id: Annotated[str, Depends(stream_owner)],
                 after: int = Query(0, ge=0)) -> AsyncIterable[ServerSentEvent]:
    """SSE. 브라우저 EventSource는 헤더를 못 보내므로 user 쿼리로 사용자를 받는다.
    재연결은 after(마지막으로 받은 seq) 또는 Last-Event-ID 다음부터 이어서 보낸다.

    종료 판정: 서버는 상태를 커밋한 뒤 종료 이벤트(run_completed·run_failed·approval_required)를
    기록한다. 그래서 상태만 보고 끝내지 않고, 해당 종료 이벤트까지 보냈거나 상태 변경 후 유예(GRACE_POLLS)가
    지났을 때 끝낸다. 연결 1회 최대 유지 시간(sse_max_seconds)이 지나면 닫으며, 클라이언트는 after=seq로 재연결한다."""
    try:
        last = int(request.headers.get("last-event-id") or after or 0)
    except ValueError:
        last = 0
    end_types = {"COMPLETED": {"run_completed"}, "FAILED": {"run_failed"}, "WAITING_APPROVAL": {"approval_required"}}
    last_type = (await asyncio.to_thread(db.fetch_one, "SELECT type FROM run_events WHERE run_id=%s AND seq=%s",
                                         (run_id, last)) or {}).get("type") if last else None
    deadline = asyncio.get_running_loop().time() + get_settings().sse_max_seconds
    idle = settled = 0
    while True:
        status = (await asyncio.to_thread(db.fetch_one, "SELECT status FROM runs WHERE run_id=%s", (run_id,)))["status"]
        rows = await asyncio.to_thread(db.fetch_all, "SELECT seq, type, payload, created_at FROM run_events "
                                       "WHERE run_id=%s AND seq > %s ORDER BY seq", (run_id, last))
        for r in rows:
            last, last_type = r["seq"], r["type"]
            yield to_sse(r)                                               # TODO 4-2
        if status in end_types and not rows:
            settled += 1
            if last_type in end_types[status] or settled >= GRACE_POLLS:
                name = "stream_paused" if status == "WAITING_APPROVAL" else "stream_end"
                yield ServerSentEvent(event=name, data={"status": status, "last_seq": last})
                return
        else:
            settled = 0
        idle = 0 if rows else idle + 1
        if idle and idle % 30 == 0:
            yield ServerSentEvent(event="heartbeat", data={"last_seq": last})
        if await request.is_disconnected() or asyncio.get_running_loop().time() > deadline:
            return
        await asyncio.sleep(0.5)


@router.get("/runs/{run_id}/todos")
def todos(run_id: str, x_user_id: Annotated[str | None, Header()] = None) -> dict:
    run = _own_run(run_id, current_user(x_user_id))
    history = db.fetch_all("SELECT seq, payload->'todos' AS todos, created_at FROM run_events "
                           "WHERE run_id=%s AND type='plan_updated' ORDER BY seq", (run_id,))
    return {"final": run["todos"], "history": history}


@router.get("/runs/{run_id}/evidence")
def evidence(run_id: str, x_user_id: Annotated[str | None, Header()] = None) -> list[dict]:
    run = _own_run(run_id, current_user(x_user_id))
    cited = set((run.get("decision_json") or {}).get("evidence_ids") or [])
    rows = db.fetch_all("""SELECT e.chunk_id, e.rank, e.score, e.query, c.document_id, c.page, c.content AS text,
                                  d.title, d.publisher, d.category, d.source_url
                           FROM evidence e JOIN chunks c USING (chunk_id) JOIN documents d USING (document_id)
                           WHERE e.run_id=%s ORDER BY e.rank""", (run_id,))
    return [{**r, "cited": r["chunk_id"] in cited} for r in rows]


@router.get("/runs/{run_id}/files")
def files(run_id: str, x_user_id: Annotated[str | None, Header()] = None) -> list[dict]:
    uid = current_user(x_user_id)
    _own_run(run_id, uid)
    ws = _workspace(uid, run_id)
    out = []
    for name in WORKSPACE_FILES:
        p = ws / name
        if p.is_file():
            out.append({"name": name, "bytes": p.stat().st_size})
    return out


@router.get("/runs/{run_id}/files/{name}", response_class=PlainTextResponse)
def file_content(run_id: str, name: str, x_user_id: Annotated[str | None, Header()] = None) -> str:
    uid = current_user(x_user_id)
    _own_run(run_id, uid)
    if name not in WORKSPACE_FILES:
        raise ApiError(404, "FILE_NOT_FOUND", "허용된 산출물 파일이 아닙니다.")
    ws = _workspace(uid, run_id)
    raw = ws / name
    if raw.is_symlink():                        # resolve 전에 검사해야 링크를 알아볼 수 있다
        raise ApiError(404, "FILE_NOT_FOUND", "파일이 없습니다.")
    p = raw.resolve()
    if not p.is_relative_to(ws) or not p.is_file():
        raise ApiError(404, "FILE_NOT_FOUND", "파일이 없습니다.")
    return p.read_text(encoding="utf-8")


def _workspace(uid: str, run_id: str):
    root = get_settings().workspace_root.resolve()
    ws = (root / uid / run_id).resolve()
    if not ws.is_relative_to(root):
        raise ApiError(400, "BAD_PATH", "잘못된 경로")
    return ws


@router.get("/runs/{run_id}/report")
def report(run_id: str, x_user_id: Annotated[str | None, Header()] = None) -> dict:
    _own_run(run_id, current_user(x_user_id))
    r = db.fetch_one("SELECT markdown, validation, updated_at FROM reports WHERE run_id=%s", (run_id,))
    if not r:
        raise ApiError(404, "REPORT_NOT_FOUND", "이 실행에는 보고서가 없습니다(SILENT 또는 진행 중).")
    return r


@router.get("/runs/{run_id}/report/download")
def download(run_id: str, x_user_id: Annotated[str | None, Header()] = None,
             user: str | None = Query(None, pattern=r"^[a-z0-9\-]{3,40}$")) -> PlainTextResponse:
    run = _own_run(run_id, current_user(x_user_id or user))
    r = db.fetch_one("SELECT markdown FROM reports WHERE run_id=%s", (run_id,))
    if not r:
        raise ApiError(404, "REPORT_NOT_FOUND", "보고서가 없습니다.")
    fname = f"safetymate_{run['event_id']}_v{run['event_version']}.md"
    return PlainTextResponse(r["markdown"], media_type="text/markdown; charset=utf-8",
                             headers={"Content-Disposition": f'attachment; filename="{fname}"'})


# ------------------------------------------------------------------ 승인
APPROVAL_FIELDS = """a.approval_id, a.run_id, a.event_id, a.event_version, a.action_name, a.action_args, a.status, a.comment,
                     a.created_at, a.decided_at, a.executed_at, a.expires_at, a.closed_reason, a.superseded_by_version"""


def _sweep_expired() -> None:
    """조회할 때 유효시간이 지난 승인 대기를 만료 처리한다(자동 승인·발송 없음). 실패해도 조회는 계속한다."""
    try:
        runs.expire_due_approvals()
    except Exception:  # noqa: BLE001
        pass


@router.get("/approvals")
def list_approvals(x_user_id: Annotated[str | None, Header()] = None,
                   status: str | None = Query(None, pattern=r"^[A-Z_]+$")) -> list[dict]:
    uid = current_user(x_user_id)
    _sweep_expired()
    rows = db.fetch_all(f"""SELECT {APPROVAL_FIELDS}, n.status AS notification_status, n.mode AS notification_mode
                            FROM approvals a LEFT JOIN notifications n USING (approval_id)
                            WHERE a.user_id=%s AND (%s::text IS NULL OR a.status=%s) ORDER BY a.created_at DESC""",
                        (uid, status, status))
    return [{**r, "request_ref": approvals.request_ref(str(r["approval_id"]))} for r in rows]


@router.get("/approvals/lookup/{ref}")
def lookup_approval(ref: str, x_user_id: Annotated[str | None, Header()] = None) -> dict:
    """알림의 요청 번호(R-XXXXXX)로 내 승인 요청을 찾는다. 다른 사용자의 요청은 '없음'과 같다(404)."""
    uid = current_user(x_user_id)
    if not re.fullmatch(r"R-[0-9A-F]{6}", ref.upper()):
        raise ApiError(404, "NOT_FOUND", "요청 번호 형식은 R-로 시작하는 6자리입니다.")
    rows = db.fetch_all("SELECT approval_id FROM approvals WHERE user_id=%s AND "
                        "upper(replace(approval_id::text,'-','')) LIKE %s", (uid, ref.upper()[2:] + "%"))
    if len(rows) != 1:
        raise ApiError(404, "NOT_FOUND", "본인 계정에서 이 요청 번호를 찾을 수 없습니다.")
    return {"approval_id": str(rows[0]["approval_id"])}


@router.get("/approvals/{approval_id}")
def approval_detail(approval_id: str, x_user_id: Annotated[str | None, Header()] = None) -> dict:
    """승인 상세(조회 전용). 링크 열기·새로고침·미리보기는 이 GET만 부르므로 승인 상태가 바뀌지 않는다.
    소유자가 아니거나 없는 요청은 404이며, 다른 요청(최근 대기 건)으로 바꿔 보여 주지 않는다."""
    uid = current_user(x_user_id)
    aid = _uuid(approval_id)
    _sweep_expired()
    a = db.fetch_one(f"SELECT {APPROVAL_FIELDS} FROM approvals a WHERE a.approval_id=%s AND a.user_id=%s", (aid, uid))
    if not a:
        raise ApiError(404, "NOT_FOUND", "승인 요청을 찾을 수 없습니다(본인 요청만 볼 수 있습니다).")
    try:
        validity = approvals.validity(aid, uid)
    except Exception:  # noqa: BLE001 — 최신 상태 확인 실패: 화면에는 '확인 불가'로 보이고 결정은 서버가 다시 막는다
        validity = {"ok": False, "code": "RECHECK_FAILED", "message": "최신 사건 상태를 확인하지 못했습니다. 잠시 후 다시 여세요."}
    run = db.fetch_one("SELECT run_id, status, decision, reason_code, decision_json, created_at, finished_at "
                       "FROM runs WHERE run_id=%s", (a["run_id"],))
    ev = db.fetch_one("SELECT payload FROM events WHERE event_id=%s AND version=%s", (a["event_id"], a["event_version"]))
    latest = db.fetch_one("SELECT version FROM events WHERE event_id=%s ORDER BY version DESC LIMIT 1", (a["event_id"],))
    rep = db.fetch_one("SELECT markdown, validation FROM reports WHERE run_id=%s", (a["run_id"],))
    p = (ev or {}).get("payload") or {}
    from app import notify
    return {"approval": {**a, "request_ref": approvals.request_ref(aid)},
            "validity": validity, "run": run,
            "event": {k: p.get(k) for k in ("event_id", "version", "title", "industry", "work_type", "hazard_types",
                                            "summary", "status", "synthetic")},
            "latest_event_version": latest["version"] if latest else None,
            "report": rep, "notification": notify.for_approval(aid, uid),
            "approver_pin_required": bool(get_settings().approver_pin)}


class DecisionIn(BaseModel):
    comment: str | None = Field(default=None, max_length=500)


def approver_pin(x_approver_pin: Annotated[str | None, Header()] = None) -> None:
    """(선택) 로컬 확인 PIN. SS01_APPROVER_PIN을 설정한 경우에만 승인·거절 POST에 요구한다.
    한계: 이 PIN과 X-User-Id는 실습용 로컬 확인일 뿐 실제 인증(로그인·세션)이 아니다."""
    import hmac
    pin = get_settings().approver_pin
    if pin and not hmac.compare_digest((x_approver_pin or "").encode(), pin.encode()):
        raise ApiError(403, "APPROVER_PIN_REQUIRED", "승인 확인 PIN이 맞지 않습니다.")


def _decide(approval_id: str, uid: str, approve: bool, body: DecisionIn | None) -> dict:
    try:
        return runs.decide_and_resume(approval_id, uid, approve, (body.comment if body else None))
    except ApprovalError as exc:
        status = {"NOT_FOUND": 404}.get(exc.code, 409)
        msg = str(exc)
        re_ = getattr(exc, "reanalysis", None)
        if re_ and re_.get("skipped"):
            msg += " " + re_.get("message", "")
        elif re_ and re_.get("error"):
            msg += " " + re_.get("message", "재분석을 시작하지 못했습니다.")
        elif re_:
            msg += (" 최신 버전 재분석을 시작했습니다." if re_.get("created") else " 최신 버전은 이미 처리되었거나 새 분석이 필요 없습니다.")
        raise ApiError(status, exc.code, msg) from exc


@router.post("/approvals/{approval_id}/notify-retry", dependencies=[Depends(approver_pin)])
def notify_retry(approval_id: str, x_user_id: Annotated[str | None, Header()] = None,
                 confirm_unknown: bool = Query(False)) -> dict:
    """실패한 승인 대기 알림을 다시 보낸다(승인 상태는 바뀌지 않는다). 결과 불명(UNKNOWN)은 채널 확인 후 confirm_unknown=true."""
    from app import notify
    r = notify.retry(_uuid(approval_id), current_user(x_user_id), confirm_unknown)
    if r.get("status") == "NOT_FOUND":
        raise ApiError(404, "NOT_FOUND", "알림을 찾을 수 없습니다.")
    if r.get("error") == "NOT_PENDING":
        raise ApiError(409, "NOT_PENDING", f"승인 대기 중인 요청이 아니라 알림을 다시 보내지 않습니다. {r.get('message', '')}".strip())
    return r


@router.post("/approvals/{approval_id}/approve", status_code=202, dependencies=[Depends(approver_pin)])
def approve(approval_id: str, body: DecisionIn | None = None, x_user_id: Annotated[str | None, Header()] = None) -> dict:
    """React 승인 패널의 [승인] 버튼이 POST /api/approvals/{id}/approve 로 호출한다(frontend/src/api.ts)."""
#@@TODO 4-3
    # ─────────────────────────────────────────────────────────────────────────────
    # [TODO 4-3a] 승인 라우트(직접 작성): 아래 raise 줄을 지우고 return 문 한 줄을 직접 쓴다(들여쓰기 4칸).
    #
    # 힌트(검사가 확인하는 것): 위의 _decide 함수를 불러 그 결과를 return한다. 인자는 차례로
    # 1) approval_id를 _uuid로 검사한 값, 2) x_user_id를 current_user로 확인한 사용자, 3) 승인이므로 True, 4) body.
    #
    # _uuid: 잘못된 ID는 404 / current_user: X-User-Id 헤더 확인(다른 사용자의 승인은 404)
    # _decide: 승인 상태 저장 → 백그라운드에서 Agent 재개(runs.decide_and_resume → TODO 4-1)
    # ─────────────────────────────────────────────────────────────────────────────
    raise NotImplementedError("[TODO 4-3] api.py의 approve 라우트를 구현하세요.")
#@@SOLUTION
    # [TODO 4-3a] 완료: 소유자 확인 → 승인 저장 → 백그라운드 재개
    return _decide(_uuid(approval_id), current_user(x_user_id), True, body)
#@@END


@router.post("/approvals/{approval_id}/reject", status_code=202, dependencies=[Depends(approver_pin)])
def reject(approval_id: str, body: DecisionIn | None = None, x_user_id: Annotated[str | None, Header()] = None) -> dict:
    """React 승인 패널의 [거절] 버튼이 POST /api/approvals/{id}/reject 로 호출한다."""
#@@TODO 4-3
    # ─────────────────────────────────────────────────────────────────────────────
    # [TODO 4-3b] 거절 라우트(직접 작성): 아래 raise 줄을 지우고 return 문 한 줄을 직접 쓴다(들여쓰기 4칸).
    #
    # 힌트(검사가 확인하는 것): 4-3a와 같은 _decide 호출이다. 다른 곳은 세 번째 인자 하나(거절이므로 False)다.
    #
    # 확인: .\scripts\check-step.ps1 -Step 4 -Todo 4-3
    # ─────────────────────────────────────────────────────────────────────────────
    raise NotImplementedError("[TODO 4-3] api.py의 reject 라우트를 구현하세요.")
#@@SOLUTION
    # [TODO 4-3b] 완료: 거절 저장 → Agent는 발송하지 않고 종료
    return _decide(_uuid(approval_id), current_user(x_user_id), False, body)
#@@END


def _uuid(v: str) -> str:
    import uuid
    try:
        return str(uuid.UUID(v))
    except ValueError as exc:
        raise ApiError(404, "NOT_FOUND", "승인 건을 찾을 수 없습니다.") from exc


@router.get("/outbox")
def outbox(x_user_id: Annotated[str | None, Header()] = None) -> list[dict]:
    uid = current_user(x_user_id)
    return db.fetch_all("SELECT outbox_id, approval_id, run_id, channel, payload, created_at FROM outbox "
                        "WHERE user_id=%s ORDER BY created_at DESC", (uid,))
