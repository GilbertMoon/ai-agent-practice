"""Live 실행 전 색인 준비 상태 검사(모델 호출 없음, 비용 0).

Live 검색(ask·이벤트 재생·Single-call 비교·API 이벤트 수신)은 1교시 색인이 끝나 있어야 의미가 있다.
색인이 비어 있는데 Live Agent를 돌리면 모델 호출 비용만 쓰고 '근거 없음(HOLD)'으로 끝난다.
그래서 실행 전에 아래 순서로 원인을 하나로 좁혀 알려 준다.

    DB_UNREACHABLE    DB 연결 실패(서버 꺼짐·주소 오류)
    PGVECTOR_MISSING  pgvector 확장 없음
    SCHEMA_MISSING    SafetyMate 테이블 없음(init-db 전)
    NO_DOCUMENTS      색인된 문서 0개(원문 받기·색인 전)
    NO_CHUNKS         청크 0개
    NO_EMBEDDINGS     청크는 있으나 유효한 임베딩 0개
    READY             색인 완료(이후 특정 질문의 검색 결과 0건은 '관련 근거 없음'이며 색인 문제와 다르다)
"""
from __future__ import annotations

FIX_INDEX = ".\\scripts\\fetch-corpus.ps1 -Sample → .\\scripts\\index-corpus.ps1 -Sample 순서로"
HINTS = {
    "DB_UNREACHABLE": "DB에 연결할 수 없습니다. Docker Desktop(또는 PostgreSQL 서비스)이 켜져 있는지 보고 "
                      ".\\scripts\\check-env.ps1 의 'DB 연결' 줄을 확인하세요.",
    "PGVECTOR_MISSING": "pgvector 확장이 없습니다. .\\scripts\\init-db.ps1 을 실행하세요.",
    "SCHEMA_MISSING": "SafetyMate 테이블이 없습니다. .\\scripts\\init-db.ps1 을 실행하세요.",
    "NO_DOCUMENTS": f"색인된 문서가 0개입니다(1교시 색인 전). {FIX_INDEX} 실행하세요.",
    "NO_CHUNKS": f"청크가 0개입니다. {FIX_INDEX} 실행하세요.",
    "NO_EMBEDDINGS": "청크는 있지만 임베딩이 0개입니다. .\\scripts\\index-corpus.ps1 -Sample 을 다시 실행하세요"
                     "(이미 임베딩된 청크는 다시 호출하지 않습니다).",
    "READY": "색인 준비됨.",
}


def index_status() -> dict:
    """{'ready': bool, 'code': ..., 'message': ..., 'documents': n, 'chunks': n, 'embeddings': n}"""
    import psycopg

    from app import db
    counts = {"documents": 0, "chunks": 0, "embeddings": 0}

    def out(code: str) -> dict:
        return {"ready": code == "READY", "code": code, "message": HINTS[code], **counts}

    try:
        row = db.fetch_one("""SELECT (SELECT extversion FROM pg_extension WHERE extname='vector') AS pgvector,
                                     to_regclass('chunks') IS NOT NULL AND to_regclass('documents') IS NOT NULL AS schema_ok""")
    except psycopg.Error:
        return out("DB_UNREACHABLE")
    if not row["pgvector"]:
        return out("PGVECTOR_MISSING")
    if not row["schema_ok"]:
        return out("SCHEMA_MISSING")
    c = db.fetch_one("""SELECT (SELECT count(*) FROM documents WHERE status='INDEXED') AS documents,
                               (SELECT count(*) FROM chunks WHERE retired_at IS NULL) AS chunks,
                               (SELECT count(embedding) FROM chunks WHERE retired_at IS NULL) AS embeddings""")
    counts.update({k: int(c[k]) for k in counts})
    if not counts["documents"]:
        return out("NO_DOCUMENTS")
    if not counts["chunks"]:
        return out("NO_CHUNKS")
    if not counts["embeddings"]:
        return out("NO_EMBEDDINGS")
    return out("READY")


def describe(st: dict) -> str:
    return (f"{st['code']} (문서 {st['documents']} · 청크 {st['chunks']} · 임베딩 {st['embeddings']}) — {st['message']}")
