"""Chapter 03 mapping: two separate pipelines meeting only at v2 storage, failure/abstention paths, block SVG
identity, NOT_PUBLIC sources without links (plan §6.3, §9.6)."""
import hashlib
import json
import re
import subprocess
import sys

from axpaths import ARCH, ROOT, load

CH = ARCH / "chapter03"


def run(*args):
    return subprocess.run([sys.executable, *args], cwd=ROOT, capture_output=True, text=True, encoding="utf-8")


def flow():
    return load(CH / "public_execution_flow.json")


def sc(key):
    return next(s for s in flow()["scenarios"] if s["scenario_id"] == key)


def test_cli_validators_cover_chapter03():
    for script in ("validate_public_data.py", "check_abstraction.py", "check_source_links.py"):
        r = run("architecture/scripts/" + script)
        assert r.returncode == 0, r.stdout + r.stderr
        assert json.loads(r.stdout)["chapters"]["chapter03"]["status"] == "PASS", script
    r = run("architecture/scripts/validate_public_data.py", "--chapter-dir", str(CH))
    assert r.returncode == 0 and json.loads(r.stdout)["status"] == "PASS", r.stdout
    for script in ("build_block_svg.py", "build_abstraction.py", "build_standalone.py"):
        r = run("architecture/scripts/" + script, "--check")
        assert r.returncode == 0 and '"chapter03": "UP_TO_DATE"' in r.stdout, script + r.stdout


def test_generated_svg_reduces_to_original_bytes():
    bb = load(CH / "public_building_blocks.json")
    gen = (CH / "figures" / "building_blocks.svg").read_text(encoding="utf-8")
    s = re.sub(r'<g class="ax-block" [^>]*>', "", gen)
    s = re.sub(r'<rect class="ax-hl" [^>]*/></g>', "", s)
    s = s.replace('<svg class="ax-blocks-svg" data-generated-from="' + bb["svg_source"]["path"] + '" ', "<svg ", 1)
    assert hashlib.sha256(s.encode("utf-8")).hexdigest() == bb["svg_source"]["sha256"]
    assert hashlib.sha256((ROOT / bb["svg_source"]["path"]).read_bytes()).hexdigest() == bb["svg_source"]["sha256"]
    assert not re.search(r"<script|<foreignObject|\son[a-z]+\s*=|javascript:", gen, re.I)


def test_eighteen_blocks_two_columns_and_storage():
    bb = load(CH / "public_building_blocks.json")
    ids = [b["block_id"] for b in bb["blocks"]]
    assert len(ids) == 18 == len(set(ids))
    assert sum(i.startswith("bb.indexing.") for i in ids) == 8
    assert sum(i.startswith("bb.query.") for i in ids) == 9
    assert "bb.storage.supabase-v2" in ids
    learning = {b["block_id"]: b["learning_state"] for b in bb["blocks"]}
    assert learning["bb.query.retrieve"] == "CURRENT" and learning["bb.query.lcel"] == "PREVIOUS"   # Ch03 신규 / Ch02 유지
    gen = (CH / "figures" / "building_blocks.svg").read_text(encoding="utf-8")
    assert set(re.findall(r'data-block-id="([^"]+)"', gen)) == set(ids)


def test_pipelines_are_separate_and_meet_only_at_storage():
    f, fm = flow(), load(CH / "public_function_map.json")
    syms = {s["symbol_id"]: s for s in fm["symbols"]}
    assert {p["pipeline_id"] for p in f["pipelines"]} == {"query", "indexing"}
    occ = {o["occurrence_id"]: o for o in f["occurrences"]}
    assert all(occ[e["from"]]["pipeline_id"] == occ[e["to"]]["pipeline_id"] for e in f["edges"])
    by = {p: {o["symbol_id"] for o in f["occurrences"] if o["pipeline_id"] == p} for p in ("query", "indexing")}
    shared = by["query"] & by["indexing"]
    assert shared == {"sym.ext.supabase_v2", "sym.data.v2_corpus"}
    assert all(syms[s]["block_ids"] == ["bb.storage.supabase-v2"] for s in shared)
    # a node of one pipeline never lights up the other pipeline's lecture block
    for p, prefix in (("query", "bb.indexing."), ("indexing", "bb.query.")):
        for s in by[p]:
            assert not any(b.startswith(prefix) for b in syms[s]["block_ids"]), (p, s)
    # Indexing writes only via register_v2 / store_v2 / activate_v2; Query reads only via match_v2
    labels = {e["edge_id"]: e["label"] for e in f["edges"] if e["kind"] == "DB_QUERY"}
    q_sql = [l for k, l in labels.items() if occ[next(e for e in f["edges"] if e["edge_id"] == k)["from"]]["pipeline_id"] == "query"]
    assert any("<schema>.match_v2(" in l for l in q_sql)
    assert not any(re.search(r"register_v2|store_v2|activate_v2", l) for l in q_sql)
    writes = [e for e in f["edges"] if e["kind"] == "DATA_TRANSFER" and occ[e["to"]]["symbol_id"] == "sym.data.v2_corpus"
              and occ[e["to"]]["pipeline_id"] == "indexing"]
    assert writes and {occ[e["from"]]["symbol_id"] for e in writes} == {"sym.ext.supabase_v2"}


def test_failure_and_abstention_paths():
    f = flow()
    keys = {(s["pipeline_id"], s["scenario_key"]) for s in f["scenarios"]}
    for k in ["normal", "no-evidence", "context-budget", "model-abstained", "output-invalid", "unknown-source",
              "citation-contract", "http-422", "http-403", "http-429", "http-503-db"]:
        assert ("query", k) in keys, k
    for k in ["normal", "dry-run", "duplicate", "version-deferred", "quality-blocked"]:
        assert ("indexing", k) in keys, k
    edges = {e["edge_id"]: e for e in f["edges"]}
    # NO_EVIDENCE: no model call at all
    for sid in ("query.mock.normal", "query.fixture.no-evidence", "query.fixture.context-budget", "query.live.no-evidence"):
        s = sc(sid)
        assert s["external_calls"]["chat_api"] == 0 and s["outcome"]["chain"] == "not_invoked", sid
        assert "e-gen-noev-ret" in s["edge_ids"] and "e-invoke-call" not in s["edge_ids"], sid
    assert "e-parser-err" in sc("query.live.output-invalid")["edge_ids"]
    assert "e-validate-err-unknown" in sc("query.live.unknown-source")["edge_ids"]
    assert "e-validate-err-contract" in sc("query.live.citation-contract")["edge_ids"]
    # DUPLICATE / VERSION_CHANGE_DEFERRED: zero embedding calls, stop at the register_v2 decision
    for sid in ("indexing.fixture.duplicate", "indexing.live.duplicate", "indexing.live.version-deferred"):
        s = sc(sid)
        assert s["external_calls"]["embedding_api"] == 0, sid
        assert not any(edges[k]["to"] == "i-embed-and-store" for k in s["edge_ids"]), sid
    assert "ie-reg-skip" in sc("indexing.live.duplicate")["edge_ids"]
    assert "ie-reg-block" in sc("indexing.live.version-deferred")["edge_ids"]
    assert "VERSION_CHANGE_DEFERRED" in sc("indexing.live.version-deferred")["outcome"]["result"]
    # QUALITY_BLOCKED: no DB, no embedding
    s = sc("indexing.live.quality-blocked")
    assert sum(s["external_calls"].values()) == 0 and "ie-quality-blocked" in s["edge_ids"]
    assert sum(sc("indexing.dry-run")["external_calls"].values()) == 0


def test_live_external_call_counts():
    assert sc("query.live.normal")["external_calls"] == {"db_connect": 1, "db_query": 3, "embedding_api": 1, "chat_api": 1,
                                                         "trace_api": 0}
    assert sc("indexing.live.normal")["external_calls"]["embedding_api"] == 1
    for s in flow()["scenarios"]:
        if "LIVE" not in s["modes"]:
            assert sum(s["external_calls"].values()) == 0, s["scenario_id"]


def test_stated_facts_only():
    text = json.dumps([load(CH / n) for n in ("public_function_map.json", "public_execution_flow.json",
                                               "public_release.json", "public_abstraction.json")], ensure_ascii=False)
    for fact in ("17청크", "PDF 4개", "D01", "1000", "39/39", "120자", "임계값"):
        assert fact in text, fact
    rel = load(CH / "public_release.json")
    assert rel["public_source"] is None and rel["release_status"] == "APPROVED"
    assert {v["status"] for v in rel["verification"] if v["item"].startswith("LIVE")} == {"NOT_VERIFIED"}


def test_sources_not_public_without_links():
    # Reference code is NOT_PUBLIC: no source link and no link to a separate "similar" implementation (plan §4.2)
    fm = load(CH / "public_function_map.json")
    statuses = {s["source"]["status"] for s in fm["symbols"]}
    assert "PUBLIC_VERIFIED" not in statuses
    for s in fm["symbols"]:
        src = s["source"]
        assert "url" not in src and "path" not in src and "counterpart" not in src
    text = json.dumps(fm, ensure_ascii=False)
    assert "/blob/" not in text and "completed-examples/" not in text
