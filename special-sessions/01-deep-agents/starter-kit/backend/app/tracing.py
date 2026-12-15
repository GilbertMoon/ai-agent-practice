"""(선택 확장) 단독 검색(S1-6) 추적과 품질 기록용 측정값.

- 추적 이름: ss01_retrieval (LangSmith run_type=retriever). LANGSMITH 추적이 꺼져 있으면 그냥 실행한다(결과 동일).
- 같은 검색 SQL(search_sql)과 결과 정리(to_evidence)를 쓰므로 터미널 결과와 Trace의 순서·점수가 같다.
- 질의 임베딩 시간과 DB 검색 시간을 따로 잰다. 관련도 하한(MIN_SCORE) 미만으로 버려진 후보도 기록에 남긴다
  (근거 누락 원인 분석: 추출 누락 / 분할 문제 / 순위 문제 구분).
- Trace에는 공개 문서 발췌(300자)와 질의만 보낸다. 키·DB 주소·개인정보는 보내지 않는다.

점수: score = 1 - cosine_distance(높을수록 비슷함), 정렬 = 거리 오름차순. 점수는 '정답 확률'이 아니다.
"""
from __future__ import annotations

import time
from typing import Any

from app import db
from app.config import get_settings
from app.indexing.chunker import CHUNK_CHARS, OVERLAP_CHARS
from app.retrieval import MAX_K, Evidence, Retriever, search_sql, to_evidence

SCORE_NAME = "score = 1 - cosine_distance (높을수록 유사, 거리 오름차순 정렬)"
TRACE_TEXT_CHARS = 300


def _docs_version(doc_ids: list[str]) -> dict[str, str]:
    if not doc_ids:
        return {}
    rows = db.fetch_all("SELECT document_id, version, sha256 FROM documents WHERE document_id = ANY(%s)", (doc_ids,))
    return {r["document_id"]: f"{r['version']}·{(r['sha256'] or '')[:8]}" for r in rows}


def _search_measured(retriever: Retriever, query: str, k: int) -> tuple[list[Evidence], dict]:
    query = (query or "").strip()
    k = max(1, min(int(k), MAX_K))
    if not query:                                   # 빈 질의는 임베딩 호출 없이 '근거 없음'
        return [], {"embed_ms": 0.0, "db_ms": 0.0, "candidates": []}
    t0 = time.perf_counter()
    vec = retriever.embedder.embed_query(query[:2000])
    t1 = time.perf_counter()
    with db.connection() as c:
        rows = c.execute(search_sql(), {"q": vec, "k": k, "documents": None}).fetchall()      # TODO 1-5a
    t2 = time.perf_counter()
    hits = to_evidence(rows, retriever.min_score)                                              # TODO 1-5b
    kept = {h.chunk_id for h in hits}
    candidates = [{"rank": i, "document_id": r["document_id"], "page": r["page"], "chunk_id": r["chunk_id"],
                   "score": round(float(r["score"]), 4), "above_min_score": r["chunk_id"] in kept}
                  for i, r in enumerate(rows, 1)]
    return hits, {"embed_ms": round((t1 - t0) * 1000, 1), "db_ms": round((t2 - t1) * 1000, 1), "candidates": candidates}


def traced_search(query: str, k: int = 5, question_id: str | None = None,
                  retriever: Retriever | None = None, flush: bool = False) -> tuple[list[Evidence], dict]:
    """단독 검색 + 기록값. 반환: (근거 목록, 기록 dict). 추적이 켜져 있으면 ss01_retrieval Trace를 남긴다.

    langsmith는 os.environ만 읽는다. .env에만 키가 있으면 호출하는 쪽이 먼저 configure_tracing_env()를 불러야
    실제로 전송된다(#320). trace_id가 None이면 Trace가 만들어지지 않은 것이다.
    flush=True(짧은 CLI): 끝나기 전에 전송 대기열을 비운다.
    """
    s = get_settings()
    retriever = retriever or Retriever()
    meta = {"question_id": question_id or "N/A", "embedding_model": getattr(retriever.embedder, "model", s.embedding_model),
            "chunk_chars": CHUNK_CHARS, "overlap_chars": OVERLAP_CHARS, "top_k": k, "min_score": retriever.min_score,
            "score": SCORE_NAME}
    holder: dict[str, Any] = {}
    st = getattr(retriever.embedder, "stats", None)
    before = (st.calls, st.prompt_tokens) if st else (0, 0)

    def run(query: str) -> list[dict]:
        hits, m = _search_measured(retriever, query, k)
        holder["hits"], holder["measure"] = hits, m
        # LangSmith retriever 형식(page_content + metadata). 공개 문서 발췌만 보낸다.
        return [{"type": "Document", "page_content": h.text[:TRACE_TEXT_CHARS],
                 "metadata": {"rank": i, "chunk_id": h.chunk_id, "document_id": h.document_id, "page": h.page,
                              "score": h.score}} for i, h in enumerate(hits, 1)]

    trace_id = None
    client = None
    if s.langsmith_tracing:
        from langsmith import get_current_run_tree, traceable

        def wrapped(query: str) -> list[dict]:
            nonlocal trace_id, client
            rt = get_current_run_tree()
            trace_id = str(rt.trace_id) if rt else None
            client = rt.client if rt else None
            return run(query)
        traceable(name="ss01_retrieval", run_type="retriever", metadata=meta,
                  tags=["ss01", "retrieval", "S1-6"])(wrapped)(query)
        if flush and client is not None:
            try:
                client.flush()
            except Exception:                     # 전송 실패가 검색 결과를 막지 않는다(결과·기록 파일은 그대로)
                pass
    else:
        run(query)
    hits, m = holder["hits"], holder["measure"]
    usage = {"embedding_calls": (st.calls - before[0]) if st else None,
             "embedding_tokens": (st.prompt_tokens - before[1]) if st else None}
    record = {**meta, "query": query, "embed_ms": m["embed_ms"], "db_ms": m["db_ms"], "usage": usage,
              "document_versions": _docs_version(sorted({c["document_id"] for c in m["candidates"]})),
              "top3": m["candidates"][:3], "candidates": m["candidates"],
              "langsmith": {"enabled": s.langsmith_tracing, "project": s.langsmith_project if s.langsmith_tracing else None,
                            "run_name": "ss01_retrieval", "trace_id": trace_id}}
    return hits, record


def first_hit_rank(record: dict, expected: list[dict]) -> int | None:
    """기대 근거(문서·쪽 기준)가 처음 나타난 순위. 청크 ID가 바뀌어도 비교할 수 있게 문서·쪽으로 판정한다."""
    want = {(e["document_id"], int(e["page"])) for e in expected}
    for c in record["candidates"]:
        if c["above_min_score"] and (c["document_id"], int(c["page"])) in want:
            return c["rank"]
    return None
