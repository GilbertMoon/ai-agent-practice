"""심화(선택) 해커톤 경로 B 검사: LangChain 로더·분할기, 색인 LangGraph, 질의응답 LangGraph.

키·외부 네트워크 없이 돈다. langchain-community·langchain-text-splitters가 없으면 해당 검사는 건너뛴다
(설치: pip install -r backend/requirements-advanced.txt). 경로 A 함수(TODO 1-1·1-2·1-4)를 쓰는 검사는
그 TODO를 먼저 완성해야 통과한다.
"""
from __future__ import annotations

import sys
import uuid
from types import SimpleNamespace

import pytest

from app import db
from app.indexing.loader import LoadedDocument, PageRecord


@pytest.fixture()
def lc():
    pytest.importorskip("langchain_community")
    pytest.importorskip("langchain_text_splitters")
    from app.hackathon import lc_ingest
    return lc_ingest


class FakeLoader:
    """PyPDFLoader 대용: lazy_load()가 0부터 시작하는 page 메타데이터를 가진 Document를 내보낸다."""

    def __init__(self, texts, fail_at=None, pages=None):
        self.texts, self.fail_at, self.pages = texts, fail_at, pages

    def lazy_load(self):
        from langchain_core.documents import Document
        for i, t in enumerate(self.texts):
            if self.fail_at is not None and i == self.fail_at:
                raise ValueError("broken page")
            page = self.pages[i] if self.pages else i
            yield Document(page_content=t, metadata={"page": page, "total_pages": len(self.texts)})


LONG = "\n".join(f"제{i}조 비계 작업발판의 단부에는 안전난간을 설치한다. 자재 반입으로 해체한 난간은 작업이 끝나면 즉시 복구한다."
                 for i in range(1, 30))


def _pdf_bytes(pages: list[list[str]]) -> bytes:
    """ASCII 텍스트만 담은 작은 PDF(Helvetica)를 만든다. pypdf가 텍스트를 추출할 수 있다."""
    def esc(s):
        return s.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    n = len(pages)
    objs = [b"<< /Type /Catalog /Pages 2 0 R >>",
            ("<< /Type /Pages /Kids [" + " ".join(f"{4 + 2 * i} 0 R" for i in range(n)) + f"] /Count {n} >>").encode(),
            b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    for i, lines in enumerate(pages):
        content = ("BT /F1 9 Tf 12 TL 30 810 Td " + " ".join(f"({esc(t)}) Tj T*" for t in lines) + " ET").encode("latin-1")
        objs.append((f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << /Font << /F1 3 0 R >> >> "
                     f"/Contents {5 + 2 * i} 0 R >>").encode())
        objs.append(b"<< /Length %d >>\nstream\n" % len(content) + content + b"\nendstream")
    out, offsets = b"%PDF-1.4\n", []
    for i, o in enumerate(objs, 1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % i + o + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1) + b"".join(b"%010d 00000 n \n" % o for o in offsets)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objs) + 1, xref)
    return out


SENT = "Scaffold guardrails must be installed at open edges and restored right after material delivery."
SYNTH_PAGES = [[SENT] * 14 + ["Site contact 010-1234-5678 for questions."],
               ["short"],
               [f"Rule {i}. Workers wear harnesses and hook them to anchors. Inspect boards daily." for i in range(12)]]


# ---------------------------------------------------------------- 경로 B 로더·분할기
def test_path_b_pages_are_one_based_and_checked(lc, tmp_path):
    doc = lc.load_pdf_lc("T80", tmp_path / "x.pdf", loader_factory=lambda p: FakeLoader([LONG, LONG, LONG]))
    assert [p.page for p in doc.pages] == [1, 2, 3], "PyPDFLoader의 0부터 page를 1부터로 바꿔야 합니다."
    assert doc.pages_total == 3 and doc.loader == "PyPDFLoader"
    with pytest.raises(ValueError):
        lc.load_pdf_lc("T80", tmp_path / "x.pdf", loader_factory=lambda p: FakeLoader([LONG, LONG], pages=[1, 2]))


def test_path_b_same_normalize_redact_and_min_chars_policy(lc, tmp_path):
    texts = ["제1조  비계   작업발판\r\n담당자 연락처 010-1234-5678 로 문의한다. 안전난간을 설치한다.", "", "짧은 쪽"]
    doc = lc.load_pdf_lc("T80", tmp_path / "x.pdf", loader_factory=lambda p: FakeLoader(texts))
    assert [p.page for p in doc.pages] == [1]
    assert "[전화번호]" in doc.pages[0].text and "010-1234" not in doc.pages[0].text
    assert "  " not in doc.pages[0].text and "\r" not in doc.pages[0].text
    assert doc.empty_pages == [2, 3] and doc.pii_hits == {"mobile": 1}


def test_path_b_broken_page_is_recorded_and_rest_continues(lc, tmp_path, monkeypatch):
    """PyPDFLoader는 한 쪽 예외로 전체가 멈춘다 → 그 쪽을 기록하고 남은 쪽은 pypdf 페이지 단위로 잇는다."""
    import pypdf

    class Page:
        def __init__(self, t):
            self.t = t

        def extract_text(self):
            return self.t
    monkeypatch.setattr(pypdf, "PdfReader", lambda p: SimpleNamespace(pages=[Page(LONG), Page("x"), Page(LONG)]))
    doc = lc.load_pdf_lc("T80", tmp_path / "x.pdf", loader_factory=lambda p: FakeLoader([LONG, "x", LONG], fail_at=1))
    assert doc.error_pages == [{"page": 2, "error": "ValueError"}]
    assert [p.page for p in doc.pages] == [1, 3] and doc.pages_total == 3
    assert any("PyPDFLoader" in n for n in doc.notes)


def test_path_b_chunk_ids_distinct_from_path_a_and_unique(lc):
    from app.indexing.chunker import CHUNK_CHARS, chunk_page
    page = PageRecord("D05", 3, LONG)
    b = lc.split_page(page)
    a = chunk_page(page)                                                    # 경로 A (TODO 1-2)
    assert len(b) >= 2 and b[0].chunk_id == "D05-p003-l00"
    assert all(c.chunk_id.startswith("D05-p003-l") and c.page == 3 for c in b)
    assert len({c.chunk_id for c in b}) == len(b), "경로 B chunk_id는 문서 안에서 유일해야 합니다."
    assert not ({c.chunk_id for c in a} & {c.chunk_id for c in b}), "경로 B는 경로 A의 chunk_id를 덮어쓰면 안 됩니다."
    assert all(len(c.text) <= CHUNK_CHARS for c in b)
    from app.indexing.chunker import content_hash
    assert all(c.content_hash == content_hash(c.text) for c in b)


def test_compare_paths_on_small_generated_pdf(lc, tmp_path):
    pdf = tmp_path / "T81.pdf"
    pdf.write_bytes(_pdf_bytes(SYNTH_PAGES))
    r = lc.compare_paths("T81", pdf)
    assert r["a"]["pages_total"] == r["b"]["pages_total"] == 3
    assert r["a"]["empty_pages"] == r["b"]["empty_pages"] == [2], "짧은 쪽 정책이 두 경로에서 같아야 합니다."
    assert r["a"]["pii_hits"] == r["b"]["pii_hits"] == {"mobile": 1}
    assert r["page_text_identical"] == 2, "같은 pypdf 추출 + 같은 정규화 → 쪽 본문이 같아야 합니다."
    assert r["a"]["chunks"] >= 2 and r["b"]["chunks"] >= 2
    assert 0.0 <= r["identical_ratio"] <= 1.0
    assert {"chunks", "avg_len", "max_len", "mid_sentence_starts", "overlap_chars"} <= set(r["pages"][0]["b"])


def test_compare_paths_on_real_corpus_pdf_if_present(lc):
    from app.config import get_settings
    pdf = get_settings().corpus_dir / "D05.pdf"
    if not pdf.exists():
        pytest.skip("실습 PDF(D05)가 없습니다(.\\scripts\\fetch-corpus.ps1 -Sample 후 다시 실행).")
    r = lc.compare_paths("D05", pdf)
    assert r["a"]["pages_total"] == r["b"]["pages_total"] > 0
    assert r["a"]["chunks"] > 0 and r["b"]["chunks"] > 0


def test_missing_advanced_packages_message(monkeypatch):
    from app.hackathon import lc_ingest
    monkeypatch.setitem(sys.modules, "langchain_text_splitters", None)
    with pytest.raises(lc_ingest.AdvancedDepsMissing, match="requirements-advanced.txt"):
        lc_ingest.require_advanced()


# ---------------------------------------------------------------- 색인 LangGraph
def _loaded(pages: list[tuple[int, str]], total: int, errors=()) -> LoadedDocument:
    return LoadedDocument("T82", None, total, pages=[PageRecord("T82", n, t) for n, t in pages],
                          error_pages=[{"page": e, "error": "ValueError"} for e in errors])


class IndexSpy:
    def __init__(self):
        self.calls = 0

    def __call__(self, state):
        self.calls += 1
        return {"stored": len(state["chunks"]), "embedded": len(state["chunks"])}


def test_ingest_graph_normal_dry_run(lc, tmp_path):
    from app.hackathon.ingest_graph import build_ingest_graph, run_ingest
    spy = IndexSpy()
    g = build_ingest_graph(loaders={"b": lambda d, p: _loaded([(1, LONG), (2, LONG)], 2)}, index_fn=spy)
    st, _ = run_ingest(g, "T82", tmp_path / "x.pdf", chunker="b", dry_run=True)
    assert st["status"] == "DRY_RUN" and spy.calls == 0, "dry-run은 임베딩·저장을 하지 않습니다."
    assert st["validation"]["ok"] and all("-l" in c["chunk_id"] for c in st["chunks"])
    assert [b.split(":")[0].split("(")[0] for b in st["branch"]] == ["load", "quality", "chunk", "validate", "index"]


def test_ingest_graph_quality_fail_retries_other_loader_then_review_pending(lc, tmp_path):
    from app.hackathon.ingest_graph import build_ingest_graph, run_ingest
    spy, used = IndexSpy(), []

    def bad(name):
        def f(d, p):
            used.append(name)
            return _loaded([], 4)                       # 텍스트 있는 쪽 0
        return f
    g = build_ingest_graph(loaders={"a": bad("a"), "b": bad("b")}, index_fn=spy)
    st, _ = run_ingest(g, "T82", tmp_path / "x.pdf", dry_run=False)
    assert used == ["b", "a"], "품질 실패 시 다른 로더로 한 번만 재시도해야 합니다."
    assert st["status"] == "REVIEW_PENDING" and spy.calls == 0 and "chunks" not in st
    assert any(b.startswith("retry:") for b in st["branch"]) and st["branch"][-1].startswith("review_pending")


def test_ingest_graph_quality_retry_succeeds_with_alternate_loader(lc, tmp_path):
    from app.hackathon.ingest_graph import build_ingest_graph, run_ingest

    def boom(d, p):
        raise OSError("cannot open")
    g = build_ingest_graph(loaders={"b": boom, "a": lambda d, p: _loaded([(1, LONG)], 1)})
    st, _ = run_ingest(g, "T82", tmp_path / "x.pdf")
    assert st["status"] == "DRY_RUN" and st["attempts"] == 2 and st["load"]["loader"] == "a"


@pytest.mark.parametrize("saver", ["memory", "postgres"])
def test_ingest_graph_borderline_interrupts_and_resumes_from_checkpoint(lc, tmp_path, saver):
    from langgraph.checkpoint.memory import InMemorySaver

    from app.hackathon.ingest_graph import build_ingest_graph, pending_review, resume, run_ingest
    cp = InMemorySaver() if saver == "memory" else "postgres"
    spy = IndexSpy()
    loaders = {"b": lambda d, p: _loaded([(1, LONG), (2, LONG), (3, LONG)], 4, errors=[4])}   # 오류 쪽 1 → 경계
    g1 = build_ingest_graph(loaders=loaders, index_fn=spy, checkpointer=cp)
    tid = f"t-{uuid.uuid4()}"
    st, config = run_ingest(g1, "T82", tmp_path / "x.pdf", dry_run=False, thread_id=tid)
    assert pending_review(g1, config) and "status" not in st and spy.calls == 0, "경계 품질이면 index 전에 멈춰야 합니다."
    assert st["quality"]["borderline"]
    # 다른 그래프 인스턴스(재시작한 프로세스와 같은 상황)가 같은 checkpoint에서 이어서 실행
    g2 = build_ingest_graph(loaders=loaders, index_fn=spy, checkpointer=cp)
    done = resume(g2, config, "approve")
    assert done["status"] == "INDEXED" and spy.calls == 1
    assert any(b.startswith("human_review:승인") for b in done["branch"])
    st2, c2 = run_ingest(g2, "T82", tmp_path / "x.pdf", dry_run=False, thread_id=f"t-{uuid.uuid4()}")
    assert resume(g2, c2, "reject")["status"] == "REVIEW_REJECTED" and spy.calls == 1


@pytest.fixture()
def t95_cleanup():
    def wipe():
        db.execute("DELETE FROM chunks WHERE document_id='T95'")
        db.execute("DELETE FROM documents WHERE document_id='T95'")
    wipe()
    yield
    wipe()


def test_ingest_graph_real_index_switch_a_to_b_replaces_chunk_ids(lc, tmp_path, t95_cleanup):
    """dry_run=False: 가짜 임베딩으로 시험 DB에 저장. 경로 A로 색인한 뒤 B로 바꾸면 -c 청크는 지워지고 -l 청크만 남는다."""
    from app.hackathon.ingest_graph import build_ingest_graph, run_ingest
    from tests.helpers import FakeEmbedder
    meta = {"title": "경로 전환 시험", "publisher": "TEST", "category": "safety_rule", "source_url": "synthetic://T95"}
    loaders = {"b": lambda d, p: LoadedDocument("T95", p, 1, pages=[PageRecord("T95", 1, LONG)])}
    g = build_ingest_graph(loaders=loaders, embedder=FakeEmbedder())
    sa, _ = run_ingest(g, "T95", tmp_path / "x.pdf", chunker="a", dry_run=False, meta=meta, thread_id="t95a")
    assert sa["status"] == "INDEXED"
    ids_a = {r["chunk_id"] for r in db.fetch_all("SELECT chunk_id FROM chunks WHERE document_id='T95'")}
    assert ids_a and all("-c" in i for i in ids_a)
    sb, _ = run_ingest(g, "T95", tmp_path / "x.pdf", chunker="b", dry_run=False, meta=meta, thread_id="t95b")
    rows = db.fetch_all("SELECT chunk_id, embedding IS NOT NULL AS emb FROM chunks WHERE document_id='T95' "
                        "AND retired_at IS NULL")
    assert rows and all("-l" in r["chunk_id"] and r["emb"] for r in rows)
    assert sb["indexed"]["deleted_stale"] == len(ids_a), "근거로 참조되지 않은 경로 A 청크는 삭제됩니다."
    assert sb["indexed"]["embedded"] == sb["indexed"]["stored"], "chunk_id가 바뀌므로 전부 다시 임베딩합니다."


# ---------------------------------------------------------------- 질의응답 LangGraph
Q = "비계 작업발판 단부 추락을 막으려면 무엇을 확인해야 하나요?"


def test_query_graph_offline_answer_has_valid_citations():
    from app.agents.offline import KeywordRetriever
    from app.decisions import citations
    from app.hackathon.query_graph import ask, build_query_graph
    out = ask(build_query_graph(KeywordRetriever()), Q)
    assert out["decision"] == "ANSWER" and out["reason_code"] == "CITED"
    retrieved = {e["chunk_id"] for e in out["evidence"]}
    cited = set(citations(out["answer"]))
    assert cited and cited <= retrieved
    assert out["attempts"] == 1 and not any(b.startswith("retry") for b in out["branch"])


def test_query_graph_no_evidence_retries_once_then_holds():
    from app.agents.offline import EmptyRetriever
    from app.hackathon.query_graph import ask, build_query_graph
    out = ask(build_query_graph(EmptyRetriever()), Q)
    assert out["attempts"] == 2 and any(b.startswith("retry:") for b in out["branch"])
    assert out["decision"] == "HOLD" and out["reason_code"] == "NO_EVIDENCE" and "answer" not in out


def test_query_graph_retry_with_reformulated_query_succeeds():
    from app.agents.offline import KeywordRetriever
    from app.hackathon.query_graph import ask, build_query_graph, reformulate
    seen = []

    class OnlyKeywords(KeywordRetriever):
        def search(self, query, k=5, categories=None, documents=None):
            seen.append(query)
            return super().search(query, k) if query == reformulate(Q) else []
    out = ask(build_query_graph(OnlyKeywords()), Q)
    assert seen == [Q, "비계 작업발판 추락"], "원 질문 → 사건 키워드 질의 순으로 1회 재시도해야 합니다."
    assert out["decision"] == "ANSWER" and out["attempts"] == 2


def test_query_graph_invalid_or_missing_citation_holds():
    from app.agents.offline import KeywordRetriever
    from app.hackathon.query_graph import ask, build_query_graph
    fake = ask(build_query_graph(KeywordRetriever(), answerer=lambda q, ev: "안전난간을 설치한다 [[D99-p001-c00]]"), Q)
    assert fake["decision"] == "HOLD" and fake["reason_code"] == "CITATION_INVALID"
    assert fake["citations"]["unknown"] == ["D99-p001-c00"]
    none = ask(build_query_graph(KeywordRetriever(), answerer=lambda q, ev: "안전난간을 설치한다."), Q)
    assert none["decision"] == "HOLD" and none["reason_code"] == "CITATION_INVALID"


def test_query_graph_low_score_or_off_topic_evidence_holds():
    from app.hackathon.query_graph import ask, build_query_graph
    from app.retrieval import Evidence

    def ev(score, text):
        return Evidence("F01-p001-c00", "F01", "t", "p", "c", 1, score, text, "synthetic://F01")

    class Fixed:
        def __init__(self, hits):
            self.hits = hits

        def search(self, query, k=5, **kw):
            return self.hits
    low = ask(build_query_graph(Fixed([ev(0.3, "비계 작업발판 안전난간")])), Q)
    assert low["decision"] == "HOLD" and low["reason_code"] == "NO_EVIDENCE"
    off = ask(build_query_graph(Fixed([ev(0.9, "크레인 정격하중 표시와 신호수 배치")])), Q)
    assert off["decision"] == "HOLD" and off["reason_code"] == "INSUFFICIENT_EVIDENCE"


# ---------------------------------------------------------------- 기존 Deep Agents 대응
def test_describe_existing_agent_reads_builder_constants():
    from app.agents import builder
    from app.hackathon import describe_existing_agent
    d = describe_existing_agent()
    assert d["hitl_tool"] == builder.HITL_TOOL and d["hitl_in_coordinator"]
    assert d["coordinator"]["planning"] and d["coordinator"]["delegation"]
    assert set(d["subagents"]) == set(builder.SUBAGENTS)
    assert "search_safety_documents" in d["subagents"]["research-analyst"]
