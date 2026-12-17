"""Chapter 06 data: schema (Draft 2020-12) and integrity; broken copies must fail."""
import copy

from axpaths import ARCH, load
from validate_public_data import FILES, integrity, schema_errors

CH = ARCH / "chapter06"


def data():
    return {f: load(CH / f) for f in FILES}


def test_real_chapter06_data_passes():
    d = data()
    for f, sch in FILES.items():
        assert schema_errors(d[f], sch) == [], f
    errs, _warns, stats = integrity(d)
    assert errs == []
    assert stats["scenarios"] == 29 and stats["blocks"] == 32
    assert stats["public_source_links"] == len(d["public_function_map.json"]["symbols"])
    assert stats.get("public_source_pending", 0) == 0


def test_every_execution_scenario_has_complete_step_details():
    for s in load(CH / "public_execution_flow.json")["scenarios"]:
        assert [d["occurrence_id"] for d in s["step_details"]] == s["occurrence_ids"], s["scenario_id"]
        assert s["lesson_ref"] and s["reproduce"], s["scenario_id"]


def test_mutations_fail_integrity():
    d = data()
    m = copy.deepcopy(d)
    s = m["public_execution_flow.json"]["scenarios"][0]
    s["step_details"].append(dict(s["step_details"][0]))
    assert any("duplicate step_details" in e for e in integrity(m)[0])
    m = copy.deepcopy(d)
    s = m["public_execution_flow.json"]["scenarios"][0]
    s["step_details"][0] = {**s["step_details"][0], "occurrence_id": "q-failed"}
    assert any("outside the scenario" in e for e in integrity(m)[0])
    m = copy.deepcopy(d)
    m["public_execution_flow.json"]["edges"].append({"edge_id": "e-cross", "kind": "DIRECT_CALL", "from": "i-run", "to": "q-run",
                                                     "direction": "CALL", "label": "x", "data": None, "condition": None})
    assert any("crosses pipelines" in e for e in integrity(m)[0])
