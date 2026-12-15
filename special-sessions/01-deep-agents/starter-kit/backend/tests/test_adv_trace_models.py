"""(선택 확장) 단독 검색 추적·품질 기록표·역할별 모델·비용 추정. 외부 호출 없음(가짜 임베딩·가짜 LangSmith 클라이언트)."""
from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from app import db, runs
from app.config import get_settings
from app.pricing import call_cost, estimate
from tests.conftest import event
from tests.helpers import FakeEmbedder


@pytest.fixture()
def indexed(clean):
    """가짜 임베딩으로 시험 코퍼스 일부를 벡터 색인한다(실제 API 호출 없음)."""
    from app.indexing.indexer import store_chunks
    rows = db.fetch_all("SELECT chunk_id, document_id, page, ordinal, content, content_hash FROM chunks ORDER BY chunk_id")
    from app.indexing.chunker import Chunk
    chunks = [Chunk(r["chunk_id"], r["document_id"], r["page"], r["ordinal"], r["content"], r["content_hash"]) for r in rows]
    emb = FakeEmbedder()
    with db.transaction() as c:
        store_chunks(c, chunks, emb.embed([x.text for x in chunks]), emb.model)
    yield chunks
    from app.cli.prepare_db import prepare
    prepare(fixture_corpus=True)          # 시험 코퍼스 상태(임베딩 없음)로 되돌린다


@pytest.fixture()
def settings_env(monkeypatch):
    def setenv(**kv):
        for k, v in kv.items():
            monkeypatch.setenv(k, v)
        get_settings.cache_clear()
    yield setenv
    monkeypatch.undo()
    get_settings.cache_clear()


def _retriever():
    from app.retrieval import Retriever
    return Retriever(embedder=FakeEmbedder(), min_score=0.0)


def test_traced_search_matches_plain_search_with_tracing_off(indexed):
    from app.tracing import traced_search
    q = indexed[0].text                                      # 같은 텍스트 → 유사도 1인 청크가 1위
    plain = _retriever().search(q, k=5)
    hits, rec = traced_search(q, k=5, question_id="Q01", retriever=_retriever())
    assert [(h.chunk_id, h.score) for h in hits] == [(h.chunk_id, h.score) for h in plain]
    assert hits[0].chunk_id == indexed[0].chunk_id and rec["top3"][0]["chunk_id"] == indexed[0].chunk_id
    assert rec["langsmith"]["enabled"] is False and rec["question_id"] == "Q01"
    assert rec["embed_ms"] >= 0 and rec["db_ms"] >= 0 and "1 - cosine_distance" in rec["score"]
    assert rec["chunk_chars"] == 800 and rec["overlap_chars"] == 120 and rec["top_k"] == 5


def test_traced_search_with_tracing_on_sends_same_ranks(indexed, settings_env):
    settings_env(SS01_LANGSMITH_TRACING="true", LANGSMITH_API_KEY="lsv2_fake_for_test")
    import langsmith
    from langsmith.run_helpers import tracing_context

    from app.tracing import traced_search
    fake = MagicMock(spec=langsmith.Client)
    q = indexed[1].text
    with tracing_context(enabled=True, client=fake, project_name="ss01-test"):
        hits, rec = traced_search(q, k=3, retriever=_retriever())
    assert rec["langsmith"]["enabled"] is True and rec["langsmith"]["run_name"] == "ss01_retrieval"
    assert rec["langsmith"]["trace_id"]
    sent = [c for c in fake.method_calls if c[0] in ("create_run", "update_run", "batch_ingest_runs", "multipart_ingest")]
    assert sent, "추적이 켜지면 가짜 클라이언트로 실행 기록이 전달된다"
    text = str(sent)
    assert "lsv2_fake_for_test" not in text and "postgresql://" not in text, "키·DB 주소를 보내지 않는다"
    assert hits[0].chunk_id == indexed[1].chunk_id


@pytest.fixture()
def env_only_in_dotenv(monkeypatch, settings_env):
    """학생 PC 상황: LangSmith 키·추적 설정이 .env(Settings)에만 있고 langsmith가 읽는 os.environ에는 없다(#320).

    configure_tracing_env()가 os.environ을 바꾸므로 원래 값으로 되돌리도록 먼저 등록하고, langsmith의 환경변수
    캐시(get_env_var)를 앞뒤로 비운다.
    """
    from langsmith import utils as ls_utils
    settings_env(SS01_LANGSMITH_TRACING="true", SS01_LANGSMITH_PROJECT="ss01-test-320",
                 LANGSMITH_API_KEY="lsv2_fake_for_test")
    assert get_settings().langsmith_tracing is True          # Settings는 여기서 캐시된다(.env에서 읽은 것과 같음)
    for k in ("LANGSMITH_TRACING", "LANGSMITH_API_KEY", "LANGSMITH_PROJECT", "LANGSMITH_ENDPOINT",
              "LANGCHAIN_TRACING_V2", "LANGSMITH_TRACING_V2"):
        monkeypatch.setenv(k, "")                            # 되돌릴 원래 값을 등록한 뒤 지운다
        monkeypatch.delenv(k)
    ls_utils.get_env_var.cache_clear()
    yield
    ls_utils.get_env_var.cache_clear()


def test_search_cli_sends_trace_when_key_is_only_in_dotenv(indexed, env_only_in_dotenv, monkeypatch, capsys):
    # S1-6 knowledge.ps1 -Search: 화면에 '추적 켜짐'이라고 쓰면 실제로 ss01_retrieval Trace가 만들어지고 전송돼야 한다
    import langsmith
    from langsmith.run_helpers import tracing_context

    import app.tracing as tracing
    from app.cli import knowledge
    monkeypatch.setattr(tracing, "Retriever", lambda: _retriever())
    fake = MagicMock(spec=langsmith.Client)
    with tracing_context(client=fake):                       # enabled는 지정하지 않는다 — 환경변수가 결정
        hits = knowledge.search(indexed[1].text, 3)
    out = capsys.readouterr().out
    assert hits and hits[0].chunk_id == indexed[1].chunk_id
    assert "trace_id" in out and "프로젝트 ss01-test-320" in out, out
    sent = [c for c in fake.method_calls if c[0] in ("create_run", "update_run", "batch_ingest_runs", "multipart_ingest")]
    assert sent, "추적 설정이 켜져 있으면 실제로 실행 기록이 전달된다"
    assert any(c[0] == "flush" for c in fake.method_calls), "짧은 CLI는 끝나기 전에 전송 대기열을 비운다"
    assert "lsv2_fake_for_test" not in str(sent)


def test_search_cli_does_not_claim_tracing_when_no_trace_was_made(indexed, settings_env, monkeypatch, capsys):
    # 설정은 켜졌지만 Trace가 만들어지지 않으면 '추적 켜짐'이라고 쓰지 않는다
    settings_env(SS01_LANGSMITH_TRACING="true", LANGSMITH_API_KEY="lsv2_fake_for_test")
    import app.tracing as tracing
    from app.cli import knowledge
    monkeypatch.setattr(tracing, "Retriever", lambda: _retriever())
    monkeypatch.setattr(knowledge, "configure_tracing_env", lambda *a, **k: None, raising=False)
    from langsmith.run_helpers import tracing_context
    with tracing_context(enabled=False):
        knowledge.search(indexed[1].text, 3)
    out = capsys.readouterr().out
    assert "추적 켜짐" not in out and "Trace가 만들어지지 않았습니다" in out, out


def test_first_hit_rank_by_document_and_page(indexed):
    from app.tracing import first_hit_rank, traced_search
    _, rec = traced_search(indexed[2].text, k=5, retriever=_retriever())
    top = rec["candidates"][0]
    assert first_hit_rank(rec, [{"document_id": top["document_id"], "page": top["page"]}]) == 1
    assert first_hit_rank(rec, [{"document_id": "D99", "page": 1}]) is None


def test_record_row_from_fixture_run(fixture_agent, tmp_path):
    from app.cli.record import COLUMNS, build_row
    fixture_agent("action")
    r = runs.submit_event("u-construction", event("E01_scaffold_fall_v1.json"), run_async=False)
    out = build_row(r["run_id"], "14", "Q01")
    row, d = out["row"], out["detail"]
    assert list(row) == COLUMNS
    assert row["실습·질문 ID"] == "14·Q01" and "EVT-SCF-001 v1" in row["실행 별칭·버전"]
    assert row["기대 근거"] == "" and row["주장·인용 판정"] == "" and row["실패 단계"] == "", "학생 판정 칸은 비워 둔다"
    calls, tools = row["모델/도구 횟수"].split("/")
    assert int(calls) > 0 and int(tools) > 0
    assert d["thread_id"] == r["run_id"] and d["approval_status"] == "PENDING_APPROVAL" and d["outbox_count"] == 0
    assert d["langsmith_project"].startswith("N/A"), "추적이 꺼져 있으면 N/A와 사유"
    assert "학생 판정" in d["sources"]


def test_pricing_estimate_and_unknown_model():
    assert call_cost("gpt-6-luna", 1_000_000, 1_000_000) == pytest.approx(0.60)
    assert call_cost("gpt-6.2-sol", 100_000, 10_000) == pytest.approx(0.30)
    assert call_cost("claude-sonnet-5-5", 1_000_000, 0) == pytest.approx(2.0)
    assert call_cost("gpt-6-luna-2026-05-18", 1_000_000, 0) == pytest.approx(0.10)
    e = estimate({"gpt-6-luna": {"calls": 3, "input_tokens": 9000, "output_tokens": 1000},
                  "fixture-model": {"calls": 1, "input_tokens": 0, "output_tokens": 0}})
    assert e["total_usd"] == "N/A" and e["unknown_models"] == ["fixture-model"], "모르는 모델을 0원으로 계산하지 않는다"
    assert e["known_total_usd"] == pytest.approx(0.0014)


def test_role_models_fallback_to_chat_model(settings_env):
    s = get_settings()
    assert all(s.role_model(r) == s.chat_model for r in ("coordinator", "research", "safety"))
    assert runs.role_models() is None, "기본 단일 모델 경로(추가 키 불필요)"
    settings_env(SS01_COORDINATOR_MODEL="gpt-6.2-sol", OPENAI_API_KEY="sk-test-not-real", CHAT_MODEL="gpt-6-luna")
    s = get_settings()
    assert s.role_model("coordinator") == "gpt-6.2-sol" and s.role_model("research") == "gpt-6-luna"
    roles = runs.role_models()
    assert roles["coordinator"].model_name == "gpt-6.2-sol" and roles["safety"].model_name == "gpt-6-luna"


def test_claude_role_requires_key(settings_env):
    settings_env(SS01_SAFETY_MODEL="claude-sonnet-5-5", OPENAI_API_KEY="sk-test-not-real", ANTHROPIC_API_KEY="")
    with pytest.raises(RuntimeError, match="ANTHROPIC_API_KEY"):
        runs.default_model("safety")
    settings_env(ANTHROPIC_API_KEY="sk-ant-test-not-real")
    m = runs.default_model("safety")
    assert type(m).__name__ == "ChatAnthropic" and m.model == "claude-sonnet-5-5"


def test_apply_role_models_only_changes_model():
    from app.agents.builder import apply_role_models
    subs = [{"name": "research-analyst", "model": "base", "tools": ["t1"], "system_prompt": "p"},
            {"name": "safety-analyst", "model": "base", "tools": ["t2"], "system_prompt": "q"}]
    assert apply_role_models(subs, None) is subs
    fake_r, fake_s = MagicMock(), MagicMock()
    fake_r.model_name, fake_s.model_name = "gpt-6-luna", "gpt-6.2-sol"
    import app.agents.builder as b
    orig = b.register_profile
    b.register_profile = lambda m: None
    try:
        out = apply_role_models(subs, {"coordinator": None, "research": fake_r, "safety": fake_s})
    finally:
        b.register_profile = orig
    assert out[0]["model"] is fake_r and out[1]["model"] is fake_s
    assert out[0]["tools"] == ["t1"] and out[1]["system_prompt"] == "q" and subs[0]["model"] == "base"


def test_budget_tracks_usage_by_model():
    from app.agents.limits import AgentLimits, Budget
    b = Budget(AgentLimits())
    b.add_usage({"input_tokens": 100, "output_tokens": 10}, "gpt-6-luna")
    b.add_usage({"input_tokens": 50, "output_tokens": 5}, "gpt-6.2-sol")
    b.add_usage({"input_tokens": 1, "output_tokens": 1}, "gpt-6-luna")
    s = b.summary()["by_model"]
    assert s["gpt-6-luna"] == {"calls": 2, "input_tokens": 101, "output_tokens": 11}
    assert s["gpt-6.2-sol"]["calls"] == 1 and b.input_tokens == 151


def test_ttl_minutes_parse_falls_back_to_default():
    from app.config import _ttl_minutes
    assert _ttl_minutes("30") == 30 and _ttl_minutes(" 5 ") == 5
    assert _ttl_minutes("") == 1440 and _ttl_minutes(None) == 1440 and _ttl_minutes("하루") == 1440
    assert _ttl_minutes("0") == 1 and _ttl_minutes("-3") == 1


def test_blank_query_skips_embedding():
    from app.tracing import _search_measured
    retriever = MagicMock()
    hits, m = _search_measured(retriever, "   ", 5)
    assert hits == [] and m["candidates"] == []
    retriever.embedder.embed_query.assert_not_called()

def test_db_suffix_applies_on_top_of_experiment_db_name(monkeypatch):
    """실험용 SS01_DATABASE_NAME이 있어도 _offline·_test 접미사는 그 뒤에 붙어 다른 DB를 쓴다."""
    monkeypatch.setenv("SS01_DATABASE_URL", "postgresql://u:p@127.0.0.1:5432/ss01?sslmode=disable")
    monkeypatch.setenv("SS01_DATABASE_NAME", "ss01_rolecmp")
    try:
        monkeypatch.setenv("SS01_DATABASE_SUFFIX", "_test")
        get_settings.cache_clear()
        assert get_settings().database_url.endswith("/ss01_rolecmp_test?sslmode=disable")
        monkeypatch.delenv("SS01_DATABASE_SUFFIX")
        get_settings.cache_clear()
        assert get_settings().database_url.endswith("/ss01_rolecmp?sslmode=disable")
        monkeypatch.delenv("SS01_DATABASE_NAME")
        monkeypatch.setenv("SS01_DATABASE_SUFFIX", "_offline")
        get_settings.cache_clear()
        assert get_settings().database_url.endswith("/ss01_offline?sslmode=disable")
    finally:
        monkeypatch.undo()
        get_settings.cache_clear()

def test_experiment_db_isolates_output_folders_and_refuses_main_name(monkeypatch):
    from app.config import OUTPUTS_DIR
    monkeypatch.setenv("SS01_DATABASE_URL", "postgresql://u:p@127.0.0.1:5432/ss01")
    for k in ("SS01_DATABASE_SUFFIX", "SS01_WORKSPACE_ROOT", "SS01_OUTBOX_DIR", "SS01_NOTIFICATIONS_DIR"):
        monkeypatch.setenv(k, "")                         # 빈 값 = 설정 안 함(.env 값도 덮는다)
    try:
        monkeypatch.setenv("SS01_DATABASE_NAME", "ss01_rolecmp")
        get_settings.cache_clear()
        s = get_settings()
        exp = OUTPUTS_DIR / "experiments" / "ss01_rolecmp"
        assert (s.workspace_root, s.outbox_dir, s.notifications_dir) == (exp / "workspaces", exp / "outbox", exp / "notifications")
        monkeypatch.setenv("SS01_DATABASE_NAME", "ss01")
        get_settings.cache_clear()
        with pytest.raises(ValueError):
            get_settings()                                 # 메인 DB 이름을 실험 DB로 적으면 거부(-Reset 사고 방지)
        monkeypatch.setenv("SS01_DATABASE_NAME", "")
        monkeypatch.setenv("SS01_OUTBOX_DIR", "outputs\\mine\\outbox")
        get_settings.cache_clear()
        assert get_settings().outbox_dir == OUTPUTS_DIR.parent / "outputs" / "mine" / "outbox"   # 상대 경로는 Kit 기준
    finally:
        monkeypatch.undo()
        get_settings.cache_clear()