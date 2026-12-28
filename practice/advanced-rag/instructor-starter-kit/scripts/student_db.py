"""Personal PostgreSQL backend (Chapter 01 personal Supabase account + schema isolation), opt-in.

RAG_DB_BACKEND selects the database path for ingestion and LIVE retrieval:
  rest (default, also when unset)  Supabase REST/RPC with the project key: the approved Gate B/C contract, unchanged.
  postgres                         the student's own DB role over psycopg: never the service_role key, never public.
Any other value fails closed before any external call.

Isolation policy of the postgres path (all checked before any paid API call and before any write):
  * all of DB_HOST, DB_PORT, DB_NAME, DB_USER, DB_PASSWORD, DB_SSLMODE, DB_SCHEMA are required
  * DB_SCHEMA must match ax2_<lowercase name>, and the login role (DB_USER before the pooler '.') must be
    <DB_SCHEMA>_user
  * TLS is mandatory (require / verify-ca / verify-full)
  * after connecting, current_user, session_user and current_schema() must be exactly that role and schema
  * USAGE on the schema and on `extensions`, and SELECT/INSERT/UPDATE on <schema>.poc_chunks must be granted
  * the schema is always an explicit SQL identifier (no search_path fallback); values are bound parameters

Local development mode (only when DB_LOCAL_DEV=1 AND DB_HOST is 127.0.0.1 or localhost; anything else keeps the
policy above unchanged):
  * the `postgres` login and DB_SSLMODE=disable are also allowed; DB_SCHEMA must still match ax2_<name>
  * the connection is pinned to 127.0.0.1 (hostaddr), so PGHOSTADDR cannot redirect it
  * search_path is set to DB_SCHEMA, public, and then verified by the same current_schema() check
  * pgvector lives in `public` (public.vector) instead of `extensions`

PostgreSQL is not HTTP: callers keep HTTP request counters (db_http_requests) as None ("not measured") on this
path instead of reporting a fabricated 0 or 1.
"""
from __future__ import annotations

import json
import os
import re

PERSONAL_DB_KEYS = ("DB_HOST", "DB_PORT", "DB_NAME", "DB_USER", "DB_PASSWORD", "DB_SSLMODE", "DB_SCHEMA")
BACKENDS = ("rest", "postgres")
SCHEMA_RE = re.compile(r"ax2_[a-z0-9_]+")
TLS_MODES = ("require", "verify-ca", "verify-full")
CONNECT_TIMEOUT_S = 10
LOCAL_HOSTS = ("127.0.0.1", "localhost")
LOCAL_ROLE = "postgres"


def db_backend() -> str:
    raw = (os.getenv("RAG_DB_BACKEND") or "").strip().lower()
    if raw in ("", "rest"):
        return "rest"
    if raw == "postgres":
        return "postgres"
    raise ValueError("RAG_DB_BACKEND must be rest or postgres")


def local_dev_mode() -> bool:
    """True only with the explicit opt-in DB_LOCAL_DEV=1 and a loopback DB_HOST."""
    return os.environ.get("DB_LOCAL_DEV") == "1" and os.environ.get("DB_HOST") in LOCAL_HOSTS


def vector_schema() -> str:
    """Schema that holds pgvector. One of two fixed literals, so it is safe to place in SQL text."""
    return "public" if local_dev_mode() else "extensions"


def personal_settings() -> dict:
    """Validated personal DB settings (no connection). Raises ValueError naming keys only, never values."""
    missing = [k for k in PERSONAL_DB_KEYS if not os.environ.get(k)]
    if missing:
        raise ValueError("Missing DB settings: " + ", ".join(missing))
    schema = os.environ["DB_SCHEMA"]
    login = os.environ["DB_USER"]
    role = login.split(".", 1)[0]
    if not SCHEMA_RE.fullmatch(schema):
        raise ValueError("Invalid personal schema")
    local = local_dev_mode()
    if role != schema + "_user" and not (local and login == LOCAL_ROLE):
        raise ValueError("DB_USER and DB_SCHEMA mismatch")
    if os.environ["DB_SSLMODE"] not in TLS_MODES and not (local and os.environ["DB_SSLMODE"] == "disable"):
        raise ValueError("TLS is required")
    try:
        port = int(os.environ["DB_PORT"])
    except ValueError:
        raise ValueError("Invalid DB_PORT") from None
    return {"host": os.environ["DB_HOST"], "port": port, "dbname": os.environ["DB_NAME"], "user": login,
            "password": os.environ["DB_PASSWORD"], "sslmode": os.environ["DB_SSLMODE"], "role": role, "schema": schema,
            "local_dev": local}


def connect_student_db(*, connect=None):
    """Connect with the student's own role and verify account, schema and privileges without writing.

    `connect` defaults to psycopg.connect (looked up at call time, so tests can inject a fake connection).
    Returns (connection, schema); the caller closes the connection."""
    from psycopg import sql

    cfg = personal_settings()  # all static checks happen before any connection attempt
    if connect is None:
        import psycopg
        connect = psycopg.connect
    local = cfg["local_dev"]
    conn = connect(host=cfg["host"], port=cfg["port"], dbname=cfg["dbname"], user=cfg["user"],
                   password=cfg["password"], sslmode=cfg["sslmode"], connect_timeout=CONNECT_TIMEOUT_S,
                   **({"hostaddr": "127.0.0.1"} if local else {}))
    role, schema = cfg["role"], cfg["schema"]
    try:
        with conn.cursor() as cur:
            if local:  # the postgres login has no per-role search_path; the identity check below verifies the result
                cur.execute(sql.SQL("SET search_path TO {}, public").format(sql.Identifier(schema)))
            cur.execute("SELECT current_user, session_user, current_schema()")
            if tuple(cur.fetchone() or ()) != (role, role, schema):
                raise PermissionError("Actual DB role or schema mismatch")
            cur.execute(
                f"SELECT has_schema_privilege(current_user, '{vector_schema()}', 'USAGE'), "
                "has_schema_privilege(current_user, %s, 'USAGE')",
                (schema,),
            )
            if tuple(cur.fetchone() or ()) != (True, True):
                raise PermissionError("Required schema USAGE missing")
            cur.execute(
                "SELECT has_table_privilege(current_user, %s, 'SELECT'), "
                "has_table_privilege(current_user, %s, 'INSERT'), "
                "has_table_privilege(current_user, %s, 'UPDATE')",
                (f"{schema}.poc_chunks",) * 3,
            )
            if tuple(cur.fetchone() or ()) != (True, True, True):
                raise PermissionError("Required table privileges missing")
            # The real target table and its columns, without reading or writing any row.
            cur.execute(sql.SQL("SELECT id, source, page, content, embedding FROM {}.poc_chunks LIMIT 0")
                        .format(sql.Identifier(schema)))
        conn.commit()
        return conn, schema
    except BaseException:
        conn.close()
        raise


def store_student_batch(conn, schema: str, batch: list[dict]) -> None:
    """Upsert one batch into <schema>.poc_chunks in one transaction. Sent once; the caller never retries."""
    from psycopg import sql

    statement = sql.SQL(
        "INSERT INTO {}.poc_chunks (id, source, page, content, embedding) "
        f"VALUES (%s, %s, %s, %s, %s::{vector_schema()}.vector) "
        "ON CONFLICT (id) DO UPDATE SET source = EXCLUDED.source, page = EXCLUDED.page, "
        "content = EXCLUDED.content, embedding = EXCLUDED.embedding"
    ).format(sql.Identifier(schema))
    values = [(r["id"], r["source"], r["page"], r["content"], json.dumps(r["embedding"], allow_nan=False))
              for r in batch]
    with conn.transaction():
        with conn.cursor() as cur:
            cur.executemany(statement, values)
