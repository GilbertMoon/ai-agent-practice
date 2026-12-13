"""SafetyMate FastAPI 앱.  uvicorn app.main:app --host 127.0.0.1 --port 8001

시작 시: 마이그레이션(IF NOT EXISTS) → 합성 프로필 적재 → LangSmith 설정 → 재시작 복구 → 이벤트 Inbox 감시 시작.
"""
from __future__ import annotations

import json
import logging
import shutil
import threading
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app import db, runs, seed
from app.api import router
from app.config import OUTPUTS_DIR, configure_tracing_env, get_settings
from app.events import EventIn

log = logging.getLogger("safetymate")
INBOX = OUTPUTS_DIR / "inbox"
_stop = threading.Event()


def process_inbox_once(inbox=INBOX, run_async: bool = True) -> dict:
    """Inbox를 한 번 훑는다: 유효한 이벤트 JSON → auto_process=true 사용자마다 처리 → processed/,
    형식 오류 → rejected/. 사용자별 제출 결과(실행 ID 또는 오류 코드)를 반환한다(시험·로그용)."""
    for d in (inbox, inbox / "processed", inbox / "rejected"):
        d.mkdir(parents=True, exist_ok=True)
    report: dict = {}
    for f in sorted(inbox.glob("*.json")):
        try:
            event = EventIn.model_validate_json(f.read_text(encoding="utf-8"))
        except Exception as exc:  # noqa: BLE001 — 형식 오류 파일은 격리
            log.warning("inbox file rejected %s: %s", f.name, type(exc).__name__)
            shutil.move(str(f), str(inbox / "rejected" / f.name))
            report[f.name] = {"status": "rejected", "error": type(exc).__name__}
            continue
        users = [r["user_id"] for r in db.fetch_all(
            "SELECT user_id FROM user_profiles WHERE (profile->'notification_preferences'->>'auto_process')::boolean "
            "ORDER BY user_id")]
        results = {}
        for uid in users:   # 한 사용자의 실패(예: 버전 충돌)가 다른 사용자 처리를 막지 않게 사용자별로 처리
            try:
                results[uid] = runs.submit_event(uid, event, source_file=f"inbox/{f.name}", run_async=run_async)["run_id"]
            except Exception as exc:  # noqa: BLE001
                log.warning("inbox event %s for %s failed: %s", f.name, uid, type(exc).__name__)
                results[uid] = {"error": type(exc).__name__}
        shutil.move(str(f), str(inbox / "processed" / f.name))
        report[f.name] = {"status": "processed", "users": results}
    return report


def watch_inbox(interval: float = 3.0) -> None:
    """로컬 이벤트 파일 도착 감시: outputs/inbox/*.json → auto_process=true 사용자에게 자동 처리."""
    while not _stop.wait(interval):
        try:
            process_inbox_once()
        except Exception:  # noqa: BLE001 — 감시 스레드는 죽지 않는다
            log.exception("inbox watcher error")


def agent_mode() -> str:
    """live(기본): 실제 LLM·임베딩. fixture: 오프라인 스크립트 모델(리허설·E2E 전용, 화면에 표시)."""
    return get_settings().agent_mode


@asynccontextmanager
async def lifespan(app: FastAPI):
    configure_tracing_env()
    mode = agent_mode()
    if mode == "fixture":
        from app.agents import offline
        s = get_settings()
        offline.enable(s.fixture_script, s.fixture_delay)
        log.warning("OFFLINE MODE: scripted model + keyword retriever (no LLM/embedding calls)")
    db.migrate()
    seed.seed()
    recovered = runs.recover_on_startup()
    log.info("startup recovery: %s", json.dumps(recovered))
    watcher = None
    if get_settings().inbox_watch:
        _stop.clear()
        watcher = threading.Thread(target=watch_inbox, name="inbox-watcher", daemon=True)
        watcher.start()
    yield
    _stop.set()
    runs.shutdown()
    db.close_pool()


app = FastAPI(title="SafetyMate API (SS01)", version="1.0.0", lifespan=lifespan,
              description="산업안전 Personal Agent 교육용 Reference API. 이벤트·프로필은 합성 데이터.")
app.add_middleware(CORSMiddleware, allow_origins=list(get_settings().cors_origins), allow_methods=["GET", "POST"],
                   allow_headers=["X-User-Id", "Content-Type", "Last-Event-ID"], expose_headers=["Content-Disposition"])
# DNS 리바인딩 방지: 로컬 호스트 이름으로 온 요청만 받는다. testserver는 FastAPI TestClient용.
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost", "testserver"])
app.include_router(router)


@app.exception_handler(StarletteHTTPException)
async def http_error(request: Request, exc: StarletteHTTPException):
    detail = exc.detail if isinstance(exc.detail, dict) else {"code": "HTTP_ERROR", "message": str(exc.detail)}
    return JSONResponse({"error": detail}, status_code=exc.status_code)


@app.exception_handler(RequestValidationError)
async def validation_error(request: Request, exc: RequestValidationError):
    errors = [{"loc": list(e.get("loc", [])), "msg": e.get("msg")} for e in exc.errors()]
    return JSONResponse({"error": {"code": "VALIDATION_ERROR", "message": "요청 형식이 올바르지 않습니다.",
                                   "details": errors}}, status_code=422)


@app.exception_handler(NotImplementedError)
async def todo_not_done(request: Request, exc: NotImplementedError):
    # Starter Kit: 아직 구현하지 않은 [TODO x-y]를 화면·응답에 그대로 알려 준다.
    return JSONResponse({"error": {"code": "TODO_NOT_IMPLEMENTED", "message": str(exc)}}, status_code=501)


@app.exception_handler(Exception)
async def unhandled(request: Request, exc: Exception):
    log.exception("unhandled error")
    return JSONResponse({"error": {"code": "INTERNAL_ERROR", "message": "서버 오류가 발생했습니다."}}, status_code=500)
