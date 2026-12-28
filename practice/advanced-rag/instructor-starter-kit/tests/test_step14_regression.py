"""Chapter 02 STEP 14 regression: personal PostgreSQL backend (opt-in), offline isolation, blank questions.

Every test is offline. OpenAI traffic goes to httpx.MockTransport; the PostgreSQL path uses an in-memory fake
connection injected in place of psycopg.connect (tests/conftest.py blocks the real one); `requests` sends
(LangSmith) are blocked and recorded by tests/conftest.py.
"""
import json
import socket
import sys

import httpx
import psycopg
import pytest
from fastapi.testclient import TestClient

import api.index as poc
import scripts.ingest as ingest
from scripts import student_db
from tests import pdf_fixtures as fx
from tests.offline_helpers import CHUNK_PREFIX, TOKEN, Upstream, offline, upstream  # noqa: F401 (fixtures)
from tests.test_pdf_quality import KO_PAGES

SCHEMA = "ax2_student01"
ROLE = SCHEMA + "_user"
PERSONAL = {"DB_HOST": "pooler.db.invalid", "DB_PORT": "6543", "DB_NAME": "postgres",
            "DB_USER": ROLE + ".projectref", "DB_PASSWORD": "placeholder-db-password",
            "DB_SSLMODE": "require", "DB_SCHEMA": SCHEMA}


def render(q) -> str:
    if isinstance(q, str):
        return q
    try:
        return q.as_string(None)
    except Exception:  # noqa: BLE001 - older psycopg needs a connection to render; repr still shows the parts
        return repr(q)


class FakeCursor:
    def __init__(self, conn):
        self.conn = conn

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def execute(self, query, params=None):
        text = render(query)
        self.conn.log.append(("execute", text, params))
        self.conn.events.append("pg:execute")
        self._last = text

    def fetchone(self):
        t = self._last
        if "current_user, session_user" in t:
            return self.conn.identity
        if "has_schema_privilege" in t:
            return self.conn.schema_usage
        if "has_table_privilege" in t:
            return self.conn.table_privs
        if "has_function_privilege" in t:
            return self.conn.function_priv
        raise AssertionError("unexpected fetchone")

    def fetchall(self):
        assert "poc_match_chunks" in self._last
        return [dict(r) for r in self.conn.rows]

    def executemany(self, query, values):
        self.conn.events.append("pg:executemany")
        self.conn.writes.append((render(query), list(values)))
        if self.conn.write_error is not None:
            raise self.conn.write_error


class FakeConn:
    """psycopg-shaped connection. Defaults: the identity and privileges match the personal settings."""

    def __init__(self, events=None, identity=(ROLE, ROLE, SCHEMA), schema_usage=(True, True),
                 table_privs=(True, True, True), function_priv=(True,), rows=(), write_error=None):
        self.events = events if events is not None else []
        self.identity, self.schema_usage, self.table_privs = identity, schema_usage, table_privs
        self.function_priv, self.rows, self.write_error = function_priv, list(rows), write_error
        self.log, self.writes, self.connect_kwargs = [], [], None
        self.commits, self.transactions, self.closed = 0, 0, False

    def cursor(self, **kw):
        return FakeCursor(self)

    def commit(self):
        self.commits += 1

    def transaction(self):
        conn = self

        class Tx:
            def __enter__(self):
                conn.transactions += 1

            def __exit__(self, *exc):
                return False
        return Tx()

    def close(self):
        self.closed = True


class Connector:
    def __init__(self, conn):
        self.conn, self.calls = conn, 0

    def __call__(self, **kw):
        self.calls += 1
        self.conn.connect_kwargs = kw
        self.conn.events.append("pg:connect")
        return self.conn


@pytest.fixture
def personal(monkeypatch):
    for k, v in PERSONAL.items():
        monkeypatch.setenv(k, v)
    monkeypatch.setenv("RAG_DB_BACKEND", "postgres")


@pytest.fixture
def no_socket(monkeypatch):
    def refuse(*a, **k):
        raise AssertionError("real network access attempted")
    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setattr(socket, "create_connection", refuse)
    monkeypatch.setenv("OPENAI_API_KEY", "placeholder-" + "openai-key-for-mock-transport")
    for k in ("SUPABASE_URL", "SUPABASE_SERVICE_ROLE_KEY"):
        monkeypatch.delenv(k, raising=False)


@pytest.fixture
def ko_pdf(tmp_path):
    p = tmp_path / "ko.pdf"
    p.write_bytes(fx.korean_tounicode_pdf(KO_PAGES))
    return p


class Embeddings:
    def __init__(self, mode="ok", events=None):
        self.mode, self.requests, self.events = mode, [], events if events is not None else []

    def handler(self, request):
        if request.url.host != "api.openai.com":
            raise AssertionError(f"unexpected host {request.url.host}")
        self.requests.append(request)
        self.events.append("embed:http")
        if self.mode == "429":
            return httpx.Response(429, json={"error": {"message": "rate limited"}})
        n = len(json.loads(request.content)["input"])
        return httpx.Response(200, json={"object": "list", "model": ingest.EMBEDDING_MODEL,
                                         "usage": {"prompt_tokens": 1, "total_tokens": 1},
                                         "data": [{"object": "embedding", "index": i, "embedding": [0.01] * 1536}
                                                  for i in range(n)]})


def load(pdf, emb, conn, **kw):
    connector = Connector(conn)
    code, rep = ingest.run(pdf, approved=True, http_transport=httpx.MockTransport(emb.handler),
                           pg_connect=connector, **kw)
    return code, rep, connector


# ---------------------------------------------------------------- collection (pytest.ini) ----
def test_s01_only_the_tests_directory_is_collected(pytestconfig):
    """Personal manual DB scripts next to the kit (db_*_test.py: getpass + real DB) are never auto-collected."""
    assert pytestconfig.getini("testpaths") == ["tests"]


# ---------------------------------------------------------------- backend selection ----------
@pytest.mark.parametrize("raw, expected", [(None, "rest"), ("", "rest"), ("rest", "rest"), (" REST ", "rest"),
                                           ("postgres", "postgres"), ("Postgres", "postgres")])
def test_s02_backend_selection(monkeypatch, raw, expected):
    if raw is None:
        monkeypatch.delenv("RAG_DB_BACKEND", raising=False)
    else:
        monkeypatch.setenv("RAG_DB_BACKEND", raw)
    assert student_db.db_backend() == expected


@pytest.mark.parametrize("raw", ["supabase", "psycopg", "mysql"])
def test_s03_unknown_backend_fails_closed(monkeypatch, raw):
    monkeypatch.setenv("RAG_DB_BACKEND", raw)
    with pytest.raises(ValueError):
        student_db.db_backend()


# ---------------------------------------------------------------- account / schema policy ----
def test_s04_account_and_schema_match_is_verified_without_writing(personal):
    conn = FakeConn()
    got, schema = student_db.connect_student_db(connect=Connector(conn))
    assert got is conn and schema == SCHEMA and not conn.closed and conn.writes == []
    kw = conn.connect_kwargs
    assert kw["user"] == PERSONAL["DB_USER"] and kw["sslmode"] == "require" and kw["port"] == 6543
    sql_text = " | ".join(t for _, t, _ in conn.log)
    assert "current_user, session_user, current_schema()" in sql_text
    assert SCHEMA in sql_text and "LIMIT 0" in sql_text and "public" not in sql_text


@pytest.mark.parametrize("key, value, message", [
    ("DB_SCHEMA", "public", "Invalid personal schema"),
    ("DB_SCHEMA", "ax2_other", "DB_USER and DB_SCHEMA mismatch"),
    ("DB_USER", "ax2_other_user.projectref", "DB_USER and DB_SCHEMA mismatch"),
    ("DB_USER", "postgres.projectref", "DB_USER and DB_SCHEMA mismatch"),
    ("DB_SSLMODE", "disable", "TLS is required"),
    ("DB_PORT", "not-a-port", "Invalid DB_PORT"),
])
def test_s05_static_mismatch_blocks_before_connecting(personal, monkeypatch, key, value, message):
    monkeypatch.setenv(key, value)
    conn = FakeConn()
    connector = Connector(conn)
    with pytest.raises(ValueError, match=message):
        student_db.connect_student_db(connect=connector)
    assert connector.calls == 0


def test_s06_missing_settings_name_keys_never_values(personal, monkeypatch):
    monkeypatch.delenv("DB_PASSWORD")
    monkeypatch.delenv("DB_HOST")
    with pytest.raises(ValueError) as e:
        student_db.connect_student_db(connect=Connector(FakeConn()))
    assert "DB_PASSWORD" in str(e.value) and "DB_HOST" in str(e.value)
    assert PERSONAL["DB_USER"] not in str(e.value)


@pytest.mark.parametrize("override", [
    {"identity": ("postgres", "postgres", "public")},
    {"identity": (ROLE, ROLE, "public")},
    {"schema_usage": (True, False)},
    {"table_privs": (True, False, True)},
])
def test_s07_actual_role_schema_or_privilege_mismatch_closes_and_blocks(personal, override):
    conn = FakeConn(**override)
    with pytest.raises(PermissionError):
        student_db.connect_student_db(connect=Connector(conn))
    assert conn.closed and conn.commits == 0 and conn.writes == []


# ---------------------------------------------------------------- ingest on the personal backend
def test_s08_postgres_load_one_embedding_one_write_into_own_schema(personal, no_socket, ko_pdf):
    events = []
    emb, conn = Embeddings(events=events), FakeConn(events=events)
    code, rep, connector = load(ko_pdf, emb, conn)
    assert code == 0, rep.message
    assert connector.calls == 1 and len(emb.requests) == 1 and len(conn.writes) == 1
    assert rep.embedding_calls == 1 and rep.db_writes == 1 and rep.embedding_http_requests == 1
    assert rep.db_backend == "postgres" and rep.db_http_requests is None   # not HTTP: not measured, not 0 or 1
    statement, values = conn.writes[0]
    assert SCHEMA in statement and "poc_chunks" in statement and "ON CONFLICT (id)" in statement
    assert [v[0] for v in values] == rep.chunk_ids
    assert all(len(json.loads(v[4])) == 1536 for v in values)
    assert conn.closed and conn.transactions == 1
    # account/schema preflight precedes the first embedding request; the write follows it
    assert events.index("pg:connect") < events.index("embed:http") < events.index("pg:executemany")
    assert PERSONAL["DB_PASSWORD"] not in rep.to_json()


def test_s09_postgres_preflight_mismatch_blocks_embedding(personal, no_socket, ko_pdf):
    emb, conn = Embeddings(), FakeConn(identity=("postgres", "postgres", "public"))
    code, rep, connector = load(ko_pdf, emb, conn)
    assert code == 4 and rep.stage == "db_preflight" and rep.error["kind"] == "DB_PREFLIGHT_FAILED"
    assert emb.requests == [] and conn.writes == [] and rep.embedding_calls == 0 and rep.db_writes == 0
    assert conn.closed and "nothing was written" in rep.message


def test_s10_postgres_static_mismatch_never_connects(personal, no_socket, ko_pdf, monkeypatch):
    monkeypatch.setenv("DB_USER", "ax2_someone_else_user.projectref")
    emb, conn = Embeddings(), FakeConn()
    code, rep, connector = load(ko_pdf, emb, conn)
    assert code == 4 and rep.error == {"kind": "DB_PREFLIGHT_FAILED", "type": "ValueError",
                                       "status_code": None, "code": None}
    assert connector.calls == 0 and emb.requests == []


def test_s11_postgres_embedding_failure_writes_nothing(personal, no_socket, ko_pdf):
    emb, conn = Embeddings(mode="429"), FakeConn()
    code, rep, _ = load(ko_pdf, emb, conn)
    assert code == 3 and rep.error["kind"] == "HTTP_429" and len(emb.requests) == 1
    assert conn.writes == [] and rep.db_writes == 0 and conn.closed


@pytest.mark.parametrize("error, kind, state", [
    (psycopg.errors.QueryCanceled(), "TIMEOUT", "57014"),
    (psycopg.errors.InternalError_(), "DB_ERROR", "XX000"),
    (psycopg.OperationalError(), "DB_ERROR", None),
])
def test_s12_postgres_write_failure_not_retried_state_unknown(personal, no_socket, ko_pdf, error, kind, state):
    emb, conn = Embeddings(), FakeConn(write_error=error)
    code, rep, _ = load(ko_pdf, emb, conn)
    assert code == 4 and rep.stage == "store" and rep.error["kind"] == kind and rep.error["code"] == state
    assert len(conn.writes) == 1 and len(emb.requests) == 1 and rep.db_writes == 1   # sent once, never retried
    assert "DATABASE STATE UNKNOWN" in rep.message and conn.closed


def test_s13_postgres_scope_mismatch_and_dry_run_never_connect(personal, no_socket, ko_pdf):
    emb, conn = Embeddings(), FakeConn()
    code, rep, connector = load(ko_pdf, emb, conn, expected_chunks=999)
    assert code == 1 and connector.calls == 0 and emb.requests == []
    connector = Connector(conn)
    code, rep = ingest.run(ko_pdf, approved=False, dry_run=True, pg_connect=connector)
    assert code == 0 and rep.stage == "dry_run" and connector.calls == 0


@pytest.mark.parametrize("raw", ["supabase", "pg"])
def test_s14_unknown_backend_blocks_before_any_client(no_socket, ko_pdf, monkeypatch, raw):
    monkeypatch.setenv("RAG_DB_BACKEND", raw)
    emb, conn = Embeddings(), FakeConn()
    code, rep, connector = load(ko_pdf, emb, conn)
    assert code == 4 and rep.error["kind"] == "DB_PREFLIGHT_FAILED"
    assert connector.calls == 0 and emb.requests == []


def test_s15_injected_factories_keep_the_approved_order(personal, no_socket, ko_pdf):
    """An injected db_factory (offline tests, other projects) is used as-is; the backend switch does not apply."""
    events = []

    class Fake:
        def embed_documents(self, texts):
            events.append(f"embed:{len(texts)}")
            return [[0.1] * 4 for _ in texts]

        def table(self, name):
            return self

        def upsert(self, batch):
            events.append(f"upsert:{len(batch)}")
            return self

        def execute(self):
            return None
    fake = Fake()
    code, rep = ingest.run(ko_pdf, approved=True,
                           embedder_factory=lambda: (events.append("embedder_factory"), fake)[1],
                           db_factory=lambda: (events.append("db_factory"), fake)[1])
    assert code == 0 and events[:2] == ["embedder_factory", "db_factory"]
    assert rep.db_backend is None and rep.db_http_requests is None


# ---------------------------------------------------------------- LIVE retrieval on the personal backend
def live(question):
    return TestClient(poc.app).post("/api/query", json={"question": question, "live": True},
                                    headers={"Authorization": f"Bearer {TOKEN}"})


ROWS = [{"id": f"{CHUNK_PREFIX}:{p}:0", "source": "doc.pdf", "page": p, "content": "근거", "similarity": s}
        for p, s in ((3, 0.5), (1, 0.4))]


@pytest.fixture
def pg(monkeypatch, personal):
    conn = FakeConn(rows=ROWS)
    connector = Connector(conn)
    monkeypatch.setattr(psycopg, "connect", connector)
    for k in ("RAG_DATA_MODE", "ONLINE_INGEST_MODE", "RETRIEVAL_RPC"):
        monkeypatch.delenv(k, raising=False)
    return conn, connector


def test_s16_postgres_legacy_live_one_embedding_one_query_one_llm(upstream, pg):
    conn, connector = pg
    r = live("안전대 점검")
    assert r.status_code == 200, r.text
    body = r.json()
    assert [s["id"] for s in body["sources"]] == [row["id"] for row in ROWS]
    assert all({"id", "source", "page"} <= set(s) for s in body["sources"])
    assert len(upstream.emb_req) == 1 and len(upstream.chat_req) == 1 and upstream.rpc_req == [] and not upstream.other
    usage = body["usage"]
    assert usage["embedding_calls"] == 1 and usage["llm_calls"] == 1
    assert usage["http_requests"] == {"embedding": 1, "llm": 1}               # no fabricated "db" HTTP count
    assert usage["retrieval"] == {"backend": "postgres", "rpc": "poc_match_chunks", "candidates": 2,
                                  "retrieval_db_queries": 1}
    sent = json.loads(upstream.chat_req[0].content)["messages"]
    assert sent[0]["content"] == poc.LEGACY_SYSTEM                             # legacy prompt unchanged
    assert set(json.loads(sent[1]["content"])) == {"role", "question", "evidence"}
    q = [(t, p) for _, t, p in conn.log if "poc_match_chunks(" in t and "FROM" in t]
    assert len(q) == 1 and SCHEMA in q[0][0] and q[0][1][1] == 4               # own schema, Top-4
    assert any("READ ONLY" in t for _, t, _ in conn.log) and conn.writes == [] and conn.closed


def test_s17_postgres_no_evidence_holds_without_llm(upstream, pg):
    conn, _ = pg
    conn.rows = []
    r = live("안전대 점검")
    assert r.status_code == 200 and r.json()["sources"] == [] and "보류" in r.json()["answer"]
    assert len(upstream.emb_req) == 1 and upstream.chat_req == [] and r.json()["usage"]["llm_calls"] == 0


@pytest.mark.parametrize("override", [{"identity": ("postgres", "postgres", "public")}, {"function_priv": (False,)}])
def test_s18_postgres_identity_or_execute_mismatch_blocks_paid_calls(upstream, pg, override):
    conn, _ = pg
    for k, v in override.items():
        setattr(conn, k, v)
    r = live("안전대 점검")
    assert r.status_code == 503 and upstream.emb_req == [] and upstream.chat_req == [] and conn.closed


@pytest.mark.parametrize("env", [{"RAG_DATA_MODE": "hybrid"}, {"ONLINE_INGEST_MODE": "supabase"},
                                 {"RETRIEVAL_RPC": "poc_match_active_chunks"}])
def test_s19_postgres_backend_is_legacy_only(upstream, pg, monkeypatch, env):
    conn, connector = pg
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    r = live("안전대 점검")
    assert r.status_code == 503 and upstream.emb_req == [] and upstream.chat_req == [] and connector.calls == 0


def test_s20_rest_default_ignores_personal_settings_and_never_uses_psycopg(upstream, monkeypatch):
    """Unset backend = the approved REST/RPC contract, even when a personal .env-style DB_* set is present."""
    for k, v in PERSONAL.items():
        monkeypatch.setenv(k, v)
    monkeypatch.delenv("RAG_DB_BACKEND", raising=False)
    r = live("안전대 점검")
    assert r.status_code == 200 and len(upstream.rpc_req) == 1 and len(upstream.emb_req) == 1


# ---------------------------------------------------------------- blank / multilingual questions
def ask(question):
    return TestClient(poc.app).post("/api/query", json={"question": question})


BLANK = ["", " ", "\t\n", "\u3000", "\u3000 \t", "\u200b", "\ufeff", "\u2060", "\u200c\u200d",
         "\u200b \ufeff \u200b", " \u200b\u3000\ufeff\t\n\u2060 ", "\ufeff\ufeff"]


@pytest.mark.parametrize("question", BLANK, ids=[q.encode("unicode_escape").decode() or "empty" for q in BLANK])
def test_s21_blank_questions_rejected_422(question):
    assert ask(question).status_code == 422


def test_s22_invisible_set_survives_bom_stripping():
    """The literal is written as escapes; a raw U+FEFF in the source was once removed by a BOM-stripping tool."""
    assert set(poc.INVISIBLE) == {"\u200b", "\u200c", "\u200d", "\u2060", "\ufeff"}
    src = open(poc.__file__, encoding="utf-8-sig").read()
    line = next(x for x in src.splitlines() if x.startswith("INVISIBLE ="))
    assert line.isascii()


VALID = ["법령", "예방", "What is a safety harness?", "12", "?!", "  법령  ", "\ufeff법령",
         "क्\u200dषेत्र सुरक्षा",            # Devanagari with ZWJ (U+200D) inside a word
         "می\u200cخواهم ایمنی",            # Persian with ZWNJ (U+200C)
         "👩\u200d🔧 안전 점검",               # emoji ZWJ sequence
         "안전대\u200b점검"]


@pytest.mark.parametrize("question", VALID)
def test_s23_valid_multilingual_questions_accepted_unchanged(question):
    r = ask(question)
    assert r.status_code == 200 and r.json()["mode"] == "MOCK"
    assert r.json()["sources"] == [] and r.json()["usage"] == {"embedding_calls": 0, "llm_calls": 0}
    assert poc.Query(question=question).question == question                   # never rewritten


# ---------------------------------------------------------------- offline LangSmith isolation
def _conftest():
    return sys.modules["conftest"]


def test_s24_requests_guard_detects_a_real_langsmith_send():
    """Control: the guard sees sends through `requests` (LangSmith's transport) and blocks them."""
    import requests
    attempts = _conftest().REAL_HTTP_ATTEMPTS
    before = len(attempts)
    with pytest.raises(requests.exceptions.ConnectionError):
        requests.Session().post("https://apac.api.smith.langchain.com/runs/multipart", data=b"{}")
    assert attempts[before:] == ["apac.api.smith.langchain.com"]
    del attempts[before:]                                                      # expected in this control test only


def test_s25_tracing_env_on_still_sends_nothing(upstream, monkeypatch):
    """Even with tracing switched on, a key and the APAC endpoint (as in a personal .env), MOCK and mock-LIVE
    queries send nothing to LangSmith."""
    from langchain_core.tracers.langchain import wait_for_all_tracers
    for k, v in {"LANGSMITH_TRACING": "true", "LANGCHAIN_TRACING_V2": "true",
                 "LANGSMITH_API_KEY": "lsv2" + "_placeholder_key_for_offline_test",
                 "LANGSMITH_ENDPOINT": "https://apac.api.smith.langchain.com"}.items():
        monkeypatch.setenv(k, v)
    attempts = _conftest().REAL_HTTP_ATTEMPTS
    before = len(attempts)
    assert ask("법령").status_code == 200
    assert live("안전대 점검").status_code == 200
    wait_for_all_tracers()
    assert attempts[before:] == []
    assert len(upstream.emb_req) == 1 and len(upstream.chat_req) == 1 and len(upstream.rpc_req) == 1


def test_s26_env_is_isolated_from_dotenv_and_real_services():
    import os

    import dotenv
    assert dotenv.load_dotenv() is False                                       # .env is never read in tests
    for k in ("DB_PASSWORD", "DB_SCHEMA", "RAG_DB_BACKEND", "LANGSMITH_API_KEY", "LANGSMITH_ENDPOINT"):
        assert k not in os.environ
    assert os.environ["LANGSMITH_TRACING"] == "false" and os.environ["LANGCHAIN_TRACING_V2"] == "false"
    with pytest.raises(AssertionError, match="real database connection attempted"):
        psycopg.connect(host="db.invalid")


# ---------------------------------------------------------------- local development mode -----
LOCAL = {"DB_LOCAL_DEV": "1", "DB_HOST": "127.0.0.1", "DB_PORT": "5432", "DB_USER": "postgres",
         "DB_SSLMODE": "disable"}


def local_conn(**kw):
    return FakeConn(identity=("postgres", "postgres", SCHEMA), **kw)


@pytest.fixture
def local(monkeypatch, personal):
    for k, v in LOCAL.items():
        monkeypatch.setenv(k, v)


@pytest.mark.parametrize("key, value", [("DB_LOCAL_DEV", ""), ("DB_LOCAL_DEV", "true"),
                                        ("DB_HOST", "pooler.db.invalid"), ("DB_HOST", "127.0.0.1.db.invalid")])
def test_s27_local_relaxations_need_the_flag_and_a_loopback_host(local, monkeypatch, key, value):
    monkeypatch.setenv(key, value)
    assert student_db.vector_schema() == "extensions"
    for user, sslmode, message in (("postgres", "require", "mismatch"),
                                   (ROLE, "disable", "TLS is required")):
        monkeypatch.setenv("DB_USER", user)
        monkeypatch.setenv("DB_SSLMODE", sslmode)
        connector = Connector(FakeConn())
        with pytest.raises(ValueError, match=message):
            student_db.connect_student_db(connect=connector)
        assert connector.calls == 0


@pytest.mark.parametrize("host", ["127.0.0.1", "localhost"])
def test_s28_local_connect_sets_and_verifies_schema(local, monkeypatch, host):
    monkeypatch.setenv("DB_HOST", host)
    conn = local_conn()
    student_db.connect_student_db(connect=Connector(conn))
    assert conn.connect_kwargs["sslmode"] == "disable" and conn.connect_kwargs["hostaddr"] == "127.0.0.1"
    texts = [t for _, t, _ in conn.log]
    assert "SET search_path" in texts[0] and SCHEMA in texts[0] and "current_schema()" in texts[1]
    assert "'public', 'USAGE'" in texts[2] and not any("extensions" in t for t in texts)


def test_s29_local_schema_mismatch_still_blocks(local):
    conn = FakeConn(identity=("postgres", "postgres", "public"))
    with pytest.raises(PermissionError):
        student_db.connect_student_db(connect=Connector(conn))
    assert conn.closed and conn.writes == []


def test_s30_local_ingest_uses_public_vector(local, no_socket, ko_pdf):
    emb, conn = Embeddings(), local_conn()
    code, rep, _ = load(ko_pdf, emb, conn)
    assert code == 0, rep.message
    statement = conn.writes[0][0]
    assert "::public.vector" in statement and "extensions" not in statement


def test_s31_local_live_retrieval_uses_public_vector(upstream, pg, monkeypatch):
    conn, _ = pg
    for k, v in LOCAL.items():
        monkeypatch.setenv(k, v)
    conn.identity = ("postgres", "postgres", SCHEMA)
    r = live("안전대 점검")
    assert r.status_code == 200, r.text
    assert any(p == (f"{SCHEMA}.poc_match_chunks(public.vector,integer)",) for _, _, p in conn.log)
    assert any("%s::public.vector" in t for _, t, _ in conn.log)
    assert not any("extensions" in t for _, t, _ in conn.log)
