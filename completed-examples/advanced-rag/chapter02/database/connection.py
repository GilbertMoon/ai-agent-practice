"""개인 Supabase PostgreSQL 연결과 계정·스키마 격리 검증.

Chapter 01 personal_schema_rag_lab.md A2 규칙을 따른다.
- 접속 정보는 서버 환경변수(DB_HOST, DB_PORT, DB_NAME, DB_USER, DB_PASSWORD, DB_SSLMODE, DB_SCHEMA)에서만 읽는다.
- 접속 직후 current_user / session_user / current_schema()가 승인된 개인 계정·스키마와 같은지 확인한다.
- public, extensions, 다른 사람 스키마로는 절대 fallback 하지 않는다.
- 비밀번호·연결 문자열은 예외 메시지나 로그에 넣지 않는다.
"""
import os
import re
from dataclasses import dataclass

import psycopg
from psycopg import sql

DB_CONNECT_TIMEOUT_S = 10
DB_STATEMENT_TIMEOUT_MS = 15000
REQUIRED_ENV = ("DB_HOST", "DB_PORT", "DB_NAME", "DB_USER", "DB_PASSWORD", "DB_SSLMODE", "DB_SCHEMA")
SCHEMA_PATTERN = re.compile(r"^ax2_[a-z0-9_]+$")
FORBIDDEN_SCHEMAS = {"public", "extensions", "auth", "storage", "pg_catalog", "information_schema"}


class DatabaseGateError(Exception):
    """DB 설정·계정·스키마 검증 실패. 메시지에는 비밀정보를 넣지 않는다."""


@dataclass(frozen=True)
class DbSettings:
    host: str
    port: int
    dbname: str
    user: str          # 접속용 계정 (pooler 접미사 .project-ref 포함 가능)
    password: str
    sslmode: str
    schema: str

    @property
    def role(self) -> str:
        """서버가 보고하는 current_user와 비교할 계정명 (pooler 접미사 제거)."""
        return self.user.split(".")[0]


def load_db_settings() -> DbSettings:
    """환경변수를 읽고 형식을 검증한다. DB 접속이나 외부 호출은 하지 않는다."""
    missing = [k for k in REQUIRED_ENV if not os.getenv(k, "").strip()]
    if missing:
        raise DatabaseGateError(f"missing DB settings: {', '.join(missing)}")
    schema = os.environ["DB_SCHEMA"].strip()
    if schema in FORBIDDEN_SCHEMAS or not SCHEMA_PATTERN.match(schema):
        raise DatabaseGateError("DB_SCHEMA is not an approved personal schema")
    user = os.environ["DB_USER"].strip()
    role = user.split(".")[0]
    if not (role.endswith("_user") and role[: -len("_user")] == schema):
        raise DatabaseGateError("DB_USER does not match DB_SCHEMA (expected <schema>_user)")
    if os.environ["DB_SSLMODE"].strip() not in ("require", "verify-ca", "verify-full"):
        raise DatabaseGateError("DB_SSLMODE must enforce TLS")
    try:
        port = int(os.environ["DB_PORT"])
    except ValueError as exc:
        raise DatabaseGateError("DB_PORT must be an integer") from exc
    return DbSettings(host=os.environ["DB_HOST"].strip(), port=port, dbname=os.environ["DB_NAME"].strip(),
                      user=user, password=os.environ["DB_PASSWORD"], sslmode=os.environ["DB_SSLMODE"].strip(),
                      schema=schema)


def connect(settings: DbSettings, read_only: bool = True) -> psycopg.Connection:
    """개인 계정으로 접속하고 실제 신원을 확인한 연결을 돌려준다(자동 재시도 없음).

    Chapter 02의 질의응답 경로는 검색만 하므로 기본값은 읽기 전용 트랜잭션이다.
    """
    conn = psycopg.connect(host=settings.host, port=settings.port, dbname=settings.dbname, user=settings.user,
                           password=settings.password, sslmode=settings.sslmode,
                           connect_timeout=DB_CONNECT_TIMEOUT_S)
    try:
        conn.read_only = read_only  # 첫 쿼리 전에 설정해야 한다
        verify_identity(conn, settings)
        with conn.cursor() as cur:
            cur.execute(sql.SQL("SET LOCAL statement_timeout = {}").format(sql.Literal(DB_STATEMENT_TIMEOUT_MS)))
        return conn
    except Exception:
        conn.close()
        raise


def verify_identity(conn: psycopg.Connection, settings: DbSettings) -> None:
    """current_user / session_user / current_schema()가 승인된 개인 값과 같은지 확인한다."""
    with conn.cursor() as cur:
        cur.execute("SELECT current_user, session_user, current_schema()")
        current_user, session_user, current_schema = cur.fetchone()
    if (current_user, session_user) != (settings.role, settings.role):
        raise DatabaseGateError("DB account mismatch")
    if current_schema != settings.schema:
        raise DatabaseGateError("DB schema mismatch")


def schema_object(settings: DbSettings, name: str) -> sql.Identifier:
    """승인된 개인 스키마로 한정한 객체 이름. 사용자 입력을 객체 이름으로 쓰지 않는다."""
    if name not in ("poc_chunks", "poc_match_chunks"):
        raise DatabaseGateError("unapproved database object")
    return sql.Identifier(settings.schema, name)


def mask(value: str) -> str:
    """보고서·로그용 마스킹: 앞 4글자만 남긴다."""
    return value[:4] + "***" if value else ""
