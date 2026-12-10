"""Chapter 03 abstraction: Level 1 (data flow · external services · Ch02 유지 / Ch03 신규) and Level 2 (the
lecture's building concepts) are faithful, partitioning views of the real flow."""
import pytest
from axpaths import ARCH, load
from check_abstraction import abstraction_errors

CH = ARCH / "chapter03"
ABS = load(CH / "public_abstraction.json")
FLOW = load(CH / "public_execution_flow.json")
FM = load(CH / "public_function_map.json")
BLK = {b["block_id"]: b for b in load(CH / "public_building_blocks.json")["blocks"]}
OCC = {o["occurrence_id"]: o for o in FLOW["occurrences"]}
EDGE = {e["edge_id"]: e for e in FLOW["edges"]}
SYM = {s["symbol_id"]: s for s in FM["symbols"]}


def groups(pipeline, level):
    pa = next(p for p in ABS["pipelines"] if p["pipeline_id"] == pipeline)
    return next(lv for lv in pa["levels"] if lv["level"] == level)["groups"]


def test_checker_passes_and_levels_are_declared():
    stats = {}
    assert abstraction_errors(ABS, FLOW, OCC, EDGE, BLK, stats) == []
    assert set(stats) == {"query", "indexing"}
    assert ABS["detail_level"] == 3 and ABS["default_level"] == 1


@pytest.mark.parametrize("pipeline", ["query", "indexing"])
@pytest.mark.parametrize("level", [1, 2])
def test_groups_partition_the_pipeline(pipeline, level):
    members = [m for g in groups(pipeline, level) for m in g["member_occurrence_ids"]]
    assert sorted(members) == sorted(o for o, v in OCC.items() if v["pipeline_id"] == pipeline)
    for g in groups(pipeline, level):
        assert {OCC[m]["lane"] for m in g["member_occurrence_ids"]} == {g["lane"]}


def test_level1_shows_external_services_and_retained_vs_new():
    q1 = groups("query", 1)
    ext = {g["label"] for g in q1 if g["lane"] == "EXTERNAL"}
    assert any("Embedding API" in x for x in ext) and any("Supabase" in x for x in ext) and any("LLM API" in x for x in ext)
    subs = " ".join((g["sublabel"] or "") for g in q1)
    assert "Ch02 유지" in subs and "Ch03 신규" in subs
    i1 = groups("indexing", 1)
    assert {g["lane"] for g in i1} == {"BACKEND", "EXTERNAL"}           # the script has no browser
    assert any("Supabase" in g["label"] for g in i1 if g["lane"] == "EXTERNAL")
    # no service group mixes services
    for p in ("query", "indexing"):
        for g in groups(p, 1):
            if g["lane"] == "EXTERNAL":
                svc = {SYM[OCC[m]["symbol_id"]]["kind"] for m in g["member_occurrence_ids"]}
                assert svc <= {"EXTERNAL_SERVICE", "DATA_OBJECT"}


def test_level2_names_the_lecture_concepts():
    text = " ".join(g["label"] + " " + (g["sublabel"] or "") for p in ("query", "indexing") for g in groups(p, 2))
    for concept in ("Loader", "품질 Gate", "Document", "Splitter", "Embedding", "Supabase v2", "Retriever",
                    "build_context", "LCEL", "Structured Output", "Citation Validation", "Abstention"):
        assert concept in text, concept
