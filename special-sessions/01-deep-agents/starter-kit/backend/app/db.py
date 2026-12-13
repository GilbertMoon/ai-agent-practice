"""PostgreSQL 연결 관리. 모든 질의는 매개변수화(%s)만 사용한다. 사용자 입력으로 SQL 문자열을 만들지 않는다."""
from __future__ import annotations

from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

import psycopg
from pgvector.psycopg import register_vector
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from psycopg_pool import ConnectionPool

from app.config import BACKEND_ROOT, get_settings

MIGRATIONS = BACKEND_ROOT / "migrations"
_pool: ConnectionPool | None = None


def _configure(conn: psycopg.Connection) -> None:
    register_vector(conn)


def pool() -> ConnectionPool:
    global _pool
    if _pool is None:
        s = get_settings()
        _pool = ConnectionPool(s.database_url, min_size=1, max_size=10, open=True, configure=_configure,
                               kwargs={"options": f"-c search_path={s.schema},public", "row_factory": dict_row,
                                       "autocommit": True})
    return _pool


def close_pool() -> None:
    global _pool
    if _pool is not None:
        _pool.close()
        _pool = None


@contextmanager
def connection() -> Iterator[psycopg.Connection]:
    with pool().connection() as conn:
        yield conn


@contextmanager
def transaction() -> Iterator[psycopg.Connection]:
    with pool().connection() as conn:
        with conn.transaction():
            yield conn


def fetch_one(sql: str, params: tuple | dict = ()) -> dict | None:
    with connection() as c:
        return c.execute(sql, params).fetchone()


def fetch_all(sql: str, params: tuple | dict = ()) -> list[dict]:
    with connection() as c:
        return c.execute(sql, params).fetchall()


def execute(sql: str, params: tuple | dict = ()) -> int:
    with connection() as c:
        return c.execute(sql, params).rowcount


def json_param(value: Any) -> Jsonb:
    return Jsonb(value)


def migrate() -> list[str]:
    """migrations/*.sql을 순서대로 적용한다(모두 IF NOT EXISTS, 반복 실행 안전)."""
    applied = []
    s = get_settings()
    with psycopg.connect(s.database_url, autocommit=True) as c:
        for f in sorted(Path(MIGRATIONS).glob("*.sql")):
            c.execute(f.read_text(encoding="utf-8"))
            applied.append(f.name)
    return applied
