"""1교시 확인 도구: PDF 한 개를 로딩·청킹해 보거나(inspect), pgvector 검색 결과를 본다(search, live-check).

    python -m app.cli.knowledge inspect --doc D05                      # 키 불필요(TODO 1-1, 1-2 사용)
    python -m app.cli.knowledge search --query "비계 작업발판 안전난간"   # Live: 질의 임베딩 1회(TODO 1-3, 1-5 사용)
    python -m app.cli.knowledge live-check                             # 1교시 Live 결과 확인(STEP 1 LIVE)
"""
from __future__ import annotations

import argparse
import sys

from app import db
from app.config import configure_tracing_env, get_settings
from app.indexing.corpus import load_manifest

CHECK_QUERY = "비계 작업발판 안전난간 설치 기준"
CHECK_DOCS = {"D05", "D06", "D12", "D13", "D15"}   # 위 질의에 대해 상위 결과로 기대하는 샘플 문서(추락·비계·안전난간)


def inspect(doc_id: str) -> int:
    from app.indexing.chunker import chunk_page
    from app.indexing.loader import load_pdf
    d = next((x for x in load_manifest()["documents"] if x["document_id"] == doc_id), None)
    if not d:
        print(f"INSPECT: FAIL — manifest에 없는 문서 ID: {doc_id}")
        return 1
    path = get_settings().corpus_dir / d["filename"]
    if not path.exists():
        print(f"INSPECT: FAIL — 원문이 없습니다: {d['filename']} → .\\scripts\\fetch-corpus.ps1 -Sample")
        return 1
    loaded = load_pdf(doc_id, path)                                    # TODO 1-1
    print(f"== {doc_id} {d['title']}  전체 {loaded.pages_total}쪽, 텍스트 있는 쪽 {len(loaded.pages)}, "
          f"빈 쪽 {loaded.empty_pages}, 개인정보 가림 {loaded.pii_hits or '없음'}")
    total = 0
    for p in loaded.pages:
        chunks = chunk_page(p)                                         # TODO 1-2
        total += len(chunks)
        print(f"  p.{p.page:<3} {len(p.text):>5}자 → 청크 {len(chunks)}개")
        for c in chunks[:2]:
            print(f"     {c.chunk_id}  hash {c.content_hash[:10]}…  \"{' '.join(c.text.split())[:60]}…\"")
    print(f"INSPECT: PASS — 청크 {total}개")
    return 0


def search(query: str, k: int, question_id: str | None = None, record_path: str | None = None) -> list:
    # 검색 + (선택) LangSmith ss01_retrieval 추적. 추적이 꺼져 있어도 같은 SQL·같은 결과다.
    import json
    from pathlib import Path

    from app.tracing import traced_search
    configure_tracing_env()          # .env의 LangSmith 설정을 langsmith가 읽는 환경변수로 옮긴다(#320)
    hits, rec = traced_search(query, k=k, question_id=question_id, flush=True)      # TODO 1-3, 1-5
    print(f"== 질의: {query}  (상위 {k}개, 관련도 하한 이상만)")
    for i, h in enumerate(hits, 1):
        print(f"  {i}. {h.score:.3f}  {h.chunk_id}  {h.title} p.{h.page}")
        print(f"       \"{' '.join(h.text.split())[:90]}…\"")
    if not hits:
        print("  (결과 없음: 색인은 준비됐지만 이 질의와 관련도 하한 이상인 근거가 없습니다. 질의를 바꿔 보세요.)")
    ls = rec["langsmith"]
    print(f"  기록: 질의 임베딩 {rec['embed_ms']}ms · DB 검색 {rec['db_ms']}ms · 점수 {rec['score']}")
    u = rec.get("usage") or {}
    print(f"  사용량: 임베딩 호출 {u.get('embedding_calls', '?')}회(토큰 {u.get('embedding_tokens', '?')}), LLM 호출 없음")
    if not ls["enabled"]:
        print("  LangSmith: 꺼짐(터미널·기록 파일로만 확인)")
    elif ls["trace_id"]:
        print(f"  LangSmith: 추적 켜짐 — 프로젝트 {ls['project']}, 실행 이름 ss01_retrieval, trace_id {ls['trace_id']}")
    else:                                   # 설정은 켜졌지만 Trace가 만들어지지 않음 — '켜짐'이라고 말하지 않는다
        print(f"  LangSmith: 추적 설정은 켜짐(프로젝트 {ls['project']})이지만 Trace가 만들어지지 않았습니다 — "
              "LANGSMITH_* 환경변수·키를 확인하세요.")
    if record_path:
        from app.config import APP_ROOT
        p = Path(record_path)
        if not p.is_absolute():               # 스크립트는 backend 폴더에서 실행되므로 상대 경로는 Kit 폴더 기준으로 푼다
            p = (APP_ROOT / p).resolve()
        p.parent.mkdir(parents=True, exist_ok=True)
        with p.open("a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False, default=str) + "\n")
        print(f"  기록 파일에 1행 추가: {p}")
    return hits


def _index_guard(label: str) -> int | None:
    """색인이 비었으면 질의 임베딩(비용)을 쓰기 전에 원인과 해결 명령을 알려 주고 2를 돌려준다."""
    from app.readiness import describe, index_status
    st = index_status()
    if st["ready"]:
        return None
    print(f"{label}: INDEX_NOT_READY — {describe(st)}")
    return 2


def live_check() -> int:
    s = get_settings()
    if not s.live_ready:
        print("STEP 1 LIVE: FAIL — OPENAI_API_KEY·임베딩 모델 설정이 없습니다.")
        return 1
    guard = _index_guard("STEP 1 LIVE")
    if guard is not None:
        return guard
    row = db.fetch_one("""SELECT count(*) FILTER (WHERE retired_at IS NULL) AS active,
                                 count(embedding) AS with_embedding,
                                 count(*) FILTER (WHERE embedding IS NULL AND retired_at IS NULL) AS missing,
                                 count(DISTINCT document_id) AS docs FROM chunks""")
    print(f"  색인: 활성 청크 {row['active']}개, 임베딩 {row['with_embedding']}개, 누락 {row['missing']}개, 문서 {row['docs']}개")
    hits = search(CHECK_QUERY, 5)
    good = [h for h in hits if h.document_id in CHECK_DOCS]
    ok = row["active"] > 0 and row["missing"] == 0 and bool(good)
    print(f"STEP 1 LIVE: {'PASS' if ok else 'FAIL'} — 기대 문서({', '.join(sorted(CHECK_DOCS))}) 결과 {len(good)}개")
    return 0 if ok else 1


def main() -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("inspect")
    p.add_argument("--doc", required=True)
    q = sub.add_parser("search")
    q.add_argument("--query", required=True)
    q.add_argument("--k", type=int, default=5)
    q.add_argument("--question-id", help="(선택) 품질 기록표의 질문 ID, 예: Q01")
    q.add_argument("--record", help="(선택) 검색 기록을 JSONL로 덧붙일 파일, 예: outputs/records/retrieval.jsonl")
    sub.add_parser("live-check")
    a = ap.parse_args()
    try:
        if a.cmd == "inspect":
            return inspect(a.doc)
        if a.cmd == "search":
            if not get_settings().live_ready:
                print("SEARCH: FAIL — 질의 임베딩에 OPENAI_API_KEY가 필요합니다.")
                return 1
            guard = _index_guard("SEARCH")
            if guard is not None:
                return guard
            hits = search(a.query, a.k, a.question_id, a.record)
            print(f"SEARCH: {'PASS' if hits else 'NO_MATCH'} — {len(hits)}개"
                  + ("" if hits else " (색인 정상, 이 질의의 관련 근거 없음)"))
            return 0 if hits else 1
        return live_check()
    finally:
        db.close_pool()


if __name__ == "__main__":
    sys.exit(main())
