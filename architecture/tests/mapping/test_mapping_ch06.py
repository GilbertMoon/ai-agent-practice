"""Chapter 06 mapping: every step value comes from really running the public lab, the figure keeps the original
progress SVG, and the recorded source ranges are current."""
import ast
import hashlib
import json
import re
import subprocess
import sys

import pytest
from axpaths import ARCH, ROOT, load

CH = ARCH / "chapter06"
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


def test_cli_validators_cover_chapter06():
    for script in ("validate_public_data.py", "check_abstraction.py", "check_source_links.py"):
        r = run("architecture/scripts/" + script)
        assert r.returncode == 0, r.stdout + r.stderr
        assert json.loads(r.stdout)["chapters"]["chapter06"]["status"] == "PASS", script
    for script in ("build_block_svg.py", "build_abstraction.py", "build_standalone.py"):
        r = run("architecture/scripts/" + script, "--check")
        assert r.returncode == 0 and '"chapter06": "UP_TO_DATE"' in r.stdout, script + r.stdout


def test_source_ranges_are_current():
    r = run("architecture/scripts/pin_source_links.py", "--chapter-dir", str(CH), "--relocate", "--dry-run")
    assert json.loads(r.stdout)["relocate"]["moved"] == []


def test_data_is_reproduced_by_running_the_lab():
    """langgraph가 있는 환경에서만 실행한다. CI에서는 Chapter 06 offline regression이 실행한다."""
    pytest.importorskip("langgraph")
    r = run("architecture/scripts/build_control_lab_data.py", "--check")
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
    current = ("bb.control.conditional-edge", "bb.control.router", "bb.control.command", "bb.state.", "bb.approval.", "bb.check.", "bb.previous.")
    assert {b for b in blocks if b.startswith(current)} <= used


def out_of(s, occ):
    return dict(table(step(s, occ), "최종 결과")["rows"])


NODES = {"q-open": "open_turn", "q-retrieve": "retrieve", "q-generate": "generate", "q-validate": "validate", "q-abstain": "abstain",
         "q-close": "close_turn", "i-check": "check_file", "i-load": "load", "i-split": "split", "i-prepare": "prepare_review",
         "i-review2": "review", "i-embed": "embed_store", "i-verify": "verify"}


def visited_nodes(s):
    return [NODES[o] for o in s["occurrence_ids"] if o in NODES]


def test_unvisited_nodes_are_not_shown():
    """조건 Edge에서는 필요 없는 Node가 화면의 흐름과 실행 기록 어디에도 없다."""
    want = {"normal": ["open_turn", "retrieve", "generate", "validate", "close_turn"],
            "value-missing": ["open_turn", "retrieve", "abstain", "close_turn"], "no-evidence": ["open_turn", "retrieve", "abstain", "close_turn"],
            "ambiguous": ["open_turn", "retrieve", "abstain", "close_turn"], "out-of-scope": ["open_turn", "abstain", "close_turn"],
            "retrieve-error": ["open_turn", "retrieve", "close_turn"], "generate-error": ["open_turn", "retrieve", "generate", "close_turn"],
            "fake-citation": ["open_turn", "retrieve", "generate", "validate", "close_turn"], "invalid-input": [],
            "second-turn": ["open_turn", "abstain", "close_turn"], "no-reset": ["open_turn", "abstain", "close_turn"],
            "approve": ["check_file", "load", "split", "prepare_review", "review", "embed_store", "verify"],
            "duplicate": ["check_file"], "parse-error": ["check_file", "load"]}
    for s in (x for x in FLOW["scenarios"] if x["pipeline_id"] != "checks"):
        if s["scenario_key"] in want:
            assert visited_nodes(s) == want[s["scenario_key"]], s["scenario_id"]
        state = next((d for d in s["step_details"] if d["occurrence_id"] in ("q-state", "i-state")), None)
        if state:
            assert [r[1] for r in table(state, "Node별 실행 기록")["rows"]] == visited_nodes(s), s["scenario_id"]


def test_every_router_choice_leaves_one_way():
    """한 실행에서 조건 Edge는 갈림길마다 하나만 고른다. 고른 곳은 Router 단계의 출력과 같다."""
    edges, label = {e["edge_id"]: e for e in FLOW["edges"]}, {o: v["label"] for o, v in OCC.items()}
    for s in FLOW["scenarios"]:
        taken = [edges[e] for e in s["edge_ids"] if edges[e]["kind"] == "CONDITIONAL"]
        assert len({e["from"] for e in taken}) == len(taken), s["scenario_id"]
        for e in taken:
            if e["from"].startswith("q-route"):
                assert step(s, e["from"])["output"] == "다음 Node: " + NODES[e["to"]] and NODES[e["to"]] in label[e["to"]]
    assert all(e["condition"] for e in edges.values() if e["kind"] == "CONDITIONAL")


def test_store_comes_only_after_approval():
    into = [e for e in FLOW["edges"] if e["to"] == "i-embed"]
    assert [(e["from"], e["kind"]) for e in into] == [("i-review2", "CONDITIONAL")]
    for s in (x for x in FLOW["scenarios"] if x["pipeline_id"] == "indexing"):
        calls = dict(table(step(s, "i-world"), "이 작업이 일으킨 호출")["rows"])
        stored = "i-embed" in s["occurrence_ids"]
        assert calls == dict.fromkeys(("임베딩 호출", "저장"), "1" if stored else "0"), s["scenario_id"]
        assert ("ie-write" in s["edge_ids"]) == stored
        if "i-review" in s["occurrence_ids"]:
            waiting = dict(table(step(s, "i-review"), "기다리는 동안의 상태")["rows"])
            assert (waiting["임베딩 호출"], waiting["저장 횟수"], waiting["상태"]) == ("0", "0", "WAITING_APPROVAL")


def test_state_rules():
    """trace · turns · source_history만 이어 붙이고, open_turn만 trace를 바꾼다(초기화를 끈 경우는 예외)."""
    for s in FLOW["scenarios"]:
        for d in s["step_details"]:
            for t in d.get("tables", []):
                if t["title"] != "State 변경: 실행 전 → 후":
                    continue
                for key, before_, after, rule in t["rows"]:
                    if d["occurrence_id"] == "q-open" and key == "trace" and s["scenario_key"] != "no-reset":
                        assert rule == "바꾸기 (Overwrite)" and json.loads(after) == ["open_turn:OK"]
                        continue
                    assert (rule == "이어 붙이기 (Reducer)") == (key in ("trace", "turns", "source_history")), (s["scenario_id"], key)
                    if rule == "이어 붙이기 (Reducer)" and key == "trace":
                        old, new = json.loads(before_), json.loads(after)
                        assert new[:len(old)] == old and len(new) == len(old) + 1


def test_lecture_expectations_hold():
    got = {k: out_of(sc("query", k), "q-print") for k in ("normal", "value-missing", "out-of-scope", "retrieve-error", "generate-error", "fake-citation",
                                                          "second-turn", "no-reset")}
    assert (got["normal"]["status"], got["normal"]["answer"], got["normal"]["sources"]) == ("COMPLETED", "8개", '["FALL-01"]')
    assert {k: (v["status"], v["code"], v["model_calls"]) for k, v in got.items() if k != "normal"} == {
        "value-missing": ("ABSTAINED", "VALUE_NOT_FOUND", "0"), "out-of-scope": ("ABSTAINED", "OUT_OF_SCOPE", "0"),
        "retrieve-error": ("ERROR", "RETRIEVE_FAILED", "0"), "generate-error": ("ERROR", "GENERATE_FAILED", "1"),
        "fake-citation": ("ABSTAINED", "CITATION_NOT_ALLOWED", "1"), "second-turn": ("ABSTAINED", "OUT_OF_SCOPE", "0"),
        "no-reset": ("ABSTAINED", "OUT_OF_SCOPE", "1")}
    assert got["no-reset"]["evidence_status"] == "SUFFICIENT" and len(json.loads(got["no-reset"]["trace"])) == 8
    results = {s["scenario_key"]: s["outcome"]["result"] for s in FLOW["scenarios"] if s["pipeline_id"] == "indexing"}
    assert results == {
        "approve": "ACTIVE · 응답 accepted · 임베딩 1 · 저장 1", "reject": "REJECTED · REJECTED_BY_REVIEWER · 응답 accepted · 임베딩 0 · 저장 0",
        "decision-yes": "WAITING_APPROVAL · 응답 ValueError: DECISION_INVALID · 임베딩 0 · 저장 0",
        "other-owner": "WAITING_APPROVAL · 응답 PermissionError: THREAD_ACCESS_DENIED · 임베딩 0 · 저장 0",
        "again": "ACTIVE · 응답 ValueError: NO_PENDING_APPROVAL · 임베딩 1 · 저장 1",
        "expired": "REJECTED · APPROVAL_EXPIRED · 응답 accepted · 임베딩 0 · 저장 0",
        "file-changed": "REJECTED · APPROVAL_STALE · 응답 accepted · 임베딩 0 · 저장 0",
        "config-changed": "REJECTED · APPROVAL_STALE · 응답 accepted · 임베딩 0 · 저장 0",
        "duplicate": "SKIPPED · DUPLICATE · 응답 not needed · 임베딩 0 · 저장 0", "parse-error": "ERROR · PARSE_FAILED · 응답 not needed · 임베딩 0 · 저장 0",
        "verify-mismatch": "FAILED · VERIFY_FAILED · 응답 accepted · 임베딩 1 · 저장 1"}
    assert {s["scenario_key"]: s["outcome"]["result"] for s in FLOW["scenarios"] if s["pipeline_id"] == "checks"} == {
        "compare": "8/9 같음 · 정해 둔 차이 1건", "command": "Command만 decide, left · 고정 Edge 추가 decide, left, right",
        "threads": "PermissionError: THREAD_ACCESS_DENIED", "history": "Checkpoint 7개", "restart": "이전 1턴 · 새 저장소 0턴",
        "matrix": "20/20 PASS", "mutation": "7/8 검출 · 1종 생존"}


def test_unexecuted_things_are_marked():
    rel = load(CH / "public_release.json")
    assert {v["status"] for v in rel["verification"] if v["axis"] in ("RAG_OPERATION", "SEMANTIC")} == {"NOT_VERIFIED"}
    assert all("chain" not in s["outcome"] or s["outcome"]["chain"].startswith("not_invoked") for s in FLOW["scenarios"])


def test_assignment_answer_is_not_explained():
    """과제 4의 답을 짐작하게 하는 문장이 늘지 않게 문구를 고정한다."""
    s = sc("checks", "mutation")
    assert [r[0] for r in table(step(s, "c-mutate"), "변이별 결과")["rows"] if r[2] == "SURVIVED"] == ["keep_draft"]
    assert s["description"] == ("규칙을 하나씩 일부러 망가뜨려 매트릭스가 잡아내는지 본다. 살아남은 변이는 시험이 빠졌거나 바꿔도 문제가 없는 경우다. "
                                "어느 쪽인지는 과제 4에서 조사한다.")
    assert step(s, "c-mutate")["reason"] == "1종은 살아남았다."


def before(s, *edges):
    pos = [s["edge_ids"].index(e) for e in edges]
    return pos == sorted(pos)


def test_replay_follows_the_real_execution_order():
    """화면의 번호와 재생은 edge_ids 순서다."""
    assert before(sc("query", "normal"), "qe-build", "qe-input", "qe-invoke", "qe-state-open", "qe-router-q", "qe-to-retrieve", "qe-search", "qe-docs",
                  "qe-state-retrieve", "qe-router-e", "qe-to-generate", "qe-model", "qe-state-generate", "qe-router-d", "qe-to-validate",
                  "qe-state-validate", "qe-validate-close", "qe-state-close", "qe-end", "qe-output", "qe-print")
    assert before(sc("query", "generate-error"), "qe-model", "qe-fail-g", "qe-state-failed", "qe-router-d", "qe-to-close-d", "qe-state-close")
    assert before(sc("query", "no-evidence"), "qe-state-retrieve", "qe-router-e", "qe-to-abstain-e", "qe-state-abstain", "qe-abstain-close")
    assert before(sc("indexing", "approve"), "ie-state-prepare", "ie-to-review", "ie-interrupt", "ie-decision", "ie-resume", "ie-recheck",
                  "ie-state-review", "ie-approved", "ie-write", "ie-state-embed", "ie-to-verify", "ie-recount", "ie-state-verify", "ie-end", "ie-print")
    edges, label = {e["edge_id"]: e for e in FLOW["edges"]}, {o: v["label"] for o, v in OCC.items()}
    for s in FLOW["scenarios"]:
        assert edges[s["edge_ids"][-1]]["to"].endswith("-print"), s["scenario_id"]
        shown = [d for d in s["step_details"] if OCC[d["occurrence_id"]]["lane"] != "EXTERNAL"]
        assert [d["next"] for d in shown[:-1]] == [label[d["occurrence_id"]] for d in shown[1:]], s["scenario_id"]
        assert [d["occurrence_id"] for d in s["step_details"] if d["next"] is None] == [s["step_details"][-1]["occurrence_id"]]


def test_verdict_matches_the_trace():
    want, seen = {"OK": "PASS", "REJECTED": "HOLD", "ERROR": "HOLD"}, set()
    for s in FLOW["scenarios"]:
        for d in s["step_details"]:
            if any(t["title"] == "State 변경: 실행 전 → 후" for t in d.get("tables", [])):
                mark = d["output"].split(" · ")[0].split(":")[1]
                held = d["occurrence_id"] == "q-abstain" or (d["occurrence_id"] == "q-open" and s["scenario_key"] == "no-reset")
                assert d["verdict"] == ("HOLD" if held else want[mark]), (s["scenario_id"], d["occurrence_id"])
                seen.add(mark)
    assert seen == set(want)


def test_tables_match_the_public_source():
    lab = ast.parse((ROOT / "book/lessons/advanced-rag/chapter06/ch06_control_lab.py").read_text(encoding="utf-8"))
    value = {n.targets[0].id: n.value for n in lab.body if isinstance(n, ast.Assign) and isinstance(n.targets[0], ast.Name)}
    docs = ast.literal_eval(value["DOCS"])
    assert table(step(sc("query", "normal"), "q-docs"), "합성 문서")["rows"] == [[d["id"], d["text"]] for d in docs]
    ids = [row.elts[0].value for row in value["MATRIX"].elts]
    assert [r[0] for r in table(step(sc("checks", "matrix"), "c-matrix"), "실패 매트릭스")["rows"]] == ids and len(ids) == 20
    mutants = ast.literal_eval(value["MUTANTS"])
    assert [r[:2] for r in table(step(sc("checks", "mutation"), "c-mutate"), "변이별 결과")["rows"]] == [[k, v] for k, v in mutants.items()]


def test_key_sentences_are_fixed():
    """학생이 오해하기 쉬운 문장은 문구를 고정한다."""
    assert step(sc("query", "normal"), "q-model")["reason"] == "규칙 함수가 값을 꺼냈다. 실제 LLM이 아니다."
    assert "정확도가 올랐다는 뜻이 아니다" in sc("checks", "compare")["description"]
    assert step(sc("query", "second-turn"), "q-owner")["reason"] == "Thread의 주인이 맞다. 이름 비교이며 로그인이 아니다."
    reasons = {"value-missing": "관련 문서는 있지만 값이 적혀 있지 않다.", "no-evidence": "질문 낱말을 모두 덮는 후보가 없다.",
               "ambiguous": "서로 다른 값이 있어 하나로 정할 수 없다.", "normal": "질문 낱말을 모두 덮고 값이 하나인 근거가 있다."}
    for key, reason in reasons.items():
        assert step(sc("query", key), "q-search")["reason"] == reason
    codes = {"reject": "사람이 거절했다. 오류가 아니라 결정이다.", "expired": "승인 버튼을 눌렀지만 만료 시각이 지났다.",
             "file-changed": "승인 버튼을 눌렀지만 기다리는 동안 내용이 바뀌었다."}
    for key, reason in codes.items():
        assert step(sc("indexing", key), "i-review2")["reason"] == reason


def test_assignment_clues_are_not_shown():
    """과제 4에서 학생이 직접 확인할 내용은 값으로도 문장으로도 보여 주지 않는다."""
    note = "내부 필드 일부는 표에서 뺐다. 실습 파일을 실행해 직접 확인한다."
    for s in FLOW["scenarios"]:
        for d in s["step_details"]:
            for t in d.get("tables", []):
                assert not any(r[0] == "draft" for r in t["rows"]) or d["occurrence_id"] == "q-generate", (s["scenario_id"], d["occurrence_id"])
                if d["occurrence_id"] in ("q-close", "q-chat") or (d["occurrence_id"] == "q-open" and s["scenario_key"] != "no-reset"):
                    assert t["note"] == note
            said = d["reason"] + d["output"]
            assert not re.search(r"초안[은을이] ?(내보내지|지우|지운|남|비우)|적은 키만|State에 남", said), (s["scenario_id"], d["occurrence_id"])


def test_check_screens_say_exactly_this():
    """바꿔 쓴 정답이나 과장이 끼어들지 못하게 문장 전체를 고정한다."""
    read = "명령 인자를 읽었다."
    want = {"mutation": {"c-cli": read, "c-mutants": "평소에는 모두 꺼져 있다.", "c-expected": "변이마다 같은 매트릭스를 쓴다.",
                         "c-matrix": "FAIL이 하나라도 있으면 변이를 잡은 것이다.", "c-mutate": "1종은 살아남았다.",
                         "c-print": "살아남은 변이를 숨기지 않고 기록한다."},
            "matrix": {"c-cli": read, "c-expected": "과제에서 행을 추가한다.", "c-matrix": "행마다 기대값과 비교했다.", "c-print": "종료 코드 0."},
            "restart": {"c-cli": read, "c-restart": "새 saver에는 이전 기록이 없다.",
                        "c-chat": "InMemorySaver는 프로세스 메모리에만 저장한다. 주인을 다시 등록해도 이전 기록은 없다.",
                        "c-owner": "소유자 기록도 사라져 원래 주인도 열 수 없다.", "c-print": '"재시작해도 이어진다"고 말하면 틀린다.'}}
    for key, reasons in want.items():
        assert {d["occurrence_id"]: d["reason"] for d in sc("checks", key)["step_details"]} == reasons, key


def test_review_checks_only_what_the_code_checks():
    """거절이면 시각도 지문도 보지 않고, 만료면 지문을 보지 않는다."""
    want = {"approve": ("ie-recheck", "전", "같음"), "again": ("ie-recheck", "전", "같음"), "verify-mismatch": ("ie-recheck", "전", "같음"),
            "file-changed": ("ie-recheck", "전", "다름"), "config-changed": ("ie-recheck", "전", "다름"),
            "expired": ("ie-clock", "지남", "확인하지 않음 (이미 만료)"), "reject": (None, "확인하지 않음 (거절)", "확인하지 않음 (거절)")}
    for key, (edge, clock, mark) in want.items():
        s = sc("indexing", key)
        assert [e for e in s["edge_ids"] if e in ("ie-recheck", "ie-clock")] == ([edge] if edge else []), key
        rows = {r[0]: r[1:] for r in table(step(s, "i-review2"), "다시 확인한 값")["rows"]}
        assert rows["시각(초)"][2].endswith(clock) and rows["내용 지문"][2] == mark, key
        assert rows["review 실행 수"] == ["1", "2", "첫 줄부터 다시 실행"], key


def test_refused_requests_keep_the_job():
    reasons = {"decision-yes": 'True나 False가 아니다. "yes"는 승인이 아니며 작업은 계속 기다린다.',
               "other-owner": "작업의 주인이 아니다. 작업은 계속 기다린다."}
    for key, reason in reasons.items():
        s = sc("indexing", key)
        assert "ie-refused" in s["edge_ids"] and "ie-resume" not in s["edge_ids"] and "i-review2" not in s["occurrence_ids"]
        assert step(s, "i-resume")["reason"] == reason and step(s, "i-resume")["verdict"] == "HOLD"
        assert step(s, "i-print")["reason"] == "계속 기다린다. 작업이 사라지지 않는다."
    s = sc("indexing", "again")
    assert (step(s, "i-resume")["output"], step(s, "i-resume")["verdict"]) == ("accepted", "PASS")
    assert (step(s, "i-resume2")["output"], step(s, "i-resume2")["verdict"]) == ("ValueError: NO_PENDING_APPROVAL", "HOLD")
    assert before(s, "ie-decision", "ie-resume", "ie-write", "ie-state-verify", "ie-again", "ie-refused-again")
    assert all("i-resume2" not in x["occurrence_ids"] for x in FLOW["scenarios"] if x["scenario_key"] != "again")


def test_edge_labels_and_limits_are_honest():
    for e in FLOW["edges"]:
        if e["kind"] == "CONDITIONAL":
            assert e["label"].startswith(("조건 Edge → ", "Command(goto=")), e["edge_id"]
        elif "고정 Edge" not in e["label"]:
            assert "조건 Edge" not in e["label"], e["edge_id"]
    said = json.dumps([FLOW, load(CH / "public_function_map.json")], ensure_ascii=False)
    for m in re.finditer(r"로그인", said):
        assert re.match(r"로그인이 아니", said[m.start():]), said[m.start() - 40:m.end() + 20]
    assert step(sc("checks", "restart"), "c-print")["reason"] == '"재시작해도 이어진다"고 말하면 틀린다.'
    assert len(re.findall("재시작", said)) == 1
    made_up = {("indexing", "verify-mismatch", "i-verify"), ("indexing", "parse-error", "i-load"), ("query", "retrieve-error", "q-search"),
               ("query", "generate-error", "q-model")}
    assert all("일부러" in step(sc(p, k), o)["reason"] for p, k, o in made_up)


def test_published_chapters_are_deployed():
    flow = (ROOT / ".github/workflows/architecture-pages.yml").read_text(encoding="utf-8")
    listed = re.search(r"for ch in ([\w ]+); do", flow).group(1).split()
    text = json.dumps(load(ARCH / "chapters.json"))
    assert listed == sorted(p.name for p in ARCH.glob("chapter*") if p.is_dir() and p.name + "/" in text)
