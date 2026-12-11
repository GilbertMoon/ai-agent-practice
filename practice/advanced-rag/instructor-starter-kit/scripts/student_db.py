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


def db_backend() -> str:
    raw = (os.getenv("RAG_DB_BACKEND") or "").strip().lower()
    if raw in ("", "rest"):
        return "rest"
    if raw == "postgres":
        return "postgres"
    raise ValueError("RAG_DB_BACKEND must be rest or postgres")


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
    if role != schema + "_user":
        raise ValueError("DB_USER and DB_SCHEMA mismatch")
    if os.environ["DB_SSLMODE"] not in TLS_MODES:
        raise ValueError("TLS is required")
    try:
        port = int(os.environ["DB_PORT"])
    except ValueError:
        raise ValueError("Invalid DB_PORT") from None
    return {"host": os.environ["DB_HOST"], "port": port, "dbname": os.environ["DB_NAME"], "user": login,
            "password": os.environ["DB_PASSWORD"], "sslmode": os.environ["DB_SSLMODE"], "role": role, "schema": schema}


def connect_student_db(*, connect=None):
    """Connect with the student's own role and verify account, schema and privileges without writing.

    `connect` defaults to psycopg.connect (looked up at call time, so tests can inject a fake connection).
    Returns (connection, schema); the caller closes the connection."""
    from psycopg import sql

    cfg = personal_settings()  # all static checks happen before any connection attempt
    if connect is None:
        import psycopg
        connect = psycopg.connect
    conn = connect(host=cfg["host"], port=cfg["port"], dbname=cfg["dbname"], user=cfg["user"],
                   password=cfg["password"], sslmode=cfg["sslmode"], connect_timeout=CONNECT_TIMEOUT_S)
    role, schema = cfg["role"], cfg["schema"]
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT current_user, session_user, current_schema()")
            if tuple(cur.fetchone() or ()) != (role, role, schema):
                raise PermissionError("Actual DB role or schema mismatch")
            cur.execute(
                "SELECT has_schema_privilege(current_user, 'extensions', 'USAGE'), "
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
        "VALUES (%s, %s, %s, %s, %s::extensions.vector) "
        "ON CONFLICT (id) DO UPDATE SET source = EXCLUDED.source, page = EXCLUDED.page, "
        "content = EXCLUDED.content, embedding = EXCLUDED.embedding"
    ).format(sql.Identifier(schema))
    values = [(r["id"], r["source"], r["page"], r["content"], json.dumps(r["embedding"], allow_nan=False))
              for r in batch]
    with conn.transaction():
        with conn.cursor() as cur:
            cur.executemany(statement, values)
