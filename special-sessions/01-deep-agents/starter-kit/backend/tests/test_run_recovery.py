"""통합 검사(유지보수용): 중단·실패 실행 구분, 명시적 재시도, 멱등, 색인 미준비, 비교 입력 기록.

check-step.ps1(교시별 TODO 검사)에는 포함되지 않는다. 4교시까지 완성된 상태(cp04)에서 전체 pytest로 실행한다.
외부 호출 없음(대본 모델 + 키워드 검색 + 시험 DB).
"""
from __future__ import annotations

import threading

import psycopg
import pytest
from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage

from app import db, runs
from tests.conftest import event
from tests.helpers import running_run

U = "u-construction"
E01 = "E01_scaffold_fall_v1.json"


def _submit(name=E01, **kw):
    return runs.submit_event(U, event(name), run_async=False, **kw)


def _count_runs(e) -> int:
    return db.fetch_one("SELECT count(*) AS n FROM runs WHERE user_id=%s AND event_id=%s AND event_version=%s "
                        "AND path <> 'baseline'", (U, e.event_id, e.version))["n"]


def _outbox() -> int:
    return db.fetch_one("SELECT count(*) AS n FROM outbox WHERE user_id=%s", (U,))["n"]


# ---------------------------------------------------------------- 새 실행 / 정상 중복(멱등)
def test_new_event_creates_run(fixture_agent):
    fixture_agent("action")
    res = _submit()
    assert res["created"] is True and res["path"] == "agent"
    assert db.fetch_one("SELECT status FROM runs WHERE run_id=%s", (res["run_id"],))["status"] == "WAITING_APPROVAL"


def test_existing_waiting_is_reported_as_waiting(fixture_agent):
    fixture_agent("action")
    first = _submit()
    again = _submit()
    assert again["created"] is False and again["run_id"] == first["run_id"]
    assert again["outcome"] == "EXISTING_WAITING_APPROVAL" and again["status"] == "WAITING_APPROVAL"
    assert _count_runs(event(E01)) == 1


def test_existing_completed_is_idempotent_and_no_duplicate_outbox(fixture_agent):
    fixture_agent("action")
    first = _submit()
    appr = db.fetch_one("SELECT approval_id FROM approvals WHERE run_id=%s", (first["run_id"],))
    runs.decide_and_resume(str(appr["approval_id"]), U, approve=True, run_async=False)
    assert _outbox() == 1
    for _ in range(2):
        again = _submit()
        assert again["created"] is False and again["outcome"] == "EXISTING_COMPLETED"
    assert _count_runs(event(E01)) == 1 and _outbox() == 1, "같은 버전 재수신은 새 실행·새 발송을 만들지 않는다"


# ---------------------------------------------------------------- 실행 중 vs 중단
def test_running_elsewhere_is_not_marked_failed(clean):
    rid = running_run(U, event(E01))
    with runs.run_lease(rid):                       # 다른 프로세스가 처리 중인 상황
        res = _submit()
        assert res["created"] is False and res["outcome"] == "EXISTING_IN_PROGRESS"
    assert db.fetch_one("SELECT status FROM runs WHERE run_id=%s", (rid,))["status"] == "RUNNING"


def test_interrupted_run_is_reported_not_passed(clean):
    rid = running_run(U, event(E01))                # 처리하던 프로세스가 끊김(표지 없음)
    res = _submit()
    assert res["created"] is False and res["outcome"] == "EXISTING_INTERRUPTED"
    assert res["status"] == "FAILED" and "-RetryFailed" in res["message"]
    row = db.fetch_one("SELECT status, error FROM runs WHERE run_id=%s", (rid,))
    assert row["status"] == "FAILED" and row["error"]["message"].startswith("INTERRUPTED")


def test_failed_run_is_reported_failed(clean):
    rid = running_run(U, event(E01))
    runs._fail(rid, RuntimeError("model timeout"))
    res = _submit()
    assert res["created"] is False and res["outcome"] == "EXISTING_FAILED" and res["status"] == "FAILED"


def test_resuming_run_is_not_failed(clean):
    """승인·거절 결정 후 재개 대기(RUNNING + APPROVED)는 중단으로 보지 않는다(재시작 시 같은 결정으로 재개)."""
    e = event(E01)
    rid = running_run(U, e)
    db.execute("""INSERT INTO approvals (approval_id, run_id, user_id, event_id, event_version, action_name, action_args,
                                         payload_hash, status)
                  VALUES (gen_random_uuid(), %s, %s, %s, %s, 'send_review_request', '{}'::jsonb, 'test', 'APPROVED')""",
               (rid, U, e.event_id, e.version))
    res = _submit()
    assert res["outcome"] == "EXISTING_RESUMING"
    assert db.fetch_one("SELECT status FROM runs WHERE run_id=%s", (rid,))["status"] == "RUNNING"


# ---------------------------------------------------------------- 명시적 재시도
def test_retry_failed_creates_new_run_and_keeps_failed_record(fixture_agent):
    fixture_agent("action")
    e = event(E01)
    old = running_run(U, e)
    runs._fail(old, RuntimeError("INTERRUPTED: test"))
    res = _submit(retry_failed=True)
    assert res["created"] is True and res["run_id"] != old
    gate = db.fetch_one("SELECT gate FROM runs WHERE run_id=%s", (res["run_id"],))["gate"]
    assert gate["retry_of"] == old and gate["previous_version"] is None
    assert db.fetch_one("SELECT status FROM runs WHERE run_id=%s", (old,))["status"] == "FAILED"
    assert _count_runs(e) == 2
    # 재시도 후에는 새 실행이 기준이 된다(정상 멱등)
    again = _submit()
    assert again["run_id"] == res["run_id"] and again["outcome"] == "EXISTING_WAITING_APPROVAL"


def test_retry_failed_does_not_touch_successful_run(fixture_agent):
    fixture_agent("action")
    first = _submit()
    res = _submit(retry_failed=True)
    assert res["created"] is False and res["run_id"] == first["run_id"]
    assert _count_runs(event(E01)) == 1


# ---------------------------------------------------------------- 재시작 복구
def test_recover_on_startup_skips_runs_alive_elsewhere(clean):
    e = event(E01)
    alive = running_run(U, e)
    other = event("E05_rack_collapse_weak_evidence.json")
    dead = running_run(U, other)
    ready = threading.Event()
    release = threading.Event()

    def hold():
        with runs.run_lease(alive):
            ready.set()
            release.wait(10)
    t = threading.Thread(target=hold)
    t.start()
    ready.wait(5)
    try:
        out = runs.recover_on_startup()
    finally:
        release.set()
        t.join()
    assert out["running_elsewhere"] == 1 and out["failed_interrupted"] == 1
    assert db.fetch_one("SELECT status FROM runs WHERE run_id=%s", (alive,))["status"] == "RUNNING"
    assert db.fetch_one("SELECT status FROM runs WHERE run_id=%s", (dead,))["status"] == "FAILED"


# ---------------------------------------------------------------- 색인 미준비
@pytest.fixture()
def no_embeddings(clean):
    """시험 동안만 활성 chunk의 임베딩을 비운다(끝나면 원래 값으로 되돌림)."""
    saved = db.fetch_all("SELECT chunk_id, embedding::text AS v FROM chunks WHERE embedding IS NOT NULL")
    db.execute("UPDATE chunks SET embedding = NULL WHERE embedding IS NOT NULL")
    yield
    with db.transaction() as c:
        for r in saved:
            c.execute("UPDATE chunks SET embedding = %s::vector WHERE chunk_id=%s", (r["v"], r["chunk_id"]))


def test_index_status_reports_missing_embeddings(no_embeddings):
    from app.readiness import index_status
    st = index_status()
    assert st["ready"] is False and st["code"] == "NO_EMBEDDINGS" and st["chunks"] > 0


def test_index_status_db_unreachable(monkeypatch):
    from app import readiness

    def boom(*a, **k):
        raise psycopg.OperationalError("connection refused")
    monkeypatch.setattr(db, "fetch_one", boom)
    assert readiness.index_status()["code"] == "DB_UNREACHABLE"


def test_live_agent_without_index_stops_before_model(no_embeddings):
    """Live 모드 + 실제 검색기(주입 없음) + 임베딩 0 → 모델 호출 없이 IndexNotReady, 실행 기록 없음."""
    calls = []
    runs.set_factories(lambda: calls.append(1), None)
    e = event(E01)
    with pytest.raises(runs.IndexNotReady):
        _submit()
    assert calls == [] and _count_runs(e) == 0


def test_api_returns_409_index_not_ready(no_embeddings):
    from app.main import app
    with TestClient(app) as c:
        r = c.post("/api/events/replay", headers={"X-User-Id": U}, json={"file": E01})
    assert r.status_code == 409 and r.json()["error"]["code"] == "INDEX_NOT_READY"


def test_deterministic_path_needs_no_index(no_embeddings):
    """이미 처리한 같은 본문(재게시)은 색인 없이도 사전 판단으로 끝난다."""
    from tests.helpers import processed
    processed(U, event(E01))
    res = _submit("E03_scaffold_fall_duplicate_post.json")
    assert res["path"] == "deterministic"


# ---------------------------------------------------------------- 비교 입력 기록(같은 입력 조건)
class _CaptureModel:
    def __init__(self):
        self.prompts = []

    def with_structured_output(self, schema, include_raw=False):
        outer = self

        class S:
            def invoke(self, prompt):
                outer.prompts.append(prompt)
                return {"raw": AIMessage(content="", usage_metadata={"input_tokens": 1, "output_tokens": 1,
                                                                     "total_tokens": 2}),
                        "parsed": schema(decision="HOLD", reason_code="INSUFFICIENT_INFORMATION",
                                         reason_summary="시험용 보류 판단입니다."), "parsing_error": None}
        return S()


def _previous_block(prompt: str) -> str:
    return prompt.split("[이 이벤트의 이전 처리 상태]")[1].split("[이벤트(데이터)]")[0]


def test_agent_run_records_input_snapshot_and_compare_uses_it(fixture_agent):
    from app import baseline
    from app.agents.offline import KeywordRetriever
    fixture_agent("action")
    e = event(E01)
    rid = _submit()["run_id"]
    snap = db.fetch_one("SELECT gate FROM runs WHERE run_id=%s", (rid,))["gate"]["input_snapshot"]
    assert snap["state"] is None, "첫 처리: 실행 시작 시점의 이전 처리 상태는 없음"
    assert snap["corpus"]["chunks"] > 0 and snap["profile_sha"] and "chat_model" in snap
    # 실행 뒤 DB에는 이 실행 자신의 판단이 '이전 처리 상태'로 들어가 있다
    assert db.fetch_one("SELECT last_run_id FROM user_event_state WHERE user_id=%s AND event_id=%s",
                        (U, e.event_id))["last_run_id"] is not None
    m_now, m_snap = _CaptureModel(), _CaptureModel()
    baseline.run(U, e.event_id, e.version, m_now, retriever=KeywordRetriever())
    baseline.run(U, e.event_id, e.version, m_snap, retriever=KeywordRetriever(), snapshot=snap)
    assert '"last_version": 1' in _previous_block(m_now.prompts[0]), "스냅샷 없이는 현재 DB 상태(자기 결과)가 들어간다"
    assert '"state": null' in _previous_block(m_snap.prompts[0]), "스냅샷을 쓰면 실행 시작 시점 상태(처음 처리)"


def test_compare_equivalence_flags_changed_inputs(fixture_agent):
    from app import baseline
    from app.cli.compare import equivalence
    fixture_agent("action")
    e = event(E01)
    rid = _submit()["run_id"]
    snap = db.fetch_one("SELECT gate FROM runs WHERE run_id=%s", (rid,))["gate"]["input_snapshot"]
    now = baseline.current_inputs(U, e.event_id, e.version)
    rows = equivalence(snap, now, None)
    assert all(same is not False for _, _, _, same in rows)
    db.execute("UPDATE user_profiles SET profile = profile || '{\"note\": \"changed\"}'::jsonb WHERE user_id=%s", (U,))
    rows = equivalence(snap, baseline.current_inputs(U, e.event_id, e.version), None)
    assert [n for n, _, _, same in rows if same is False] == ["담당자 프로필"]
    assert equivalence(None, now, None)[0][3] is False, "기록이 없는 이전 실행은 같은 조건을 보장할 수 없다"


# ---------------------------------------------------------------- 검토 반영: 경합·중복 재개·표지 실패·발송 후 중단
def test_conditional_fail_keeps_waiting_run_and_its_approval(fixture_agent):
    fixture_agent("action")
    rid = _submit()["run_id"]                                       # WAITING_APPROVAL + PENDING
    runs._fail(rid, RuntimeError("INTERRUPTED: race"), expected_status="RUNNING")
    assert db.fetch_one("SELECT status FROM runs WHERE run_id=%s", (rid,))["status"] == "WAITING_APPROVAL"
    assert db.fetch_one("SELECT status FROM approvals WHERE run_id=%s", (rid,))["status"] == "PENDING_APPROVAL"


def test_resume_is_not_repeated_for_finished_run(fixture_agent):
    fixture_agent("action")
    rid = _submit()["run_id"]
    appr = db.fetch_one("SELECT approval_id FROM approvals WHERE run_id=%s", (rid,))
    runs.decide_and_resume(str(appr["approval_id"]), U, approve=False, run_async=False)
    assert db.fetch_one("SELECT status FROM runs WHERE run_id=%s", (rid,))["status"] == "COMPLETED"
    calls = []
    runs.set_factories(lambda: calls.append(1), None)
    runs._safe_resume(rid, False, None)                              # 늦게 도착한 복구 재개
    assert calls == [], "이미 끝난 실행은 다시 재개하지 않는다(모델 중복 호출 없음)"


def test_lease_unavailable_fails_before_model_and_is_retryable(fixture_agent, monkeypatch):
    fixture_agent("action")
    def no_conn():
        raise psycopg.OperationalError("too many connections")
    monkeypatch.setattr(runs, "_lease_conn", no_conn)
    res = _submit()
    row = db.fetch_one("SELECT status, error FROM runs WHERE run_id=%s", (res["run_id"],))
    assert row["status"] == "FAILED" and row["error"]["message"].startswith("LEASE_UNAVAILABLE")
    assert db.fetch_one("SELECT count(*) AS n FROM run_events WHERE run_id=%s AND type='run_started'",
                        (res["run_id"],))["n"] == 0
    monkeypatch.undo()
    fixture_agent("action")
    again = _submit(retry_failed=True)
    assert again["created"] is True


def test_interrupted_after_send_is_not_retried(clean):
    e = event(E01)
    rid = running_run(U, e)
    aid = db.fetch_one("""INSERT INTO approvals (approval_id, run_id, user_id, event_id, event_version, action_name,
                                                 action_args, payload_hash, status)
                          VALUES (gen_random_uuid(), %s, %s, %s, %s, 'send_review_request', '{}'::jsonb, 't', 'EXECUTED')
                          RETURNING approval_id""", (rid, U, e.event_id, e.version))["approval_id"]
    db.execute("""INSERT INTO outbox (outbox_id, approval_id, run_id, user_id, channel, payload)
                  VALUES (gen_random_uuid(), %s, %s, %s, 'email', '{}'::jsonb)""", (aid, rid, U))
    res = _submit()
    assert res["created"] is False and res["outcome"] == "EXISTING_FAILED_AFTER_SEND"
    again = _submit(retry_failed=True)
    assert again["created"] is False and again["run_id"] == rid and _count_runs(e) == 1 and _outbox() == 1


def test_repost_of_failed_run_after_send_is_still_duplicate(clean):
    from app.events import pre_gate, register
    e = event(E01)
    rid = running_run(U, e)
    db.execute("UPDATE runs SET status='FAILED' WHERE run_id=%s", (rid,))

    def gate():
        reg = register(event("E03_scaffold_fall_duplicate_post.json"))
        with db.transaction() as c:
            return pre_gate(c, U, reg)
    assert gate().path == "agent"                       # 아무것도 보내지 못한 실패 실행: 재게시는 다시 판단
    aid = db.fetch_one("""INSERT INTO approvals (approval_id, run_id, user_id, event_id, event_version, action_name,
                                                 action_args, payload_hash, status)
                          VALUES (gen_random_uuid(), %s, %s, %s, %s, 'send_review_request', '{}'::jsonb, 't', 'EXECUTED')
                          RETURNING approval_id""", (rid, U, e.event_id, e.version))["approval_id"]
    db.execute("""INSERT INTO outbox (outbox_id, approval_id, run_id, user_id, channel, payload)
                  VALUES (gen_random_uuid(), %s, %s, %s, 'email', '{}'::jsonb)""", (aid, rid, U))
    g = gate()                                          # 이미 보낸 실패 실행: 같은 본문 재게시는 중복(두 번 보내지 않음)
    assert (g.path, g.reason_code) == ("deterministic", "DUPLICATE_EVENT")


def test_claim_if_idle_treats_connection_failure_as_live(monkeypatch):
    def boom():
        raise psycopg.OperationalError("too many connections")
    monkeypatch.setattr(runs, "_lease_conn", boom)
    with runs.claim_if_idle("00000000-0000-0000-0000-000000000000") as idle:
        assert idle is False
    assert runs.run_is_live("00000000-0000-0000-0000-000000000000") is True
    with pytest.raises(runs.LeaseUnavailable):
        with runs.run_lease("00000000-0000-0000-0000-000000000000"):
            pass


def test_recover_protects_fresh_queued_and_cleans_old_queued(clean):
    e = event(E01)
    rid = running_run(U, e)
    db.execute("UPDATE runs SET status='QUEUED' WHERE run_id=%s", (rid,))
    runs.recover_on_startup()
    assert db.fetch_one("SELECT status FROM runs WHERE run_id=%s", (rid,))["status"] == "QUEUED"
    db.execute("UPDATE runs SET created_at = now() - interval '10 minutes' WHERE run_id=%s", (rid,))
    runs.recover_on_startup()
    assert db.fetch_one("SELECT status FROM runs WHERE run_id=%s", (rid,))["status"] == "FAILED"


def test_snapshot_includes_history_and_approvals_for_new_version(fixture_agent):
    from app import baseline
    from app.agents.offline import KeywordRetriever
    fixture_agent("action")
    first = _submit()["run_id"]
    appr = db.fetch_one("SELECT approval_id FROM approvals WHERE run_id=%s", (first,))
    runs.decide_and_resume(str(appr["approval_id"]), U, approve=True, run_async=False)
    v2 = event("E08_scaffold_fall_v2_material_correction.json")
    rid = runs.submit_event(U, v2, run_async=False)["run_id"]
    snap = db.fetch_one("SELECT gate FROM runs WHERE run_id=%s", (rid,))["gate"]["input_snapshot"]
    assert snap["state"]["last_version"] == 1
    assert [h["event_version"] for h in snap["history"]] == [1], "자기 실행은 이력에서 빠진다"
    assert [a["status"] for a in snap["approvals"]] == ["EXECUTED"]
    m = _CaptureModel()
    baseline.run(U, v2.event_id, v2.version, m, retriever=KeywordRetriever(), snapshot=snap)
    block = _previous_block(m.prompts[0])
    assert '"approvals": [{' in block and '"status": "EXECUTED"' in block.split('"approvals"')[1]
    assert "user_id" not in m.prompts[0].split("[담당자 프로필]")[1].split("[기존 안전관리 문서]")[0]
