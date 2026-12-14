"""(선택 심화) 기본 경로와 심화 경로가 같은 DB를 쓸 때의 경계: 기본 색인 재실행이 표·그림 청크는 지우지 않고 경로 B 본문 청크는 경로 A로 되돌린다,
인용 인식이 심화 청크 형식도 받는다, 초기화가 외부 수집 상태도 비운다. 실제 API 호출 없음."""
from __future__ import annotations

from dataclasses import replace

import pytest

from app import db
from tests.helpers import FakeEmbedder


@pytest.fixture()
def t93():
    def wipe():
        db.execute("DELETE FROM chunks WHERE document_id='T93'")
        db.execute("DELETE FROM documents WHERE document_id='T93'")
    wipe()
    yield
    wipe()


def test_default_reindex_keeps_table_figure_and_reverts_path_b_chunks(monkeypatch, tmp_path, t93):
    from app.config import get_settings as real
    from app.indexing import indexer
    from app.indexing.loader import LoadedDocument, PageRecord
    (tmp_path / "T93.pdf").write_bytes(b"%PDF-fake")
    texts = {"v": "비계 작업발판 단부에는 안전난간을 설치한다.\n\n해체한 난간은 즉시 복구한다.", "page": 1}
    monkeypatch.setattr(indexer, "get_settings", lambda: replace(real(), corpus_dir=tmp_path))
    monkeypatch.setattr(indexer, "load_manifest", lambda: {"documents": [{
        "document_id": "T93", "title": "경계 시험", "publisher": "TEST", "category": "safety_rule",
        "source_url": "synthetic://T93", "filename": "T93.pdf"}]})
    monkeypatch.setattr(indexer, "load_pdf", lambda d, p: LoadedDocument(d, p, 1, pages=[PageRecord(d, texts["page"], texts["v"])]))
    indexer.index_documents(["T93"], embedder=FakeEmbedder())
    vec = FakeEmbedder().embed(["x"])[0]
    with db.transaction() as c:
        for cid, ordinal in (("T93-p001-t01r01", 1101), ("T93-p001-f01", 2001), ("T93-p001-l00", 3000)):
            c.execute(indexer.UPSERT_CHUNK_SQL, (cid, "T93", 1, ordinal, f"심화 {cid}", f"h-{cid}", vec, "fake"))
    texts.update(v="완전히 바뀐 본문: 개구부에는 덮개를 설치한다.", page=2)   # 1쪽 본문 청크가 사라진 원문
    r = indexer.index_documents(["T93"], embedder=FakeEmbedder())
    assert r["deleted_stale"] >= 1, "사라진 본문 청크(-cNN)는 기본 색인이 정리한다"
    assert not db.fetch_one("SELECT 1 AS x FROM chunks WHERE chunk_id='T93-p001-c00'")
    left = {x["chunk_id"] for x in db.fetch_all("SELECT chunk_id FROM chunks WHERE document_id='T93' AND retired_at IS NULL")}
    assert {"T93-p001-t01r01", "T93-p001-f01"} <= left, "표·그림 청크는 기본 색인이 지우지 않는다"
    assert "T93-p001-l00" not in left, "경로 B 본문 청크는 기본 색인(경로 A)으로 되돌아온다(중복 검색 방지)"
    assert not db.fetch_one("SELECT 1 AS x FROM chunks WHERE document_id='T93' AND embedding IS NULL AND retired_at IS NULL"), \
        "되돌린 뒤 임베딩 없는 활성 청크가 남으면 INDEX가 FAIL로 끝난다"


def test_bare_chunk_ids_for_advanced_formats():
    from app.decisions import citations
    text = "표 D08-p001-t01r02 와 D08-p002-t01r10s1, 그림 D13-p002-f01, 경로 B D05-p001-l00, 본문 D12-p004-c00, 긴 쪽 D12-p004-c101."
    assert set(citations(text)) == {"D08-p001-t01r02", "D08-p002-t01r10s1", "D13-p002-f01", "D05-p001-l00",
                                    "D12-p004-c00", "D12-p004-c101"}
    assert citations("표 D08-p001-t101r1002, 그림 D13-p002-f100") == ["D08-p001-t101r1002", "D13-p002-f100"]
    assert citations("xD12-p004-c00 D12-p004-c0 D12-p004-x01") == [], "경계가 붙은 형식·모르는 접미사는 인용 아님"


def test_reset_runtime_clears_feed_state():
    from app.cli.reset_runtime import reset
    db.execute("INSERT INTO feed_sources (source_key, url, kind, baseline_done) VALUES ('t-reset', 'fixture://x', 'fixture', true)"
               " ON CONFLICT (source_key) DO NOTHING")
    db.execute("INSERT INTO feed_items (source_key, external_id, event_id, version, content_hash, material_hash, status,"
               " change_kind) VALUES ('t-reset','e1','EXT-t-1',1,'c','m','OPEN','BASELINE') ON CONFLICT DO NOTHING")
    counts = reset()
    assert counts["feed_items"] >= 1 and counts["feed_sources"] >= 1
    assert db.fetch_one("SELECT count(*) AS n FROM feed_sources")["n"] == 0
