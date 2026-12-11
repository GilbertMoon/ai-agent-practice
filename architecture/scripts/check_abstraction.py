"""Integrity checks for public_abstraction.json (UI v1.1, plan STEP 10).

The Level 1 / Level 2 group definitions must be an exact, lane-consistent, hierarchical view of the one
verified execution flow. These checks are what lets the UI claim that nothing it draws is invented:

  1. every group maps only to occurrences that really exist, in the right pipeline and lane;
  2. the groups of one level partition that pipeline exactly - no gaps, no overlap;
  3. a representative is always a real member, or explicitly null for a CONCEPT_GROUP;
  4. level 2 refines level 1, so every group has one parent and well-defined sub-groups;
  5. every original edge is either internal to a group or maps to exactly one display edge, so an
     A -> B -> C chain can never be redrawn as a direct "A calls C";
  6. an external display edge never merges two different services, so per-scenario external call
     aggregation keeps its meaning;
  7. the detail level is never redefined, so the original data stays reachable in full;
  8. each stage covers one contiguous run in execution order, so a band is never drawn twice.

Imported by validate_public_data.py; runnable on its own for a quick report.

usage: python architecture/scripts/check_abstraction.py [--chapter-dir DIR]
"""
import argparse
import json
import sys
from pathlib import Path

ARCH = Path(__file__).resolve().parents[1]
DERIVED_PREFIX = "g:"           # namespace the UI uses for synthetic display-edge ids
EXTERNAL_KINDS = ("EXTERNAL_REQUEST", "DB_CONNECT", "DB_QUERY")


def abstraction_errors(abst, flow, occ, edges, blocks, level_stats):
    """Returns a list of error strings; fills level_stats in place."""
    errs = []
    if (abst["chapter_id"], abst["release_id"]) != (flow["chapter_id"], flow["release_id"]):
        errs.append("public_abstraction.json: chapter/release does not match the execution flow")
    detail = abst["detail_level"]
    declared = {x["level"] for x in abst["level_labels"]}
    if detail not in declared:
        errs.append("abstraction: detail_level {} missing from level_labels".format(detail))
    if abst["default_level"] not in declared:
        errs.append("abstraction: default_level {} missing from level_labels".format(abst["default_level"]))
    for i in list(occ) + list(edges) + list(blocks):
        if i.startswith(DERIVED_PREFIX):
            errs.append("abstraction: real id {} collides with the derived-edge namespace".format(i))

    pipes = {p["pipeline_id"] for p in flow["pipelines"]}
    seen_pipes = set()
    for pa in abst["pipelines"]:
        pid = pa["pipeline_id"]
        seen_pipes.add(pid)
        if pid not in pipes:
            errs.append("abstraction: unknown pipeline {}".format(pid))
            continue
        pocc = {o["occurrence_id"] for o in flow["occurrences"] if o["pipeline_id"] == pid}
        pedges = [e for e in flow["edges"] if occ[e["from"]]["pipeline_id"] == pid]
        stage_ids = [s["stage_id"] for s in pa["stages"]]
        if len(set(stage_ids)) != len(stage_ids):
            errs.append("abstraction {}: duplicate stage_id".format(pid))

        owner, levels_here = {}, {}
        for lv in pa["levels"]:
            n = lv["level"]
            if n == detail:
                errs.append("abstraction {}: level {} must not redefine the detail level".format(pid, n))
            if n in levels_here:
                errs.append("abstraction {}: duplicate level {}".format(pid, n))
            levels_here[n] = lv
            seen, gids = {}, set()
            for g in lv["groups"]:
                gid = g["group_id"]
                if gid in gids:
                    errs.append("abstraction {} L{}: duplicate group_id {}".format(pid, n, gid))
                gids.add(gid)
                if gid in occ or gid in edges or gid in blocks:
                    errs.append("abstraction {}: group_id collides with an existing element id".format(gid))
                if g["stage_id"] not in stage_ids:
                    errs.append("abstraction {}: unknown stage_id {}".format(gid, g["stage_id"]))
                rep = g["representative_occurrence_id"]
                if (g["kind"] == "CONCEPT_GROUP") != (rep is None):
                    errs.append("abstraction {}: CONCEPT_GROUP needs a null representative, "
                                "FUNCTION_GROUP a real one".format(gid))
                if rep is not None and rep not in g["member_occurrence_ids"]:
                    errs.append("abstraction {}: representative {} is not a member".format(gid, rep))
                for m in g["member_occurrence_ids"]:
                    if m not in occ:
                        errs.append("abstraction {}: unknown occurrence {}".format(gid, m))
                        continue
                    if occ[m]["pipeline_id"] != pid:
                        errs.append("abstraction {}: occurrence {} belongs to another pipeline".format(gid, m))
                    if occ[m]["lane"] != g["lane"]:
                        errs.append("abstraction {}: member {} is in lane {}, group says {}".format(
                            gid, m, occ[m]["lane"], g["lane"]))
                    if m in seen:
                        errs.append("abstraction {} L{}: occurrence {} is in both {} and {}".format(
                            pid, n, m, seen[m], gid))
                    seen[m] = gid
            missing = pocc - set(seen)
            if missing:
                errs.append("abstraction {} L{}: occurrences not covered by any group: {}".format(
                    pid, n, sorted(missing)))
            owner[n] = seen

        # the renderer opens a stage band on each run of equal stage_id down the ordered nodes, so a
        # stage must occupy one contiguous run or the same title would be drawn twice
        for n, lv in levels_here.items():
            seq, seen_runs = [], {}
            for g in sorted(lv["groups"], key=lambda q: min(occ[m]["order"] for m in q["member_occurrence_ids"])):
                if not seq or seq[-1] != g["stage_id"]:
                    seq.append(g["stage_id"])
            for stage in seq:
                seen_runs[stage] = seen_runs.get(stage, 0) + 1
            for stage, runs in seen_runs.items():
                if runs > 1:
                    errs.append("abstraction {} L{}: stage {} is split into {} runs; "
                                "it must cover one contiguous range".format(pid, n, stage, runs))
            if seq != [s for s in stage_ids if s in seq]:
                errs.append("abstraction {} L{}: stages run out of declared order: {}".format(pid, n, seq))

        ordered = sorted(owner)
        for a, b in zip(ordered, ordered[1:]):
            for g in levels_here[b]["groups"]:
                parents = {owner[a][m] for m in g["member_occurrence_ids"] if m in owner[a]}
                if len(parents) > 1:
                    errs.append("abstraction {}: L{} group spans several L{} groups {}".format(
                        g["group_id"], b, a, sorted(parents)))

        for n in ordered:
            own = owner[n]
            derived, internal = {}, 0
            for e in pedges:
                a2, b2 = own.get(e["from"]), own.get(e["to"])
                if a2 is None or b2 is None:
                    errs.append("abstraction {} L{}: edge {} has an ungrouped endpoint".format(pid, n, e["edge_id"]))
                    continue
                if a2 == b2:
                    internal += 1
                else:
                    derived.setdefault((a2, b2, e["kind"], e["direction"]), []).append(e["edge_id"])
            covered = sum(len(v) for v in derived.values()) + internal
            if covered != len(pedges):
                errs.append("abstraction {} L{}: {} of {} edges mapped".format(pid, n, covered, len(pedges)))
            for key, src in derived.items():
                if key[2] in EXTERNAL_KINDS:
                    services = {occ[edges[x]["to"]]["symbol_id"] for x in src}
                    if len(services) != 1:
                        errs.append("abstraction {} L{}: external edge {}->{} merges services {}".format(
                            pid, n, key[0], key[1], sorted(services)))
            level_stats.setdefault(pid, {})["L{}".format(n)] = {
                "nodes": len(levels_here[n]["groups"]), "display_edges": len(derived), "internal_edges": internal}
        level_stats.setdefault(pid, {})["L{}".format(detail)] = {
            "nodes": len(pocc), "display_edges": len(pedges), "internal_edges": 0}
    for p in sorted(pipes - seen_pipes):
        errs.append("abstraction: pipeline {} has no group definitions".format(p))

    # every pipeline must offer the same levels, and level_labels must describe exactly those plus
    # the detail level: otherwise a pipeline missing a level renders the untouched detail flow under
    # a "summary" button and label
    offered = {pa["pipeline_id"]: {lv["level"] for lv in pa["levels"]} for pa in abst["pipelines"]}
    sets = {frozenset(v) for v in offered.values()}
    if len(sets) > 1:
        errs.append("abstraction: pipelines offer different levels: {}".format(
            {k: sorted(v) for k, v in sorted(offered.items())}))
    declared_levels = {x["level"] for x in abst["level_labels"]}
    for v in sets:
        want = set(v) | {abst["detail_level"]}
        if declared_levels != want:
            errs.append("abstraction: level_labels {} do not match the levels offered {}".format(
                sorted(declared_levels), sorted(want)))
    return errs


def published_dirs():
    """Chapter directories listed as PUBLISHED in chapters.json (the default set when no --chapter-dir is given)."""
    chapters = json.loads((ARCH / "chapters.json").read_text(encoding="utf-8"))["chapters"]
    return [ARCH / c["route"].strip("/") for c in chapters if c["status"] == "PUBLISHED" and c.get("route")]


def check_dir(cdir):
    abst = json.loads((cdir / "public_abstraction.json").read_text(encoding="utf-8"))
    flow = json.loads((cdir / "public_execution_flow.json").read_text(encoding="utf-8"))
    blocks = {b["block_id"]: b for b in json.loads((cdir / "public_building_blocks.json").read_text(encoding="utf-8"))["blocks"]}
    occ = {o["occurrence_id"]: o for o in flow["occurrences"]}
    edges = {e["edge_id"]: e for e in flow["edges"]}
    stats = {}
    errs = abstraction_errors(abst, flow, occ, edges, blocks, stats)
    return {"status": "PASS" if not errs else "FAIL", "errors": errs, "levels": stats}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--chapter-dir", default=None, help="one chapter directory (default: every PUBLISHED chapter)")
    a = ap.parse_args()
    if a.chapter_dir:
        res = check_dir(Path(a.chapter_dir))
    else:
        per = {d.name: check_dir(d) for d in published_dirs()}
        res = {"status": "PASS" if all(r["status"] == "PASS" for r in per.values()) else "FAIL", "chapters": per}
    print(json.dumps(res, ensure_ascii=False, indent=1))
    return 0 if res["status"] == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
