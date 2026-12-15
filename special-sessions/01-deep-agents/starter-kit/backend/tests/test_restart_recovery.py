"""통합 검사(유지보수용): 승인 뒤 재개 중 프로세스가 끊긴 실행의 재시작 복구(이슈 #324).

프로세스 중단은 BaseException(_Crash)으로 흉내 낸다. _safe_resume·_safe_execute는 Exception만 잡으므로
_Crash는 DB를 그 순간의 상태로 남긴 채 위로 빠져나간다(실제 프로세스 종료와 같은 DB 상태).
외부 호출 없음(대본 모델 + 키워드 검색 + 시험 DB).

검사하는 것(시나리오 번호는 이슈 #324 검증 표와 같다)
1 발송 전 중단 → 재시작 시 같은 결정으로 재개, 발송 1건
2 Outbox 커밋 직후(파일 기록 전) 중단 → 모델·Tool 재호출 없이 완료, Outbox 파일 복원, 발송 1건
3 approval EXECUTED 직후 중단 → 모델·Tool 재호출 없이 COMPLETED, 보고서 10절 = 실행됨
4 보고서 저장 직전 중단 → 같은 결과
5 COMPLETED 뒤 재시작 → 아무것도 바뀌지 않음
6 재시작 반복 → 완료 기록 1번, 발송 1건
7 같은 이벤트 재수신(재시작 없이·재시작 뒤·-RetryFailed) → 새 실행·새 발송 없음, 기존 run_id
8 여러 프로세스 동시 복구 → 한 번만 완료, 발송 1건
그 밖: 거절 결정 꼬리 복구, 발송 여부를 확인할 수 없는 상태(SEND_UNVERIFIED)
"""
from __future__ import annotations

import threading
import time

import pytest

from app import approvals, db, reports, runs
from app.config import get_settings
from tests.conftest import event

U = "u-construction"
E01 = "E01_scaffold_fall_v1.json"
EXECUTED_LABEL = reports.APPROVAL_LABEL["EXECUTED"]


class _Crash(BaseException):
    """프로세스 강제 종료 흉내(except Exception에 잡히지 않는다)."""


@pytest.fixture()
def agent(fixture_agent):
    """대본 Agent + 모델 생성·Tool 실행 횟수 기록."""
    from app.agents.fixture_model import ScriptedAgentModel
    from app.agents.offline import KeywordRetriever
    fixture_agent("action")
    counts = {"model": 0, "tool": 0}

    def model():
        counts["model"] += 1
        return ScriptedAgentModel(script="action")
    runs.set_factories(model, KeywordRetriever)
    real = approvals.execute_review_request

    def counted(run_id, args):
        counts["tool"] += 1
        return real(run_id, args)
    approvals.execute_review_request = counted
    try:
        yield counts
    finally:
        approvals.execute_review_request = real


def _pending() -> tuple[str, str]:
    r = runs.submit_event(U, event(E01), run_async=False)
    a = db.fetch_one("SELECT approval_id, status FROM approvals WHERE run_id=%s", (r["run_id"],))
    assert a and a["status"] == "PENDING_APPROVAL"
    return r["run_id"], str(a["approval_id"])


def _state(rid: str) -> dict:
    row = db.fetch_one("""SELECT r.status, r.error, a.status AS approval,
                                 (SELECT count(*) FROM outbox o WHERE o.run_id=r.run_id) AS outbox,
                                 rp.markdown
                          FROM runs r LEFT JOIN approvals a USING (run_id) LEFT JOIN reports rp USING (run_id)
                          WHERE r.run_id=%s""", (rid,))
    return dict(row)


def _events(rid: str, type_: str) -> list[dict]:
    return db.fetch_all("SELECT seq, payload FROM run_events WHERE run_id=%s AND type=%s ORDER BY seq", (rid, type_))


def _section10(md: str) -> str:
    return md.split("## 10. 검토 및 승인 상태")[1]


def _outbox_files(rid: str) -> list:
    folder = get_settings().outbox_dir / U
    ids = [str(r["outbox_id"]) for r in db.fetch_all("SELECT outbox_id FROM outbox WHERE run_id=%s", (rid,))]
    return [i for i in ids if (folder / f"{i}.json").is_file()]


def _crash_after_execute(monkeypatch, drop_file: bool = False):
    """Tool이 Outbox 행 + EXECUTED를 커밋한 직후 프로세스가 끊긴다(drop_file: 파일 기록 전)."""
    current = approvals.execute_review_request

    def wrapped(run_id, args):
        res = current(run_id, args)
        if drop_file and res.get("executed"):
            (get_settings().outbox_dir / U / f"{res['outbox_id']}.json").unlink()
        raise _Crash("killed after outbox commit")
    monkeypatch.setattr(approvals, "execute_review_request", wrapped)


def _crash_at_report_save(monkeypatch):
    """재개 그래프가 끝나고 _complete가 보고서를 저장하려는 순간 프로세스가 끊긴다."""
    def boom(*a, **k):
        raise _Crash("killed before report save")
    monkeypatch.setattr(reports, "save", boom)


def _approve_and_crash(aid: str, approve: bool = True) -> None:
    with pytest.raises(_Crash):
        runs.decide_and_resume(aid, U, approve=approve, run_async=False)


def _assert_completed_once(rid: str, counts: dict, model_before: int, tool_before: int) -> None:
    s = _state(rid)
    assert s["status"] == "COMPLETED", s
    assert s["approval"] == "EXECUTED" and s["outbox"] == 1
    assert EXECUTED_LABEL in _section10(s["markdown"]), "보고서 10절이 실제 발송 결과(실행됨)와 같아야 한다"
    assert counts["model"] == model_before, "꼬리만 남은 복구에서 모델을 다시 부르면 안 된다"
    assert counts["tool"] == tool_before, "꼬리만 남은 복구에서 Tool을 다시 부르면 안 된다"
    assert len(_events(rid, "run_completed")) == 1 and not _events(rid, "run_failed")
    results = _events(rid, "approval_result")
    assert len(results) == 1 and results[0]["payload"]["status"] == "EXECUTED"


# ---------------------------------------------------------------- 1 발송 전 중단
def test_s1_stop_before_send_resumes_and_sends_once(agent):
    rid, aid = _pending()
    approvals.decide(aid, U, True)                    # 결정은 저장, 재개(Tool) 전에 프로세스 종료
    assert _state(rid)["status"] == "RUNNING"
    out = runs.recover_on_startup()
    assert out["resumed_after_decision"] == 1
    runs.wait_idle(90)
    s = _state(rid)
    assert (s["status"], s["approval"], s["outbox"]) == ("COMPLETED", "EXECUTED", 1)
    assert EXECUTED_LABEL in _section10(s["markdown"])
    assert agent["tool"] == 1


# ---------------------------------------------------------------- 2 Outbox 커밋 직후(파일 기록 전)
def test_s2_stop_right_after_outbox_commit(agent, monkeypatch):
    rid, aid = _pending()
    _crash_after_execute(monkeypatch, drop_file=True)
    _approve_and_crash(aid)
    s = _state(rid)
    assert (s["status"], s["approval"], s["outbox"]) == ("RUNNING", "EXECUTED", 1)
    assert _outbox_files(rid) == []
    m, t = agent["model"], agent["tool"]
    runs.recover_on_startup()
    runs.wait_idle(30)
    _assert_completed_once(rid, agent, m, t)
    assert len(_outbox_files(rid)) == 1, "DB에 기록된 Mock 발송의 파일 사본을 복원한다(새 발송 아님)"


# ---------------------------------------------------------------- 3 EXECUTED 직후
def test_s3_stop_right_after_approval_executed(agent, monkeypatch):
    rid, aid = _pending()
    _crash_after_execute(monkeypatch)
    _approve_and_crash(aid)
    s = _state(rid)
    assert (s["status"], s["approval"], s["outbox"]) == ("RUNNING", "EXECUTED", 1)
    m, t = agent["model"], agent["tool"]
    out = runs.recover_on_startup()
    runs.wait_idle(30)
    assert out["failed_interrupted"] == 0
    _assert_completed_once(rid, agent, m, t)
    assert _events(rid, "approval_result")[0]["payload"].get("recovered") is True


# ---------------------------------------------------------------- 4 보고서 저장 직전
def test_s4_stop_before_report_save(agent, monkeypatch):
    rid, aid = _pending()
    _crash_at_report_save(monkeypatch)
    _approve_and_crash(aid)
    s = _state(rid)
    assert (s["status"], s["approval"], s["outbox"]) == ("RUNNING", "EXECUTED", 1)
    assert EXECUTED_LABEL not in _section10(s["markdown"]), "중단 시점 보고서는 아직 승인 대기 내용"
    monkeypatch.undo()
    m, t = agent["model"], agent["tool"]
    runs.recover_on_startup()
    runs.wait_idle(30)
    _assert_completed_once(rid, agent, m, t)


# ---------------------------------------------------------------- 5 COMPLETED 뒤 재시작
def test_s5_restart_after_completed_changes_nothing(agent):
    rid, aid = _pending()
    runs.decide_and_resume(aid, U, approve=True, run_async=False)
    before = _state(rid)
    n_events = db.fetch_one("SELECT count(*) AS n FROM run_events WHERE run_id=%s", (rid,))["n"]
    m, t = agent["model"], agent["tool"]
    out = runs.recover_on_startup()
    runs.wait_idle(30)
    assert out["failed_interrupted"] == 0 and out["resumed_after_decision"] == 0
    assert _state(rid) == before
    assert db.fetch_one("SELECT count(*) AS n FROM run_events WHERE run_id=%s", (rid,))["n"] == n_events
    assert (agent["model"], agent["tool"]) == (m, t)


# ---------------------------------------------------------------- 6 재시작 반복
def test_s6_repeated_restarts_are_idempotent(agent, monkeypatch):
    rid, aid = _pending()
    _crash_after_execute(monkeypatch)
    _approve_and_crash(aid)
    m, t = agent["model"], agent["tool"]
    for _ in range(3):
        runs.recover_on_startup()
        runs.wait_idle(30)
    _assert_completed_once(rid, agent, m, t)


def test_s6_restart_interrupted_during_recovery_then_restart_again(agent, monkeypatch):
    """복구(꼬리) 도중 또 끊겨도 다음 재시작이 같은 결과로 마무리한다."""
    rid, aid = _pending()
    _crash_after_execute(monkeypatch)
    _approve_and_crash(aid)
    monkeypatch.undo()
    m, t = agent["model"], agent["tool"]
    _crash_at_report_save(monkeypatch)
    with pytest.raises(_Crash):
        runs.recover_on_startup()
    assert _state(rid)["status"] == "RUNNING"
    monkeypatch.undo()
    runs.recover_on_startup()
    runs.wait_idle(30)
    _assert_completed_once(rid, agent, m, t)


# ---------------------------------------------------------------- 7 같은 이벤트 재수신
def test_s7_rereceive_without_restart_finalizes_instead_of_failing(agent, monkeypatch):
    """백엔드가 꺼진 채 다른 프로세스(CLI)가 같은 이벤트를 다시 받는 경우."""
    rid, aid = _pending()
    _crash_after_execute(monkeypatch)
    _approve_and_crash(aid)
    m, t = agent["model"], agent["tool"]
    res = runs.submit_event(U, event(E01), run_async=False)
    assert res["created"] is False and res["run_id"] == rid
    assert res["outcome"] == "EXISTING_COMPLETED", res
    _assert_completed_once(rid, agent, m, t)


def test_s7_rereceive_and_retry_after_restart(agent, monkeypatch):
    rid, aid = _pending()
    _crash_after_execute(monkeypatch)
    _approve_and_crash(aid)
    m, t = agent["model"], agent["tool"]
    runs.recover_on_startup()
    runs.wait_idle(30)
    for kw in ({}, {"retry_failed": True}):
        res = runs.submit_event(U, event(E01), run_async=False, **kw)
        assert res["created"] is False and res["run_id"] == rid and res["outcome"] == "EXISTING_COMPLETED"
    assert db.fetch_one("SELECT count(*) AS n FROM runs WHERE user_id=%s AND path='agent'", (U,))["n"] == 1
    _assert_completed_once(rid, agent, m, t)


# ---------------------------------------------------------------- 8 여러 프로세스 동시 복구
def test_s8_concurrent_recovery_finalizes_once(agent, monkeypatch):
    rid, aid = _pending()
    _crash_after_execute(monkeypatch)
    _approve_and_crash(aid)
    monkeypatch.undo()
    m, t = agent["model"], agent["tool"]
    real_compose = reports.compose

    def slow_compose(*a, **k):                         # 경합 구간을 넓힌다
        time.sleep(0.4)
        return real_compose(*a, **k)
    monkeypatch.setattr(reports, "compose", slow_compose)
    start = threading.Barrier(4)
    errors: list[BaseException] = []

    def worker(fn):
        try:
            start.wait(5)
            fn()
        except BaseException as exc:  # noqa: BLE001
            errors.append(exc)
    jobs = [runs.recover_on_startup, runs.recover_on_startup, runs.recover_on_startup,
            lambda: runs.submit_event(U, event(E01), run_async=False)]
    threads = [threading.Thread(target=worker, args=(f,)) for f in jobs]
    for th in threads:
        th.start()
    for th in threads:
        th.join(60)
    runs.wait_idle(30)
    assert errors == []
    _assert_completed_once(rid, agent, m, t)
    assert len(_events(rid, "report_saved")) == 2, "승인 대기 1번 + 복구 완료 1번"


# ---------------------------------------------------------------- 거절 결정의 꼬리 복구
def test_rejected_tail_only_is_finalized_without_model_call(agent, monkeypatch):
    rid, aid = _pending()
    _crash_at_report_save(monkeypatch)
    _approve_and_crash(aid, approve=False)
    s = _state(rid)
    assert (s["status"], s["approval"], s["outbox"]) == ("RUNNING", "REJECTED", 0)
    monkeypatch.undo()
    m, t = agent["model"], agent["tool"]
    runs.recover_on_startup()
    runs.wait_idle(30)
    s = _state(rid)
    assert (s["status"], s["approval"], s["outbox"]) == ("COMPLETED", "REJECTED", 0)
    assert reports.APPROVAL_LABEL["REJECTED"] in _section10(s["markdown"])
    assert (agent["model"], agent["tool"]) == (m, t)


# ---------------------------------------------------------------- 발송 여부를 확인할 수 없는 상태
@pytest.mark.parametrize("approval,outbox", [("EXECUTED", False), ("APPROVED", True)])
def test_send_unverified_is_not_resent_nor_completed(agent, approval, outbox):
    rid, aid = _pending()
    approvals.decide(aid, U, True)
    if outbox:      # Outbox 행은 있는데 승인 상태가 EXECUTED가 아님(같은 트랜잭션이라 정상 경로에서는 불가)
        db.execute("""INSERT INTO outbox (outbox_id, approval_id, run_id, user_id, channel, payload)
                      VALUES (gen_random_uuid(), %s, %s, %s, 'email', '{}'::jsonb)""", (aid, rid, U))
    else:           # 승인은 EXECUTED인데 Outbox 행이 없음
        db.execute("UPDATE approvals SET status='EXECUTED', executed_at=now() WHERE approval_id=%s", (aid,))
    m, t = agent["model"], agent["tool"]
    runs.recover_on_startup()
    runs.wait_idle(30)
    s = _state(rid)
    assert s["status"] == "FAILED" and s["error"]["message"].startswith("SEND_UNVERIFIED"), s
    assert s["approval"] == approval and s["outbox"] == (1 if outbox else 0)
    assert (agent["model"], agent["tool"]) == (m, t), "확인할 수 없으면 다시 보내지 않는다"
    for kw in ({}, {"retry_failed": True}):
        res = runs.submit_event(U, event(E01), run_async=False, **kw)
        assert res["created"] is False and res["run_id"] == rid
        assert res["outcome"] in ("EXISTING_SEND_UNVERIFIED", "EXISTING_FAILED_AFTER_SEND"), res
    assert db.fetch_one("SELECT count(*) AS n FROM runs WHERE user_id=%s AND path='agent'", (U,))["n"] == 1


# ---------------------------------------------------------------- 결정표 단위 검사(_recovery_plan)
@pytest.mark.parametrize("approval,comment,outbox,returned,decided,expected", [
    (None, None, False, False, True, "FAIL"),
    ("PENDING_APPROVAL", None, False, False, True, "FAIL"),
    ("APPROVED", None, False, False, True, "RESUME"),
    ("REJECTED", None, False, False, True, "RESUME"),
    ("APPROVED", None, False, True, True, "TAIL"),
    ("REJECTED", None, False, True, True, "TAIL"),
    ("EXECUTED", None, True, False, True, "TAIL"),
    ("EXECUTED", None, True, True, True, "TAIL"),
    ("SUPERSEDED", None, False, False, True, "TAIL"),
    ("FAILED", "승인 후 실행되지 않음", False, True, True, "TAIL"),
    ("FAILED", "재개 실패: RuntimeError", False, False, True, "FAIL"),
    ("EXECUTED", None, True, False, False, "FAIL"),
    ("EXECUTED", None, False, False, True, "SEND_UNVERIFIED"),
    ("APPROVED", None, True, False, True, "SEND_UNVERIFIED"),
    ("REJECTED", None, True, True, True, "SEND_UNVERIFIED"),
])
def test_recovery_plan_decision_table(clean, approval, comment, outbox, returned, decided, expected):
    from tests.helpers import running_run
    e = event(E01)
    rid = running_run(U, e)
    if decided:
        db.execute("UPDATE runs SET decision='ACTION', decision_json='{\"decision\": \"ACTION\"}'::jsonb WHERE run_id=%s",
                   (rid,))
    if returned:
        db.execute("UPDATE runs SET trace='{\"resume_returned\": true}'::jsonb WHERE run_id=%s", (rid,))
    if approval:
        aid = db.fetch_one("""INSERT INTO approvals (approval_id, run_id, user_id, event_id, event_version, action_name,
                                                     action_args, payload_hash, status, comment)
                              VALUES (gen_random_uuid(), %s, %s, %s, %s, 'send_review_request', '{}'::jsonb, 't', %s, %s)
                              RETURNING approval_id""", (rid, U, e.event_id, e.version, approval, comment))["approval_id"]
        if outbox:
            db.execute("""INSERT INTO outbox (outbox_id, approval_id, run_id, user_id, channel, payload)
                          VALUES (gen_random_uuid(), %s, %s, %s, 'email', '{}'::jsonb)""", (aid, rid, U))
    action, facts = runs._recovery_plan(rid)
    assert action == expected, facts
    db.execute("UPDATE runs SET status='COMPLETED' WHERE run_id=%s", (rid,))
    assert runs._recovery_plan(rid)[0] == "SKIP"


def test_tail_without_stored_decision_fails_as_after_send(clean):
    """판단이 저장되지 않은 실행은 보고서를 만들 근거가 없다 → 완료로 표시하지 않고 발송 사실을 남겨 FAILED."""
    from tests.helpers import running_run
    e = event(E01)
    rid = running_run(U, e)
    aid = db.fetch_one("""INSERT INTO approvals (approval_id, run_id, user_id, event_id, event_version, action_name,
                                                 action_args, payload_hash, status)
                          VALUES (gen_random_uuid(), %s, %s, %s, %s, 'send_review_request', '{}'::jsonb, 't', 'EXECUTED')
                          RETURNING approval_id""", (rid, U, e.event_id, e.version))["approval_id"]
    db.execute("""INSERT INTO outbox (outbox_id, approval_id, run_id, user_id, channel, payload)
                  VALUES (gen_random_uuid(), %s, %s, %s, 'email', '{}'::jsonb)""", (aid, rid, U))
    runs.recover_on_startup()
    s = _state(rid)
    assert s["status"] == "FAILED" and s["error"]["message"].startswith("INTERRUPTED_AFTER_SEND")
    assert s["approval"] == "EXECUTED" and s["outbox"] == 1


def test_tail_db_error_leaves_running_for_next_attempt(agent, monkeypatch):
    """꼬리 기록 중 일시적 DB 오류: FAILED로 잘못 닫지 않고 RUNNING으로 남겨 다음 재시작이 마무리한다."""
    rid, aid = _pending()
    _crash_after_execute(monkeypatch)
    _approve_and_crash(aid)
    monkeypatch.undo()
    m, t = agent["model"], agent["tool"]

    def flaky(*a, **k):
        raise RuntimeError("lock timeout")
    monkeypatch.setattr(reports, "save", flaky)
    out = runs.recover_on_startup()
    assert out["finalize_pending"] == 1 and out["failed_interrupted"] == 0
    assert _state(rid)["status"] == "RUNNING"
    monkeypatch.undo()
    out = runs.recover_on_startup()
    assert out["finalized_after_resume"] == 1
    _assert_completed_once(rid, agent, m, t)


# ---------------------------------------------------------------- 재시작 없이 발송 직후 예외(모델 429·DB 오류 등)
def _error_after_execute(monkeypatch):
    """Tool이 Outbox 행 + EXECUTED를 커밋한 뒤 일반 예외가 난다(프로세스는 살아 있다)."""
    current = approvals.execute_review_request

    def wrapped(run_id, args):
        current(run_id, args)
        raise RuntimeError("model 429 after the send")
    monkeypatch.setattr(approvals, "execute_review_request", wrapped)


def test_error_after_send_finalizes_without_restart(agent, monkeypatch):
    rid, aid = _pending()
    _error_after_execute(monkeypatch)
    m = agent["model"]
    runs.decide_and_resume(aid, U, approve=True, run_async=False)
    s = _state(rid)
    assert (s["status"], s["approval"], s["outbox"]) == ("COMPLETED", "EXECUTED", 1), s
    assert EXECUTED_LABEL in _section10(s["markdown"]), "발송된 요청을 '승인 대기'로 보고하면 안 된다"
    assert db.fetch_one("SELECT count(*) AS n FROM outbox")["n"] == 1
    assert agent["model"] == m + 1, "재개 1번 외에 모델을 다시 부르지 않는다"
    assert len(_events(rid, "run_completed")) == 1 and not _events(rid, "run_failed")


def test_error_after_send_and_tail_failure_fails_without_resend(agent, monkeypatch):
    rid, aid = _pending()
    _error_after_execute(monkeypatch)

    def save_fails(*a, **k):
        raise RuntimeError("db down")
    monkeypatch.setattr(reports, "save", save_fails)
    runs.decide_and_resume(aid, U, approve=True, run_async=False)
    s = _state(rid)
    assert (s["status"], s["approval"], s["outbox"]) == ("FAILED", "EXECUTED", 1), s
    assert "INTERRUPTED_AFTER_SEND" in str(s["error"])
    assert db.fetch_one("SELECT count(*) AS n FROM outbox")["n"] == 1


def test_error_before_send_still_fails_and_closes_approval(agent, monkeypatch):
    rid, aid = _pending()

    def boom(run_id, args):
        raise RuntimeError("tool failed before send")
    monkeypatch.setattr(approvals, "execute_review_request", boom)
    runs.decide_and_resume(aid, U, approve=True, run_async=False)
    s = _state(rid)
    assert (s["status"], s["approval"], s["outbox"]) == ("FAILED", "FAILED", 0), s
