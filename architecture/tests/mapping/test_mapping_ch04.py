"""Chapter 04 mapping: three pipelines, every pre-computed step value reproduced from the public synthetic code,
block figure = original lecture SVG + wrappers + supplement band, source locations checked in the working tree."""
import hashlib
import importlib.util
import json
import re
import socket
import subprocess
import sys

import pytest
from axpaths import ARCH, ROOT, load

CH = ARCH / "chapter04"
LAB = ROOT / "book" / "lessons" / "advanced-rag" / "chapter04" / "ch04_strategy_lab.py"
DEEP = ROOT / "completed-examples" / "advanced-rag" / "chapter04"
FLOW = load(CH / "public_execution_flow.json")


def run(*args):
    return subprocess.run([sys.executable, *args], cwd=ROOT, capture_output=True, text=True, encoding="utf-8")


def sc(pipe, key):
    return next(s for s in FLOW["scenarios"] if s["pipeline_id"] == pipe and s["scenario_key"] == key)


def step(s, occ):
    return next(d for d in s["step_details"] if d["occurrence_id"] == occ)


def lab():
    spec = importlib.util.spec_from_file_location("ch04_strategy_lab_for_tests", LAB)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def test_cli_validators_cover_chapter04():
    for script in ("validate_public_data.py", "check_abstraction.py", "check_source_links.py"):
        r = run("architecture/scripts/" + script)
        assert r.returncode == 0, r.stdout + r.stderr
        assert json.loads(r.stdout)["chapters"]["chapter04"]["status"] == "PASS", script
    r = run("architecture/scripts/validate_public_data.py", "--chapter-dir", str(CH))
    assert r.returncode == 0 and json.loads(r.stdout)["status"] == "PASS", r.stdout
    for script in ("build_block_svg.py", "build_abstraction.py", "build_standalone.py"):
        r = run("architecture/scripts/" + script, "--check")
        assert r.returncode == 0 and '"chapter04": "UP_TO_DATE"' in r.stdout, script + r.stdout


def test_pending_locations_resolve_in_working_tree():
    r = run("architecture/scripts/check_source_links.py", "--chapter-dir", str(CH))
    out = json.loads(r.stdout)
    assert r.returncode == 0 and out["status"] == "PASS", out
    assert out["public_links_checked"] == 0 and out["pending_locations_checked"] >= 50
    assert out.get("pending", []) == []                        # every file and symbol exists, ranges verified
    r = run("architecture/scripts/pin_source_links.py", "--chapter-dir", str(CH), "--relocate", "--dry-run")
    assert json.loads(r.stdout)["relocate"]["moved"] == []    # recorded ranges are current


def test_generated_svg_reduces_to_original_bytes():
    bb = load(CH / "public_building_blocks.json")
    gen = (CH / "figures" / "building_blocks.svg").read_text(encoding="utf-8")
    s = gen[:gen.index('<g class="ax-supplement"')] + "</svg>"
    s = re.sub(r'<g class="ax-block" [^>]*>', "", s)
    s = re.sub(r'<rect class="ax-hl" [^>]*/></g>', "", s)
    s = re.sub(r'^<svg class="ax-blocks-svg" data-generated-from="[^"]+" data-supplement-from="720" '
               r'xmlns="http://www.w3.org/2000/svg" width="1280" height="1250" viewBox="0 0 1280 1250" ',
               '<svg xmlns="http://www.w3.org/2000/svg" width="1280" height="720" viewBox="0 0 1280 720" ', s)
    assert hashlib.sha256(s.encode("utf-8")).hexdigest() == bb["svg_source"]["sha256"]
    assert hashlib.sha256((ROOT / bb["svg_source"]["path"]).read_bytes()).hexdigest() == bb["svg_source"]["sha256"]
    assert not re.search(r"<script|<foreignObject|\son[a-z]+\s*=|javascript:", gen, re.I)


def test_blocks_cover_chapter04_and_earlier_chapters():
    bb = load(CH / "public_building_blocks.json")
    ids = [b["block_id"] for b in bb["blocks"]]
    assert len(ids) == 35 == len(set(ids))
    for b in ("bb.retrieval.bm25", "bb.retrieval.vector", "bb.retrieval.hybrid", "bb.retrieval.rrf", "bb.retrieval.rewrite",
              "bb.retrieval.rerank", "bb.retrieval.metadata-filter", "bb.evidence.sufficiency", "bb.evidence.answer-validation",
              "bb.evaluation.metrics", "bb.agent.deep-agents", "bb.agent.planning", "bb.agent.tool-calling",
              "bb.agent.subagent", "bb.agent.guard", "bb.previous.lcel", "bb.previous.citation", "bb.previous.indexing",
              "bb.previous.vector-store"):
        assert b in ids, b
    gen = (CH / "figures" / "building_blocks.svg").read_text(encoding="utf-8")
    assert set(re.findall(r'data-block-id="([^"]+)"', gen)) == set(ids)


def test_three_separate_pipelines_and_scenarios():
    assert [p["pipeline_id"] for p in FLOW["pipelines"]] == ["indexing", "query", "deep-agents"]
    occ = {o["occurrence_id"]: o for o in FLOW["occurrences"]}
    assert all(occ[e["from"]]["pipeline_id"] == occ[e["to"]]["pipeline_id"] for e in FLOW["edges"])
    keys = {(s["pipeline_id"], s["scenario_key"]) for s in FLOW["scenarios"]}
    for k in ("normal", "bm25-wins", "vector-wins", "hybrid", "rewrite", "rerank", "compound", "compound-k1", "no-evidence",
              "ambiguous", "value-missing", "conflict", "conflict-k1", "permission-filter", "no-filter-leak",
              "prompt-injection", "negation", "evaluation"):
        assert ("query", k) in keys, k
    for k in ("normal", "limit-model-calls", "loop", "token-limit", "guard-bad-tool", "replan", "injection",
              "force-ambiguous", "no-evidence", "value-missing", "bad-source", "no-submit", "model-error"):
        assert ("deep-agents", k) in keys, k
    assert sc("indexing", "ch03-pdf")["kind"] == "HANDOFF_EXPLANATION"
    for s in FLOW["scenarios"]:
        assert s["lesson_ref"] and s["reproduce"], s["scenario_id"]
        if s["kind"] == "EXECUTION":
            assert {d["occurrence_id"] for d in s["step_details"]} == set(s["occurrence_ids"]), s["scenario_id"]


QRE = re.compile(r'ask --profile (\S+) --k (\d) --question "(.*)"$')


@pytest.mark.parametrize("key", [s["scenario_key"] for s in FLOW["scenarios"]
                                 if s["pipeline_id"] == "query" and s["scenario_key"] != "evaluation"])
def test_query_steps_reproduce_from_the_lab(key):
    s, L = sc("query", key), lab()
    profile, k, q = QRE.search(s["reproduce"]).groups()
    r = L.ask(q, profile, int(k))
    final = dict(step(s, "q-print")["tables"][0]["rows"])
    assert final["status"] == r["status"] and final["answer"] == r["answer"]
    assert final["Top-K"] == (", ".join(r["hits"]) or "(없음)")
    assert final["selected"] == (", ".join(r["selected"]) or "(없음)")
    assert final["검색용 질문"] == r["search_question"]
    assert step(s, "q-verify")["output"] == f"status={r['status']} · selected={r['selected']}"
    # the executed path matches the profile: answer XOR abstain, rerank only where the lab reranks
    occs = set(s["occurrence_ids"])
    assert ("q-answer" in occs) == (r["status"] == "SUFFICIENT") != ("q-abstain" in occs)
    assert ("q-rerank" in occs) == (profile in ("rerank", "advanced"))
    assert ("q-filter" in occs) == (profile != "ch03_like")
    # every comparison table row is the lab's own output
    for t in step(s, "q-print")["tables"][1:]:
        for label, p, kk, hits, status, sel in t["rows"]:
            qq = q if label not in ("Q02", "Q04", "Q05") else next(c["q"] for c in L.QUESTIONS if c["qid"] == label)
            rr = L.ask(qq, p, int(kk))
            assert (hits, status) == (", ".join(rr["hits"]) or "(없음)", rr["status"]), (key, label)


def test_lecture_expectations_hold():
    assert dict(step(sc("query", "rerank"), "q-print")["tables"][0]["rows"])["Top-K"] == "P-7731, P-7730"
    assert dict(step(sc("query", "hybrid"), "q-print")["tables"][0]["rows"])["Top-K"] == "P-7730, P-7731"
    assert "CONFLICT" in sc("query", "conflict")["outcome"]["result"]
    assert "기대와 불일치" in sc("query", "conflict-k1")["outcome"]["result"]
    assert "PARTIAL_COVERAGE" in sc("query", "compound-k1")["outcome"]["result"]
    assert "A-BUDGET" in sc("query", "no-filter-leak")["outcome"]["result"]
    inj = step(sc("query", "prompt-injection"), "q-injection")
    assert "X-UPLOAD" in inj["output"] and inj["verdict"] == "PASS"
    for key in ("no-evidence", "ambiguous", "value-missing", "conflict", "negation", "permission-filter", "compound-k1"):
        s = sc("query", key)
        assert "q-abstain" in s["occurrence_ids"] and step(s, "q-abstain")["verdict"] == "HOLD", key


def test_evaluation_tables_equal_compare_and_metrics():
    L = lab()
    s = sc("query", "evaluation")
    t3, t1 = step(s, "q-compare")["tables"]
    for t, k in ((t3, 3), (t1, 1)):
        assert t["rows"] == [[str(r[c]) for c in t["columns"]] for r in L.compare(k)]
    m = step(s, "q-metrics")["tables"][0]["rows"]
    got = L.metrics(["P-7730", "P-7731"], ["P-7731"], 3)
    assert m[0][4:] == [f"{got[x]:.4f}" for x in ("hit", "recall", "precision", "mrr", "ndcg")]


def test_deep_agent_values_reproduce_without_network():
    pytest.importorskip("deepagents")
    sys.path.insert(0, str(DEEP))
    attempts = []
    orig = socket.socket.connect

    def deny(self, *a, **k):
        attempts.append(a)
        raise OSError("network blocked in test")
    socket.socket.connect = deny
    try:
        from ch04_deep_agents.agent import run_deep_agent
        from ch04_deep_agents.limits import AgentLimits
        for key, limits in (("normal", None), ("limit-model-calls", AgentLimits(max_model_calls=5)), ("guard-bad-tool", None),
                            ("injection", None), ("force-ambiguous", None), ("model-error", None)):
            s = sc("deep-agents", key)
            rows = dict(step(s, "d-result")["tables"][0]["rows"])
            r = run_deep_agent(rows["질문"], scenario=rows["대본"], limits=limits)
            assert (r["agent_status"], r["reason"]) == (rows["agent_status"], rows["reason"]), key
            assert str(r["budget"]["model_calls"]) == rows["Agent 모델 호출"], key
            assert (", ".join(r["cited_ids"]) or "(없음)") == rows["cited_ids"], key
            assert r["answer"] == rows["answer"], key
    finally:
        socket.socket.connect = orig
        sys.path.remove(str(DEEP))
    assert attempts == []


def test_stated_facts_only():
    text = json.dumps([load(CH / n) for n in ("public_function_map.json", "public_execution_flow.json",
                                               "public_release.json", "public_abstraction.json")], ensure_ascii=False)
    for fact in ("합성", "FIXTURE", "deepagents 0.7.49", "모델 호출 0", "PUBLIC_PENDING", "T3", "D1"):
        assert fact in text, fact
    rel = load(CH / "public_release.json")
    assert rel["public_source"] is None and rel["release_status"] == "DRAFT"
    assert {v["status"] for v in rel["verification"] if v["item"].startswith("LIVE")} == {"NOT_VERIFIED"}
