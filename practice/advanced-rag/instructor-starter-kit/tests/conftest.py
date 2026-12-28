"""Session-wide OFFLINE isolation for the Starter Kit regression suite.

pytest imports this file before any test module, and so before api.index / api.crud. Without it the suite depended
on the developer's machine:

* api/crud.py calls load_dotenv(<kit>/.env) at import time. A personal .env (DB_*, RAG_DB_BACKEND, LANGSMITH_*)
  then flowed into the test process, so tests could reach a real database through psycopg (libpq sockets are not
  Python sockets: the per-test socket guards do not see them) and LangSmith tracing could switch on.
* langsmith caches environment reads (utils.get_env_var is lru_cached), so a per-test
  monkeypatch.setenv("LANGSMITH_TRACING", "false") is ignored once an earlier read cached "true".

What this file guarantees for every test (on top of each module's own socket guard and MockTransport):

1. .env is never read: dotenv.load_dotenv is replaced by a no-op that records the call.
2. Real-service settings are removed from os.environ (keys only; values are never printed) and tracing is forced
   off; tests set the placeholder values they need with monkeypatch.
3. langsmith's env cache is cleared around each test and each test runs inside tracing_context(enabled=False);
   a test may still open its own inner tracing_context with a fake client (Gate D tracing tests do).
4. Any HTTP send through `requests` (LangSmith's transport) to a real host is blocked and fails the test;
   fake adapters mounted by a test are unaffected.
5. psycopg.connect is blocked (tests that exercise the PostgreSQL path inject a fake connection).
6. After each test none of the removed keys may be present (no environment pollution), and the process
   environment is restored at the end of the session.
"""
from __future__ import annotations

import os

import pytest

FORCED = {
    "LIVE_ENABLED": "0",
    "LANGSMITH_TRACING": "false",
    "LANGSMITH_TRACING_V2": "false",
    "LANGCHAIN_TRACING_V2": "false",
    "LANGCHAIN_TRACING": "false",
}
REMOVED = (
    # LangSmith / LangChain tracing destinations and credentials
    "LANGSMITH_API_KEY", "LANGCHAIN_API_KEY", "LANGSMITH_ENDPOINT", "LANGCHAIN_ENDPOINT",
    "LANGSMITH_PROJECT", "LANGCHAIN_PROJECT", "LANGSMITH_AGENT_ID", "LANGSMITH_AGENT_ENVIRONMENT",
    "LANGSMITH_RUNS_ENDPOINTS", "AGENT_TRACING",
    # personal PostgreSQL account (Chapter 01 / CRUD) and backend selector
    "DB_HOST", "DB_PORT", "DB_NAME", "DB_USER", "DB_PASSWORD", "DB_SSLMODE", "DB_SCHEMA", "DB_LOCAL_DEV",
    "RAG_DB_BACKEND",
    "DATABASE_URL", "CRUD_ENABLED", "CRUD_API_TOKEN",
    # real provider credentials (tests use placeholders set by their own fixtures)
    "OPENAI_API_KEY", "OPENAI_BASE_URL", "SUPABASE_URL", "SUPABASE_SERVICE_ROLE_KEY", "POC_TOKEN",
    # data-mode switches a developer shell may carry
    "RAG_DATA_MODE", "ONLINE_INGEST_MODE", "RETRIEVAL_RPC",
)

_ORIGINAL_ENV = dict(os.environ)
for _k in REMOVED:
    os.environ.pop(_k, None)
os.environ.update(FORCED)

# 1. Never read a .env file during tests (api/crud.py binds load_dotenv at import, so patch before that import).
import dotenv  # noqa: E402
import dotenv.main  # noqa: E402

DOTENV_CALLS: list = []


def _no_dotenv(*args, **kwargs):
    DOTENV_CALLS.append(1)
    return False


dotenv.load_dotenv = _no_dotenv
dotenv.main.load_dotenv = _no_dotenv

# 4. Block real HTTP through `requests` (LangSmith client transport). Subclass adapters (test fakes) override send.
import requests.adapters  # noqa: E402

REAL_HTTP_ATTEMPTS: list = []
_REAL_SEND = requests.adapters.HTTPAdapter.send


def _blocked_send(self, request, *args, **kwargs):
    REAL_HTTP_ATTEMPTS.append(request.url.split("?", 1)[0].split("/")[2])  # host only
    raise requests.exceptions.ConnectionError("real HTTP blocked in tests")


requests.adapters.HTTPAdapter.send = _blocked_send


def _clear_langsmith_env_cache():
    try:
        from langsmith import utils as ls_utils
    except ImportError:  # pragma: no cover - langsmith is pinned in requirements.txt
        return
    for name in ("get_env_var", "get_tracer_project"):
        fn = getattr(ls_utils, name, None)
        if hasattr(fn, "cache_clear"):
            fn.cache_clear()


_clear_langsmith_env_cache()


def _flush_tracers():
    try:
        from langchain_core.tracers.langchain import wait_for_all_tracers
        wait_for_all_tracers()
    except Exception:  # pragma: no cover - flushing is best effort; attempts are still recorded
        pass


@pytest.fixture(autouse=True)
def no_env_pollution():
    """Set up before monkeypatch, so its teardown runs after every monkeypatch is undone: the sensitive keys must
    be absent again and tracing still forced off."""
    yield
    leaked = sorted(k for k in REMOVED if k in os.environ)
    wrong = sorted(k for k, v in FORCED.items() if os.environ.get(k) != v)
    assert not leaked and not wrong, f"environment polluted: present={leaked} changed={wrong}"


@pytest.fixture(autouse=True)
def offline_isolation(no_env_pollution, monkeypatch):
    # 5. No real PostgreSQL connection from any test (libpq bypasses the Python socket guards).
    try:
        import psycopg

        def _no_db(*a, **k):
            raise AssertionError("real database connection attempted")
        monkeypatch.setattr(psycopg, "connect", _no_db)
    except ImportError:  # pragma: no cover
        pass
    _clear_langsmith_env_cache()
    attempts_before = len(REAL_HTTP_ATTEMPTS)
    from langsmith import tracing_context
    with tracing_context(enabled=False):
        yield
    _flush_tracers()
    _clear_langsmith_env_cache()
    new = REAL_HTTP_ATTEMPTS[attempts_before:]
    assert not new, f"real HTTP attempted during test: {sorted(set(new))}"


def pytest_unconfigure(config):
    requests.adapters.HTTPAdapter.send = _REAL_SEND
    os.environ.clear()
    os.environ.update(_ORIGINAL_ENV)
