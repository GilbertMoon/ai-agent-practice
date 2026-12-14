"""색인 흐름을 LangGraph StateGraph로 만든 버전(경로 B).

    load → quality_check ─ 통과 ──────────────→ chunk → validate_chunks ─ 정상 ─→ index → END
                │                                            │   └ 경계(borderline) → human_review → index
                ├ 실패(1회차) → switch_loader → load(다른 로더로 1회 재시도)   └ 이상 → END(INVALID_CHUNKS)
                └ 실패(2회차) → review_pending → END (색인하지 않음)

- 로더: "b" = PyPDFLoader(lc_ingest.load_pdf_lc), "a" = 경로 A loader.load_pdf. 품질 실패 시 다른 쪽으로 한 번만 바꿔 본다.
- 청커: "a" = 경로 A chunker.chunk_page(-c 아이디), "b" = RecursiveCharacterTextSplitter(-l 아이디).
- index: 기본은 dry-run(임베딩·DB 쓰기 없음). dry_run=False면 주입한 embedder로 임베딩하고
  indexer.store_chunks(TODO 1-4)로 저장한다(사라진 청크 삭제·근거로 쓰인 청크 은퇴 규칙은 indexer와 같다).
- human_review: 품질이 '경계'(오류 쪽 있음, 텍스트 있는 쪽 비율 낮음)이면 index 직전에 멈춘다
  (compile(interrupt_before=["human_review"])). 사람이 update_state로 review_decision을 넣고
  graph.invoke(None, config)로 재개한다. 상태는 checkpointer(기본 InMemorySaver, 선택 PostgresSaver)에 저장된다.
- 상태의 branch 목록에 분기 이유를 쌓는다(실행 추적용).
"""
from __future__ import annotations

import operator
from pathlib import Path
from typing import Annotated, Callable, TypedDict

from langgraph.graph import END, START, StateGraph

from app.indexing.chunker import CHUNK_CHARS, Chunk, content_hash
from app.indexing.loader import LoadedDocument, PageRecord

QUALITY_MIN_OK_RATIO = 0.5        # 텍스트 있는 쪽 비율이 이보다 낮으면 실패
QUALITY_BORDERLINE_RATIO = 0.8    # 이보다 낮으면(또는 오류 쪽이 있으면) 사람 검토
MAX_LOAD_ATTEMPTS = 2             # 처음 로더 + 다른 로더 1회


class IngestState(TypedDict, total=False):
    document_id: str
    path: str
    loader: str                   # "b"(PyPDFLoader) | "a"(PdfReader)
    chunker: str                  # "a" | "b"
    dry_run: bool
    meta: dict                    # documents 행에 쓸 제목·발행처 등(없으면 manifest에서 찾음)
    attempts: int
    pages: list[dict]
    load: dict
    quality: dict
    chunks: list[dict]
    validation: dict
    review_decision: str          # human_review에서 사람이 넣는 값: approve | reject
    indexed: dict
    status: str
    branch: Annotated[list[str], operator.add]


def _default_loaders() -> dict[str, Callable[[str, Path], LoadedDocument]]:
    from app.indexing.loader import load_pdf
    from app.hackathon.lc_ingest import load_pdf_lc
    return {"a": load_pdf, "b": load_pdf_lc}


def _default_chunkers() -> dict[str, Callable[[list[PageRecord]], list[Chunk]]]:
    def a(pages):
        from app.indexing.chunker import chunk_page
        return [c for p in pages for c in chunk_page(p)]

    def b(pages):
        from app.hackathon.lc_ingest import make_splitter, split_page
        sp = make_splitter()
        return [c for p in pages for c in split_page(p, sp)]
    return {"a": a, "b": b}


def quality_of(load: dict) -> dict:
    total = load.get("pages_total") or 0
    ok = load.get("pages_ok") or 0
    ratio = round(ok / total, 3) if total else 0.0
    errors = len(load.get("error_pages") or [])
    reasons = []
    if load.get("load_error"):
        reasons.append(f"로딩 실패({load['load_error']})")
    if total == 0:
        reasons.append("쪽 수 0")
    if ok == 0:
        reasons.append("텍스트 있는 쪽 없음")
    elif ratio < QUALITY_MIN_OK_RATIO:
        reasons.append(f"텍스트 있는 쪽 비율 {ratio} < {QUALITY_MIN_OK_RATIO}")
    border = []
    if not reasons:
        if errors:
            border.append(f"추출 오류 쪽 {errors}개")
        if ratio < QUALITY_BORDERLINE_RATIO:
            border.append(f"텍스트 있는 쪽 비율 {ratio} < {QUALITY_BORDERLINE_RATIO}")
    return {"pages_total": total, "pages_ok": ok, "ok_ratio": ratio, "empty_pages": load.get("empty_pages") or [],
            "error_pages": load.get("error_pages") or [], "pii_hits": load.get("pii_hits") or {},
            "chars": load.get("chars", 0), "ok": not reasons, "fail_reasons": reasons,
            "borderline": bool(border), "borderline_reasons": border}


def validate(chunks: list[dict], pages: list[dict]) -> dict:
    problems = []
    ids = [c["chunk_id"] for c in chunks]
    if not chunks:
        problems.append("청크 0개")
    dup = sorted({i for i in ids if ids.count(i) > 1})
    if dup:
        problems.append(f"chunk_id 중복 {dup[:5]}")
    page_set = {p["page"] for p in pages}
    stray = sorted({c["page"] for c in chunks} - page_set)
    if stray:
        problems.append(f"로딩되지 않은 쪽을 가리키는 청크 {stray}")
    empty = [c["chunk_id"] for c in chunks if not c["text"].strip()]
    if empty:
        problems.append(f"빈 청크 {empty[:5]}")
    bad_hash = [c["chunk_id"] for c in chunks if c["content_hash"] != content_hash(c["text"])]
    if bad_hash:
        problems.append(f"content_hash 불일치 {bad_hash[:5]}")
    bad_prefix = [c["chunk_id"] for c in chunks
                  if not c["chunk_id"].startswith(f"{c['document_id']}-p{c['page']:03d}-")]
    if bad_prefix:
        problems.append(f"chunk_id 형식(문서·쪽) 불일치 {bad_prefix[:5]}")
    hashes = [c["content_hash"] for c in chunks]
    dup_text = len(hashes) - len(set(hashes))
    over = sum(1 for c in chunks if len(c["text"]) > CHUNK_CHARS)
    return {"ok": not problems, "problems": problems, "chunks": len(chunks),
            "pages_with_chunks": len({c["page"] for c in chunks}),
            "duplicate_text": dup_text,       # 같은 문서 안 같은 텍스트: 색인 때 1개만 남긴다(UNIQUE(document_id, content_hash))
            "over_chunk_chars": over}


def build_ingest_graph(*, loaders: dict | None = None, chunkers: dict | None = None,
                       index_fn: Callable[[IngestState], dict] | None = None, embedder=None,
                       checkpointer=None, review_borderline: bool = True):
    """checkpointer: None이면 InMemorySaver, "postgres"면 app.runs의 PostgresSaver(ss01_checkpoints 스키마)."""
    loaders = loaders or _default_loaders()
    chunkers = chunkers or _default_chunkers()
    if index_fn is None and embedder is not None:
        def index_fn(state, _emb=embedder):
            return index_chunks(state, _emb)

    def load(state: IngestState) -> dict:
        key = state.get("loader") or "b"
        attempts = (state.get("attempts") or 0) + 1
        info: dict = {"loader": key}
        try:
            doc = loaders[key](state["document_id"], Path(state["path"]))
            pages = [{"page": p.page, "text": p.text} for p in doc.pages]
            info.update(pages_total=doc.pages_total, pages_ok=len(doc.pages), empty_pages=list(doc.empty_pages),
                        error_pages=list(doc.error_pages), pii_hits=dict(doc.pii_hits), chars=doc.chars,
                        notes=list(getattr(doc, "notes", []) or []))
        except NotImplementedError:
            raise                                       # 경로 A TODO 미구현은 숨기지 않는다
        except Exception as exc:  # noqa: BLE001 — 파일을 못 여는 등 로딩 전체 실패는 품질 실패로 처리
            pages = []
            info.update(pages_total=0, pages_ok=0, load_error=type(exc).__name__)
        return {"attempts": attempts, "pages": pages, "load": info,
                "branch": [f"load:{key}(시도 {attempts}) 텍스트 쪽 {info['pages_ok']}/{info['pages_total']}"]}

    def quality_check(state: IngestState) -> dict:
        q = quality_of(state["load"])
        if q["ok"]:
            why = "quality:통과" + (f"(경계: {', '.join(q['borderline_reasons'])})" if q["borderline"] else "")
        else:
            why = f"quality:실패({', '.join(q['fail_reasons'])})"
        return {"quality": q, "branch": [why]}

    def after_quality(state: IngestState) -> str:
        if state["quality"]["ok"]:
            return "chunk"
        return "switch_loader" if (state.get("attempts") or 0) < MAX_LOAD_ATTEMPTS else "review_pending"

    def switch_loader(state: IngestState) -> dict:
        new = "a" if (state.get("loader") or "b") == "b" else "b"
        return {"loader": new, "branch": [f"retry:다른 로더({new})로 1회 재시도"]}

    def review_pending(state: IngestState) -> dict:
        return {"status": "REVIEW_PENDING",
                "branch": ["review_pending:재시도 후에도 품질 기준 미달 → 색인하지 않고 담당자 검토로 넘김"]}

    def chunk(state: IngestState) -> dict:
        key = state.get("chunker") or "b"
        pages = [PageRecord(state["document_id"], p["page"], p["text"]) for p in state["pages"]]
        chunks = [{"chunk_id": c.chunk_id, "document_id": c.document_id, "page": c.page, "ordinal": c.ordinal,
                   "text": c.text, "content_hash": c.content_hash} for c in chunkers[key](pages)]
        return {"chunks": chunks, "branch": [f"chunk:{key} 청크 {len(chunks)}개"]}

    def validate_chunks(state: IngestState) -> dict:
        v = validate(state["chunks"], state["pages"])
        msg = "validate:정상" if v["ok"] else f"validate:이상({'; '.join(v['problems'])})"
        out: dict = {"validation": v, "branch": [msg]}
        if not v["ok"]:
            out["status"] = "INVALID_CHUNKS"
        return out

    def after_validate(state: IngestState) -> str:
        if not state["validation"]["ok"]:
            return END
        if review_borderline and state["quality"].get("borderline"):
            return "human_review"
        return "index"

    def human_review(state: IngestState) -> dict:
        d = (state.get("review_decision") or "").lower()
        if d == "approve":
            return {"branch": ["human_review:승인 → 색인 진행"]}
        if d == "reject":
            return {"status": "REVIEW_REJECTED", "branch": ["human_review:거절 → 색인하지 않음"]}
        return {"status": "REVIEW_PENDING", "branch": ["human_review:결정 없이 재개 → 색인하지 않음"]}

    def after_review(state: IngestState) -> str:
        return "index" if (state.get("review_decision") or "").lower() == "approve" else END

    def index(state: IngestState) -> dict:
        unique = len({c["content_hash"] for c in state["chunks"]})
        if state.get("dry_run", True):
            return {"status": "DRY_RUN", "indexed": {"would_store": unique, "embedded": 0},
                    "branch": [f"index:dry-run(임베딩·DB 쓰기 없음) 저장 예정 {unique}개"]}
        if index_fn is None:
            return {"status": "FAILED", "branch": ["index:embedder/index_fn이 주입되지 않음"]}
        res = index_fn(state)
        return {"status": "INDEXED", "indexed": res,
                "branch": [f"index:저장 {res.get('stored', 0)}개, 임베딩 {res.get('embedded', 0)}개, "
                           f"삭제 {res.get('deleted_stale', 0)}, 은퇴 {res.get('retired_stale', 0)}"]}

    g = StateGraph(IngestState)
    for name, fn in [("load", load), ("quality_check", quality_check), ("switch_loader", switch_loader),
                     ("review_pending", review_pending), ("chunk", chunk), ("validate_chunks", validate_chunks),
                     ("human_review", human_review), ("index", index)]:
        g.add_node(name, fn)
    g.add_edge(START, "load")
    g.add_edge("load", "quality_check")
    g.add_conditional_edges("quality_check", after_quality, ["chunk", "switch_loader", "review_pending"])
    g.add_edge("switch_loader", "load")
    g.add_edge("review_pending", END)
    g.add_edge("chunk", "validate_chunks")
    g.add_conditional_edges("validate_chunks", after_validate, ["human_review", "index", END])
    g.add_conditional_edges("human_review", after_review, ["index", END])
    g.add_edge("index", END)
    if checkpointer is None:
        from langgraph.checkpoint.memory import InMemorySaver
        checkpointer = InMemorySaver()
    elif checkpointer == "postgres":
        from app.runs import get_checkpointer
        checkpointer = get_checkpointer()
    return g.compile(checkpointer=checkpointer, interrupt_before=["human_review"])


def run_ingest(graph, document_id: str, path: Path | str, *, chunker: str = "b", loader: str = "b",
               dry_run: bool = True, thread_id: str | None = None, meta: dict | None = None) -> tuple[dict, dict]:
    """그래프를 한 번 실행한다. (최종 상태 값, config)를 돌려준다. 멈췄으면 status가 없고 next에 human_review가 있다."""
    config = {"configurable": {"thread_id": thread_id or f"ingest-{document_id}-{chunker}"}}
    state: IngestState = {"document_id": document_id, "path": str(path), "chunker": chunker, "loader": loader,
                          "dry_run": dry_run, "branch": []}
    if meta:
        state["meta"] = meta
    graph.invoke(state, config)
    return graph.get_state(config).values, config


def pending_review(graph, config: dict) -> bool:
    return "human_review" in (graph.get_state(config).next or ())


def resume(graph, config: dict, decision: str) -> dict:
    """사람 결정(approve|reject)을 상태에 넣고 멈춘 지점부터 이어서 실행한다."""
    graph.update_state(config, {"review_decision": decision})
    graph.invoke(None, config)
    return graph.get_state(config).values


# ---------------------------------------------------------------- 실제 저장(dry_run=False)
def index_chunks(state: IngestState, embedder) -> dict:
    """indexer.index_documents와 같은 규칙으로 한 문서의 청크를 교체 저장한다.

    - 같은 (chunk_id, content_hash)가 이미 임베딩돼 있으면 다시 임베딩하지 않는다.
    - 이번 청크 목록에 없는 기존 청크(예: 경로 A의 -c 청크)는 삭제하고, 과거 실행의 근거로 참조된 청크는 은퇴시킨다.
      → 경로를 바꾸면 chunk_id가 모두 바뀌므로 같은 텍스트라도 전부 다시 임베딩한다(비용 발생).
    """
    from app import db
    from app.indexing.corpus import load_manifest, sha256
    from app.indexing.indexer import store_chunks
    doc_id = state["document_id"]
    meta = state.get("meta") or next((d for d in load_manifest()["documents"] if d["document_id"] == doc_id), None)
    if not meta:
        raise ValueError(f"문서 메타데이터가 없습니다: {doc_id}")
    path = Path(state["path"])
    seen, unique = set(), []
    for c in state["chunks"]:
        if c["content_hash"] not in seen:
            seen.add(c["content_hash"])
            unique.append(Chunk(**c))
    db.execute("""INSERT INTO documents (document_id, title, publisher, category, source_url, sha256, pages_total, status)
                  VALUES (%s,%s,%s,%s,%s,%s,%s,'INDEXED')
                  ON CONFLICT (document_id) DO UPDATE SET title=EXCLUDED.title, category=EXCLUDED.category,
                    sha256=EXCLUDED.sha256, pages_total=EXCLUDED.pages_total, status=EXCLUDED.status, indexed_at=now()""",
               (doc_id, meta["title"], meta["publisher"], meta["category"], meta["source_url"],
                sha256(path) if path.exists() else None, state["load"].get("pages_total")))
    existing = {(r["chunk_id"], r["content_hash"]) for r in db.fetch_all(
        "SELECT chunk_id, content_hash FROM chunks WHERE document_id=%s AND embedding IS NOT NULL "
        "AND retired_at IS NULL", (doc_id,))}
    todo = [c for c in unique if (c.chunk_id, c.content_hash) not in existing]
    vectors = embedder.embed([c.text for c in todo]) if todo else []
    keep_ids = [c.chunk_id for c in unique]
    with db.transaction() as conn:
        # 본문 청크(-c 경로 A, -l 경로 B)만 바꾼다. 표 행(-t…)·그림(-f…) 청크는 extras 명령이 관리하므로 남긴다.
        deleted = conn.execute(
            """DELETE FROM chunks WHERE document_id=%s AND chunk_id ~ '-[cl][0-9]{2,}$' AND NOT (chunk_id = ANY(%s))
               AND chunk_id NOT IN (SELECT chunk_id FROM evidence)""", (doc_id, keep_ids)).rowcount
        retired = conn.execute(
            """UPDATE chunks SET retired_at = now(), embedding = NULL,
                 content_hash = CASE WHEN content_hash LIKE 'retired:%%' THEN content_hash
                                     ELSE 'retired:' || chunk_id || ':' || content_hash END
               WHERE document_id=%s AND chunk_id ~ '-[cl][0-9]{2,}$' AND NOT (chunk_id = ANY(%s)) AND retired_at IS NULL""",
            (doc_id, keep_ids)).rowcount
        if todo:
            conn.execute("""UPDATE chunks SET content_hash = 'moving:' || chunk_id, embedding = NULL
                            WHERE document_id=%s AND (chunk_id, content_hash) IN
                              (SELECT x.chunk_id, h FROM chunks x, unnest(%s::text[], %s::text[]) AS m(cid, h)
                               WHERE x.document_id=%s AND x.content_hash = m.h AND x.chunk_id <> m.cid)""",
                         (doc_id, [c.chunk_id for c in todo], [c.content_hash for c in todo], doc_id))
        store_chunks(conn, todo, vectors, embedder.model)                         # TODO 1-4 재사용
    return {"stored": len(unique), "embedded": len(todo), "skipped_existing": len(unique) - len(todo),
            "deleted_stale": deleted, "retired_stale": retired}
