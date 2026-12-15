"""DB 준비: (없으면) 데이터베이스 생성 → pgvector 확장·스키마 마이그레이션 → 합성 프로필 적재.

    python -m app.cli.prepare_db                      # 메인 DB(SS01_DATABASE_URL) — 1교시 Live 색인이 들어갈 곳
    python -m app.cli.prepare_db --fixture-corpus     # 격리 DB(오프라인 데모·자동 검사)에 합성 교육용 코퍼스 적재

격리 DB 이름은 SS01_DATABASE_SUFFIX(_offline, _test)로 정한다(scripts가 설정). 합성 코퍼스는 메인 DB에는 넣지 않는다.
비밀번호는 출력하지 않는다.
"""
from __future__ import annotations

import argparse
import json
import sys

import psycopg
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict, make_conninfo

from app import db, seed
from app.config import DATA_DIR, get_settings

FIXTURE_CORPUS = DATA_DIR / "fixtures" / "offline_corpus.json"
# 문서 필터 검색이 SET hnsw.iterative_scan(retrieval.py)을 쓰므로 pgvector 0.8 이상이 필요하다.
MIN_PGVECTOR = (0, 8)


def pgvector_ok(version: str | None) -> bool:
    """pgvector 확장 버전 문자열(예: '0.8.0', '1.0.0')이 MIN_PGVECTOR 이상인지."""
    try:
        parts = tuple(int(x) for x in (version or "").split(".")[:2])
    except ValueError:
        return False
    return len(parts) == 2 and parts >= MIN_PGVECTOR


def db_name(url: str) -> str:
    return conninfo_to_dict(url).get("dbname") or ""


class DatabaseSetupError(Exception):
    """DB 준비 실패를 원인별로 나눈다. kind: server_unreachable · auth_or_access · create_denied."""

    def __init__(self, kind: str, database: str, detail: str = ""):
        super().__init__(f"{kind}: {database}")
        self.kind, self.database, self.detail = kind, database, detail


def _server_reachable(url: str, timeout: float = 3.0) -> bool:
    """호스트·포트에 TCP로 닿는지만 본다(서버 꺼짐과 인증 실패를 구분하는 데 쓴다). 소켓 경로·여러 호스트면 True로 둔다."""
    import socket
    info = conninfo_to_dict(url)
    host, port = info.get("host") or "localhost", int(info.get("port") or 5432)
    if host.startswith("/") or "," in host:
        return True
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def ensure_database(url: str) -> bool:
    """대상 데이터베이스가 없으면 만든다(같은 서버의 관리용 DB로 접속해 CREATE DATABASE). 만들었으면 True.

    'DB 없음'은 오류 문구가 아니라 pg_database 조회로 판정한다. 접속 시작 단계의 오류에는 SQLSTATE가 없고
    문구는 서버 로캘을 따른다(한국어 Windows 설치 기본값 lc_messages=Korean_Korea.949는 CP949로 보내 UTF-8
    클라이언트에서 깨진다). 그래서 문자열 비교로는 판정할 수 없다.
    - 서버에 닿지 않음 → DatabaseSetupError("server_unreachable")
    - 서버는 켜져 있지만 관리용 DB에도 접속 못함(비밀번호·사용자·pg_hba) → DatabaseSetupError("auth_or_access")
    - DB가 이미 있는데 접속 실패(CONNECT 권한 등) → DatabaseSetupError("auth_or_access")
    - DB가 없고 CREATEDB 권한이 없음(SQLSTATE 42501) → DatabaseSetupError("create_denied")
    이미 있는 DB와 그 안의 데이터는 건드리지 않는다(두 번째 실행은 False를 돌려준다).
    """
    name = db_name(url)
    try:
        with psycopg.connect(url, connect_timeout=5):
            return False
    except psycopg.OperationalError as exc:
        original = exc
    last: psycopg.OperationalError = original
    for admin_db in ("postgres", "template1"):
        try:
            c = psycopg.connect(make_conninfo(url, dbname=admin_db), autocommit=True, connect_timeout=5)
        except psycopg.OperationalError as exc:
            last = exc
            continue
        with c:
            if c.execute("SELECT 1 FROM pg_database WHERE datname = %s", (name,)).fetchone():
                raise DatabaseSetupError("auth_or_access", name, str(original)) from original
            try:
                c.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
            except psycopg.errors.InsufficientPrivilege as exc:
                raise DatabaseSetupError("create_denied", name, exc.sqlstate or "") from exc
            except psycopg.errors.DuplicateDatabase:     # 동시에 다른 창이 먼저 만든 경우
                return False
        return True
    kind = "server_unreachable" if not _server_reachable(url) else "auth_or_access"
    raise DatabaseSetupError(kind, name, str(last)) from last


def load_fixture_corpus(force: bool = False) -> dict:
    """합성 교육용 코퍼스(data/fixtures/offline_corpus.json)를 현재 DB에 넣는다. 활성 청크가 이미 있으면 건너뛴다."""
    n = db.fetch_one("SELECT count(*) AS n FROM chunks WHERE retired_at IS NULL")["n"]
    if n and not force:
        return {"loaded": False, "active_chunks": n}
    data = json.loads(FIXTURE_CORPUS.read_text(encoding="utf-8"))
    from app.indexing.chunker import content_hash
    with db.transaction() as c:
        for d in data["documents"]:
            c.execute("""INSERT INTO documents (document_id, title, publisher, category, source_url, status)
                         VALUES (%s,%s,%s,%s,%s,'INDEXED') ON CONFLICT (document_id) DO NOTHING""",
                      (d["document_id"], d["title"], d["publisher"], d["category"], d["source_url"]))
        for ch in data["chunks"]:
            c.execute("""INSERT INTO chunks (chunk_id, document_id, page, ordinal, content, content_hash, embedding,
                                             embedding_model) VALUES (%s,%s,%s,%s,%s,%s,NULL,'none')
                         ON CONFLICT (chunk_id) DO NOTHING""",
                      (ch["chunk_id"], ch["document_id"], ch["page"], ch["ordinal"], ch["content"],
                       content_hash(ch["content"])))
    n = db.fetch_one("SELECT count(*) AS n FROM chunks WHERE retired_at IS NULL")["n"]
    return {"loaded": True, "active_chunks": n}


SETUP_FAIL = {
    "server_unreachable": "INIT-DB: FAIL — DB 서버에 닿지 않습니다. 옵션 A는 Windows 서비스 'postgresql-x64-버전'이 실행 중인지, "
                          "옵션 B는 'docker compose up -d db'를 실행했는지, .env의 SS01_DATABASE_URL 호스트·포트가 맞는지 확인하세요.",
    "auth_or_access": "INIT-DB: FAIL — DB 서버는 켜져 있지만 접속이 거부됐습니다(DB {db}). .env의 SS01_DATABASE_URL 사용자·비밀번호가 "
                      "PostgreSQL 설치 때 정한 값과 같은지 확인하세요. 비밀번호에 @ : / # 같은 문자가 있으면 URL 인코딩이 필요합니다.",
    "create_denied": "INIT-DB: FAIL — DB {db}가 없고, 이 계정에는 DB를 만들 권한(CREATEDB)이 없습니다. 관리자(postgres) 계정으로 "
                     "psql에서 'CREATE DATABASE {db};'를 실행하거나 'ALTER ROLE 사용자 CREATEDB;'로 권한을 받은 뒤 다시 실행하세요.",
}


def prepare(fixture_corpus: bool = False) -> dict:
    s = get_settings()
    if not s.database_url:
        raise SystemExit("INIT-DB: FAIL — SS01_DATABASE_URL이 없습니다. .env를 확인하세요(scripts\\setup.ps1이 만든다).")
    name = db_name(s.database_url)
    if fixture_corpus and not any(name.endswith(x) for x in ("_offline", "_test")):
        raise SystemExit(f"INIT-DB: FAIL — 합성 코퍼스는 격리 DB(_offline/_test)에만 넣습니다. 현재 DB: {name}")
    created = ensure_database(s.database_url)
    migrations = db.migrate()
    seeded = seed.seed()
    info = db.fetch_one("""SELECT (SELECT extversion FROM pg_extension WHERE extname='vector') AS pgvector,
                                  (SELECT count(*) FROM chunks WHERE retired_at IS NULL) AS active_chunks,
                                  (SELECT count(embedding) FROM chunks) AS with_embedding""")
    out = {"database": name, "created": created, "migrations": migrations, "seed": seeded, **info}
    if fixture_corpus:
        out["fixture_corpus"] = load_fixture_corpus()
        out["active_chunks"] = out["fixture_corpus"]["active_chunks"]
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--fixture-corpus", action="store_true", help="격리 DB에 합성 교육용 코퍼스 적재")
    a = ap.parse_args()
    try:
        out = prepare(a.fixture_corpus)
    except DatabaseSetupError as exc:
        print(SETUP_FAIL[exc.kind].format(db=exc.database))
        return 1
    except psycopg.OperationalError as exc:
        print(f"INIT-DB: FAIL — DB에 연결할 수 없습니다({type(exc).__name__}). DB 서버가 실행 중인지, .env의 "
              "SS01_DATABASE_URL(호스트·포트·사용자·비밀번호)이 맞는지 확인하세요.")
        return 1
    except psycopg.Error as exc:
        msg = str(exc)
        # 권한 오류를 먼저 본다('permission denied to create extension "vector"'를 미설치로 잘못 안내하지 않게).
        if "vector" in msg and "permission denied" not in msg and "권한" not in msg and (
                "extension" in msg or "control file" in msg or "확장" in msg):
            print("INIT-DB: FAIL — pgvector 확장이 설치되지 않은 PostgreSQL입니다. 옵션 B(Docker pgvector)를 쓰거나 pgvector를 설치하세요.")
        elif "permission denied" in msg or "권한" in msg:
            print(f"INIT-DB: FAIL — 권한 부족({type(exc).__name__}). DB 생성(CREATEDB)·확장 생성 권한이 있는 계정을 쓰거나, "
                  "관리자가 DB와 vector 확장을 먼저 만들어 주세요.")
        else:
            print(f"INIT-DB: FAIL — {type(exc).__name__}: {msg.splitlines()[0] if msg else ''}")
        return 1
    finally:
        db.close_pool()
    print(json.dumps(out, ensure_ascii=False, indent=1, default=str))
    if not pgvector_ok(out["pgvector"]):
        print(f"INIT-DB: FAIL — pgvector {out['pgvector']}은 너무 낮습니다. 0.8 이상이 필요합니다(문서 필터 검색의 "
              "hnsw.iterative_scan). 옵션 A는 pgvector를 0.8 이상으로 올린 뒤 DB에서 'ALTER EXTENSION vector UPDATE;'를 "
              "실행하고, 어렵다면 옵션 B(Docker)를 쓰세요.")
        return 1
    print(f"INIT-DB: PASS — DB {out['database']} (pgvector {out['pgvector']}), 활성 청크 {out['active_chunks']}개, "
          f"프로필 {out['seed']['profiles']}명")
    return 0


if __name__ == "__main__":
    sys.exit(main())
