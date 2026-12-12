"""Validate Explorer public data: JSON Schema (Draft 2020-12) + referential integrity (plan §9.6).

usage: python architecture/scripts/validate_public_data.py [--chapter-dir DIR] [--no-svg-hash]
Exit code 0 = PASS. Prints a JSON report.
"""
import argparse
import hashlib
import json
import sys
from collections import Counter
from pathlib import Path

from check_abstraction import abstraction_errors
from jsonschema import Draft202012Validator, FormatChecker

ARCH = Path(__file__).resolve().parents[1]
ROOT = ARCH.parent
SCHEMAS = ARCH / "schemas"
FILES = {"public_release.json": "public_release.schema.json",
         "public_function_map.json": "public_function_map.schema.json",
         "public_execution_flow.json": "public_execution_flow.schema.json",
         "public_building_blocks.json": "public_building_blocks.schema.json",
         "public_change_summary.json": "public_change_summary.schema.json",
         "public_abstraction.json": "public_abstraction.schema.json"}
OPTIONAL_FILES = {"public_abstraction.json"}   # additive: a chapter may publish detail level only
EXTERNAL_KINDS = {"EXTERNAL_REQUEST": None, "DB_CONNECT": "db_connect", "DB_QUERY": "db_query"}


def load(p):
    return json.loads(Path(p).read_text(encoding="utf-8"))


def schema_errors(data, schema_name):
    v = Draft202012Validator(load(SCHEMAS / schema_name), format_checker=FormatChecker())
    return [f"{schema_name}: {'/'.join(map(str, e.path)) or '<root>'}: {e.message}" for e in v.iter_errors(data)]


SERVICES = {"sym.ext.openai_embeddings": "embedding_api", "sym.ext.openai_chat": "chat_api",
            "sym.ext.langsmith": "trace_api"}


def service_of(symbol_id):
    """External-call class of a service symbol. A per-pipeline variant (e.g. sym.ext.openai_embeddings.indexing,
    so one pipeline's service node does not light up another pipeline's block) counts as the same service."""
    for base, kind in SERVICES.items():
        if symbol_id == base or symbol_id.startswith(base + "."):
            return kind
    return "other"


def integrity(d):
    """d: dict of loaded public files. Returns (errors, warnings, stats)."""
    errs, warns = [], []
    fm, flow, bb, rel, cs = (d["public_function_map.json"], d["public_execution_flow.json"],
                             d["public_building_blocks.json"], d["public_release.json"], d["public_change_summary.json"])
    ids = {(f["chapter_id"], f["release_id"]) for f in (fm, flow, bb, rel, cs)}
    if len(ids) != 1:
        errs.append(f"chapter/release mismatch across files: {sorted(ids)}")

    def dup(name, items):
        for k, n in Counter(items).items():
            if n > 1:
                errs.append(f"duplicate {name}: {k}")

    syms = {s["symbol_id"]: s for s in fm["symbols"]}
    blocks = {b["block_id"]: b for b in bb["blocks"]}
    occ = {o["occurrence_id"]: o for o in flow["occurrences"]}
    edges = {e["edge_id"]: e for e in flow["edges"]}
    pipes = {p["pipeline_id"]: p for p in flow["pipelines"]}
    dup("symbol_id", [s["symbol_id"] for s in fm["symbols"]])
    dup("block_id", [b["block_id"] for b in bb["blocks"]])
    dup("occurrence_id", [o["occurrence_id"] for o in flow["occurrences"]])
    dup("edge_id", [e["edge_id"] for e in flow["edges"]])
    dup("scenario_id", [s["scenario_id"] for s in flow["scenarios"]])
    # global id namespace must not collide (deep links use bare ids)
    dup("global id", list(occ) + list(edges) + list(blocks))

    for s in fm["symbols"]:
        for b in s["block_ids"]:
            if b not in blocks:
                errs.append(f"{s['symbol_id']}: unknown block {b}")
        src = s["source"]
        if src["status"] in ("PUBLIC_VERIFIED", "PUBLIC_PENDING") and src.get("start_line", 0) > src.get("end_line", 0):
            errs.append(f"{s['symbol_id']}: start_line > end_line")
    for o in flow["occurrences"]:
        if o["symbol_id"] not in syms:
            errs.append(f"{o['occurrence_id']}: unknown symbol {o['symbol_id']}")
        if o["pipeline_id"] not in pipes:
            errs.append(f"{o['occurrence_id']}: unknown pipeline {o['pipeline_id']}")
    for e in flow["edges"]:
        for end in ("from", "to"):
            if e[end] not in occ:
                errs.append(f"{e['edge_id']}: unknown {end} occurrence {e[end]}")
        if e["from"] in occ and e["to"] in occ and occ[e["from"]]["pipeline_id"] != occ[e["to"]]["pipeline_id"]:
            errs.append(f"{e['edge_id']}: crosses pipelines")
        if e["kind"] == "CONDITIONAL" and not e.get("condition"):
            warns.append(f"{e['edge_id']}: CONDITIONAL edge without condition")
        kinds_to_external = {"EXTERNAL_REQUEST", "DB_CONNECT", "DB_QUERY"}
        if e["kind"] in kinds_to_external and e["to"] in occ:
            tgt = syms.get(occ[e["to"]]["symbol_id"], {})
            if tgt.get("kind") != "EXTERNAL_SERVICE":
                errs.append(f"{e['edge_id']}: {e['kind']} must target an EXTERNAL_SERVICE")
        if e["kind"] == "HTTP_REQUEST" and e["to"] in occ:
            if syms.get(occ[e["to"]]["symbol_id"], {}).get("kind") == "EXTERNAL_SERVICE":
                errs.append(f"{e['edge_id']}: browser HTTP_REQUEST must not target an external service (use EXTERNAL_REQUEST/DB_*)")

    modes = set(flow["modes"])
    if flow["default_mode"] not in modes:
        errs.append("default_mode not in modes")
    for p in flow["pipelines"]:
        if not any(s["pipeline_id"] == p["pipeline_id"] and s["scenario_key"] == p["default_scenario"] for s in flow["scenarios"]):
            errs.append(f"pipeline {p['pipeline_id']}: default_scenario {p['default_scenario']} missing")
    combos = Counter()
    for s in flow["scenarios"]:
        sid = s["scenario_id"]
        if s["pipeline_id"] not in pipes:
            errs.append(f"{sid}: unknown pipeline")
        if not set(s["modes"]) <= modes:
            errs.append(f"{sid}: unsupported mode")
        for m in s["modes"]:
            combos[(s["pipeline_id"], m, s["scenario_key"])] += 1
        ends = set()
        for k in s["edge_ids"]:
            if k not in edges:
                errs.append(f"{sid}: unknown edge {k}")
                continue
            ends |= {edges[k]["from"], edges[k]["to"]}
            if occ.get(edges[k]["from"], {}).get("pipeline_id") != s["pipeline_id"]:
                errs.append(f"{sid}: edge {k} belongs to another pipeline")
        for o in s["occurrence_ids"]:
            if o not in occ:
                errs.append(f"{sid}: unknown occurrence {o}")
        if not ends <= set(s["occurrence_ids"]):
            errs.append(f"{sid}: edge endpoints missing from occurrence_ids: {sorted(ends - set(s['occurrence_ids']))}")
        if s["kind"] == "EXECUTION":
            cnt = Counter()
            for k in s["edge_ids"]:
                e = edges.get(k)
                if not e:
                    continue
                if e["kind"] in ("DB_CONNECT", "DB_QUERY"):
                    cnt[EXTERNAL_KINDS[e["kind"]]] += 1
                elif e["kind"] == "EXTERNAL_REQUEST":
                    sym = occ[e["to"]]["symbol_id"]
                    cnt[service_of(sym)] += 1
            for k, v in s["external_calls"].items():
                if cnt.get(k, 0) != v:
                    errs.append(f"{sid}: external_calls.{k}={v} but edges give {cnt.get(k, 0)}")
            if cnt.get("other"):
                errs.append(f"{sid}: external request to unclassified service")
        # optional per-scenario step results: one per executed occurrence, tables are rectangular
        seen_steps = Counter(sd["occurrence_id"] for sd in s.get("step_details", []))
        for o, n in seen_steps.items():
            if o not in s["occurrence_ids"]:
                errs.append(f"{sid}: step_details for an occurrence outside the scenario: {o}")
            if n > 1:
                errs.append(f"{sid}: duplicate step_details for {o}")
        for sd in s.get("step_details", []):
            for t in sd.get("tables", []):
                if any(len(r) != len(t["columns"]) for r in t["rows"]):
                    errs.append(f"{sid}: {sd['occurrence_id']}: table '{t['title']}' row width differs from columns")
                if any(i >= len(t["rows"]) for i in t.get("highlight", [])):
                    errs.append(f"{sid}: {sd['occurrence_id']}: table '{t['title']}' highlights a missing row")
        for o in s["occurrence_ids"]:
            if s["kind"] == "EXECUTION" and o in occ and not set(s["modes"]) <= set(occ[o]["executed_in_modes"]):
                errs.append(f"{sid}: occurrence {o} executed_in_modes inconsistent")
    for k, n in combos.items():
        if n > 1:
            errs.append(f"ambiguous scenario for pipeline/mode/key {k}")
    used_syms = {o["symbol_id"] for o in flow["occurrences"]}
    for s in syms:
        if s not in used_syms:
            warns.append(f"symbol without occurrence: {s}")
    unused_blocks = set(blocks) - {b for s in fm["symbols"] for b in s["block_ids"]}
    for b in sorted(unused_blocks):
        warns.append(f"block without mapped symbol (expected for future-learning blocks): {b}")
    for new in cs["id_aliases"].values():
        if new not in occ and new not in edges and new not in blocks:
            errs.append(f"id_alias target missing: {new}")
    # ---- abstraction levels (UI v1.1, plan STEP 10) ----
    abst = d.get("public_abstraction.json")
    level_stats = {}
    if abst:
        errs += abstraction_errors(abst, flow, occ, edges, blocks, level_stats)

    stats = {"symbols": len(syms), "occurrences": len(occ), "edges": len(edges), "scenarios": len(flow["scenarios"]),
             "blocks": len(blocks), "symbol_block_links": sum(len(s["block_ids"]) for s in fm["symbols"]),
             "blocks_with_symbols": len(blocks) - len(unused_blocks),
             "public_source_links": sum(1 for s in fm["symbols"] if s["source"]["status"] == "PUBLIC_VERIFIED")}
    pending = sum(1 for s in fm["symbols"] if s["source"]["status"] == "PUBLIC_PENDING")
    if pending:
        stats["public_source_pending"] = pending
    if level_stats:
        stats["levels"] = level_stats
    return errs, warns, stats


def validate_dir(cdir, chapters_path, no_svg_hash=False):
    errors, data = [], {}
    chapters = load(chapters_path)
    errors += schema_errors(chapters, "chapters.schema.json")
    for f, sch in FILES.items():
        if f in OPTIONAL_FILES and not (cdir / f).exists():
            continue
        data[f] = load(cdir / f)
        errors += schema_errors(data[f], sch)
    if errors:
        return {"status": "FAIL", "errors": errors}
    ierr, warns, stats = integrity(data)
    errors += ierr
    if not no_svg_hash:
        bb = data["public_building_blocks.json"]
        src = ROOT / bb["svg_source"]["path"]
        if hashlib.sha256(src.read_bytes()).hexdigest() != bb["svg_source"]["sha256"]:
            errors.append("original lecture SVG changed: re-run build_block_svg.py and re-verify")
        gen = ROOT / bb["generated_svg"]["path"]
        if hashlib.sha256(gen.read_bytes()).hexdigest() != bb["generated_svg"]["sha256"]:
            errors.append("generated SVG does not match recorded hash")
    ch = {c["chapter_id"]: c for c in chapters["chapters"]}
    rel = data["public_release.json"]
    if rel["chapter_id"] not in ch:
        errors.append("chapter not listed in chapters.json")
    elif ch[rel["chapter_id"]].get("release_id") != rel["release_id"]:
        errors.append("release_id differs from chapters.json")
    return {"status": "PASS" if not errors else "FAIL", "errors": errors, "warnings": warns, "stats": stats}


def published_dirs(chapters_path):
    chapters = load(chapters_path)["chapters"]
    return [ARCH / c["route"].strip("/") for c in chapters if c["status"] == "PUBLISHED" and c.get("route")]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--chapter-dir", default=None, help="one chapter directory (default: every PUBLISHED chapter)")
    ap.add_argument("--chapters", default=str(ARCH / "chapters.json"))
    ap.add_argument("--no-svg-hash", action="store_true")
    a = ap.parse_args()
    if a.chapter_dir:
        res = validate_dir(Path(a.chapter_dir), a.chapters, a.no_svg_hash)
    else:
        per = {d.name: validate_dir(d, a.chapters, a.no_svg_hash) for d in published_dirs(a.chapters)}
        res = {"status": "PASS" if per and all(r["status"] == "PASS" for r in per.values()) else "FAIL", "chapters": per}
    print(json.dumps(res, ensure_ascii=False, indent=1))
    return 0 if res["status"] == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
