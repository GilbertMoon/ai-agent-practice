"""Chapter 05 mapping: every step value comes from really running the public lab, the figure keeps the original
progress SVG, and the recorded source ranges are current."""
import ast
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
    assert "(model_calls) 1" in sc("query", "generate-error")["outcome"]["result"]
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


def before(s, *edges):
    pos = [s["edge_ids"].index(e) for e in edges]
    return pos == sorted(pos)


def test_replay_follows_the_real_execution_order():
    """화면의 번호와 재생은 edge_ids 순서다. 실패를 State에 먼저 쓰고, 그 뒤 Node가 SKIPPED를 남긴다."""
    s = sc("query", "retrieve-error")
    assert before(s, "qe-wrap", "qe-run", "qe-input", "qe-invoke", "qe-search", "qe-fail-r", "qe-state-f", "qe-r-g", "qe-state-sg",
                  "qe-g-v", "qe-state-sv", "qe-end", "qe-print")
    s = sc("query", "generate-error")
    assert before(s, "qe-state-r", "qe-r-g", "qe-evidence", "qe-draft", "qe-model", "qe-fail-g", "qe-state-f", "qe-g-v", "qe-state-sv", "qe-end")
    s = sc("query", "normal")
    assert before(s, "qe-search", "qe-docs", "qe-state-r", "qe-r-g", "qe-evidence", "qe-draft", "qe-model", "qe-state-g", "qe-g-v",
                  "qe-citation", "qe-state-v", "qe-end", "qe-output", "qe-print")
    for s in (x for x in FLOW["scenarios"] if x["pipeline_id"] == "indexing"):
        order = [e for n in range(1, 7) for e in (f"ie-state-{n}", f"ie-edge-{n}")][:-1]
        assert before(s, "ie-invoke", "ie-file", *order, "ie-end", "ie-print"), s["scenario_id"]
        if "ie-pages" in s["edge_ids"]:
            assert before(s, "ie-edge-1", "ie-pages", "ie-state-2")
    assert before(sc("checks", "mutation"), "ce-mutate", "ce-mutate-matrix", "ce-expected", "ce-mutate-out")
    edges = {e["edge_id"]: e for e in FLOW["edges"]}
    for s in FLOW["scenarios"]:
        assert edges[s["edge_ids"][-1]]["to"].endswith("-print"), s["scenario_id"]


def test_next_step_is_the_next_executed_step():
    def nexts(key, *occ):
        return [step(sc("query", key), o)["next"] for o in occ]
    label = {o: v["label"] for o, v in OCC.items()}
    assert nexts("retrieve-error", "q-search", "q-failed", "q-generate", "q-validate") == [
        label["q-failed"], label["q-generate"], label["q-validate"], label["q-output"]]
    assert nexts("generate-error", "q-model", "q-failed", "q-validate") == [label["q-failed"], label["q-validate"], label["q-output"]]
    for s in FLOW["scenarios"]:                       # 번호 목록도 실행 순서다
        shown = [d["occurrence_id"] for d in s["step_details"]]
        visited = [d for d in s["step_details"] if OCC[d["occurrence_id"]]["lane"] != "EXTERNAL"]
        assert [d["next"] for d in visited[:-1]] == [label[d["occurrence_id"]] for d in visited[1:]], s["scenario_id"]
        if "q-failed" in shown:
            failed_node = "q-retrieve" if s["scenario_key"] == "retrieve-error" else "q-generate"
            later = [o for o in ("q-generate", "q-validate") if o != failed_node]
            assert shown.index(failed_node) < shown.index("q-failed") < min(map(shown.index, later)), s["scenario_id"]
        last = s["step_details"][-1]
        assert [d["occurrence_id"] for d in s["step_details"] if d["next"] is None] == [last["occurrence_id"]], s["scenario_id"]


def test_verdict_matches_the_trace():
    want, seen = {"OK": "PASS", "REJECTED": "HOLD", "ERROR": "HOLD", "SKIPPED": "SKIP"}, set()
    for s in FLOW["scenarios"]:
        for d in s["step_details"]:
            if any(t["title"] == "State 변경: 실행 전 → 후" for t in d.get("tables", [])):
                mark = d["output"].split(" · ")[0].split(":")[1]
                assert d["verdict"] == want[mark], (s["scenario_id"], d["occurrence_id"])
                seen.add(mark)
    assert seen == set(want)


def test_tables_match_the_public_sources():
    lab = ast.parse((ROOT / "book/lessons/advanced-rag/chapter05/ch05_graph_lab.py").read_text(encoding="utf-8"))
    docs = next(ast.literal_eval(n.value) for n in lab.body if isinstance(n, ast.Assign) and n.targets[0].id == "DOCS")
    shown = table(step(sc("query", "old-version"), "q-docs"), "합성 문서")["rows"]
    assert shown == [[d["id"], str(d["version"]), "예" if d["active"] else "아니요", d["text"]] for d in docs]
    assert ["LADDER-00", "아니요"] in [[r[0], r[2]] for r in shown]
    limits = (ROOT / "completed-examples/advanced-rag/chapter04/ch04_deep_agents/limits.py").read_text(encoding="utf-8")
    value = {k: int(float(v)) for k, v in re.findall(r"(max_\w+): \w+ = ([\d.]+)", limits)}
    rows = {r[0]: r[2] for r in table(step(sc("checks", "deep-agent-boundary"), "c-agent"), "누가 다음 단계를 정하나")["rows"]}
    assert rows["질문당 모델 호출"] == f"Agent 최대 {value['max_model_calls']}회 + 답변 0~1회"
    assert rows["실행 한도"] == (f"모델 {value['max_model_calls']} · Tool {value['max_tool_calls']} · 검색 {value['max_search_calls']} · "
                             f"{value['max_wall_seconds']}초 등")
    edges = table(step(sc("query", "normal"), "q-build"), "고정 Edge")["rows"]
    assert edges == [["START", "retrieve"], ["retrieve", "generate"], ["generate", "validate"], ["validate", "END"]]


def test_key_sentences_are_fixed():
    """학생이 오해하기 쉬운 문장은 문구를 고정한다."""
    assert step(sc("query", "normal"), "q-model")["reason"] == "규칙 함수가 값을 꺼냈다. 실제 LLM이 아니다."
    assert "정확도가 올랐다는 뜻이 아니다" in sc("checks", "compare")["description"]
    reasons = {"value-missing": "관련 문서는 있지만 값이 적혀 있지 않다.", "no-evidence": "질문 낱말을 모두 덮는 후보가 없다.",
               "ambiguous": "서로 다른 값이 있어 하나로 정할 수 없다.", "normal": "질문 낱말을 모두 덮고 값이 하나인 근거가 있다."}
    for key, reason in reasons.items():
        assert step(sc("query", key), "q-evidence")["reason"] == reason
    s = sc("checks", "mutation")                      # 과제 4의 답을 짐작하게 하는 문장이 늘지 않게 한다
    assert s["description"] == ("코드를 한 곳씩 일부러 망가뜨려 매트릭스가 잡아내는지 본다. 살아남은 변이는 시험이 빠졌거나 "
                                "동작이 정말 같은 경우다. 어느 쪽인지는 과제 4에서 조사한다.")
    assert step(s, "c-mutate")["reason"] == "1종은 살아남았다."


def test_published_chapters_are_deployed():
    flow = (ROOT / ".github/workflows/architecture-pages.yml").read_text(encoding="utf-8")
    listed = re.search(r"for ch in ([\w ]+); do", flow).group(1).split()
    text = json.dumps(load(ARCH / "chapters.json"))
    assert listed == sorted(p.name for p in ARCH.glob("chapter*") if p.is_dir() and p.name + "/" in text)
