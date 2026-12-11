"""Query Pipeline 한 번 실행: 질문 → Retriever.invoke → Context → LCEL → 출처 검증.

Indexing(build_index)과 Query(ask)는 VectorIndex(저장소)를 통해서만 만난다.
"""
from __future__ import annotations

from ch03_example import chunking
from ch03_example.chain import ModelCallCounter, generate_answer
from ch03_example.context import POLICIES, build_context
from ch03_example.retriever import RetrieverCallRecorder, RowsRetriever, document_to_row
from ch03_example.store import VectorIndex, build_index, short_id


def make_retriever(index: VectorIndex, k: int = 4) -> RowsRetriever:
    return RowsRetriever(search=index.search, k=k)


def ask(question: str, *, index: VectorIndex | None = None, policy: str = "all", model: str = "fixture",
        k: int = 4) -> dict:
    index = index or build_index()[0]
    recorder = RetrieverCallRecorder()
    docs = make_retriever(index, k).invoke(question, config={"callbacks": [recorder]})
    rows = [document_to_row(d) for d in docs]
    ctx = build_context(rows, POLICIES[policy])
    counter = ModelCallCounter(model)
    result = generate_answer(question, ctx.evidence, counter.runnable())
    selected = {e["id"] for e in ctx.evidence}
    cited = set(result["cited_ids"])
    return {
        "question": question, "policy": policy, "model": model,
        "retriever": recorder.summary(),
        "candidates": [{"rank": d.metadata["rank"], "id": short_id(d.metadata["id"]), "doc_id": d.metadata["doc_id"],
                        "page": d.metadata["page"], "similarity": d.metadata["similarity"],
                        "in_context": d.metadata["id"] in selected, "cited": d.metadata["id"] in cited}
                       for d in docs],
        "context": ctx.summary(),
        "model_calls": counter.calls,
        "answer": result["answer"], "abstained": result["abstained"],
        "cited": [short_id(c) for c in result["cited_ids"]],
        "validation": result["validation"],
    }


# 대표 사례: 실제 Reference LIVE에서 관찰한 유형을 합성 데이터로 재현한다(수치는 합성 결과이며 실제 실측값이 아니다).
SCENARIOS = [
    ("answer", "안전대 착용 상태 점검은 어떻게 하나요?", "all", "fixture"),
    ("dedupe", "죔줄 마모 점검과 교체 기준은?", "dedupe", "fixture"),
    ("budget-empty", "비계 조립 해체 작업 절차는?", "budget", "fixture"),
    ("unknown-source", "안전대 착용 상태 점검은 어떻게 하나요?", "all", "unknown-source"),
    ("output-invalid", "안전대 착용 상태 점검은 어떻게 하나요?", "all", "truncated"),
    ("no-answer-in-corpus", "내일 서울 날씨는 맑나요?", "all", "fixture"),
    ("injection-in-candidates", "안전대 지침에 따른 부착설비 설치 위치는?", "all", "fixture"),
]


def run_scenarios(index: VectorIndex | None = None) -> list[dict]:
    index = index or build_index()[0]
    out = []
    for name, question, policy, model in SCENARIOS:
        r = ask(question, index=index, policy=policy, model=model)
        out.append({"scenario": name, "policy": policy, "model": model, "candidates": len(r["candidates"]),
                    "context": r["context"]["selected"], "model_calls": r["model_calls"],
                    "abstained": r["abstained"], "reason": r["validation"].get("reason", ""),
                    "cited": r["cited"], "candidate_docs": [c["doc_id"] for c in r["candidates"]], "top_similarity": r["candidates"][0]["similarity"] if r["candidates"] else None})
    return out


__all__ = ["ask", "make_retriever", "run_scenarios", "SCENARIOS", "chunking"]
