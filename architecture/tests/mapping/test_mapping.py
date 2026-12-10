"""Mapping integrity + block SVG identity (plan §6.3 option B, §9.6)."""
import hashlib
import re
import subprocess
import sys

from axpaths import ARCH, ROOT, load

CH = ARCH / "chapter02"


def run(*args):
    return subprocess.run([sys.executable, *args], cwd=ROOT, capture_output=True, text=True, encoding="utf-8")


def test_validate_public_data_cli_passes():
    r = run("architecture/scripts/validate_public_data.py")
    assert r.returncode == 0, r.stdout + r.stderr


def test_block_svg_is_up_to_date_and_original_untouched():
    r = run("architecture/scripts/build_block_svg.py", "--check")
    assert r.returncode == 0, r.stdout
    bb = load(CH / "public_building_blocks.json")
    assert hashlib.sha256((ROOT / bb["svg_source"]["path"]).read_bytes()).hexdigest() == bb["svg_source"]["sha256"]


def test_generated_svg_reduces_to_original_bytes():
    """Removing only the added wrappers/overlays must give back the original lecture SVG byte-for-byte."""
    bb = load(CH / "public_building_blocks.json")
    gen = (CH / "figures" / "building_blocks.svg").read_text(encoding="utf-8")
    s = re.sub(r'<g class="ax-block" [^>]*>', "", gen)
    s = re.sub(r'<rect class="ax-hl" [^>]*/></g>', "", s)
    s = s.replace('<svg class="ax-blocks-svg" data-generated-from="' + bb["svg_source"]["path"] + '" ', "<svg ", 1)
    assert hashlib.sha256(s.encode("utf-8")).hexdigest() == bb["svg_source"]["sha256"]


def test_sixteen_blocks_with_ids_and_states():
    bb = load(CH / "public_building_blocks.json")
    gen = (CH / "figures" / "building_blocks.svg").read_text(encoding="utf-8")
    ids = re.findall(r'data-block-id="([^"]+)"', gen)
    assert len(ids) == 16 == len(set(ids)) == len(bb["blocks"])
    assert set(ids) == {b["block_id"] for b in bb["blocks"]}
    learning = {b["block_id"]: b["learning_state"] for b in bb["blocks"]}
    assert learning["bb.engine.langchain"] == "CURRENT"
    assert learning["bb.engine.langgraph"] == "FUTURE"
    impl = {b["block_id"]: b["implementation_state"] for b in bb["blocks"]}
    assert impl["bb.engine.langgraph"] == "NOT_IMPLEMENTED"  # Chapter 02 does not use LangGraph


def test_no_langgraph_symbols_and_langsmith_separate():
    fm = load(CH / "public_function_map.json")
    flow = load(CH / "public_execution_flow.json")
    assert not [s for s in fm["symbols"] if "bb.engine.langgraph" in s["block_ids"]]
    occ = {o["occurrence_id"]: o for o in flow["occurrences"]}
    for sc in flow["scenarios"]:
        if sc["pipeline_id"] == "query":
            assert sc["external_calls"]["trace_api"] == 0
            assert not any(occ[o]["symbol_id"] == "sym.ext.langsmith" for o in sc["occurrence_ids"])
    assert any(s["pipeline_id"] == "observability" for s in flow["scenarios"])
    assert {p["pipeline_id"]: p["kind"] for p in flow["pipelines"]}["indexing"] == "HANDOFF"


def test_mock_and_fixture_make_no_external_calls():
    flow = load(CH / "public_execution_flow.json")
    for sc in flow["scenarios"]:
        if sc["kind"] == "EXECUTION" and "LIVE" not in sc["modes"]:
            assert sum(sc["external_calls"].values()) == 0, sc["scenario_id"]


def test_required_error_scenarios_present():
    flow = load(CH / "public_execution_flow.json")
    keys = {s["scenario_key"] for s in flow["scenarios"] if s["pipeline_id"] == "query"}
    for k in ["normal", "no-evidence", "model-abstained", "output-invalid", "unknown-source", "citation-contract",
              "http-422", "http-403", "http-429", "http-503-db", "http-503-model", "network-error", "body-read"]:
        assert k in keys, k


def test_no_fake_source_links():
    fm = load(CH / "public_function_map.json")
    rel = load(CH / "public_release.json")
    for s in fm["symbols"]:
        if s["source"]["status"] == "PUBLIC_VERIFIED":
            assert rel["public_source"] and rel["public_source"]["commit"] in s["source"]["url"]
    r = run("architecture/scripts/check_source_links.py")
    assert r.returncode == 0, r.stdout + r.stderr


def test_generated_svg_has_no_active_content():
    gen = (CH / "figures" / "building_blocks.svg").read_text(encoding="utf-8")
    assert not re.search(r"<script|<foreignObject|\son[a-z]+\s*=|javascript:", gen, re.I)


def test_jsx_source_check_rejects_substring_matches():
    from check_source_links import defined_in_range
    text = "const task = 1;\nfunction ask(e) {}\n<textarea id=\"question\" />\n"
    assert not defined_in_range(text, "src.jsx", "ask(e)", 1, 1)[0]          # "task" is not "ask"
    assert defined_in_range(text, "src.jsx", "ask(e)", 2, 2)[0]
    assert defined_in_range(text, "src.jsx", "textarea#question", 3, 3)[0]
    assert not defined_in_range(text, "src.jsx", "textarea#answer", 3, 3)[0]
