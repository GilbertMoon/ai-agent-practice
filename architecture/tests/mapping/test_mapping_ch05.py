"""Chapter 05 mapping: every step value comes from really running the public lab, the figure keeps the original
progress SVG, and the recorded source ranges are current."""
import hashlib
import json
import re
import subprocess
import sys

import pytest
from axpaths import ARCH, ROOT, load

CH = ARCH / "chapter05"
FLOW = load(CH / "public_execution_flow.json")
OCC = {o["occurrence_id"]: o for o in FLOW["occurrences"]}


def run(*args):
    return subprocess.run([sys.executable, *args], cwd=ROOT, capture_output=True, text=True, encoding="utf-8")


def sc(pipe, key):
    return next(s for s in FLOW["scenarios"] if s["pipeline_id"] == pipe and s["scenario_key"] == key)


def step(s, occ):
    return next(d for d in s["step_details"] if d["occurrence_id"] == occ)


def table(d, title):
    return next(t for t in d["tables"] if t["title"] == title)


def test_cli_validators_cover_chapter05():
    for script in ("validate_public_data.py", "check_abstraction.py", "check_source_links.py"):
        r = run("architecture/scripts/" + script)
        assert r.returncode == 0, r.stdout + r.stderr
        assert json.loads(r.stdout)["chapters"]["chapter05"]["status"] == "PASS", script
    for script in ("build_block_svg.py", "build_abstraction.py", "build_standalone.py"):
        r = run("architecture/scripts/" + script, "--check")
        assert r.returncode == 0 and '"chapter05": "UP_TO_DATE"' in r.stdout, script + r.stdout


def test_source_ranges_are_current():
    r = run("architecture/scripts/pin_source_links.py", "--chapter-dir", str(CH), "--relocate", "--dry-run")
    assert json.loads(r.stdout)["relocate"]["moved"] == []


def test_data_is_reproduced_by_running_the_lab():
    """langgraph가 있는 환경에서만 실행한다. CI에서는 Chapter 05 offline regression이 실행한다."""
    pytest.importorskip("langgraph")
    r = run("architecture/scripts/build_graph_lab_data.py", "--check")
    assert r.returncode == 0, r.stdout + r.stderr


def test_generated_svg_reduces_to_original_bytes():
    bb = load(CH / "public_building_blocks.json")
    gen = (CH / "figures" / "building_blocks.svg").read_text(encoding="utf-8")
    s = gen[:gen.index('<g class="ax-supplement"')] + "</svg>"
    s = re.sub(r'<g class="ax-block" [^>]*>', "", s)
    s = re.sub(r'<rect class="ax-hl" [^>]*/></g>', "", s)
    s = re.sub(r'^<svg class="ax-blocks-svg" data-generated-from="[^"]+" data-supplement-from="720" '
               r'xmlns="http://www.w3.org/2000/svg" width="1280" height="(\d+)" viewBox="0 0 1280 \1" ',
               '<svg xmlns="http://www.w3.org/2000/svg" width="1280" height="720" viewBox="0 0 1280 720" ', s)
    assert hashlib.sha256(s.encode("utf-8")).hexdigest() == bb["svg_source"]["sha256"]
    assert hashlib.sha256((ROOT / bb["svg_source"]["path"]).read_bytes()).hexdigest() == bb["svg_source"]["sha256"]
    assert set(re.findall(r'data-block-id="([^"]+)"', gen)) == {b["block_id"] for b in bb["blocks"]}
    assert not re.search(r"<script|<foreignObject|\son[a-z]+\s*=|javascript:", gen, re.I)


def test_current_blocks_are_backed_by_code():
    blocks = {b["block_id"] for b in load(CH / "public_building_blocks.json")["blocks"]}
    used = {b for s in load(CH / "public_function_map.json")["symbols"] for b in s["block_ids"]}
    assert used <= blocks
    assert {b for b in blocks if b.startswith(("bb.graph.", "bb.workflow.", "bb.check."))} <= used


def test_fixed_edges_have_no_branching():
    """Chapter 05에는 조건부 Edge가 없다. Node 사이 연결은 조건 없는 고정 Edge 한 줄이다."""
    nodes = {"query": ["q-retrieve", "q-generate", "q-validate"],
             "indexing": ["i-check", "i-load", "i-split", "i-embed", "i-store", "i-verify"]}
    for names in nodes.values():
        got = [(e["from"], e["to"], e["condition"]) for e in FLOW["edges"] if e["from"] in names and e["to"] in names]
        assert got == [(a, b, None) for a, b in zip(names, names[1:])]
    for s in FLOW["scenarios"]:                       # 실패해도 모든 Node를 지난다
        if s["pipeline_id"] in nodes and s["scenario_key"] != "invalid-input":
            assert set(nodes[s["pipeline_id"]]) <= set(s["occurrence_ids"]), s["scenario_id"]


def test_reducer_appends_and_other_keys_overwrite():
    for s in FLOW["scenarios"]:
        for d in s["step_details"]:
            for t in d.get("tables", []):
                if t["title"] != "State 변경: 실행 전 → 후":
                    continue
                for key, before, after, rule in t["rows"]:
                    assert (rule == "이어 붙이기 (Reducer)") == (key == "trace")
                    if key == "trace":
                        old, new = json.loads(before), json.loads(after)
                        assert new[:len(old)] == old and len(new) == len(old) + 1
                if d["verdict"] == "SKIP":
                    assert [r[0] for r in t["rows"]] == ["trace"], (s["scenario_id"], d["occurrence_id"])


def test_lecture_expectations_hold():
    want = {"normal": ("COMPLETED", "8개", "FALL-01", "1"), "old-version": ("COMPLETED", "30일", "LADDER-01", "1")}
    for key, (status, answer, source, calls) in want.items():
        out = dict(table(step(sc("query", key), "q-print"), "최종 결과")["rows"])
        assert (out["status"], out["answer"], json.loads(out["sources"]), out["model_calls"]) == (status, answer, [source], calls)
    for key, evidence in (("value-missing", "VALUE_NOT_FOUND"), ("no-evidence", "NO_EVIDENCE"), ("ambiguous", "AMBIGUOUS")):
        s = sc("query", key)
        assert "q-model" not in s["occurrence_ids"] and evidence in s["outcome"]["result"]
    assert "RETRIEVE_FAILED" in sc("query", "retrieve-error")["outcome"]["result"]
    assert "모델 호출 1" in sc("query", "generate-error")["outcome"]["result"]
    assert "CITATION_NOT_ALLOWED" in sc("query", "fake-citation")["outcome"]["result"]
    assert "q-retrieve" not in sc("query", "invalid-input")["occurrence_ids"]
    results = {k: sc("indexing", k)["outcome"]["result"] for k in ("normal", "duplicate", "parse-error", "embed-error", "verify-mismatch")}
    assert results == {"normal": "ACTIVE · 저장 행 3 · 활성 예", "duplicate": "SKIPPED · 저장 행 3 · 활성 예",
                       "parse-error": "ERROR · 저장 행 0 · 활성 아니요", "embed-error": "ERROR · 저장 행 0 · 활성 아니요",
                       "verify-mismatch": "FAILED · 저장 행 3 · 활성 아니요"}
    assert sc("checks", "compare")["outcome"]["result"] == "18/18 같음"
    assert sc("checks", "matrix")["outcome"]["result"] == "14/14 PASS"
    assert sc("checks", "mutation")["outcome"]["result"] == "6/7 검출 · 1종 생존"


def test_unexecuted_things_are_marked():
    s = sc("checks", "deep-agent-boundary")
    assert s["kind"] == "HANDOFF_EXPLANATION" and OCC["c-agent"]["executed_in_modes"] == []
    assert all("c-agent" not in x["occurrence_ids"] for x in FLOW["scenarios"] if x["kind"] == "EXECUTION")
    rel = load(CH / "public_release.json")
    assert {v["status"] for v in rel["verification"] if v["axis"] in ("RAG_OPERATION", "SEMANTIC")} == {"NOT_VERIFIED"}


def test_assignment_answer_is_not_explained():
    t = table(step(sc("checks", "mutation"), "c-mutate"), "변이별 결과")
    assert [r[0] for r in t["rows"] if r[2] == "SURVIVED"] == ["tie_order"]
    assert "과제 4" in sc("checks", "mutation")["description"]
