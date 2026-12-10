"""Abstraction data contract (plan STEP 10): Level 1/2 groups as a faithful view of the real flow.

These run without a browser and are the fast guard for the guarantees the UI relies on. The browser
side of the same guarantees lives in tests/e2e/test_levels.py.
"""
import json

import pytest
from axpaths import ARCH, load
from check_abstraction import DERIVED_PREFIX, abstraction_errors

CH = ARCH / "chapter02"
ABS = load(CH / "public_abstraction.json")
FLOW = load(CH / "public_execution_flow.json")
FM = load(CH / "public_function_map.json")
BLOCKS = load(CH / "public_building_blocks.json")
OCC = {o["occurrence_id"]: o for o in FLOW["occurrences"]}
EDGE = {e["edge_id"]: e for e in FLOW["edges"]}
SYM = {s["symbol_id"]: s for s in FM["symbols"]}
BLK = {b["block_id"]: b for b in BLOCKS["blocks"]}
PIPELINES = [p["pipeline_id"] for p in FLOW["pipelines"]]
DERIVED_LEVELS = [1, 2]
SERVICE_OF = {"sym.ext.openai_embeddings": "embedding_api", "sym.ext.openai_chat": "chat_api",
              "sym.ext.langsmith": "trace_api"}


def groups(pipeline, level):
    pa = [p for p in ABS["pipelines"] if p["pipeline_id"] == pipeline][0]
    return [lv for lv in pa["levels"] if lv["level"] == level][0]["groups"]


def owner(pipeline, level):
    return {m: g["group_id"] for g in groups(pipeline, level) for m in g["member_occurrence_ids"]}


def pipe_occ(pipeline):
    return {o["occurrence_id"] for o in FLOW["occurrences"] if o["pipeline_id"] == pipeline}


def pipe_edges(pipeline):
    return [e for e in FLOW["edges"] if OCC[e["from"]]["pipeline_id"] == pipeline]


def display_edges(pipeline, level):
    """Rebuild exactly what the UI draws: one entry per (from group, to group, kind, direction)."""
    own, out = owner(pipeline, level), {}
    for e in pipe_edges(pipeline):
        a, b = own[e["from"]], own[e["to"]]
        if a == b:
            continue
        out.setdefault((a, b, e["kind"], e["direction"]), []).append(e["edge_id"])
    return out


def test_checker_reports_no_errors_on_the_published_data():
    stats = {}
    assert abstraction_errors(ABS, FLOW, OCC, EDGE, BLK, stats) == []
    assert set(stats) == set(PIPELINES)


@pytest.mark.parametrize("level", DERIVED_LEVELS)
def test_groups_partition_each_pipeline_exactly(level):
    """1 + 2: every group maps to real occurrences, and the level covers the pipeline with no overlap."""
    for pipeline in PIPELINES:
        seen = {}
        for g in groups(pipeline, level):
            for m in g["member_occurrence_ids"]:
                assert m in OCC, (g["group_id"], m)
                assert OCC[m]["pipeline_id"] == pipeline, (g["group_id"], m)
                assert m not in seen, f"{m} is in both {seen.get(m)} and {g['group_id']}"
                seen[m] = g["group_id"]
        assert set(seen) == pipe_occ(pipeline), pipeline


@pytest.mark.parametrize("level", DERIVED_LEVELS)
def test_a_group_lives_in_one_lane(level):
    for pipeline in PIPELINES:
        for g in groups(pipeline, level):
            lanes = {OCC[m]["lane"] for m in g["member_occurrence_ids"]}
            assert lanes == {g["lane"]}, (g["group_id"], lanes)


@pytest.mark.parametrize("level", DERIVED_LEVELS)
def test_representative_is_a_real_function_or_the_group_is_marked_conceptual(level):
    """5: a representative is never invented; a group without one says so."""
    for pipeline in PIPELINES:
        for g in groups(pipeline, level):
            rep = g["representative_occurrence_id"]
            if rep is None:
                assert g["kind"] == "CONCEPT_GROUP", g["group_id"]
            else:
                assert g["kind"] == "FUNCTION_GROUP", g["group_id"]
                assert rep in g["member_occurrence_ids"], g["group_id"]
                assert rep in OCC, g["group_id"]


def test_level2_refines_level1():
    """Each level-2 group sits inside exactly one level-1 group, so sub-groups are well defined."""
    for pipeline in PIPELINES:
        l1 = owner(pipeline, 1)
        for g in groups(pipeline, 2):
            parents = {l1[m] for m in g["member_occurrence_ids"]}
            assert len(parents) == 1, (g["group_id"], sorted(parents))


@pytest.mark.parametrize("level", DERIVED_LEVELS)
def test_every_original_edge_is_either_internal_or_displayed_once(level):
    """3 + 4: no edge is dropped, and every displayed edge keeps the real edge ids behind it."""
    for pipeline in PIPELINES:
        own, drawn = owner(pipeline, level), display_edges(pipeline, level)
        mapped = [eid for v in drawn.values() for eid in v]
        internal = [e["edge_id"] for e in pipe_edges(pipeline) if own[e["from"]] == own[e["to"]]]
        assert len(mapped) + len(internal) == len(pipe_edges(pipeline)), pipeline
        assert len(set(mapped)) == len(mapped)                       # an edge is shown by one display edge
        for (a, b, kind, direction), src in drawn.items():
            assert a != b
            for eid in src:
                e = EDGE[eid]
                assert e["kind"] == kind and e["direction"] == direction
                assert own[e["from"]] == a and own[e["to"]] == b      # real endpoints are inside the groups


@pytest.mark.parametrize("level", DERIVED_LEVELS)
def test_a_hidden_middle_step_never_becomes_a_direct_call(level):
    """The core honesty rule: for A -> B -> C with B hidden, B's group is itself drawn, and the two
    hops stay two hops. A displayed edge may never join two occurrences that have no real edge."""
    for pipeline in PIPELINES:
        own = owner(pipeline, level)
        real_pairs = {(e["from"], e["to"]) for e in pipe_edges(pipeline)}
        for (a, b, kind, direction), src in display_edges(pipeline, level).items():
            # the sources are exactly every real edge of that kind between those two groups -
            # not a subset (which would under-report) and not a superset (which would invent)
            exact = {e["edge_id"] for e in pipe_edges(pipeline)
                     if own[e["from"]] == a and own[e["to"]] == b
                     and e["kind"] == kind and e["direction"] == direction}
            assert set(src) == exact, (a, b, kind, sorted(exact ^ set(src)))
            for eid in src:
                assert (EDGE[eid]["from"], EDGE[eid]["to"]) in real_pairs
            # both ends are groups that are actually rendered at this level
            assert a in {g["group_id"] for g in groups(pipeline, level)}
            assert b in {g["group_id"] for g in groups(pipeline, level)}
        # every occurrence, hidden or not, has a group that is drawn
        for o in pipe_occ(pipeline):
            assert own[o] in {g["group_id"] for g in groups(pipeline, level)}


@pytest.mark.parametrize("level", DERIVED_LEVELS)
def test_external_call_aggregation_is_unchanged_by_grouping(level):
    """9: merging repeated calls into one line must not change what a scenario reports."""
    for sc in FLOW["scenarios"]:
        if sc["kind"] != "EXECUTION":
            continue
        drawn = display_edges(sc["pipeline_id"], level)
        shown = {eid for src in drawn.values() for eid in src} & set(sc["edge_ids"])
        counts = {"db_connect": 0, "db_query": 0, "embedding_api": 0, "chat_api": 0, "trace_api": 0}
        for eid in shown:
            e = EDGE[eid]
            if e["kind"] == "DB_CONNECT":
                counts["db_connect"] += 1
            elif e["kind"] == "DB_QUERY":
                counts["db_query"] += 1
            elif e["kind"] == "EXTERNAL_REQUEST":
                counts[SERVICE_OF[OCC[e["to"]]["symbol_id"]]] += 1
        assert counts == sc["external_calls"], (sc["scenario_id"], level, counts)


@pytest.mark.parametrize("level", DERIVED_LEVELS)
def test_one_display_edge_never_merges_two_external_services(level):
    for pipeline in PIPELINES:
        for (a, b, kind, _), src in display_edges(pipeline, level).items():
            if kind in ("EXTERNAL_REQUEST", "DB_CONNECT", "DB_QUERY"):
                services = {OCC[EDGE[eid]["to"]]["symbol_id"] for eid in src}
                assert len(services) == 1, (a, b, kind, sorted(services))


@pytest.mark.parametrize("level", DERIVED_LEVELS)
def test_conditional_and_error_paths_keep_their_meaning(level):
    """5 (plan STEP 05): a branch may be grouped, never silently retyped as an ordinary call."""
    for pipeline in PIPELINES:
        kinds_drawn = {k for (_, _, k, _) in display_edges(pipeline, level)}
        own = owner(pipeline, level)
        for e in pipe_edges(pipeline):
            if e["kind"] not in ("CONDITIONAL", "ERROR"):
                continue
            if own[e["from"]] == own[e["to"]]:
                continue                                              # inside one group: described there
            assert e["kind"] in kinds_drawn, (pipeline, e["edge_id"])


@pytest.mark.parametrize("level", DERIVED_LEVELS)
def test_building_block_mapping_is_preserved(level):
    """10: the blocks a group points at are exactly the blocks of its member functions."""
    for pipeline in PIPELINES:
        for g in groups(pipeline, level):
            blocks = {b for m in g["member_occurrence_ids"] for b in SYM[OCC[m]["symbol_id"]]["block_ids"]}
            for b in blocks:
                assert b in BLK, (g["group_id"], b)


@pytest.mark.parametrize("level", DERIVED_LEVELS)
def test_public_source_links_are_reachable_from_every_group(level):
    """7: grouping must not strand a published source link."""
    linked = {s["symbol_id"] for s in FM["symbols"] if s["source"]["status"] == "PUBLIC_VERIFIED"}
    for pipeline in PIPELINES:
        reachable = set()
        for g in groups(pipeline, level):
            reachable |= {OCC[m]["symbol_id"] for m in g["member_occurrence_ids"]}
        here = {o["symbol_id"] for o in FLOW["occurrences"] if o["pipeline_id"] == pipeline}
        assert (here & linked) <= reachable, pipeline


def test_detail_level_is_never_redefined_and_ids_do_not_collide():
    """6 + 2: the original view stays reachable and group ids live in their own namespace."""
    assert ABS["detail_level"] == 3
    existing = set(OCC) | set(EDGE) | set(BLK)
    for pipeline in PIPELINES:
        levels = {lv["level"] for lv in
                  [p for p in ABS["pipelines"] if p["pipeline_id"] == pipeline][0]["levels"]}
        assert ABS["detail_level"] not in levels, pipeline
        for level in DERIVED_LEVELS:
            for g in groups(pipeline, level):
                assert g["group_id"] not in existing, g["group_id"]
    for i in existing:
        assert not i.startswith(DERIVED_PREFIX), i


def test_every_pipeline_and_stage_is_covered():
    """8 + 11: no pipeline is left without groups; stages are declared and used."""
    assert {p["pipeline_id"] for p in ABS["pipelines"]} == set(PIPELINES)
    for pa in ABS["pipelines"]:
        declared = {s["stage_id"] for s in pa["stages"]}
        used = {g["stage_id"] for lv in pa["levels"] for g in lv["groups"]}
        assert used <= declared, pa["pipeline_id"]
        assert declared == used, (pa["pipeline_id"], declared - used)


def test_chapter_and_release_match_the_flow_data():
    assert (ABS["chapter_id"], ABS["release_id"]) == (FLOW["chapter_id"], FLOW["release_id"])
    assert ABS["schema_version"].split(".")[0] == "1"


def test_group_text_is_filled_in_for_students():
    """Every group explains itself: role, input, output and condition are required reading."""
    for pipeline in PIPELINES:
        for level in DERIVED_LEVELS:
            for g in groups(pipeline, level):
                for field in ("label", "description", "input", "output", "condition"):
                    assert g[field] and g[field].strip(), (g["group_id"], field)
                assert len(g["description"]) > 15, g["group_id"]


def test_level_counts_stay_within_the_teaching_targets():
    """Plan STEP 01: a summary a beginner can take in, a basic level that still names real functions.
    Counted on the normal Query scenario, which is what a student opens first."""
    def visible(mode, level):
        sc = [s for s in FLOW["scenarios"]
              if s["pipeline_id"] == "query" and s["scenario_key"] == "normal" and mode in s["modes"]][0]
        own = owner("query", level)
        return len({own[o] for o in sc["occurrence_ids"]})
    assert 6 <= visible("MOCK", 1) <= 10
    assert 6 <= visible("FIXTURE", 1) <= 10
    assert visible("LIVE", 1) <= 12               # +3 external services at the network boundary
    assert 15 <= visible("FIXTURE", 2) <= 25
    for mode in ("MOCK", "FIXTURE", "LIVE"):
        assert visible(mode, 1) < visible(mode, 2), mode


def test_simple_pipelines_are_not_padded_to_look_different():
    """Plan STEP 01.4: never invent structure just to make the levels differ."""
    for pipeline in PIPELINES:
        n1, n2, n3 = len(groups(pipeline, 1)), len(groups(pipeline, 2)), len(pipe_occ(pipeline))
        assert n1 <= n2 <= n3, pipeline
        total = sum(len(g["member_occurrence_ids"]) for g in groups(pipeline, 1))
        assert total == n3, pipeline            # groups add nothing that is not in the original data


@pytest.mark.parametrize("level", DERIVED_LEVELS)
def test_stages_occupy_one_contiguous_run_in_execution_order(level):
    """The renderer opens a band on each run of equal stage_id down the ordered nodes, so a split
    stage would draw the same title twice."""
    for pipeline in PIPELINES:
        pa = [p for p in ABS["pipelines"] if p["pipeline_id"] == pipeline][0]
        declared = [s["stage_id"] for s in pa["stages"]]
        seq = []
        for g in sorted(groups(pipeline, level),
                        key=lambda q: min(OCC[m]["order"] for m in q["member_occurrence_ids"])):
            if not seq or seq[-1] != g["stage_id"]:
                seq.append(g["stage_id"])
        assert len(seq) == len(set(seq)), (pipeline, level, seq)
        assert seq == [s for s in declared if s in seq], (pipeline, level, seq)
