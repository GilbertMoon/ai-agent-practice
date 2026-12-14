"""코퍼스 → chunks(pgvector) 인덱싱. 증분·멱등.

- 이미 같은 (document_id, content_hash)가 임베딩까지 저장돼 있으면 다시 임베딩하지 않는다(비용 0).
- 문서 내용이 바뀌면 그 문서의 청크를 새 내용으로 교체한다(같은 chunk_id는 Upsert, 사라진 청크는 삭제).
  사라진 청크가 과거 실행의 근거(evidence)로 참조되면 지우지 않고 retired_at을 찍어 검색에서 뺀다.
- 청크 순서가 바뀌어 같은 내용이 다른 chunk_id로 옮겨 가면, UNIQUE(document_id, content_hash) 충돌을
  막기 위해 기존 행을 먼저 정리한다.

    python -m app.indexing.indexer --sample          # 실습용 7개 문서(SAMPLE_DOCS) — 임베딩 API 호출(비용 발생)
    python -m app.indexing.indexer --all             # 내려받은 전체 코퍼스
"""
from __future__ import annotations

import argparse
import json
import sys
import time

from app import db
from app.config import get_settings
from app.indexing.chunker import Chunk, chunk_page
from app.indexing.corpus import SAMPLE_DOCS, load_manifest, sha256
from app.indexing.embedder import Embedder
from app.indexing.loader import load_pdf

# 청크 1개를 저장(Upsert)하는 SQL. 매개변수 8개의 순서:
#   chunk_id, document_id, page, ordinal, content(본문), content_hash, embedding(벡터), embedding_model
UPSERT_CHUNK_SQL = """
INSERT INTO chunks (chunk_id, document_id, page, ordinal, content, content_hash, embedding, embedding_model)
VALUES (%s,%s,%s,%s,%s,%s,%s,%s)
ON CONFLICT (chunk_id) DO UPDATE SET content=EXCLUDED.content, content_hash=EXCLUDED.content_hash,
  embedding=EXCLUDED.embedding, embedding_model=EXCLUDED.embedding_model, page=EXCLUDED.page,
  ordinal=EXCLUDED.ordinal, retired_at=NULL
"""


def store_chunks(conn, chunks: list[Chunk], vectors: list[list[float]], model_name: str) -> int:
    """청크와 같은 순서의 벡터 목록을 chunks 테이블에 저장하고, 저장한 개수를 반환한다.
    conn은 열린 트랜잭션(db.transaction())의 연결이다."""
#@@TODO 1-4
    # ─────────────────────────────────────────────────────────────────────────────
    # [TODO 1-4] 색인 저장: 청크 c와 벡터 v를 짝지어 UPSERT_CHUNK_SQL로 한 행씩 저장한다.
    #
    # 아래 raise 줄을 지우고 다음 코드를 쓴다(들여쓰기 4칸).
    #
    #     if len(chunks) != len(vectors):
    #         raise ValueError(f"청크 {len(chunks)}개와 벡터 {len(vectors)}개의 수가 다릅니다.")
    #     for c, v in zip(chunks, vectors):
    #         conn.execute(UPSERT_CHUNK_SQL,
    #                      (c.chunk_id, c.document_id, c.page, c.ordinal, c.text, c.content_hash, v, model_name))
    #     return len(chunks)
    #
    # 참고: v(파이썬 float 목록)는 pgvector 어댑터(db.py의 register_vector)가 vector(1536) 값으로 바꿔 준다.
    # 확인: .\scripts\check-step.ps1 -Step 1 -Todo 1-4
    # ─────────────────────────────────────────────────────────────────────────────
    raise NotImplementedError("[TODO 1-4] indexer.py의 store_chunks에서 청크와 벡터를 저장하세요.")
#@@SOLUTION
    # [TODO 1-4] 완료: 청크·벡터 짝을 Upsert(같은 chunk_id면 갱신)
    if len(chunks) != len(vectors):
        raise ValueError(f"청크 {len(chunks)}개와 벡터 {len(vectors)}개의 수가 다릅니다.")
    for c, v in zip(chunks, vectors):
        conn.execute(UPSERT_CHUNK_SQL,
                     (c.chunk_id, c.document_id, c.page, c.ordinal, c.text, c.content_hash, v, model_name))
    return len(chunks)
#@@END


def index_documents(doc_ids: list[str] | None, embedder: Embedder | None = None) -> dict:
    s = get_settings()
    embedder = embedder or Embedder()
    report = {"documents": [], "embedded_chunks": 0, "skipped_existing": 0, "deleted_stale": 0, "retired_stale": 0}
    t0 = time.perf_counter()
    for d in load_manifest()["documents"]:
        if doc_ids and d["document_id"] not in doc_ids:
            continue
        path = s.corpus_dir / d["filename"]
        base = (d["document_id"], d["title"], d["publisher"], d["category"], d["source_url"])
        if not path.exists():
            db.execute("""INSERT INTO documents (document_id, title, publisher, category, source_url, status)
                          VALUES (%s,%s,%s,%s,%s,'MISSING')
                          ON CONFLICT (document_id) DO UPDATE SET status='MISSING'""", base)
            report["documents"].append({"document_id": d["document_id"], "status": "MISSING"})
            continue
        loaded = load_pdf(d["document_id"], path)                       # TODO 1-1
        chunks = [c for p in loaded.pages for c in chunk_page(p)]       # TODO 1-2
        # 문서 내 동일 텍스트 청크는 1개만 남긴다(UNIQUE(document_id, content_hash)).
        seen, unique = set(), []
        for c in chunks:
            if c.content_hash not in seen:
                seen.add(c.content_hash)
                unique.append(c)
        status = "INDEXED" if unique else "NO_TEXT"
        db.execute("""INSERT INTO documents (document_id, title, publisher, category, source_url, sha256, pages_total, status)
                      VALUES (%s,%s,%s,%s,%s,%s,%s,%s)
                      ON CONFLICT (document_id) DO UPDATE SET title=EXCLUDED.title, category=EXCLUDED.category,
                        sha256=EXCLUDED.sha256, pages_total=EXCLUDED.pages_total, status=EXCLUDED.status,
                        indexed_at=now()""", (*base, sha256(path), loaded.pages_total, status))
        existing = {(r["chunk_id"], r["content_hash"]) for r in db.fetch_all(
            "SELECT chunk_id, content_hash FROM chunks WHERE document_id=%s AND embedding IS NOT NULL "
            "AND retired_at IS NULL", (d["document_id"],))}
        todo = [c for c in unique if (c.chunk_id, c.content_hash) not in existing]
        report["skipped_existing"] += len(unique) - len(todo)
        vectors = embedder.embed([c.text for c in todo]) if todo else []    # TODO 1-3 (임베딩 API)
        with db.transaction() as conn:
            keep_ids = [c.chunk_id for c in unique]
            # 기본 색인은 본문 청크(경로 A -cNN, 경로 B -lNN)를 관리한다. 경로 B로 바꿨던 문서도 다시 색인하면 경로 A로 돌아온다.
            # 선택 심화의 표 행(-tNNrNN)·그림(-fNN) 청크는 extras 명령이 관리하므로 여기서 지우거나 은퇴시키지 않는다.
            report["deleted_stale"] += conn.execute(
                """DELETE FROM chunks WHERE document_id=%s AND chunk_id ~ '-[cl][0-9]{2,}$' AND NOT (chunk_id = ANY(%s))
                   AND chunk_id NOT IN (SELECT chunk_id FROM evidence)""", (d["document_id"], keep_ids)).rowcount
            # 근거로 참조되어 지울 수 없는 사라진 청크: 검색에서 제외(은퇴)하고 content_hash에 표식을 붙인다.
            report["retired_stale"] += conn.execute(
                """UPDATE chunks SET retired_at = now(), embedding = NULL,
                     content_hash = CASE WHEN content_hash LIKE 'retired:%%' THEN content_hash
                                         ELSE 'retired:' || chunk_id || ':' || content_hash END
                   WHERE document_id=%s AND chunk_id ~ '-[cl][0-9]{2,}$' AND NOT (chunk_id = ANY(%s))
                     AND retired_at IS NULL""",
                (d["document_id"], keep_ids)).rowcount
            # 남는 chunk_id끼리 내용이 자리를 바꾼 경우: 새로 쓸 행과 content_hash가 겹치는 다른 행을 먼저 비운다.
            moved = [(c.chunk_id, c.content_hash) for c in todo]
            if moved:
                conn.execute("""UPDATE chunks SET content_hash = 'moving:' || chunk_id, embedding = NULL
                                WHERE document_id=%s AND (chunk_id, content_hash) IN
                                  (SELECT x.chunk_id, h FROM chunks x, unnest(%s::text[], %s::text[]) AS m(cid, h)
                                   WHERE x.document_id=%s AND x.content_hash = m.h AND x.chunk_id <> m.cid)""",
                             (d["document_id"], [m[0] for m in moved], [m[1] for m in moved], d["document_id"]))
            store_chunks(conn, todo, vectors, embedder.model)                # TODO 1-4
        report["embedded_chunks"] += len(todo)
        report["documents"].append({"document_id": d["document_id"], "status": status, "chunks": len(unique),
                                    "embedded": len(todo), "empty_pages": len(loaded.empty_pages),
                                    "pii_redactions": loaded.pii_hits})
    st = embedder.stats
    report["embedding"] = {"model": embedder.model, "dim": embedder.dim, "calls": st.calls, "inputs": st.inputs,
                           "outputs": st.outputs, "prompt_tokens": st.prompt_tokens, "retries": st.retries,
                           "invalid": st.invalid}
    report["elapsed_s"] = round(time.perf_counter() - t0, 2)
    report["db"] = db.fetch_one("""SELECT count(*) AS chunks, count(embedding) AS with_embedding,
                                    count(*) FILTER (WHERE embedding IS NULL AND retired_at IS NULL) AS missing_embedding,
                                    count(DISTINCT document_id) AS documents FROM chunks""")
    return report


def main() -> int:
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--sample", action="store_true", help="실습용 7개 문서")
    g.add_argument("--all", action="store_true", help="내려받은 전체 문서")
    g.add_argument("--ids", nargs="+")
    a = ap.parse_args()
    s = get_settings()
    if not s.openai_api_key or not s.embedding_model:
        print("INDEX: FAIL — OPENAI_API_KEY 또는 임베딩 모델 설정이 없습니다. 실제 임베딩 색인은 키가 필요합니다(.env 확인).")
        return 1
    db.migrate()
    ids = SAMPLE_DOCS if a.sample else (a.ids if a.ids else None)
    report = index_documents(ids)
    print(json.dumps(report, ensure_ascii=False, indent=1, default=str))
    missing = [d["document_id"] for d in report["documents"] if d["status"] == "MISSING"]
    ok = report["db"]["chunks"] > 0 and report["db"]["missing_embedding"] == 0 and not missing
    if missing:
        print(f"원문 PDF가 없는 문서: {', '.join(missing)} → .\\scripts\\fetch-corpus.ps1 를 먼저 실행하세요.")
    print(f"INDEX: {'PASS' if ok else 'FAIL'} — 청크 {report['db']['chunks']}개, 임베딩 {report['db']['with_embedding']}개, "
          f"이번에 임베딩 {report['embedded_chunks']}개(토큰 {report['embedding']['prompt_tokens']}), {report['elapsed_s']}초")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
