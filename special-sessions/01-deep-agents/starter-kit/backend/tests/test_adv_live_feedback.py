"""(선택 확장) 선택 심화 Live 검증에서 나온 개선(#325, #326) 시험. 외부 호출 없음(MockTransport·가짜 클라이언트).

검증하는 것
- Vision: 호출별 HTTP 상태·finish_reason·토큰(추론 포함) 기록, 빈 응답·한도 잘림 1회 재시도(한도 2배), 재시도 뒤 실패는
  vision_status=FAILED + 사유, 실패 시 이전 설명·모델 표시까지 비움, 빈·실패 설명은 색인하지 않음, CLI 사용량 줄
- check-env: 역할 모델 확인(403·404 사유, 프로젝트 ID 가림), 승인 유효시간 값 경고, Live 사용량 줄
- 승인: 이미 닫힌 요청의 상태별 오류 코드(SUPERSEDED·EXPIRED), 메시지는 그대로
- 알림 미리보기 문구의 만료 시각
- 해커톤 ask: Trace 이름·메타데이터, 사용량 줄, configure_tracing_env 호출
- Single-call: Trace 루트 이름 ss01_single_call과 메타데이터
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import httpx
import pytest

from app import approvals, db, notify, runs
from app.config import get_settings, ttl_minutes_check
from app.indexing import figures as F
from tests.conftest import event

U = "u-construction"


def _fig(**kw) -> F.FigureRecord:
    base = dict(document_id="D98", page=1, figure_no=1, bbox=(100, 100, 300, 250), image_sha256="ab" * 32,
                caption="캡션", caption_status=F.LINKED)
    base.update(kw)
    return F.FigureRecord(**base)


def _resp(content, finish="stop", completion=50, reasoning=0, prompt=300):
    return httpx.Response(200, json={
        "choices": [{"message": {"content": content}, "finish_reason": finish}],
        "usage": {"prompt_tokens": prompt, "completion_tokens": completion, "total_tokens": prompt + completion,
                  "completion_tokens_details": {"reasoning_tokens": reasoning}}})


def _scripted(*responses):
    """요청 순서대로 응답을 돌려주는 MockTransport. 보낸 본문은 sent에 쌓인다."""
    sent, queue = [], list(responses)

    def handler(request: httpx.Request):
        sent.append(json.loads(request.content))
        r = queue.pop(0)
        return r(request) if callable(r) else r
    return httpx.MockTransport(handler), sent


# ---------------------------------------------------------------- Vision (#326 K1·K2)
def test_vision_sends_budget_and_reasoning_effort_and_records_usage():
    tr, sent = _scripted(_resp("작업발판 사진", completion=40, reasoning=8))
    prov = F.OpenAIVisionProvider("test-key", "m", transport=tr)
    f = _fig()
    assert prov.apply(f, b"png")
    assert sent[0]["max_completion_tokens"] == F.VISION_MAX_COMPLETION_TOKENS > 400
    assert sent[0]["reasoning_effort"] == "low"
    assert f.vision_status == F.DRAFT and f.vision_attempts == 1 and f.validation_status == F.UNVERIFIED
    rec = prov.log[0]
    assert (rec["http_status"], rec["finish_reason"], rec["completion_tokens"], rec["reasoning_tokens"]) == (200, "stop", 40, 8)
    s = prov.summary()
    assert s["calls"] == 1 and s["retries"] == 0 and s["failures"] == 0 and s["reasoning_tokens"] == 8
    assert s["finish_reasons"] == {"stop": 1}


def test_vision_empty_length_retries_once_with_bigger_budget_then_succeeds():
    tr, sent = _scripted(_resp("", finish="length", completion=1200, reasoning=1200), _resp("안전난간 사진", completion=300))
    prov = F.OpenAIVisionProvider("test-key", "m", transport=tr)
    f = _fig()
    assert prov.apply(f, b"png")
    assert [b["max_completion_tokens"] for b in sent] == [F.VISION_MAX_COMPLETION_TOKENS, 2 * F.VISION_MAX_COMPLETION_TOKENS]
    assert prov.calls == 2 and prov.retries == 1 and prov.failures == 0
    assert "비어 있음" in prov.log[0]["error"] and prov.log[0]["finish_reason"] == "length" and prov.log[0]["retryable"]
    assert f.ai_description == "안전난간 사진" and f.vision_attempts == 2
    assert prov.summary()["completion_tokens"] == 1500, "실패한 시도의 토큰도 사용량에 넣는다(비용이 든다)"


def test_vision_truncated_text_is_not_accepted():
    tr, _ = _scripted(_resp("도면에 적힌 치수: 길", finish="length"), _resp("도면 전체 설명"))
    prov = F.OpenAIVisionProvider("test-key", "m", transport=tr)
    f = _fig()
    assert prov.apply(f, b"png") and f.ai_description == "도면 전체 설명"
    assert "잘림" in prov.log[0]["error"]


def test_vision_fails_after_retry_and_clears_previous_description(tmp_path):
    # 예시(fixture) 설명이 붙은 그림에 Vision이 두 번 모두 빈 응답 → 이전 설명·모델 표시까지 비우고 FAILED (#326 K2)
    fx = tmp_path / "fx.json"
    fx.write_text(json.dumps({"descriptions": [{"document_id": "D98", "page": 1, "image_sha256": "ab" * 32,
                                                "description": "예시 설명", "validation_status": "UNVERIFIED"}]},
                             ensure_ascii=False), encoding="utf-8")
    f = _fig()
    assert F.FixtureDescriptionProvider(fx).apply(f) and f.description_model == F.FIXTURE_MODEL_LABEL
    tr, sent = _scripted(_resp("", finish="length"), _resp("   ", finish="length"))
    prov = F.OpenAIVisionProvider("test-key", "m", transport=tr)
    assert not prov.apply(f, b"png")
    assert len(sent) == 2 and prov.retries == 1 and prov.failures == 1
    assert f.ai_description is None and f.description_model is None and f.description_source is None
    assert f.vision_status == F.FAILED and f.vision_attempts == 2
    assert "비어 있음" in f.vision_error and "2회 시도 후 실패" in f.vision_error and f.review_notes == f.vision_error
    assert F.figure_chunks([f], "vision")[0].text == "[그림] 캡션", "실패한 그림은 캡션만 색인(설명 없음)"


def test_vision_failed_or_blank_description_is_never_indexed_even_if_marked_verified():
    for f in (_fig(ai_description="   ", validation_status=F.VERIFIED),
              _fig(ai_description="설명", validation_status=F.VERIFIED, vision_status=F.FAILED)):
        assert F.figure_text(f, "vision") == "[그림] 캡션"


def test_vision_drops_unsupported_reasoning_effort_without_counting_retry():
    bad = httpx.Response(400, json={"error": {"message": "Unsupported parameter: 'reasoning_effort'"}})
    tr, sent = _scripted(bad, _resp("설명"))
    prov = F.OpenAIVisionProvider("test-key", "gpt-old", transport=tr)
    assert prov.apply(_fig(), b"png")
    assert "reasoning_effort" in sent[0] and "reasoning_effort" not in sent[1]
    assert prov.retries == 0 and prov.reasoning_effort is None and prov.calls == 2


def test_vision_non_retryable_http_error_is_tried_once():
    tr, sent = _scripted(httpx.Response(401, json={"error": {"message": "bad key"}}))
    prov = F.OpenAIVisionProvider("test-key", "m", transport=tr)
    f = _fig()
    assert not prov.apply(f, b"png")
    assert len(sent) == 1 and f.vision_status == F.FAILED and "HTTP 401" in f.vision_error


def test_run_figures_reports_vision_usage_and_per_call_log(tmp_path, monkeypatch, capsys):
    pytest.importorskip("pdfplumber")
    from app.cli import extras
    from tests import adv_pdf
    from tests.test_adv_figures import _fake_docs, _pdf
    path = _pdf(tmp_path, [[adv_pdf.image("Im1", 100, 100, 200, 150), adv_pdf.text(110, 256, "Figure 1 A")]],
                {"Im1": adv_pdf.rgb(6)})
    monkeypatch.setattr(extras, "_docs", _fake_docs(path))
    monkeypatch.setattr(extras, "OUT", tmp_path / "out")
    monkeypatch.setattr(extras, "FIXTURE", tmp_path / "none.json")
    tr, _ = _scripted(_resp("", finish="length", completion=1200, reasoning=1200), _resp("", finish="length"))
    prov = F.OpenAIVisionProvider("test-key", "gpt-6-luna", transport=tr)
    monkeypatch.setattr(F, "OpenAIVisionProvider", lambda key, model, **kw: prov)
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test-not-real")
    get_settings.cache_clear()
    try:
        assert extras.cmd_figures(["D98"], "vision", True, True) == 0
    finally:
        monkeypatch.delenv("OPENAI_API_KEY")
        get_settings.cache_clear()
    out = capsys.readouterr().out
    assert "D98-p001-f01 1회차: Vision 응답이 비어 있음" in out and "재시도" in out
    assert "Vision 실패" in out
    assert "Vision 사용량: 그림 1개, API 호출 2회(재시도 1), 실패 1" in out and "추론 1200" in out
    assert out.strip().splitlines()[-1].endswith("Vision 호출 2(실패 1, 재시도 1)")
    data = json.loads((tmp_path / "out" / "figures_review.json").read_text(encoding="utf-8"))
    assert data["vision_usage"]["calls"] == 2 and len(data["vision_calls"]) == 2
    assert data["figures"][0]["vision_status"] == "FAILED" and data["figures"][0]["ai_description"] is None
    assert "sk-test-not-real" not in json.dumps(data, ensure_ascii=False)


# ---------------------------------------------------------------- check-env (#326 K5·K3, #325-3)
class _Err(Exception):
    def __init__(self, code, msg):
        super().__init__(msg)
        self.status_code = code


class _FakeOpenAI:
    def __init__(self, visible=(), chat=None):
        self.visible, self.chat_result, self.calls = set(visible), chat, []
        self.models = SimpleNamespace(retrieve=self._retrieve)
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))

    def _retrieve(self, name):
        self.calls.append(("retrieve", name))
        if name in self.visible:
            return SimpleNamespace(id=name)
        raise _Err(404, "Error code: 404 - That model does not exist")

    def _create(self, model, **kw):
        self.calls.append(("chat", model))
        raise _Err(403, f"Error code: 403 - Project `proj_AbC123xyz` does not have access to model `{model}`")


def test_role_models_check_reports_403_without_project_id():
    from app.cli.check_env import check_role_models, live_usage_line
    s = SimpleNamespace(chat_model="gpt-6-luna", coordinator_model="gpt-6.2-sol", research_model="gpt-6-luna",
                        safety_model="gpt-6.2-sol", anthropic_api_key="")
    fake = _FakeOpenAI(visible={"gpt-6-luna"})
    rows = check_role_models(s, client=fake)
    by = {r["role"]: r for r in rows}
    assert by["research"]["status"] == "PASS" and by["research"]["calls"] == 0, "CHAT_MODEL과 같으면 다시 부르지 않는다"
    assert by["coordinator"]["status"] == "FAIL" and by["coordinator"]["http_status"] == 403
    assert "403" in by["coordinator"]["detail"] and "SS01_COORDINATOR_MODEL" in by["coordinator"]["detail"]
    assert "proj_AbC123xyz" not in json.dumps(rows) and "proj_<redacted>" in by["coordinator"]["detail"]
    assert by["safety"]["status"] == "FAIL" and by["safety"]["calls"] == 0, "같은 모델은 한 번만 확인"
    assert fake.calls == [("retrieve", "gpt-6.2-sol"), ("chat", "gpt-6.2-sol")]
    line = live_usage_line({"llm": {"usage": {"input_tokens": 12, "output_tokens": 5}},
                            "embedding": {"prompt_tokens": 7}, "role_models": rows})
    assert line.startswith("사용량: LLM 호출 1회(입력 12·출력 5 토큰)") and "Embedding 호출 1회(7 토큰)" in line
    assert "역할 모델 확인 요청 2회(토큰 0)" in line


def test_role_models_check_skips_unset_and_claude():
    from app.cli.check_env import check_role_models
    s = SimpleNamespace(chat_model="gpt-6-luna", coordinator_model="", research_model="claude-haiku-5-5",
                        safety_model="", anthropic_api_key="")
    fake = _FakeOpenAI()
    rows = check_role_models(s, client=fake)
    assert [r["role"] for r in rows] == ["research"] and rows[0]["status"] == "FAIL" and fake.calls == []
    assert "Anthropic" in rows[0]["detail"]


@pytest.mark.parametrize("raw,minutes,warn", [
    ("", 1440, False), (None, 1440, False), ("30", 30, False), (" 5 ", 5, False),
    ("0.5", 1, True), ("1e3", 1000, True), ("90.4", 90, True), ("0", 1, True), ("-3", 1, True),
    ("하루", 1440, True), ("nan", 1440, True), ("99999999999", 525600, True),
])
def test_ttl_minutes_check_warns_and_clamps(raw, minutes, warn):
    n, note = ttl_minutes_check(raw)
    assert n == minutes and bool(note) is warn


def test_check_env_prints_ttl_warning(monkeypatch, capsys):
    from app.cli import check_env
    monkeypatch.setenv("SS01_APPROVAL_TTL_MINUTES", "0.5")
    get_settings.cache_clear()
    monkeypatch.setattr(check_env, "check_db", lambda s: {"status": "PASS", "server_version": "test",
                                                          "vector_installed": "0.8.0"})
    monkeypatch.setattr("sys.argv", ["check_env"])
    try:
        check_env.main()
    finally:
        monkeypatch.setenv("SS01_APPROVAL_TTL_MINUTES", "")
        get_settings.cache_clear()
    out = capsys.readouterr().out
    assert "WARN  승인 유효시간" in out and "'0.5'" in out and "1분으로 보정" in out
    assert get_settings().approval_ttl_minutes == 1440


# ---------------------------------------------------------------- 승인 코드 (#325-2)
def _pending(fixture_agent) -> dict:
    fixture_agent("action")
    r = runs.submit_event(U, event("E01_scaffold_fall_v1.json"), run_async=False)
    return db.fetch_one("SELECT * FROM approvals WHERE run_id=%s", (r["run_id"],))


@pytest.mark.parametrize("status,code", [("SUPERSEDED", "SUPERSEDED"), ("EXPIRED", "EXPIRED"),
                                         ("REJECTED", "ALREADY_DECIDED"), ("EXECUTED", "ALREADY_DECIDED")])
def test_closed_approval_has_status_specific_code_and_same_message(fixture_agent, status, code):
    a = _pending(fixture_agent)
    aid = str(a["approval_id"])
    db.execute("UPDATE approvals SET status=%s, decided_at=now() WHERE approval_id=%s", (status, aid))
    v = approvals.validity(aid, U)
    assert v["ok"] is False and v["code"] == code
    assert v["message"] == f"현재 상태 {status}에서는 결정할 수 없습니다."
    run_before = db.fetch_one("SELECT status, closed_reason FROM runs WHERE run_id=%s", (a["run_id"],))
    with pytest.raises(approvals.ApprovalError) as e:
        runs.decide_and_resume(aid, U, True, run_async=False)
    assert e.value.code == code and str(e.value) == f"현재 상태 {status}에서는 결정할 수 없습니다."
    assert getattr(e.value, "run_id", None) is None, "이미 닫힌 요청은 실행 마무리를 다시 하지 않는다"
    assert db.fetch_one("SELECT status, closed_reason FROM runs WHERE run_id=%s", (a["run_id"],)) == run_before


@pytest.fixture()
def client(fixture_agent):
    fixture_agent("action")
    from fastapi.testclient import TestClient

    from app.main import app
    with TestClient(app) as c:
        yield c


def test_closed_approval_code_via_api(client):
    rid = client.post("/api/events/replay", headers={"X-User-Id": U}, json={"file": "E01_scaffold_fall_v1.json"}).json()["run_id"]
    runs.wait_idle(60)
    aid = str(db.fetch_one("SELECT approval_id FROM approvals WHERE run_id=%s", (rid,))["approval_id"])
    db.execute("UPDATE approvals SET status='SUPERSEDED', decided_at=now() WHERE approval_id=%s", (aid,))
    r = client.post(f"/api/approvals/{aid}/reject", headers={"X-User-Id": U})
    assert r.status_code == 409 and r.json()["error"]["code"] == "SUPERSEDED"
    assert "현재 상태 SUPERSEDED" in r.json()["error"]["message"]


# ---------------------------------------------------------------- 알림 만료 시각 (#326 K6)
def test_preview_text_has_expiry_time():
    exp = datetime(2026, 12, 16, 1, 30, tzinfo=timezone.utc)
    p = {"account": "u-construction", "request_ref": "R-ABC123", "risk": "추락", "decision": "ACTION",
         "reason_code": "R", "link": "http://localhost:5311/approvals/x", "expires_at": exp.isoformat()}
    text = notify.preview_text(p)
    local = exp.astimezone()
    assert f"{local:%Y-%m-%d %H:%M} 만료" in text and "(UTC" in text
    assert "만료 시각 미정" in notify.preview_text({**p, "expires_at": None})


def test_preview_file_has_expiry(fixture_agent):
    a = _pending(fixture_agent)
    p = db.fetch_one("SELECT payload FROM notifications WHERE approval_id=%s", (a["approval_id"],))["payload"]
    text = (get_settings().notifications_dir / U / f"{p['request_ref']}.txt").read_text(encoding="utf-8")
    assert f"{a['expires_at'].astimezone():%Y-%m-%d %H:%M} 만료" in text


# ---------------------------------------------------------------- 해커톤 ask (#326 K4·K3)
def test_hackathon_ask_root_run_name_and_metadata():
    pytest.importorskip("langgraph")
    from langchain_core.tracers.context import collect_runs

    from app.agents.offline import KeywordRetriever
    from app.hackathon.query_graph import TRACE_NAME, ask, build_query_graph, root_trace_id
    from app.hackathon.query_graph import make_chat_answerer
    from langchain_core.language_models.fake_chat_models import FakeListChatModel

    # 답변기 안의 모델 호출도 수집 목록에 섞인다(Live에서 첫 항목이 ChatOpenAI였다) → 이름·부모로 루트를 고른다
    answerer = make_chat_answerer(FakeListChatModel(responses=["확인 [[F01-p001-c00]]"]))
    with collect_runs() as cb:
        out = ask(build_query_graph(KeywordRetriever(), answerer), "비계 작업발판 추락", metadata={"mode": "offline"})
    assert out["decision"] in ("ANSWER", "HOLD")
    rid = root_trace_id(cb.traced_runs)
    root = next(r for r in cb.traced_runs if str(r.id) == rid)
    assert root.name == TRACE_NAME == "ss01_hackathon_ask" and root.parent_run_id is None
    md = (root.extra or {}).get("metadata", {})
    assert md.get("mode") == "offline" and md.get("ss01_activity") == "A3-hackathon-ask"
    assert "hackathon" in (root.tags or [])


def test_chat_answerer_accumulates_usage():
    from langchain_core.messages import AIMessage

    from app.hackathon.query_graph import make_chat_answerer

    class FakeChat:
        model_name = "gpt-6-luna"

        def invoke(self, msgs):
            return AIMessage(content="답 [[D05-p001-c00]]", usage_metadata={
                "input_tokens": 100, "output_tokens": 20, "total_tokens": 120, "output_token_details": {"reasoning": 4}})
    ans = make_chat_answerer(FakeChat())
    ans("q", [{"chunk_id": "D05-p001-c00", "text": "t"}])
    ans("q", [{"chunk_id": "D05-p001-c00", "text": "t"}])
    assert ans.usage["calls"] == 2 and ans.usage["input_tokens"] == 200 and ans.usage["reasoning_tokens"] == 8


def test_hackathon_cli_configures_tracing_and_prints_usage(monkeypatch, capsys, clean):
    pytest.importorskip("langgraph")
    from app.cli import hackathon
    called = []
    monkeypatch.setattr(hackathon, "configure_tracing_env", lambda *a, **k: called.append(1))
    import app.cli.replay as replay
    monkeypatch.setattr(replay, "use_offline", lambda: None)     # 시험 DB(_test)의 합성 코퍼스를 그대로 쓴다
    monkeypatch.setattr("sys.argv", ["hackathon", "ask", "--offline", "--question", "비계 작업발판 추락을 막으려면?"])
    try:
        rc = hackathon.main()
    finally:
        get_settings.cache_clear()
    out = capsys.readouterr().out
    assert rc == 0 and called, "해커톤 CLI도 .env의 LangSmith 설정을 환경변수로 옮긴다(#320과 같은 방식)"
    assert "사용량: 유료 호출 없음" in out and "LangSmith: 꺼짐" in out


def test_ask_usage_line_live_counts():
    from app.cli.hackathon import _ask_usage_line
    from tests.helpers import FakeEmbedder
    emb = FakeEmbedder()
    emb.stats.calls, emb.stats.prompt_tokens = 2, 31
    ans = SimpleNamespace(usage={"calls": 1, "input_tokens": 1000, "output_tokens": 200, "reasoning_tokens": 50,
                                 "model": "gpt-6-luna"})
    line = _ask_usage_line(False, SimpleNamespace(embedder=emb), ans)
    assert line.startswith("사용량: 질의 임베딩 2회(토큰 31), LLM 호출 1회(입력 1000·출력 200 토큰, 그중 추론 50)")
    assert "0.0002 USD" in line


# ---------------------------------------------------------------- Single-call Trace 이름 (#326 K7)
def test_single_call_trace_root_name_and_metadata(monkeypatch):
    from app import baseline
    seen = {}
    monkeypatch.setattr(baseline, "call_single_model", lambda model, prompt: ("raw", "parsed"))
    assert baseline.traced_single_call(object(), "p", {"ss01_run_id": "r1"}) == ("raw", "parsed")   # 추적 꺼짐: 그대로

    def fake_traceable(name, run_type, metadata, tags):
        seen.update(name=name, run_type=run_type, metadata=metadata, tags=tags)
        return lambda fn: fn
    import langsmith
    monkeypatch.setattr(langsmith, "traceable", fake_traceable)
    import app.config as config
    monkeypatch.setattr(config, "get_settings", lambda: SimpleNamespace(langsmith_tracing=True))
    assert baseline.traced_single_call(object(), "p", {"ss01_run_id": "r1", "event_id": "EVT"}) == ("raw", "parsed")
    assert seen["name"] == "ss01_single_call" and seen["metadata"]["ss01_run_id"] == "r1"
    assert seen["metadata"]["event_id"] == "EVT" and seen["metadata"]["ss01_path"] == "baseline"


def test_knowledge_search_record_has_embedding_usage(monkeypatch):
    from app.tracing import traced_search
    from tests.helpers import FakeEmbedder
    from app.retrieval import Retriever
    _, rec = traced_search("비계 작업발판", k=3, retriever=Retriever(embedder=FakeEmbedder(), min_score=0.0))
    assert rec["usage"]["embedding_calls"] == 1


def test_expires_label_handles_bad_values():
    assert notify.expires_label("not-a-date").startswith("만료 ")
    assert notify.expires_label((datetime.now(timezone.utc) + timedelta(hours=1)).isoformat()).endswith(")")


def test_role_same_as_chat_model_follows_llm_result():
    from app.cli.check_env import check_role_models
    s = SimpleNamespace(chat_model="gpt-6-luna", coordinator_model="gpt-6-luna", research_model="",
                        safety_model="", anthropic_api_key="")
    rows = check_role_models(s, client=_FakeOpenAI(), llm_status="FAIL")
    assert rows[0]["status"] == "FAIL", "LLM 호출이 실패했으면 같은 모델 역할도 PASS로 보이지 않는다"


def test_detail_redacts_org_and_project_ids():
    from app.cli.check_env import _detail
    d = _detail(Exception("429 for organization org-AbC123xyz in Project proj_Xyz789"))
    assert "org-AbC123xyz" not in d and "proj_Xyz789" not in d
    assert "org_<redacted>" in d and "proj_<redacted>" in d


@pytest.mark.parametrize("raw,mode,warn", [(None, "preview", False), ("", "preview", False), (" Relay ", "relay", False),
                                           ("off", "off", False), ("slack", "preview", True)])
def test_notify_mode_check_warns_on_unknown_value(raw, mode, warn):
    from app.config import notify_mode_check
    got, note = notify_mode_check(raw)
    assert got == mode and bool(note) is warn
    if warn:
        assert "slack" in note and "preview" in note


def test_notify_mode_warning_hides_pasted_secret():
    from app.config import notify_mode_check
    mode, note = notify_mode_check("https://hooks.example/T0/abc123")
    assert mode == "preview" and "abc123" not in note and "hooks" not in note


def test_check_env_shows_notify_mode_warning(monkeypatch, capsys):
    from app import config
    from app.cli import check_env
    real = config._load_env
    monkeypatch.setattr(config, "_load_env", lambda *a, **k: {**real(*a, **k), "SS01_NOTIFY_MODE": "slack"})
    monkeypatch.setattr("sys.argv", ["check_env"])
    check_env.main()
    line = next(ln for ln in capsys.readouterr().out.splitlines() if "알림 모드" in ln)
    assert "WARN" in line and "slack" in line and "relay" in line
