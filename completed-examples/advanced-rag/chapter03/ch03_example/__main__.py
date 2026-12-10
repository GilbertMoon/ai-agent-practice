"""python -m ch03_example <명령> — 외부 호출 없는 Chapter 03 실습 CLI. 결과는 JSON으로 출력한다."""
from __future__ import annotations

import argparse
import json
import sys

from ch03_example import chunking, fixtures, pipeline
from ch03_example.context import compare_policies
from ch03_example.retriever import RetrieverCallRecorder, document_to_row
from ch03_example.store import VectorIndex, build_index, short_id, to_document_summary

COMMANDS = ("corpus", "documents", "split-compare", "config-compare", "chunk-ids", "index", "version",
            "retrieve", "context", "ask", "scenarios")


def _config(args) -> chunking.SplitterConfig:
    return chunking.SplitterConfig(args.size, args.overlap)


def run(args) -> object:
    if args.command == "corpus":
        return [{"document_key": d["document_key"], "title": d["title"], "pages": len(d["pages"]),
                 "chars": [len(t) for _, t in sorted(d["pages"].items())],
                 "sha256": fixtures.document_sha256(d)[:16] + "…"} for d in fixtures.DOCUMENTS]
    if args.command == "documents":
        docs = chunking.page_documents(fixtures.find(args.document))
        return [{"page_content_chars": len(d.page_content), "page_content_head": d.page_content[:40],
                 "metadata": {k: (v[:16] + "…" if k == "sha256" else v) for k, v in d.metadata.items()}}
                for d in docs]
    if args.command == "split-compare":
        return chunking.compare_splitters(_config(args))
    if args.command == "config-compare":
        return chunking.compare_configs()
    if args.command == "chunk-ids":
        doc = fixtures.find(args.document)
        chunks = chunking.split_documents(chunking.page_documents(doc), _config(args))
        other = chunking.split_documents(chunking.page_documents(doc, version=2), _config(args))
        return {"chunks": [{"chunk_id": short_id(c.metadata["chunk_id"]), "page": c.metadata["page"],
                            "start_index": c.metadata["start_index"], "chars": len(c.page_content),
                            "doc_id": c.metadata["doc_id"], "splitter_config_id": c.metadata["splitter_config_id"]}
                           for c in chunks],
                "same_text_version2_ids_differ": all(a.metadata["chunk_id"] != b.metadata["chunk_id"]
                                                      for a, b in zip(chunks, other)),
                "full_chunk_id_example": chunks[0].metadata["chunk_id"]}
    if args.command == "index":
        index = VectorIndex(config=_config(args))
        first = [vars(r) for r in (index.index_document(d) for d in fixtures.DOCUMENTS)]
        second = [vars(r) for r in (index.index_document(d) for d in fixtures.DOCUMENTS)]
        return {"first_run": first, "second_run": second, "searchable_chunks": index.searchable_chunks(),
                "embedding_document_calls_total": index.embeddings.document_calls}
    if args.command == "version":
        index, _ = build_index()
        base = fixtures.find("SYN3-RAILING")
        v2 = fixtures.edited(base, 1, "가상 기준 개정: 중간 난간대는 상부 난간대와 바닥면의 중간에 설치한다.")
        steps = [{"step": "v2 적재 시도(v1 ACTIVE)", **vars(index.index_document(v2))}]
        index.revoke("SYN3-RAILING@v1")
        steps.append({"step": "관리자가 v1을 REVOKED로 변경", "doc_id": "SYN3-RAILING@v1",
                      "state": index.docs["SYN3-RAILING@v1"].state})
        steps.append({"step": "v2 다시 적재", **vars(index.index_document(v2))})
        steps.append({"step": "v1 바이트 다시 적재", **vars(index.index_document(base))})
        hits = index.search("중간 난간대 설치 위치", 4)
        return {"steps": steps, "search_doc_ids": sorted({h["doc_id"] for h in hits if h["document_key"] == "SYN3-RAILING"}),
                "states": {d.doc_id: d.state for d in index.docs.values() if d.document_key == "SYN3-RAILING"}}
    if args.command == "retrieve":
        index, _ = build_index()
        recorder = RetrieverCallRecorder()
        docs = pipeline.make_retriever(index, args.k).invoke(args.question, config={"callbacks": [recorder]})
        return {"retriever": recorder.summary(), "type": type(docs[0]).__name__ if docs else None,
                "documents": [to_document_summary(d) for d in docs],
                "first_metadata_keys": sorted(docs[0].metadata) if docs else []}
    if args.command == "context":
        index, _ = build_index()
        docs = pipeline.make_retriever(index, args.k).invoke(args.question)
        return compare_policies([document_to_row(d) for d in docs])
    if args.command == "ask":
        return pipeline.ask(args.question, policy=args.policy, model=args.model, k=args.k)
    if args.command == "scenarios":
        return pipeline.run_scenarios()
    raise SystemExit(f"unknown command {args.command}")


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="python -m ch03_example", description=__doc__)
    p.add_argument("command", choices=COMMANDS)
    p.add_argument("--question", default="안전대 착용 상태 점검은 어떻게 하나요?")
    p.add_argument("--document", default="SYN3-HARNESS", choices=[d["document_key"] for d in fixtures.DOCUMENTS])
    p.add_argument("--size", type=int, default=chunking.DEFAULT_CONFIG.chunk_size)
    p.add_argument("--overlap", type=int, default=chunking.DEFAULT_CONFIG.chunk_overlap)
    p.add_argument("--k", type=int, default=4, choices=[1, 2, 3, 4, 5, 6])
    p.add_argument("--policy", default="all", choices=["all", "dedupe", "budget"])
    p.add_argument("--model", default="fixture", choices=["fixture", "unknown-source", "truncated", "abstain"])
    args = p.parse_args(argv)
    try:
        out = run(args)
    except ValueError as exc:
        print(json.dumps({"error": str(exc)}, ensure_ascii=False))
        return 2
    sys.stdout.write(json.dumps(out, ensure_ascii=False, indent=1) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
