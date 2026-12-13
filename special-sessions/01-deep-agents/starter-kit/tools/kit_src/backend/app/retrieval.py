"""pgvector 검색: Query Embedding → cosine Top-K → Metadata Filter → 근거 구조화.

- 거리 함수 `<=>`(cosine distance) ↔ 인덱스 `vector_cosine_ops` 일치.
- score = 1 - cosine_distance. MIN_SCORE 미만은 근거로 쓰지 않는다(근거 없음 → 빈 결과, 호출 측은 HOLD로 처리).
- 검색된 문서 텍스트는 신뢰할 수 없는 데이터다. 결과에 `untrusted=True`를 붙이고, Agent 프롬프트에서 데이터로만 다루게 한다.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass

from app import db
from app.indexing.embedder import Embedder

MIN_SCORE = 0.45          # 검색 평가로 정한 하한: 무관 질의 6건 중 5건 제거, 관련 질의 hit 손실 0.
MAX_K = 10


@dataclass
class Evidence:
    chunk_id: str
    document_id: str
    title: str
    publisher: str
    category: str
    page: int
    score: float
    text: str
    source_url: str
    untrusted: bool = True

    def as_dict(self, max_chars: int | None = None) -> dict:
        d = asdict(self)
        if max_chars and len(d["text"]) > max_chars:
            d["text"] = d["text"][:max_chars] + " …"
        return d


class Retriever:
    def __init__(self, embedder: Embedder | None = None, min_score: float = MIN_SCORE):
        self.embedder = embedder or Embedder()
        self.min_score = min_score

    def search(self, query: str, k: int = 5, categories: list[str] | None = None,
               documents: list[str] | None = None) -> list[Evidence]:
        query = (query or "").strip()
        if not query:
            return []
        k = max(1, min(int(k), MAX_K))
        if categories:
            allowed = [r["document_id"] for r in db.fetch_all(
                "SELECT document_id FROM documents WHERE category = ANY(%s)", (categories,))]
            documents = [d for d in (documents or allowed) if d in allowed]
            if not documents:
                return []
        vec = self.embedder.embed_query(query[:2000])                 # 질의도 같은 모델로 임베딩
        with db.connection() as c:
            if documents:
                # 문서 필터가 있을 때 HNSW가 k개를 채울 때까지 더 탐색한다(pgvector 0.8 이상 설정).
                c.execute("SET hnsw.iterative_scan = relaxed_order")
            rows = c.execute(search_sql(), {"q": vec, "k": k, "documents": documents or None}).fetchall()
            if documents:
                c.execute("RESET hnsw.iterative_scan")
        return to_evidence(rows, self.min_score)


def search_sql() -> str:
    """pgvector 유사도 검색 SQL. 매개변수: %(q)s 질의 벡터, %(k)s 개수, %(documents)s 문서 ID 필터(없으면 NULL)."""
#@@TODO 1-5
    # ─────────────────────────────────────────────────────────────────────────────
    # [TODO 1-5a] 유사도 검색 SQL: 아래 raise 줄을 지우고 다음 return 문을 쓴다(들여쓰기 4칸).
    #
    #     return """
    #     SELECT nn.chunk_id, nn.document_id, d.title, d.publisher, d.category, nn.page, nn.text, d.source_url,
    #            1 - nn.dist AS score
    #     FROM (
    #       SELECT c.chunk_id, c.document_id, c.page, c.content AS text, c.embedding <=> %(q)s::vector AS dist
    #       FROM chunks c
    #       WHERE c.retired_at IS NULL AND c.embedding IS NOT NULL
    #         AND (%(documents)s::text[] IS NULL OR c.document_id = ANY(%(documents)s::text[]))
    #       ORDER BY c.embedding <=> %(q)s::vector
    #       LIMIT %(k)s
    #     ) nn JOIN documents d USING (document_id)
    #     ORDER BY nn.dist
    #     """
    #
    # 읽는 법
    # - `<=>`는 pgvector의 cosine 거리(0=같은 방향). 인덱스(vector_cosine_ops, 001_init.sql)와 거리 함수가 같아야 HNSW를 쓴다.
    # - 안쪽 SELECT가 가까운 순서로 k개만 고르고(ORDER BY … LIMIT), 바깥에서 문서 제목·출처(metadata)를 붙인다.
    # - score = 1 - 거리 → 1에 가까울수록 비슷하다.
    # ─────────────────────────────────────────────────────────────────────────────
    raise NotImplementedError("[TODO 1-5] retrieval.py의 search_sql에서 pgvector 검색 SQL을 반환하세요.")
#@@SOLUTION
    # [TODO 1-5a] 완료: cosine 거리(<=>) 오름차순 Top-K → 문서 metadata 결합 → score = 1 - 거리
    return """
    SELECT nn.chunk_id, nn.document_id, d.title, d.publisher, d.category, nn.page, nn.text, d.source_url,
           1 - nn.dist AS score
    FROM (
      SELECT c.chunk_id, c.document_id, c.page, c.content AS text, c.embedding <=> %(q)s::vector AS dist
      FROM chunks c
      WHERE c.retired_at IS NULL AND c.embedding IS NOT NULL
        AND (%(documents)s::text[] IS NULL OR c.document_id = ANY(%(documents)s::text[]))
      ORDER BY c.embedding <=> %(q)s::vector
      LIMIT %(k)s
    ) nn JOIN documents d USING (document_id)
    ORDER BY nn.dist
    """
#@@END


def to_evidence(rows: list[dict], min_score: float) -> list[Evidence]:
    """SQL 결과 행을 Evidence 목록으로 바꾸고, 관련도 하한(min_score) 미만은 버린다."""
#@@TODO 1-5
    # ─────────────────────────────────────────────────────────────────────────────
    # [TODO 1-5b] 검색 결과 정리(직접 작성): 아래 raise 줄을 지우고 return 문 하나를 직접 쓴다(들여쓰기 4칸).
    #
    # 힌트(검사가 확인하는 것)
    # - rows의 각 행 r(dict)를 Evidence(**r) 형태로 Evidence 하나로 바꾼다(키 이름이 Evidence 필드와 같다).
    # - 이때 score는 float로 바꿔 소수 4자리로 반올림한 값을 넣는다(round(…, 4)).
    # - score가 min_score보다 작은 행은 버린다(같으면 남긴다). 순서는 rows 순서 그대로.
    #
    # 왜 하한? 관련 없는 문서도 '가장 가까운 k개'에는 들어온다. 하한(MIN_SCORE=0.45) 미만은 근거로 쓰지 않고,
    # 근거가 없으면 Agent는 HOLD(근거 없음)로 판단한다.
    # 확인: .\scripts\check-step.ps1 -Step 1 -Todo 1-5
    # ─────────────────────────────────────────────────────────────────────────────
    raise NotImplementedError("[TODO 1-5] retrieval.py의 to_evidence에서 하한 이상 결과만 Evidence로 반환하세요.")
#@@SOLUTION
    # [TODO 1-5b] 완료: 점수 반올림, 하한 미만 제거
    return [Evidence(**{**r, "score": round(float(r["score"]), 4)})
            for r in rows if float(r["score"]) >= min_score]
#@@END


def get_chunks(chunk_ids: list[str]) -> dict[str, dict]:
    if not chunk_ids:
        return {}
    rows = db.fetch_all("""SELECT c.chunk_id, c.document_id, d.title, d.publisher, c.page, c.content AS text, d.source_url
                           FROM chunks c JOIN documents d USING (document_id) WHERE c.chunk_id = ANY(%s)""", (chunk_ids,))
    return {r["chunk_id"]: r for r in rows}


