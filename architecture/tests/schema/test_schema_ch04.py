"""Chapter 04 data: schema (Draft 2020-12) + integrity, and the optional fields it adds stay optional and closed."""
import copy

from axpaths import ARCH, load
from validate_public_data import FILES, integrity, schema_errors

CH4 = ARCH / "chapter04"


def data():
    return {f: load(CH4 / f) for f in FILES}


def test_real_chapter04_data_passes():
    d = data()
    for f, sch in FILES.items():
        assert schema_errors(d[f], sch) == [], f
    errs, _warns, stats = integrity(d)
    assert errs == []
    assert stats["public_source_links"] >= 50                # pinned to a public commit
    assert stats.get("public_source_pending", 0) == 0
    assert stats["scenarios"] == 35 and stats["blocks"] == 35


def test_pending_source_has_path_but_never_a_url():
    fm = load(CH4 / "public_function_map.json")
    src = next(s for s in fm["symbols"] if s["source"]["status"] == "PUBLIC_VERIFIED")
    fm = copy.deepcopy(fm)                                    # simulate the pre-pin state of one symbol
    s0 = next(s for s in fm["symbols"] if s["symbol_id"] == src["symbol_id"])
    s0["source"] = {k: v for k, v in s0["source"].items() if k != "url"}
    s0["source"]["status"] = "PUBLIC_PENDING"
    assert schema_errors(fm, "public_function_map.schema.json") == []
    bad = copy.deepcopy(fm)
    s0 = next(s for s in bad["symbols"] if s["symbol_id"] == src["symbol_id"])
    s0["source"]["url"] = ("https://github.com/GilbertMoon/ai-agent-practice/blob/" + "0" * 40 + "/"
                           + s0["source"]["path"] + "#L1-L2")
    assert schema_errors(bad, "public_function_map.schema.json")
    bad = copy.deepcopy(fm)
    s0 = next(s for s in bad["symbols"] if s["symbol_id"] == src["symbol_id"])
    del s0["source"]["end_line"]                              # a range is all or nothing
    assert schema_errors(bad, "public_function_map.schema.json")
    bad = copy.deepcopy(fm)
    s0 = next(s for s in bad["symbols"] if s["source"]["status"] == "NOT_PUBLIC")
    s0["source"]["path"] = "completed-examples/advanced-rag/chapter04/x.py"   # NOT_PUBLIC never carries a location
    assert schema_errors(bad, "public_function_map.schema.json")


def test_step_details_are_optional_and_closed():
    flow = load(CH4 / "public_execution_flow.json")
    assert all(s.get("step_details") for s in flow["scenarios"] if s["kind"] == "EXECUTION")
    lean = copy.deepcopy(flow)
    for s in lean["scenarios"]:
        for k in ("step_details", "lesson_ref", "reproduce"):
            s.pop(k, None)
    assert schema_errors(lean, "public_execution_flow.schema.json") == []
    bad = copy.deepcopy(flow)
    bad["scenarios"][0]["step_details"][0]["verdict"] = "OK"
    assert schema_errors(bad, "public_execution_flow.schema.json")
    bad = copy.deepcopy(flow)
    bad["scenarios"][0]["step_details"][0]["extra"] = 1
    assert schema_errors(bad, "public_execution_flow.schema.json")


def test_mutations_fail_integrity():
    d = data()
    m = copy.deepcopy(d)
    sc = m["public_execution_flow.json"]["scenarios"][0]
    sc["step_details"].append(dict(sc["step_details"][0]))
    assert any("duplicate step_details" in e for e in integrity(m)[0])
    m = copy.deepcopy(d)
    sc = m["public_execution_flow.json"]["scenarios"][0]
    sc["step_details"][0] = {**sc["step_details"][0], "occurrence_id": "q-compare"}
    assert any("outside the scenario" in e for e in integrity(m)[0])
    m = copy.deepcopy(d)
    sd = next(x for s in m["public_execution_flow.json"]["scenarios"] for x in s["step_details"] if x.get("tables"))
    sd["tables"][0]["rows"][0].append("extra")
    assert any("row width" in e for e in integrity(m)[0])
    m = copy.deepcopy(d)
    flow = m["public_execution_flow.json"]
    q = next(o for o in flow["occurrences"] if o["pipeline_id"] == "query")
    dd = next(o for o in flow["occurrences"] if o["pipeline_id"] == "deep-agents")
    flow["edges"].append({"edge_id": "e-cross", "kind": "DIRECT_CALL", "from": dd["occurrence_id"], "to": q["occurrence_id"],
                          "direction": "CALL", "label": "x", "data": None, "condition": None})
    assert any("crosses pipelines" in e for e in integrity(m)[0])


def test_release_base_path_still_closed():
    rel = load(CH4 / "public_release.json")
    assert rel["public_source"]["base_path"] == "book/lessons/advanced-rag/chapter04" and rel["release_status"] == "APPROVED"
    bad = copy.deepcopy(rel)
    bad["public_source"] = {"repo": "GilbertMoon/ai-agent-practice", "commit": "0" * 40,
                            "base_path": "practice/advanced-rag/chapter04", "approved": False}
    assert schema_errors(bad, "public_release.schema.json")
