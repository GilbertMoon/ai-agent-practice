"""(심화·선택) 표·그림 처리 실습 도구. 기본 실습 경로와 따로 동작하며 pdfplumber가 필요하다(requirements-advanced.txt).

    python -m app.cli.extras survey  --ids D06 D08 D15                     # 문서별 표·그림 개수(파서 기준)
    python -m app.cli.extras tables  --ids D08 D15 --dry-run               # 표 추출·검증·행 청크(저장 안 함)
    python -m app.cli.extras tables  --ids D08 D15                         # PASS 표 행 청크를 chunks 표에 저장(임베딩 비용)
    python -m app.cli.extras figures --ids D12 D13 --mode vision --dry-run # 그림·캡션·검토된 설명(fixture)
    python -m app.cli.extras figures --ids D13 --mode vision --vision-api  # (유료) Vision API로 설명 초안 — 명시할 때만
    python -m app.cli.extras compare --question "김천 추락 사고 공사금액은?" --ids D08
    python -m app.cli.extras compare --cases ../data/eval/table_cases.json   # 정답 사례 묶음으로 비교(키 불필요)

결과 파일: outputs/extras/ (survey.json, tables_review.json, figures_review.json, compare.json)
마지막 줄: EXTRAS: PASS|FAIL …
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

from app.config import DATA_DIR, OUTPUTS_DIR, get_settings
from app.indexing.corpus import SAMPLE_DOCS, load_manifest

OUT = OUTPUTS_DIR / "extras"
FIXTURE = DATA_DIR / "fixtures" / "figures" / "descriptions.json"
TABLE_ID_RE = r"^D[0-9]{2}-p[0-9]{3}-t[0-9]{2}r"
FIGURE_ID_RE = r"^D[0-9]{2}-p[0-9]{3}-f[0-9]{2}$"


def _write(name: str, data) -> Path:
    OUT.mkdir(parents=True, exist_ok=True)
    p = OUT / name
    p.write_text(json.dumps(data, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    return p


def _docs(ids: list[str] | None, corpus_dir: Path | None) -> list[tuple[dict, Path]]:
    cdir = corpus_dir or get_settings().corpus_dir
    out = []
    for d in load_manifest()["documents"]:
        if d["document_id"] in (ids or SAMPLE_DOCS):
            out.append((d, cdir / d["filename"]))
    return out


# ---------------------------------------------------------------- 일반(기본 경로) 쪽 텍스트 청크 — 비교 기준
def plain_page_chunks(document_id: str, path: Path):
    """기본 경로와 같은 방식: pypdf 쪽 텍스트 → 정규화 → 개인정보 가림 → chunker.chunk_page.
    (chunk_page가 아직 [TODO 1-2] 상태면 같은 규칙의 참고 구현으로 대신한다.)"""
    from pypdf import PdfReader

    from app.indexing.loader import MIN_PAGE_CHARS, PageRecord, normalize, redact
    out = []
    for i, page in enumerate(PdfReader(str(path)).pages, 1):
        try:
            text = redact(normalize(page.extract_text() or ""))[0]
        except Exception:  # noqa: BLE001
            continue
        if len(text) < MIN_PAGE_CHARS:
            continue
        out.extend(_chunk(PageRecord(document_id, i, text)))
    return out


def _chunk(page):
    from app.indexing import chunker
    try:
        return chunker.chunk_page(page)
    except NotImplementedError:
        return _reference_chunk_page(page)


def _reference_chunk_page(page):
    """chunker.chunk_page와 같은 규칙(TODO 1-2 미구현일 때 비교용으로만 사용)."""
    from app.indexing.chunker import CHUNK_CHARS, OVERLAP_CHARS, Chunk, _pieces, content_hash
    chunks, buf = [], ""
    for piece in _pieces(page.text):
        cand = f"{buf}\n\n{piece}" if buf else piece
        if len(cand) <= CHUNK_CHARS:
            buf = cand
            continue
        if buf:
            chunks.append(buf)
            tail = buf[-OVERLAP_CHARS:]
            buf = f"{tail}\n\n{piece}" if len(tail) + len(piece) + 2 <= CHUNK_CHARS else piece
        else:
            buf = piece
    if buf:
        chunks.append(buf)
    return [Chunk(f"{page.document_id}-p{page.page:03d}-c{i:02d}", page.document_id, page.page, i, t, content_hash(t))
            for i, t in enumerate(chunks)]


# ---------------------------------------------------------------- 저장(임베딩)
def store_extra_chunks(document: dict, chunks: list, embedder, id_pattern: str) -> dict:
    """표 행/그림 청크를 기존 chunks 표에 저장한다. 본문 청크(-cNN)는 건드리지 않는다.
    같은 문서의 이전 표/그림 청크 중 이번에 없는 것은 지운다(근거로 쓰인 것은 은퇴 처리)."""
    from app import db
    from app.indexing.indexer import UPSERT_CHUNK_SQL
    doc_id = document["document_id"]
    db.execute("""INSERT INTO documents (document_id, title, publisher, category, source_url, status)
                  VALUES (%s,%s,%s,%s,%s,'INDEXED') ON CONFLICT (document_id) DO NOTHING""",
               (doc_id, document["title"], document["publisher"], document["category"], document["source_url"]))
    seen, unique = set(), []
    for c in chunks:
        if c.content_hash not in seen:
            seen.add(c.content_hash)
            unique.append(c)
    existing = {(r["chunk_id"], r["content_hash"]) for r in db.fetch_all(
        "SELECT chunk_id, content_hash FROM chunks WHERE document_id=%s AND embedding IS NOT NULL AND retired_at IS NULL "
        "AND chunk_id ~ %s", (doc_id, id_pattern))}
    todo = [c for c in unique if (c.chunk_id, c.content_hash) not in existing]
    vectors = embedder.embed([c.text for c in todo]) if todo else []
    if len(vectors) != len(todo):
        raise ValueError("임베딩 개수가 청크 개수와 다릅니다.")
    keep = [c.chunk_id for c in unique]
    with db.transaction() as conn:
        deleted = conn.execute("""DELETE FROM chunks WHERE document_id=%s AND chunk_id ~ %s AND NOT (chunk_id = ANY(%s))
                                  AND chunk_id NOT IN (SELECT chunk_id FROM evidence)""",
                               (doc_id, id_pattern, keep)).rowcount
        retired = conn.execute("""UPDATE chunks SET retired_at=now(), embedding=NULL,
                                    content_hash = 'retired:' || chunk_id || ':' || content_hash
                                  WHERE document_id=%s AND chunk_id ~ %s AND NOT (chunk_id = ANY(%s))
                                    AND retired_at IS NULL""", (doc_id, id_pattern, keep)).rowcount
        for c, v in zip(todo, vectors):
            conn.execute(UPSERT_CHUNK_SQL, (c.chunk_id, c.document_id, c.page, c.ordinal, c.text, c.content_hash,
                                            v, embedder.model))
    return {"stored": len(todo), "skipped_existing": len(unique) - len(todo), "deleted": deleted, "retired": retired}


def _embedder_or_none():
    s = get_settings()
    if not s.openai_api_key or not s.embedding_model:
        print("임베딩 키·모델 설정이 없습니다(.env). 저장하지 않으려면 --dry-run 을 쓰세요.")
        return None
    from app.indexing.embedder import Embedder
    return Embedder()


def _print_embedding_usage(emb) -> None:
    st = emb.stats
    print(f"임베딩 사용량: 호출 {st.calls}회, 입력 {st.inputs}개, 토큰 {st.prompt_tokens}, 재시도 {st.retries} "
          f"(모델 {emb.model}; 이미 저장된 같은 청크는 다시 임베딩하지 않음)")


def _print_vision_usage(r: dict) -> None:
    for c in r.get("vision_log", []):
        if c.get("error"):
            print(f"  ! {c['figure_id']} {c['attempt']}회차: {c['error']}"
                  + (" → 출력 한도를 늘려 1회 재시도" if c.get("retryable") and c["attempt"] == 1 else ""))
    u = r["vision_usage"]
    fr = ", ".join(f"{k} {v}" for k, v in sorted(u["finish_reasons"].items())) or "-"
    print(f"Vision 사용량: 그림 {u['figures']}개, API 호출 {u['calls']}회(재시도 {u['retries']}), 실패 {u['failures']}, "
          f"토큰 입력 {u['prompt_tokens']} / 출력 {u['completion_tokens']}(그중 추론 {u['reasoning_tokens']}), "
          f"finish_reason {fr}, {u.get('elapsed_s', '?')}초, 추정 비용 {u['estimated_usd']} USD "
          f"(모델 {u['model']}, 추론 강도 {u['reasoning_effort'] or '미지정'}, 출력 한도 {u['max_completion_tokens']})")


# ---------------------------------------------------------------- survey
def cmd_survey(ids, corpus_dir=None) -> int:
    from app.indexing import figures as F
    from app.indexing import tables as T
    report, missing = [], []
    print(f"{'문서':<5}{'쪽':>4}  {'표(PASS/검토/제외)':<20}{'표 있는 쪽':<16}{'그림(캡션 연결/전체)':<22}")
    for d, path in _docs(ids, corpus_dir):
        if not path.exists():
            missing.append(d["document_id"])
            print(f"{d['document_id']:<5}  원문 없음 → .\\scripts\\fetch-corpus.ps1 -Sample")
            continue
        pages = T.extract_document(path, d["document_id"], d["source_url"])
        tabs = [t for p in pages for t in p.tables]
        figs, finfo = F.extract_figures(path, d["document_id"], d["source_url"])
        cnt = {v: sum(t.verdict == v for t in tabs) for v in (T.PASS, T.REVIEW, T.FAIL)}
        tpages = sorted({t.page for t in tabs if t.verdict != T.FAIL})
        linked = sum(f.caption_status == F.LINKED for f in figs)
        row = {"document_id": d["document_id"], "title": d["title"], "pages": len(pages),
               "tables": {"pass": cnt[T.PASS], "review_pending": cnt[T.REVIEW], "fail": cnt[T.FAIL]},
               "table_pages_excluding_fail": tpages,
               "figures": len(figs), "figures_caption_linked": linked,
               "figures_skipped_small": sum(x.get("skipped_small", 0) for x in finfo),
               "table_detail": [{"table_id": t.table_id, "verdict": t.verdict, "reasons": t.reasons,
                                 "columns": t.columns, "rows": len(t.rows), "title": t.title} for t in tabs]}
        report.append(row)
        print(f"{d['document_id']:<5}{len(pages):>4}  {cnt[T.PASS]}/{cnt[T.REVIEW]}/{cnt[T.FAIL]:<16}"
              f"{','.join(map(str, tpages)) or '-':<16}{linked}/{len(figs)}")
    p = _write("survey.json", {"note": "파서 기준 집계. 실제 표/그림 여부는 원문 쪽을 눈으로 확인해야 한다"
                                       "(docs/advanced/PDF_TABLE_FIGURE_SURVEY.md).", "documents": report})
    ok = bool(report) and not missing
    print(f"결과 파일: {p}")
    print(f"EXTRAS: {'PASS' if ok else 'FAIL'} — survey 문서 {len(report)}개"
          + (f", 원문 없음 {','.join(missing)}" if missing else ""))
    return 0 if ok else 1


# ---------------------------------------------------------------- tables
def run_tables(ids, dry_run: bool, corpus_dir=None, embedder=None, show: int = 2) -> dict:
    from app.indexing import tables as T
    out = {"tables": [], "chunks": 0, "stored": {}, "missing": [], "body_pages": 0}
    records = []
    for d, path in _docs(ids, corpus_dir):
        if not path.exists():
            out["missing"].append(d["document_id"])
            continue
        pages = T.extract_document(path, d["document_id"], d["source_url"])
        tabs = [t for p in pages for t in p.tables]
        records.extend(tabs)
        chunks = [c for t in tabs for c in T.table_chunks(t)]
        out["chunks"] += len(chunks)
        for t in tabs:
            mark = {"PASS": "PASS  ", "REVIEW_PENDING": "검토  ", "FAIL": "제외  "}[t.verdict]
            print(f"  {mark}{t.table_id}  {t.strategy:<5} 열 {t.ncols} 행 {len(t.rows):>2}  "
                  f"{(t.reasons[0] if t.reasons else (t.warnings[0] if t.warnings else ''))[:70]}")
        for c in chunks[:show]:
            print(f"     └ {c.chunk_id}  \"{c.text[:110]}…\"")
        if not dry_run:      # 청크가 0개여도 실행: 이전에 PASS였다가 검토 대기로 바뀐 표의 청크를 지운다
            if embedder is None:
                raise RuntimeError("임베딩 도구가 없습니다.")
            out["stored"][d["document_id"]] = store_extra_chunks(d, chunks, embedder, TABLE_ID_RE)
    out["tables"] = [t.summary() for t in records]
    out["review_file"] = str(T.write_review_queue(records, OUT / "tables_review.json"))
    out["counts"] = {v: sum(t.verdict == v for t in records) for v in (T.PASS, T.REVIEW, T.FAIL)}
    return out


def cmd_tables(ids, dry_run, corpus_dir=None) -> int:
    from app.indexing.tables import AdvancedDependencyError
    emb = None
    if not dry_run:
        emb = _embedder_or_none()
        if emb is None:
            print("EXTRAS: FAIL — tables 저장에 임베딩 설정이 필요합니다(--dry-run 가능).")
            return 1
        from app import db
        db.migrate()
    try:
        r = run_tables(ids, dry_run, corpus_dir, emb)
    except AdvancedDependencyError as exc:
        print(f"EXTRAS: FAIL — {exc}")
        return 1
    c = r["counts"]
    print(f"검토 대기 파일: {r['review_file']}  (REVIEW_PENDING·FAIL 표는 색인하지 않음, 본문 텍스트에는 남음)")
    if r["stored"]:
        print(f"저장: {json.dumps(r['stored'], ensure_ascii=False)}")
    if emb is not None:
        _print_embedding_usage(emb)
    ok = not r["missing"] and (c["PASS"] + c["REVIEW_PENDING"] + c["FAIL"]) > 0
    print(f"EXTRAS: {'PASS' if ok else 'FAIL'} — 표 PASS {c['PASS']}, 검토 {c['REVIEW_PENDING']}, 제외 {c['FAIL']}, "
          f"행 청크 {r['chunks']}개{'(저장 안 함: --dry-run)' if dry_run else ''}"
          + (f", 원문 없음 {','.join(r['missing'])}" if r["missing"] else ""))
    return 0 if ok else 1


# ---------------------------------------------------------------- figures
def run_figures(ids, mode: str, vision_api: bool, dry_run: bool, corpus_dir=None, embedder=None,
                vision_provider=None, fixture_path: Path | None = None) -> dict:
    from app.indexing import figures as F
    fixture = F.FixtureDescriptionProvider(fixture_path or FIXTURE)
    import time
    out = {"figures": [], "chunks": 0, "stored": {}, "missing": [], "vision_calls": 0, "vision_failures": 0,
           "vision_figures": 0}
    t0 = time.perf_counter()
    for d, path in _docs(ids, corpus_dir):
        if not path.exists():
            out["missing"].append(d["document_id"])
            continue
        figs, _ = F.extract_figures(path, d["document_id"], d["source_url"])
        for f in figs:
            fixture.apply(f)
        if vision_api and mode == "vision":
            for f in figs:
                if f.caption_status != F.LINKED or f.validation_status == F.VERIFIED:
                    continue
                png = F.render_png(path, f.page, f.bbox)
                out["vision_figures"] += 1
                if not vision_provider.apply(f, png):
                    out["vision_failures"] += 1
        chunks = F.figure_chunks(figs, mode)
        out["chunks"] += len(chunks)
        out["ai_chunks"] = out.get("ai_chunks", 0) + sum(F.is_ai_text(c.text) for c in chunks)
        for f in figs:
            desc = {"VERIFIED": "설명 검토됨", "UNVERIFIED": "설명 미검토" if f.ai_description else "설명 없음",
                    "REJECTED": "설명 반려"}[f.validation_status]
            if f.vision_status == F.FAILED:
                desc = "Vision 실패"         # 설명 없음(색인·인용 안 함). 사유는 검토 파일의 vision_error
            print(f"  {f.figure_id}  {f.caption_status:<12} {desc:<8} 캡션: {f.caption or '-'}"
                  + (f"  ({f.caption_note})" if f.caption_note else ""))
        for c in chunks:
            if "설명(AI" in c.text:
                print(f"     └ {c.chunk_id}  \"{c.text[:120]}…\"")
        out["figures"].extend(f.as_dict() for f in figs)
        if not dry_run:      # 청크가 0개여도 실행(사라진 그림 청크 정리)
            out["stored"][d["document_id"]] = store_extra_chunks(d, chunks, embedder, FIGURE_ID_RE)
    # 실제 HTTP 요청 수(재시도 포함). 제공자가 세지 않으면(시험용 가짜) 요청한 그림 수로 본다.
    out["vision_calls"] = getattr(vision_provider, "calls", out["vision_figures"]) if vision_provider else 0
    out["vision_retries"] = getattr(vision_provider, "retries", 0) if vision_provider else 0
    out["vision_usage"] = vision_provider.summary() if hasattr(vision_provider, "summary") else None
    if out["vision_usage"] is not None:
        out["vision_usage"]["elapsed_s"] = round(time.perf_counter() - t0, 1)
    review = {"note": "ai_description은 원문이 아니라 AI(또는 예시 fixture)가 만든 설명이다. VERIFIED만 색인된다. "
                      "caption_status=NEEDS_REVIEW 그림은 캡션을 추측하지 않고 색인에서 뺀다. "
                      "vision_status=FAILED 그림은 설명이 비어 있고 색인·인용하지 않는다(사유: vision_error).",
              "mode": mode, "figures": out["figures"]}
    out["vision_log"] = list(getattr(vision_provider, "log", []) or [])
    if out["vision_usage"] is not None:
        review["vision_usage"] = out["vision_usage"]
        review["vision_calls"] = out["vision_log"]          # 호출별 HTTP 상태·finish_reason·토큰·오류
    out["review_file"] = str(_write("figures_review.json", review))
    return out


def cmd_figures(ids, mode, vision_api, dry_run, corpus_dir=None) -> int:
    from app.indexing import figures as F
    from app.indexing.tables import AdvancedDependencyError
    provider = None
    if vision_api:
        if mode != "vision":
            print("EXTRAS: FAIL — --vision-api 는 --mode vision 과 함께 써야 합니다.")
            return 1
        s = get_settings()
        print("주의: Vision API 호출은 비용이 듭니다. 캡션이 연결되고 검토된 설명이 없는 그림마다 1회 호출합니다. "
              "결과는 UNVERIFIED로 저장되며 사람이 검토하기 전에는 색인되지 않습니다.")
        try:
            import os
            provider = F.OpenAIVisionProvider(s.openai_api_key, os.environ.get("SS01_VISION_MODEL") or s.chat_model,
                                              reasoning_effort=os.environ.get("SS01_VISION_REASONING_EFFORT")
                                              or s.reasoning_effort)
        except F.VisionUnavailable as exc:
            print(f"EXTRAS: FAIL — {exc}")
            return 1
    emb = None
    if not dry_run:
        emb = _embedder_or_none()
        if emb is None:
            print("EXTRAS: FAIL — figures 저장에 임베딩 설정이 필요합니다(--dry-run 가능).")
            return 1
        from app import db
        db.migrate()
    try:
        r = run_figures(ids, mode, vision_api, dry_run, corpus_dir, emb, provider)
    except AdvancedDependencyError as exc:
        print(f"EXTRAS: FAIL — {exc}")
        return 1
    figs = r["figures"]
    linked = sum(f["caption_status"] == F.LINKED for f in figs)
    verified = sum(f["validation_status"] == F.VERIFIED for f in figs)
    print(f"검토 파일: {r['review_file']}")
    if vision_api and r.get("vision_usage"):
        _print_vision_usage(r)
    if emb is not None:
        _print_embedding_usage(emb)
    ok = not r["missing"]
    print(f"EXTRAS: {'PASS' if ok else 'FAIL'} — 그림 {len(figs)}개, 캡션 연결 {linked}, 검토된 설명 {verified}"
          f"(그중 색인 {r.get('ai_chunks', 0)}), 색인 청크 {r['chunks']}개(mode={mode}{', 저장 안 함' if dry_run else ''})"
          + (f", Vision 호출 {r['vision_calls']}(실패 {r['vision_failures']}, 재시도 {r.get('vision_retries', 0)})"
             if vision_api else "")
          + (f", 원문 없음 {','.join(r['missing'])}" if r["missing"] else ""))
    return 0 if ok else 1


# ---------------------------------------------------------------- compare(오프라인 키워드 비교)
_JOSA = ("에서", "으로", "에게", "은", "는", "이", "가", "을", "를", "의", "에", "로", "와", "과", "도")


def tokens(text: str) -> list[str]:
    out = []
    for t in re.findall(r"[가-힣A-Za-z]+|\d+(?:\.\d+)?", text.lower()):
        for j in _JOSA:
            if re.fullmatch(r"[가-힣]+", t) and t.endswith(j) and len(t) - len(j) >= 2:
                t = t[: -len(j)]
                break
        out.append(t)
    return out


def compact(text: str) -> str:
    return re.sub(r"\s+", "", text or "").lower()


def keyword_score(question: str, text: str) -> int:
    """질문 토큰(중복 제거) 중 청크에 들어 있는 개수. 임베딩·API 없이 도는 단순 점수."""
    body = compact(text)
    return sum(1 for t in dict.fromkeys(tokens(question)) if len(t) >= 2 and t in body)


def top_k(question: str, chunks: list, k: int = 3) -> list[tuple[int, object]]:
    scored = [(keyword_score(question, c.text), c) for c in chunks]
    scored.sort(key=lambda x: (-x[0], x[1].chunk_id))
    return [s for s in scored[:k] if s[0] > 0]


def build_pools(ids, corpus_dir=None) -> dict:
    """before = 기본 경로 쪽 텍스트 청크, after = 본문(PASS 표 영역 제외) 청크 + 표 행 청크."""
    from app.indexing import tables as T
    from app.indexing.loader import MIN_PAGE_CHARS, PageRecord
    pools = {"before": [], "after": [], "tables": [], "missing": []}
    for d, path in _docs(ids, corpus_dir):
        if not path.exists():
            pools["missing"].append(d["document_id"])
            continue
        pools["before"].extend(plain_page_chunks(d["document_id"], path))
        pages = T.extract_document(path, d["document_id"], d["source_url"])
        for p in pages:
            if len(p.body_text) >= MIN_PAGE_CHARS:
                pools["after"].extend(_chunk(PageRecord(d["document_id"], p.page, p.body_text)))
            for t in p.tables:
                pools["tables"].append(t)
                pools["after"].extend(T.table_chunks(t))
    return pools


def _distractors(case: dict, tables: list) -> list[str]:
    col = case.get("row_key_column")
    if not col:
        return []
    for t in tables:
        if t.document_id == case["document_id"] and t.verdict == "PASS" and col in t.columns:
            c = t.columns.index(col)
            # 이어진 표(쪽 넘김)도 함께 본다
            keys = {" ".join((r.cells[c] or "").split()) for tt in tables
                    if tt.document_id == t.document_id and tt.verdict == "PASS" and tt.columns == t.columns
                    for r in tt.rows}
            return sorted(k for k in keys if k and k != case["row_key"])
    return []


def evaluate_case(case: dict, pools: dict, k: int = 3) -> dict:
    res = {"case_id": case.get("case_id"), "question": case["question"], "expected": case["answer"]}
    others = _distractors(case, pools["tables"])
    for name in ("before", "after"):
        hits = top_k(case["question"], [c for c in pools[name] if c.document_id in case.get("search_docs", [case["document_id"]])], k)
        rows = []
        for score, c in hits:
            body = compact(c.text)
            rows.append({"chunk_id": c.chunk_id, "page": c.page, "score": score,
                         "answer_in_chunk": compact(case["answer"]) in body,
                         "row_key_in_chunk": compact(case["row_key"]) in body,
                         "other_rows_in_chunk": sum(compact(o) in body for o in others)})
        top1 = rows[0] if rows else None
        res[name] = {"top": rows,
                     "answer_at3": any(r["answer_in_chunk"] for r in rows),
                     "answer_at1": bool(top1 and top1["answer_in_chunk"]),
                     "page_ok_at1": bool(top1 and top1["page"] == case["page"]
                                         and top1["chunk_id"].startswith(case["document_id"])),
                     "row_scoped_at1": bool(top1 and top1["answer_in_chunk"] and top1["row_key_in_chunk"]
                                            and top1["other_rows_in_chunk"] == 0)}
    return res


def cmd_compare(question, ids, cases_path, corpus_dir=None) -> int:
    from app.indexing import tables as T
    from app.indexing.tables import AdvancedDependencyError
    if cases_path:
        spec = json.loads(Path(cases_path).read_text(encoding="utf-8"))
        cases = spec["cases"]
        ids = ids or sorted({d for c in cases for d in c.get("search_docs", [c["document_id"]])})
    else:
        cases = [{"case_id": "Q", "question": question, "document_id": (ids or ["?"])[0], "page": -1,
                  "answer": "", "row_key": "", "search_docs": ids or SAMPLE_DOCS}]
    try:
        pools = build_pools(ids, corpus_dir)
    except AdvancedDependencyError as exc:
        print(f"EXTRAS: FAIL — {exc}")
        return 1
    if pools["missing"]:
        print(f"EXTRAS: FAIL — 원문 없음 {','.join(pools['missing'])} → .\\scripts\\fetch-corpus.ps1 -Sample")
        return 1
    results = []
    for case in cases:
        r = evaluate_case(case, pools)
        results.append(r)
        print(f"\n[{r['case_id']}] {r['question']}" + (f"  (정답: {r['expected']}, {case['document_id']} p.{case['page']})"
                                                       if case.get("answer") else ""))
        for name, label in (("before", "기본(쪽 텍스트 청크)"), ("after", "심화(본문+표 행 청크)")):
            print(f"  {label}")
            for i, h in enumerate(r[name]["top"], 1):
                flag = ("값+단위 O" if h["answer_in_chunk"] else "값+단위 X") if case.get("answer") else ""
                extra = f", 다른 행 {h['other_rows_in_chunk']}개 섞임" if case.get("answer") else ""
                print(f"    {i}. {h['chunk_id']:<18} p.{h['page']}  점수 {h['score']}  {flag}{extra}")
            if not r[name]["top"]:
                print("    (일치 없음)")
    n = len(results)
    summary = {}
    for name in ("before", "after"):
        summary[name] = {m: sum(r[name][m] for r in results) for m in ("answer_at3", "answer_at1", "page_ok_at1", "row_scoped_at1")}
    review = sum(t.verdict != T.PASS for t in pools["tables"])
    fails = sum(t.verdict == T.FAIL for t in pools["tables"])
    summary.update({"cases": n, "tables_total": len(pools["tables"]), "tables_review_pending": review - fails,
                    "tables_fail": fails, "chunks_before": len(pools["before"]), "chunks_after": len(pools["after"]),
                    "retrieval": "keyword(오프라인). 임베딩 검색 비교는 실행하지 않음(LIVE_PENDING)"})
    _write("compare.json", {"summary": summary, "results": results})
    if cases_path:
        print("\n== 요약(분모 = 사례 수) ==")
        for name, label in (("before", "기본"), ("after", "심화")):
            s = summary[name]
            print(f"  {label}: 값+단위 top-3 {s['answer_at3']}/{n}, top-1 {s['answer_at1']}/{n}, "
                  f"top-1 쪽 일치 {s['page_ok_at1']}/{n}, top-1 한 행만 담김 {s['row_scoped_at1']}/{n}")
        print(f"  표 {summary['tables_total']}개 중 검토 대기 {summary['tables_review_pending']}, 제외 {fails} "
              f"(검색 방식: 키워드, 임베딩 비교는 LIVE_PENDING)")
    ok = n > 0 and all(r["before"]["top"] or r["after"]["top"] for r in results)
    print(f"EXTRAS: {'PASS' if ok else 'FAIL'} — compare 사례 {n}개 (결과 {OUT / 'compare.json'})")
    return 0 if ok else 1


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="(심화·선택) 표·그림 처리 실습 도구")
    sub = ap.add_subparsers(dest="cmd", required=True)
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--ids", nargs="+", help="문서 ID(기본: 실습용 7개)")
    common.add_argument("--corpus-dir", type=Path, help="원문 PDF 폴더(기본: data/corpus/pdf)")
    sub.add_parser("survey", parents=[common], help="문서별 표·그림 개수(파서 기준)")
    t = sub.add_parser("tables", parents=[common], help="표 추출·검증·행 청크")
    t.add_argument("--dry-run", action="store_true", help="저장(임베딩) 없이 결과만")
    f = sub.add_parser("figures", parents=[common], help="그림·캡션·설명")
    f.add_argument("--mode", choices=["caption", "vision"], default="caption",
                   help="caption: 캡션만 색인 / vision: 캡션+검토된 설명")
    f.add_argument("--vision-api", action="store_true", help="(유료) Vision API로 설명 초안 만들기 — 명시할 때만")
    f.add_argument("--dry-run", action="store_true")
    c = sub.add_parser("compare", parents=[common], help="기본 청크 vs 표 행 청크(키워드 점수, 키 불필요)")
    g = c.add_mutually_exclusive_group(required=True)
    g.add_argument("--question")
    g.add_argument("--cases", help="정답 사례 JSON(예: ../data/eval/table_cases.json)")
    a = ap.parse_args(argv)
    try:
        if a.cmd == "survey":
            return cmd_survey(a.ids, a.corpus_dir)
        if a.cmd == "tables":
            return cmd_tables(a.ids, a.dry_run, a.corpus_dir)
        if a.cmd == "figures":
            return cmd_figures(a.ids, a.mode, a.vision_api, a.dry_run, a.corpus_dir)
        return cmd_compare(a.question, a.ids, a.cases, a.corpus_dir)
    except Exception as exc:  # noqa: BLE001
        from app.indexing.tables import AdvancedDependencyError
        if isinstance(exc, AdvancedDependencyError):
            print(f"EXTRAS: FAIL — {exc}")
            return 1
        raise
    finally:
        try:
            from app import db
            db.close_pool()
        except Exception:  # noqa: BLE001
            pass


if __name__ == "__main__":
    sys.exit(main())
