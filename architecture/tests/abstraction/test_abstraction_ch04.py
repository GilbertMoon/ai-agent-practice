"""Chapter 04 abstraction: three pipelines, each Level 1 / Level 2 view partitions the real flow and names the
lecture's building blocks."""
import pytest
from axpaths import ARCH, load
from check_abstraction import abstraction_errors

CH = ARCH / "chapter04"
ABS = load(CH / "public_abstraction.json")
FLOW = load(CH / "public_execution_flow.json")
BLK = {b["block_id"]: b for b in load(CH / "public_building_blocks.json")["blocks"]}
OCC = {o["occurrence_id"]: o for o in FLOW["occurrences"]}
EDGE = {e["edge_id"]: e for e in FLOW["edges"]}
PIPES = ("indexing", "query", "deep-agents")


def groups(pipeline, level):
    pa = next(p for p in ABS["pipelines"] if p["pipeline_id"] == pipeline)
    return next(lv for lv in pa["levels"] if lv["level"] == level)["groups"]


def test_checker_passes_and_levels_are_declared():
    stats = {}
    assert abstraction_errors(ABS, FLOW, OCC, EDGE, BLK, stats) == []
    assert set(stats) == set(PIPES)
    assert ABS["detail_level"] == 3 and ABS["default_level"] == 1


@pytest.mark.parametrize("pipeline", PIPES)
@pytest.mark.parametrize("level", [1, 2])
def test_groups_partition_the_pipeline(pipeline, level):
    members = [m for g in groups(pipeline, level) for m in g["member_occurrence_ids"]]
    assert sorted(members) == sorted(o for o, v in OCC.items() if v["pipeline_id"] == pipeline)
    for g in groups(pipeline, level):
        assert {OCC[m]["lane"] for m in g["member_occurrence_ids"]} == {g["lane"]}


def test_level1_follows_the_lecture_pipeline_order():
    stages = [s["label"] for s in next(p for p in ABS["pipelines"] if p["pipeline_id"] == "query")["stages"]]
    order = ["Metadata Filtering", "Query Rewriting", "Vector · BM25", "RRF · Reranking · Top-K", "근거 충분성", "답변 또는 보류", "평가"]
    pos = [next(i for i, s in enumerate(stages) if key in s) for key in order]
    assert pos == sorted(pos)
    d1 = " ".join(g["label"] + " " + (g["sublabel"] or "") for g in groups("deep-agents", 1))
    for concept in ("write_todos", "retrieval-specialist", "search_evidence", "evidence-verifier", "verify_evidence",
                    "submit_evidence", "재검증", "LCEL", "Guard"):
        assert concept in d1, concept


def test_level2_names_the_retrieval_functions():
    text = " ".join(g["label"] for g in groups("query", 2))
    for fn in ("allowed()", "rewrite()", "vector()", "bm25()", "rrf()", "rerank()", "hits[:k]", "verify()", "covers()", "metrics()"):
        assert fn in text, fn
