"""Chapter 06 abstraction: three pipelines, each Level 1 / Level 2 view partitions the real flow."""
import pytest
from axpaths import ARCH, load
from check_abstraction import abstraction_errors

CH = ARCH / "chapter06"
ABS = load(CH / "public_abstraction.json")
FLOW = load(CH / "public_execution_flow.json")
BLK = {b["block_id"]: b for b in load(CH / "public_building_blocks.json")["blocks"]}
OCC = {o["occurrence_id"]: o for o in FLOW["occurrences"]}
EDGE = {e["edge_id"]: e for e in FLOW["edges"]}
PIPES = ("query", "indexing", "checks")


def pipe(pipeline):
    return next(p for p in ABS["pipelines"] if p["pipeline_id"] == pipeline)


def groups(pipeline, level):
    return next(lv for lv in pipe(pipeline)["levels"] if lv["level"] == level)["groups"]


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


def test_level1_follows_the_lecture_order():
    for pipeline, order in (("query", ["입력 검사", "open_turn", "retrieve", "generate", "abstain", "close_turn"]),
                            ("indexing", ["작업 시작", "파일 확인", "interrupt", "재개", "저장", "State"])):
        labels = [s["label"] for s in pipe(pipeline)["stages"]]
        pos = [next(i for i, s in enumerate(labels) if key in s) for key in order]
        assert pos == sorted(pos), pipeline


def test_level2_names_every_node():
    text = [g["label"] for p in PIPES for g in groups(p, 2)]
    for name in ("open_turn", "retrieve", "generate", "validate", "abstain", "close_turn", "check_file", "load", "split", "prepare_review",
                 "review (1회째)", "review (2회째)", "embed_store", "verify"):
        assert name in text, name
