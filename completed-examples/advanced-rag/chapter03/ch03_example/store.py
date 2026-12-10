"""합성 Embedding, InMemoryVectorStore, 문서 버전·상태 관리(중복 적재 방지).

Reference와의 대응:
- Reference는 OpenAI text-embedding-3-small(1536차원)과 Supabase pgvector를 쓴다. 이 예제는 네트워크 없이 같은 흐름을
  보이도록 단어 해시 기반 합성 Embedding(기본 256차원)과 langchain_core InMemoryVectorStore를 쓴다.
  합성 Embedding은 의미를 이해하지 않는다. 단어·글자 조각이 겹칠수록 비슷한 벡터가 된다.
- 문서 상태 4개(PROCESSING / ACTIVE / FAILED / REVOKED)와 등록 결과 코드(NEW_DOCUMENT, NEW_VERSION, DUPLICATE,
  VERSION_CHANGE_DEFERRED 등)를 구분한다. 결과 코드는 상태가 아니다.
- 같은 바이트(SHA-256)의 문서를 다시 적재하면 DUPLICATE이며 Embedding을 호출하지 않는다.
- 한 document_key에는 ACTIVE 판이 최대 1개다. ACTIVE 판이 있으면 새 판은 VERSION_CHANGE_DEFERRED로 미뤄진다.
  (Reference에서는 관리자가 기존 판을 REVOKED로 바꾼 뒤 새 판을 적재한다.)
- 검색은 ACTIVE 문서의 청크만 본다.
"""
from __future__ import annotations

import hashlib
import math
import re
from dataclasses import dataclass, field

from langchain_core.documents import Document
from langchain_core.embeddings import Embeddings
from langchain_core.vectorstores import InMemoryVectorStore

from ch03_example import chunking, fixtures

STATES = ("PROCESSING", "ACTIVE", "FAILED", "REVOKED")
TOKEN = re.compile(r"[가-힣]+|[a-z]+|\d+")


class SyntheticEmbeddings(Embeddings):
    """단어 + 한글 2글자 조각을 해시해 차원에 더하는 결정적 Embedding. 외부 호출 없음, 호출 수를 센다."""

    def __init__(self, dim: int = 256):
        self.dim = dim
        self.document_calls = 0      # embed_documents 호출 수(실제 서비스라면 유료 요청 수)
        self.documents_embedded = 0  # 벡터로 바꾼 텍스트 수
        self.query_calls = 0

    def _features(self, text: str):
        for tok in TOKEN.findall(text.lower()):
            yield "w:" + tok, 1.0
            if len(tok) >= 2 and "가" <= tok[0] <= "힣":
                for i in range(len(tok) - 1):
                    yield "b:" + tok[i:i + 2], 0.5

    def _vector(self, text: str) -> list[float]:
        v = [0.0] * self.dim
        for feat, weight in self._features(text):
            h = hashlib.sha256(feat.encode("utf-8")).digest()
            v[int.from_bytes(h[:4], "big") % self.dim] += weight if h[4] % 2 else -weight
        norm = math.sqrt(sum(x * x for x in v))
        if norm == 0:
            v[0], norm = 1.0, 1.0
        return [x / norm for x in v]

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        self.document_calls += 1
        self.documents_embedded += len(texts)
        return [self._vector(t) for t in texts]

    def embed_query(self, text: str) -> list[float]:
        self.query_calls += 1
        return self._vector(text)


@dataclass
class DocRecord:
    doc_id: str
    document_key: str
    version: int
    sha256: str
    state: str
    chunk_ids: list[str] = field(default_factory=list)
    reason: str = ""


@dataclass
class IndexResult:
    document_key: str
    result_code: str            # 등록 결과 코드(상태 아님)
    doc_id: str | None
    state: str | None           # 처리 후 문서 상태
    chunks: int
    embedding_calls: int        # 이번 적재에서 늘어난 embed_documents 호출 수


class VectorIndex:
    """문서 레지스트리 + InMemoryVectorStore. Indexing(쓰기)과 Query(읽기)가 만나는 유일한 지점이다."""

    def __init__(self, embeddings: SyntheticEmbeddings | None = None,
                 config: chunking.SplitterConfig = chunking.DEFAULT_CONFIG):
        self.embeddings = embeddings or SyntheticEmbeddings()
        self.config = config
        self.store = InMemoryVectorStore(embedding=self.embeddings)
        self.docs: dict[str, DocRecord] = {}

    # ---------- Indexing ----------
    def _by_sha(self, sha: str):
        return next((d for d in self.docs.values() if d.sha256 == sha), None)

    def _by_key(self, key: str) -> list[DocRecord]:
        return [d for d in self.docs.values() if d.document_key == key]

    def index_document(self, doc: dict, *, fail_store: bool = False) -> IndexResult:
        key, sha = doc["document_key"], fixtures.document_sha256(doc)
        calls_before = self.embeddings.document_calls
        existing = self._by_sha(sha)
        if existing is not None:                          # 같은 바이트: 다시 나누지도, 임베딩하지도 않는다
            return IndexResult(key, "DUPLICATE", existing.doc_id, existing.state, len(existing.chunk_ids), 0)
        same_key = self._by_key(key)
        if any(d.state == "ACTIVE" for d in same_key):    # 한 key에 ACTIVE는 하나뿐
            return IndexResult(key, "VERSION_CHANGE_DEFERRED", None, None, 0, 0)
        version = max((d.version for d in same_key), default=0) + 1
        record = DocRecord(f"{key}@v{version}", key, version, sha, "PROCESSING")
        self.docs[record.doc_id] = record
        code = "NEW_VERSION" if same_key else "NEW_DOCUMENT"
        chunks = chunking.split_documents(chunking.page_documents(doc, version), self.config)
        try:
            if fail_store:
                raise RuntimeError("simulated store failure")
            self.store.add_documents(chunks, ids=[c.metadata["chunk_id"] for c in chunks])
        except RuntimeError:
            record.state, record.reason = "FAILED", "STORE_FAILED"
            return IndexResult(key, code, record.doc_id, record.state, 0,
                               self.embeddings.document_calls - calls_before)
        record.chunk_ids = [c.metadata["chunk_id"] for c in chunks]
        record.state = "ACTIVE"                           # 모든 청크 저장 뒤에만 ACTIVE
        return IndexResult(key, code, record.doc_id, record.state, len(chunks),
                           self.embeddings.document_calls - calls_before)

    def revoke(self, doc_id: str) -> None:
        """관리자 작업(예제): ACTIVE 판을 REVOKED로 바꾼다. 행은 지우지 않고 검색에서만 빠진다."""
        record = self.docs[doc_id]
        if record.state != "ACTIVE":
            raise ValueError("NOT_ALLOWED_STATE")
        record.state = "REVOKED"

    # ---------- Query ----------
    def searchable_chunks(self) -> int:
        return sum(len(d.chunk_ids) for d in self.docs.values() if d.state == "ACTIVE")

    def search(self, question: str, k: int = 4) -> list[dict]:
        """ACTIVE 문서의 청크만 대상으로 코사인 유사도 Top-k. 행 계약: id/source/page/content/similarity + 출처."""
        active = {d.doc_id for d in self.docs.values() if d.state == "ACTIVE"}
        hits = self.store.similarity_search_with_score(question, k=k,
                                                       filter=lambda d: d.metadata["doc_id"] in active)
        rows = []
        for doc, score in hits:
            md = doc.metadata
            rows.append({"id": md["chunk_id"], "source": md["source"], "page": md["page"],
                         "content": doc.page_content, "similarity": round(float(score), 4),
                         "document_key": md["document_key"], "doc_id": md["doc_id"], "version": md["version"],
                         "source_version_label": md["source_version_label"], "page_start": md["page_start"],
                         "page_end": md["page_end"], "start_index": md["start_index"]})
        return rows


def build_index(config: chunking.SplitterConfig = chunking.DEFAULT_CONFIG) -> tuple[VectorIndex, list[IndexResult]]:
    index = VectorIndex(config=config)
    return index, [index.index_document(doc) for doc in fixtures.DOCUMENTS]


def short_id(chunk_id: str) -> str:
    """화면 표시용 줄임: 문서 해시 앞 8자리 … 청크 해시 앞 8자리. 검증에는 항상 전체 ID를 쓴다."""
    sha, _, h = chunk_id.partition(":")
    return f"{sha[:8]}…:{h[:8]}"


def to_document_summary(doc: Document) -> dict:
    md = doc.metadata
    return {k: md[k] for k in ("rank", "similarity", "doc_id", "page", "start_index") if k in md} | {
        "id": short_id(md["id"]), "chars": len(doc.page_content)}
