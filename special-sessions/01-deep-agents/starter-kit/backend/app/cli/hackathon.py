"""심화(선택) 해커톤 경로 B 확인 도구. 마지막 줄은 'HACKATHON: PASS|FAIL …'.

    python -m app.cli.hackathon compare-chunks --ids D05            # 경로 A vs B 청킹 비교(키·DB 불필요, PDF 필요)
    python -m app.cli.hackathon compare-chunks --sample             # 실습용 7개 문서
    python -m app.cli.hackathon ingest --ids D05 --path b --dry-run # 색인 LangGraph(임베딩·DB 쓰기 없음)
    python -m app.cli.hackathon ask --offline --question "비계 작업발판 추락을 막으려면?"   # 키 불필요(격리 DB)
    python -m app.cli.hackathon describe-agent                      # 기존 Deep Agents 구성과 경로 B의 대응

ingest에서 --dry-run을 빼면 실제 임베딩 API를 호출해 .env가 가리키는 DB(실험용 SS01_DATABASE_NAME을 정했으면 그 DB)에 저장한다(비용 발생, 경로 A 청크는 교체됨).
ask에서 --offline을 빼면 실제 임베딩 검색 + LLM 답변을 쓴다(비용 발생).
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from app.config import configure_tracing_env, get_settings


def _fail(msg: str) -> int:
    print(f"HACKATHON: FAIL — {msg}")
    return 1


def _doc_paths(ids: list[str], pdf_dir: str | None) -> list[tuple[str, Path | None]]:
    from app.indexing.corpus import load_manifest
    base = Path(pdf_dir) if pdf_dir else get_settings().corpus_dir
    docs = {d["document_id"]: d for d in load_manifest()["documents"]}
    out = []
    for i in ids:
        d = docs.get(i)
        out.append((i, (base / d["filename"]) if d else None))
    return out


def _ids(a) -> list[str]:
    from app.indexing.corpus import SAMPLE_DOCS
    return list(SAMPLE_DOCS) if getattr(a, "sample", False) else (a.ids or [])


def cmd_compare(a) -> int:
    from app.hackathon.lc_ingest import compare_paths
    ids = _ids(a)
    if not ids:
        return _fail("--ids 또는 --sample을 지정하세요.")
    rows, missing, results = [], [], []
    for doc_id, path in _doc_paths(ids, a.pdf_dir):
        if path is None or not path.exists():
            missing.append(doc_id)
            print(f"  {doc_id}: 원문 PDF 없음 → .\\scripts\\fetch-corpus.ps1 -Sample (또는 --pdf-dir 지정)")
            continue
        r = compare_paths(doc_id, path)
        results.append(r)
        A, B = r["a"], r["b"]
        rows.append(r)
        print(f"== {doc_id}  쪽 {A['pages_total']} (텍스트 쪽 A {A['pages_ok']} / B {B['pages_ok']}, "
              f"쪽 본문 동일 {r['page_text_identical']}), 빈 쪽 A {A['empty_pages']} / B {B['empty_pages']}, "
              f"오류 쪽 A {len(A['error_pages'])} / B {len(B['error_pages'])}, 개인정보 가림 A {A['pii_hits'] or '없음'} / B {B['pii_hits'] or '없음'}")
        print(f"   청크 수 A {A['chunks']} / B {B['chunks']}, 평균 길이 A {A['avg_len']} / B {B['avg_len']}, "
              f"최대 A {A['max_len']} / B {B['max_len']}")
        print(f"   같은 텍스트 청크 {r['identical_chunks']}개(합집합 대비 {r['identical_ratio']}), "
              f"시작 위치가 한쪽에만 있는 경계 A {r['boundary_only_a']} / B {r['boundary_only_b']}")
        print(f"   문장 중간 시작 청크 A {A['mid_sentence_starts']} / B {B['mid_sentence_starts']}, "
              f"겹침 글자 합 A {A['overlap_chars']} / B {B['overlap_chars']}")
        for n in B.get("notes") or []:
            print(f"   (경로 B 메모) {n}")
        for s in r["samples"][:2]:
            print(f"   경계 예시 p.{s['page']}: …{s['before']} | {s['path_b_starts']}…"
                  f"{' (문장 중간)' if s['mid_sentence'] else ''}")
    if a.json:
        Path(a.json).write_text(json.dumps(results, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"  JSON 저장: {a.json}")
    if rows:
        ta, tb = sum(r["a"]["chunks"] for r in rows), sum(r["b"]["chunks"] for r in rows)
        same = sum(r["identical_chunks"] for r in rows)
        print(f"== 합계 {len(rows)}개 문서: 청크 A {ta} / B {tb}, 같은 텍스트 청크 {same}개")
    if missing or not rows:
        return _fail(f"비교 {len(rows)}개, 원문 없음 {', '.join(missing) or '-'}")
    print(f"HACKATHON: PASS — compare-chunks {len(rows)}개 문서 비교(어느 쪽이 낫다는 판정이 아니라 차이 측정)")
    return 0


def cmd_ingest(a) -> int:
    from app.hackathon.ingest_graph import build_ingest_graph, pending_review, resume, run_ingest
    ids = _ids(a)
    if not ids:
        return _fail("--ids 또는 --sample을 지정하세요.")
    embedder = None
    if not a.dry_run:
        s = get_settings()
        if not s.openai_api_key or not s.embedding_model:
            return _fail("실제 색인에는 OPENAI_API_KEY·임베딩 모델 설정이 필요합니다(비용 발생). 확인만 하려면 --dry-run.")
        from app import db
        from app.indexing.embedder import Embedder
        db.migrate()
        embedder = Embedder()
    graph = build_ingest_graph(embedder=embedder)
    ok_all = True
    for doc_id, path in _doc_paths(ids, a.pdf_dir):
        if path is None or not path.exists():
            print(f"  {doc_id}: 원문 PDF 없음")
            ok_all = False
            continue
        state, config = run_ingest(graph, doc_id, path, chunker=a.path, loader=a.loader, dry_run=a.dry_run)
        if pending_review(graph, config):
            print(f"  {doc_id}: 품질 경계 → human_review 앞에서 멈춤(checkpoint 저장). "
                  f"{'--approve-borderline로 승인 후 재개' if a.approve_borderline else '승인하려면 --approve-borderline'}")
            if a.approve_borderline:
                state = resume(graph, config, "approve")
        print(f"== {doc_id} (청커 {a.path}, 시작 로더 {a.loader}) 상태 {state.get('status', 'WAITING_REVIEW')}")
        for b in state.get("branch", []):
            print(f"   - {b}")
        ids_preview = [c["chunk_id"] for c in state.get("chunks", [])[:3]]
        if ids_preview:
            print(f"   chunk_id 예: {', '.join(ids_preview)}")
        ok_all &= state.get("status") in ("DRY_RUN", "INDEXED")
    if embedder is not None:
        st = embedder.stats
        print(f"== 사용량: 임베딩 호출 {st.calls}회, 입력 {st.inputs}개, 토큰 {st.prompt_tokens}, 재시도 {st.retries} "
              f"(모델 {embedder.model})")
    mode = "dry-run(임베딩·DB 쓰기 없음)" if a.dry_run else "실제 색인"
    if not ok_all:
        return _fail(f"ingest {mode}: 일부 문서가 DRY_RUN/INDEXED에 이르지 못함(위 분기 기록 확인)")
    print(f"HACKATHON: PASS — ingest {mode} {len(ids)}개 문서, 청커 {a.path}")
    return 0


def cmd_ask(a) -> int:
    from app.hackathon.query_graph import ask, build_query_graph, make_chat_answerer, root_trace_id, template_answer
    if a.offline:
        from app.agents.offline import KeywordRetriever
        from app.cli.replay import use_offline
        use_offline()                                    # 격리 DB(<메인>_offline) + 합성 교육용 코퍼스
        retriever, answerer, mode = KeywordRetriever(), template_answer, "오프라인(키워드 검색 + 원문 인용 템플릿)"
    else:
        s = get_settings()
        if not s.live_ready:
            return _fail("Live 질의에는 OPENAI_API_KEY·CHAT_MODEL·임베딩 모델이 필요합니다. 키 없이 확인하려면 --offline.")
        from app.retrieval import Retriever
        retriever, answerer, mode = Retriever(), make_chat_answerer(), f"Live({s.chat_model})"
    graph = build_query_graph(retriever, answerer)
    s = get_settings()
    trace_id = None
    if s.langsmith_tracing:
        from langchain_core.tracers.context import collect_runs
        with collect_runs() as cb:
            out = ask(graph, a.question, k=a.k, metadata={"mode": "offline" if a.offline else "live"})
        trace_id = root_trace_id(cb.traced_runs)
        _flush_traces()
    else:
        out = ask(graph, a.question, k=a.k, metadata={"mode": "offline" if a.offline else "live"})
    print(f"== 질문: {a.question}")
    print(f"== 모드: {mode}")
    print("== 분기 기록")
    for b in out.get("branch", []):
        print(f"   - {b}")
    print(f"== 근거: {', '.join(e['chunk_id'] for e in out.get('evidence', [])) or '없음'}")
    if out.get("answer"):
        print("== 답변")
        print(out["answer"])
    print(f"== 판단: {out.get('decision')} ({out.get('reason_code')}) — {out.get('reason')}")
    print("== " + _ask_usage_line(a.offline, retriever, answerer))
    if not s.langsmith_tracing:
        print("== LangSmith: 꺼짐(터미널로만 확인)")
    elif trace_id:
        print(f"== LangSmith: 추적 켜짐 — 프로젝트 {s.langsmith_project}, 실행 이름 ss01_hackathon_ask, trace_id {trace_id}")
    else:
        print(f"== LangSmith: 추적 설정은 켜짐(프로젝트 {s.langsmith_project})이지만 Trace가 만들어지지 않았습니다 — "
              "LANGSMITH_* 환경변수·키를 확인하세요.")
    if out.get("decision") not in ("ANSWER", "HOLD"):
        return _fail("그래프가 판단 없이 끝났습니다.")
    print(f"HACKATHON: PASS — ask 그래프 정상 종료, 판단 {out['decision']}({out['reason_code']})")
    return 0


def _flush_traces() -> None:
    """짧은 CLI가 끝나기 전에 LangSmith 전송 대기열을 비운다(전송 실패가 결과를 막지 않는다)."""
    try:
        from langchain_core.tracers.langchain import wait_for_all_tracers
        wait_for_all_tracers()
    except Exception:  # noqa: BLE001
        pass


def _ask_usage_line(offline: bool, retriever, answerer) -> str:
    if offline:
        return "사용량: 유료 호출 없음(오프라인 키워드 검색 + 템플릿 답변)"
    st = getattr(getattr(retriever, "embedder", None), "stats", None)
    u = getattr(answerer, "usage", None) or {}
    from app.pricing import call_cost
    cost = call_cost(u.get("model") or get_settings().chat_model, u.get("input_tokens", 0), u.get("output_tokens", 0))
    return (f"사용량: 질의 임베딩 {st.calls if st else '?'}회(토큰 {st.prompt_tokens if st else '?'}), "
            f"LLM 호출 {u.get('calls', 0)}회(입력 {u.get('input_tokens', 0)}·출력 {u.get('output_tokens', 0)} 토큰, "
            f"그중 추론 {u.get('reasoning_tokens', 0)}), LLM 추정 비용 {cost if cost is not None else 'N/A'} USD")


def cmd_describe(_a) -> int:
    from app.hackathon import describe_existing_agent
    d = describe_existing_agent()
    print("== 기존 SafetyMate Deep Agent 구성(builder.py 상수)")
    print(f"   Coordinator Tool: {', '.join(d['coordinator']['tools'])}")
    print(f"   계획(write_todos): {'있음' if d['coordinator']['planning'] else '없음'}, "
          f"위임(task): {'있음' if d['coordinator']['delegation'] else '없음'}")
    for name, tools in d["subagents"].items():
        print(f"   Subagent {name}: {', '.join(tools)}")
    print(f"   파일시스템: 읽기 {', '.join(d['filesystem']['read'])} / 쓰기 {', '.join(d['filesystem']['write'])}")
    print(f"   HITL Tool: {d['hitl_tool']} (Coordinator에 {'있음' if d['hitl_in_coordinator'] else '없음'})")
    print(f"   제외한 built-in: {', '.join(d['excluded_builtins'])}")
    print(f"   Checkpointer: {d['checkpointer']}")
    print("== 경로 B ↔ Deep Agents 대응")
    for m in d["mapping"]:
        print(f"   {m['path_b']:<36} ↔ {m['deep_agents']}")
    ok = d["hitl_in_coordinator"] and d["coordinator"]["planning"] and d["coordinator"]["delegation"]
    if not ok:
        return _fail("builder.py 구성이 예상과 다릅니다(write_todos·task·HITL Tool 확인).")
    print(f"HACKATHON: PASS — describe-agent Subagent {len(d['subagents'])}개, HITL {d['hitl_tool']}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(prog="app.cli.hackathon")
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("compare-chunks")
    c.add_argument("--ids", nargs="+")
    c.add_argument("--sample", action="store_true")
    c.add_argument("--pdf-dir")
    c.add_argument("--json", help="비교 결과 JSON 저장 경로(선택)")
    i = sub.add_parser("ingest")
    i.add_argument("--ids", nargs="+")
    i.add_argument("--sample", action="store_true")
    i.add_argument("--path", choices=["a", "b"], default="b", help="청커: a=직접 만든 chunker, b=RecursiveCharacterTextSplitter")
    i.add_argument("--loader", choices=["a", "b"], default="b", help="처음 쓸 로더: a=PdfReader, b=PyPDFLoader")
    i.add_argument("--dry-run", action="store_true", help="임베딩·DB 쓰기 없이 흐름만 확인")
    i.add_argument("--approve-borderline", action="store_true", help="품질 경계로 멈추면 승인하고 재개")
    i.add_argument("--pdf-dir")
    q = sub.add_parser("ask")
    q.add_argument("--question", required=True)
    q.add_argument("--offline", action="store_true")
    q.add_argument("--k", type=int, default=5)
    sub.add_parser("describe-agent")
    a = ap.parse_args()
    configure_tracing_env()     # .env의 LangSmith 설정을 환경변수로 옮긴다(#320과 같은 방식, #326 K4)
    from app.hackathon.lc_ingest import AdvancedDepsMissing
    try:
        return {"compare-chunks": cmd_compare, "ingest": cmd_ingest, "ask": cmd_ask,
                "describe-agent": cmd_describe}[a.cmd](a)
    except AdvancedDepsMissing as exc:
        return _fail(str(exc))
    except NotImplementedError as exc:
        return _fail(f"경로 A 코드가 아직 TODO 상태입니다({exc}). 1교시 TODO 1-1·1-2를 먼저 완성하세요.")
    finally:
        if get_settings().langsmith_tracing:
            _flush_traces()                  # ingest 등 다른 하위 명령의 Trace도 전송을 마치고 끝낸다
        try:
            from app import db
            db.close_pool()
        except Exception:  # noqa: BLE001
            pass


if __name__ == "__main__":
    sys.exit(main())
