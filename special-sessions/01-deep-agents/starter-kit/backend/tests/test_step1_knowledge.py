"""1교시 Build the Knowledge — TODO 1-1 ~ 1-5 (키·PDF 없이 도는 검사)."""
from __future__ import annotations

import hashlib
from dataclasses import replace
from types import SimpleNamespace

import pytest

from app import db
from tests.helpers import DIM, FakeEmbedder, one_hot

pytestmark = pytest.mark.step1


class FakePage:
    def __init__(self, text: str, fail: bool = False):
        self.text, self.fail = text, fail

    def extract_text(self):
        if self.fail:
            raise ValueError("broken page")
        return self.text


@pytest.fixture()
def t9x_cleanup():
    def wipe():
        db.execute("DELETE FROM chunks WHERE document_id LIKE 'T9%%'")
        db.execute("DELETE FROM documents WHERE document_id LIKE 'T9%%'")
    wipe()
    yield
    wipe()


# ---------------------------------------------------------------- TODO 1-1
def test_todo_1_1_load_pdf_extracts_normalizes_and_redacts(monkeypatch, tmp_path):
    from app.indexing import loader
    pages = [FakePage("제1조  비계   작업발판\r\n담당자 연락처 010-1234-5678 로 문의한다. 안전난간을 설치한다."),
             FakePage(""), FakePage("손상", fail=True), FakePage("짧은 쪽")]
    monkeypatch.setattr(loader, "PdfReader", lambda p: SimpleNamespace(pages=pages))
    doc = loader.load_pdf("T90", tmp_path / "T90.pdf")
    assert doc.pages_total == 4
    assert [p.page for p in doc.pages] == [1], "텍스트가 충분한 1쪽만 doc.pages에 들어가야 합니다(페이지 번호는 1부터)."
    assert "[전화번호]" in doc.pages[0].text and "010-1234" not in doc.pages[0].text, "redact(normalize(raw))를 적용하세요."
    assert "  " not in doc.pages[0].text and "\r" not in doc.pages[0].text, "normalize로 공백·줄바꿈을 정리하세요."
    assert doc.empty_pages == [2, 4], "MIN_PAGE_CHARS 미만 쪽은 empty_pages에 쪽 번호를 넣으세요."
    assert doc.error_pages == [{"page": 3, "error": "ValueError"}], "추출 오류 쪽은 error_pages에 기록하고 건너뛰세요."
    assert doc.pii_hits == {"mobile": 1}, "가린 개인정보 개수를 doc.pii_hits에 더하세요."


# ---------------------------------------------------------------- TODO 1-2
def test_todo_1_2_chunk_metadata():
    from app.indexing.chunker import CHUNK_CHARS, chunk_page
    from app.indexing.loader import PageRecord
    paras = [f"제{i}조 비계 작업발판 단부에는 안전난간을 설치하고 해체 후에는 즉시 복구한다. " * 4 for i in range(1, 8)]
    chunks = chunk_page(PageRecord("D05", 3, "\n\n".join(paras)))
    assert isinstance(chunks, list) and len(chunks) >= 2, "긴 페이지는 여러 청크가 되어야 합니다."
    assert [c.chunk_id for c in chunks][:2] == ["D05-p003-c00", "D05-p003-c01"], \
        "chunk_id는 '문서ID-p쪽(3자리)-c순번(2자리)' 형식입니다. 예) D05-p003-c00"
    assert [c.ordinal for c in chunks] == list(range(len(chunks)))
    assert all(c.page == 3 and c.document_id == "D05" for c in chunks)
    assert all(c.content_hash == hashlib.sha256(c.text.encode("utf-8")).hexdigest() for c in chunks), \
        "content_hash는 content_hash(text) 결과여야 합니다."
    assert all(len(c.text) <= CHUNK_CHARS for c in chunks)


# ---------------------------------------------------------------- TODO 1-3
def test_todo_1_3_embedding_call_sorts_by_index_and_counts_usage():
    from app.indexing.embedder import Embedder
    calls = []

    class FakeEmbeddings:
        def create(self, model, input):
            calls.append((model, list(input)))
            data = [SimpleNamespace(index=i, embedding=[float(i + 1), 0.5, 0.25]) for i in range(len(input))]
            return SimpleNamespace(data=list(reversed(data)), usage=SimpleNamespace(prompt_tokens=7))

    e = Embedder(client=SimpleNamespace(embeddings=FakeEmbeddings()), model="fake-model", dim=3)
    vecs = e.embed(["가", "나", "다"])
    assert calls == [("fake-model", ["가", "나", "다"])], "client.embeddings.create(model=self.model, input=texts)로 한 번 호출하세요."
    assert [v[0] for v in vecs] == [1.0, 2.0, 3.0], "응답 data를 index 순서로 정렬해 입력 순서와 맞추세요."
    assert e.stats.calls == 1 and e.stats.prompt_tokens == 7, "stats.calls와 stats.prompt_tokens를 기록하세요."


# ---------------------------------------------------------------- TODO 1-4
def test_todo_1_4_store_chunks_writes_vectors(t9x_cleanup):
    from app.indexing.chunker import Chunk
    from app.indexing.indexer import store_chunks
    db.execute("INSERT INTO documents (document_id, title, publisher, category, source_url) "
               "VALUES ('T90','시험 문서','TEST','safety_rule','synthetic://T90')")
    chunks = [Chunk(f"T90-p001-c0{i}", "T90", 1, i, f"시험 청크 {i}", f"h{i}") for i in range(3)]
    with db.transaction() as conn:
        n = store_chunks(conn, chunks, [one_hot(i) for i in range(3)], "fake-embedding")
    assert n == 3, "저장한 청크 수를 반환하세요."
    rows = db.fetch_all("SELECT chunk_id, page, ordinal, content, embedding_model, vector_dims(embedding) AS dims "
                        "FROM chunks WHERE document_id='T90' ORDER BY chunk_id")
    assert [r["chunk_id"] for r in rows] == ["T90-p001-c00", "T90-p001-c01", "T90-p001-c02"]
    assert all(r["dims"] == DIM and r["embedding_model"] == "fake-embedding" for r in rows), \
        "embedding(벡터)과 embedding_model을 함께 저장하세요(매개변수 순서 확인)."
    with pytest.raises(ValueError):
        with db.transaction() as conn:
            store_chunks(conn, chunks, [one_hot(0)], "fake-embedding")


# ---------------------------------------------------------------- TODO 1-5
def test_todo_1_5_search_sql_and_threshold(t9x_cleanup):
    from app.indexing.chunker import Chunk
    from app.indexing.indexer import UPSERT_CHUNK_SQL
    from app.retrieval import Retriever
    db.execute("INSERT INTO documents (document_id, title, publisher, category, source_url) "
               "VALUES ('T91','검색 시험 문서','TEST','checklist','synthetic://T91')")
    with db.transaction() as conn:
        for i, c in enumerate([Chunk("T91-p001-c00", "T91", 1, 0, "가까운 청크", "a"),
                               Chunk("T91-p002-c00", "T91", 2, 0, "먼 청크", "b")]):
            conn.execute(UPSERT_CHUNK_SQL, (c.chunk_id, c.document_id, c.page, c.ordinal, c.text, c.content_hash,
                                            one_hot(10 if i == 0 else 20), "fake"))

    class QueryEmbedder(FakeEmbedder):
        def embed_query(self, text):
            v = one_hot(10)
            v[11] = 0.5                       # 가까운 청크와 cosine ≈ 0.894, 먼 청크와 0
            return v

    hits = Retriever(embedder=QueryEmbedder()).search("비계 안전난간", k=5)
    assert [h.chunk_id for h in hits] == ["T91-p001-c00"], \
        "가장 가까운 청크만 남아야 합니다(먼 청크는 score 0 → MIN_SCORE 미만 제거)."
    assert hits[0].score == pytest.approx(0.8944, abs=1e-3), "score = 1 - cosine 거리(<=>)입니다."
    assert hits[0].title == "검색 시험 문서" and hits[0].page == 1 and hits[0].source_url == "synthetic://T91", \
        "documents 테이블의 metadata(제목·출처)를 붙이세요."
    filtered = Retriever(embedder=QueryEmbedder()).search("비계", k=5, categories=["safety_rule"])
    assert filtered == [], "category 필터(documents 목록)가 SQL에 반영되어야 합니다."


# ---------------------------------------------------------------- 통합: 색인 → 검색
def test_step1_pipeline_index_then_search(monkeypatch, tmp_path, t9x_cleanup):
    from app.indexing import indexer
    from app.indexing.loader import LoadedDocument, PageRecord
    from app.retrieval import Retriever
    pdf = tmp_path / "T92.pdf"
    pdf.write_bytes(b"%PDF-fake")
    text = "비계 작업발판 단부에는 안전난간을 설치한다.\n\n자재 반입 후 해체한 난간은 즉시 복구하고 확인한다."
    from app.config import get_settings as real
    monkeypatch.setattr(indexer, "get_settings", lambda: replace(real(), corpus_dir=tmp_path))
    monkeypatch.setattr(indexer, "load_manifest", lambda: {"documents": [{
        "document_id": "T92", "title": "통합 시험 문서", "publisher": "TEST", "category": "safety_rule",
        "source_url": "synthetic://T92", "filename": "T92.pdf"}]})
    monkeypatch.setattr(indexer, "load_pdf", lambda doc_id, path: LoadedDocument(
        doc_id, path, 1, pages=[PageRecord(doc_id, 1, text)]))
    emb = FakeEmbedder()
    first = indexer.index_documents(["T92"], embedder=emb)
    assert first["embedded_chunks"] >= 1 and first["documents"][0]["status"] == "INDEXED"
    again = indexer.index_documents(["T92"], embedder=FakeEmbedder())
    assert again["embedded_chunks"] == 0 and again["skipped_existing"] == first["embedded_chunks"], \
        "같은 내용은 다시 임베딩하지 않아야 합니다(증분·멱등)."
    stored = db.fetch_one("SELECT content FROM chunks WHERE document_id='T92' ORDER BY chunk_id LIMIT 1")["content"]
    hits = Retriever(embedder=FakeEmbedder()).search(stored, k=3)
    assert hits and hits[0].document_id == "T92" and hits[0].score == pytest.approx(1.0, abs=1e-6)
