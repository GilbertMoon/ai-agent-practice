"""Chapter 03 data: schema (Draft 2020-12) + integrity, and the optional fields added for it stay optional."""
import copy

from axpaths import ARCH, load
from validate_public_data import FILES, integrity, schema_errors

CH3 = ARCH / "chapter03"


def data():
    return {f: load(CH3 / f) for f in FILES}


def test_real_chapter03_data_passes():
    d = data()
    for f, sch in FILES.items():
        assert schema_errors(d[f], sch) == [], f
    errs, _warns, stats = integrity(d)
    assert errs == []
    assert stats["public_source_links"] == 0          # Reference code is NOT_PUBLIC
    assert stats["blocks"] == stats["blocks_with_symbols"] == 18


def test_source_rejects_similar_function_links():
    # plan §4.2 (no branch-name links, no similar-function links): the source object stays closed,
    # so a link to a separate implementation (e.g. a student example) cannot be added to a NOT_PUBLIC entry
    fm = load(CH3 / "public_function_map.json")
    assert not any("counterpart" in s["source"] for s in fm["symbols"])
    bad = copy.deepcopy(fm)
    bad["symbols"][0]["source"]["counterpart"] = {"label": "x", "path": "z.py"}
    assert schema_errors(bad, "public_function_map.schema.json")


def test_badge_anchor_is_optional():
    bb = load(CH3 / "public_building_blocks.json")
    assert any("badge_y" in b["svg_anchor"] for b in bb["blocks"])
    assert not any("badge_y" in b["svg_anchor"] for b in load(ARCH / "chapter02" / "public_building_blocks.json")["blocks"])
    bad = copy.deepcopy(bb)
    bad["blocks"][0]["svg_anchor"]["badge_y"] = -1
    assert schema_errors(bad, "public_building_blocks.schema.json")


def test_mutations_fail_integrity():
    d = data()
    m = copy.deepcopy(d)
    flow = m["public_execution_flow.json"]
    q = next(o for o in flow["occurrences"] if o["pipeline_id"] == "query")
    i = next(o for o in flow["occurrences"] if o["pipeline_id"] == "indexing")
    flow["edges"].append({"edge_id": "e-cross", "kind": "DIRECT_CALL", "from": i["occurrence_id"], "to": q["occurrence_id"],
                          "direction": "CALL", "label": "x", "data": None, "condition": None})
    assert any("crosses pipelines" in e for e in integrity(m)[0])
    m = copy.deepcopy(d)
    sc = next(s for s in m["public_execution_flow.json"]["scenarios"] if s["scenario_id"] == "query.live.normal")
    sc["external_calls"]["embedding_api"] = 0
    assert any("external_calls.embedding_api" in e for e in integrity(m)[0])
