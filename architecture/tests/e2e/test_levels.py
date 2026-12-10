"""Chapter 02 Explorer — UI v1.1 three-level abstraction, detail panel, mini map (UI-IMP-01..25).

Runs in every channel of AX_CHANNELS (real Chrome and Edge). These tests are additive: the
detail-level regressions live in test_explorer.py and are unchanged.
"""
import json
import os
import re
from pathlib import Path

import pytest
from axe_playwright_python.sync_playwright import Axe
from axpaths import ARCH, VIEWPORTS

CH = "/architecture/chapter02/"
SHOTS = os.environ.get("AX_SHOT_DIR")
FLOW = json.loads((ARCH / "chapter02" / "public_execution_flow.json").read_text(encoding="utf-8"))
ABS = json.loads((ARCH / "chapter02" / "public_abstraction.json").read_text(encoding="utf-8"))
PIPELINES = [p["pipeline_id"] for p in FLOW["pipelines"]]
REPO = "https://github.com/GilbertMoon/ai-agent-practice/"      # public source links must stay in this repo


def url(server, h=""):
    return server + CH + h


def clean(w):
    assert w.errors == [], w.errors
    assert w.external() == [], w.external()


def wait_js(pg, expr, want, timeout=5.0):
    """Poll without wait_for_function: the page CSP forbids eval, which wait_for_function needs."""
    import time
    end = time.time() + timeout
    while time.time() < end:
        if pg.evaluate("() => " + expr) == want:
            return
        pg.wait_for_timeout(25)
    raise AssertionError(f"{expr} != {want!r} (got {pg.evaluate('() => ' + expr)!r})")


def occ_of(pipeline):
    return {o["occurrence_id"] for o in FLOW["occurrences"] if o["pipeline_id"] == pipeline}


def edges_of(pipeline):
    byocc = {o["occurrence_id"]: o for o in FLOW["occurrences"]}
    return {e["edge_id"] for e in FLOW["edges"] if byocc[e["from"]]["pipeline_id"] == pipeline}


def groups_at(pipeline, level):
    pa = [p for p in ABS["pipelines"] if p["pipeline_id"] == pipeline][0]
    return [lv for lv in pa["levels"] if lv["level"] == level][0]["groups"]


# ---------------------------------------------------------------- UI-IMP-01 / 02
def test_imp01_first_entry_is_level_one(make_page, server):
    """UI-IMP-01: a visitor with no deep link lands on the summary level."""
    w = make_page()
    pg = w.open(url(server))
    assert pg.evaluate("AX.state().level") == 1
    assert pg.evaluate("AX.data().abs.default_level") == 1
    assert "level=1" in pg.evaluate("location.hash")
    assert pg.locator("#ax-level-1").get_attribute("aria-pressed") == "true"
    assert pg.locator("#ax-level-3").get_attribute("aria-pressed") == "false"
    assert pg.evaluate("AX.state().visibility") == "active"       # summary shows the executed path
    clean(w)


def test_imp02_level_switching(make_page, server):
    """UI-IMP-02: 1 <-> 2 <-> 3 switching changes the rendered model, in both directions."""
    w = make_page()
    pg = w.open(url(server, "#pipeline=query&mode=live&scenario=normal&level=1"))
    seen = {}
    for lv in (1, 2, 3):
        pg.click(f"#ax-level-{lv}")
        wait_js(pg, "AX.state().level", lv)
        seen[lv] = pg.locator(".ax-node").count()
        assert f"level={lv}" in pg.evaluate("location.hash")
        assert pg.locator(f"#ax-level-{lv}").get_attribute("aria-pressed") == "true"
    assert seen[1] < seen[2] < seen[3], seen
    pg.click("#ax-level-1")                                        # and back down again
    wait_js(pg, "AX.state().level", 1)
    assert pg.locator(".ax-node").count() == seen[1]
    clean(w)


# ---------------------------------------------------------------- UI-IMP-03
@pytest.mark.parametrize("pipeline", PIPELINES)
def test_imp03_level3_keeps_every_original_node_and_edge(make_page, server, pipeline):
    """UI-IMP-03: nothing the published detail view used to show may go missing."""
    w = make_page()
    pg = w.open(url(server, f"#pipeline={pipeline}&level=3&visibility=all"))
    drawn_occ = set(pg.evaluate("() => [...document.querySelectorAll('[data-occ-id]')].map(e => e.dataset.occId)"))
    drawn_edges = set(pg.evaluate("() => [...document.querySelectorAll('[data-edge-id]')].map(e => e.dataset.edgeId)"))
    assert occ_of(pipeline) <= drawn_occ, sorted(occ_of(pipeline) - drawn_occ)
    assert edges_of(pipeline) <= drawn_edges, sorted(edges_of(pipeline) - drawn_edges)
    # every detail node keeps its own identity (no grouping at the detail level)
    assert pg.evaluate("AX.view().grouped") is False
    clean(w)


def test_imp03b_detail_level_totals_match_the_published_data(make_page, server):
    w = make_page()
    pg = w.open(url(server, "#level=3&visibility=all"))
    totals = pg.evaluate("""() => { const out = {};
        for (const p of AX.data().flow.pipelines) { const v = AX.buildView(p.pipeline_id, 3);
            out[p.pipeline_id] = {nodes: v.nodes.length, edges: v.edges.length}; } return out; }""")
    for p in PIPELINES:
        assert totals[p]["nodes"] == len(occ_of(p)), p
        assert totals[p]["edges"] == len(edges_of(p)), p
    assert sum(t["nodes"] for t in totals.values()) == len(FLOW["occurrences"]) == 84
    assert sum(t["edges"] for t in totals.values()) == len(FLOW["edges"]) == 124
    clean(w)


# ---------------------------------------------------------------- UI-IMP-04
@pytest.mark.parametrize("level", [1, 2])
def test_imp04_every_group_maps_onto_original_nodes(make_page, server, level):
    """UI-IMP-04: groups partition the real occurrences exactly — no gaps, no overlap, no invented ids."""
    w = make_page()
    pg = w.open(url(server, f"#level={level}&visibility=all"))
    real = {o["occurrence_id"] for o in FLOW["occurrences"]}
    for pipeline in PIPELINES:
        gs = groups_at(pipeline, level)
        members, seen = [], set()
        for g in gs:
            assert g["member_occurrence_ids"], g["group_id"]
            for m in g["member_occurrence_ids"]:
                assert m in real, (g["group_id"], m)
                assert m not in seen, (g["group_id"], m)
                seen.add(m)
                members.append(m)
            rep = g["representative_occurrence_id"]
            assert (rep is None) == (g["kind"] == "CONCEPT_GROUP"), g["group_id"]
            if rep is not None:
                assert rep in g["member_occurrence_ids"], g["group_id"]
        assert seen == occ_of(pipeline), pipeline
    drawn = pg.evaluate("() => [...document.querySelectorAll('.ax-node')].map(e => e.dataset.nodeId)")
    assert sorted(drawn) == sorted(g["group_id"] for g in groups_at("query", level))
    clean(w)


# ---------------------------------------------------------------- UI-IMP-05
@pytest.mark.parametrize("level", [1, 2])
def test_imp05_abbreviated_edges_keep_their_original_path(make_page, server, level):
    """UI-IMP-05: a displayed edge exists only because real edges cross that group boundary, and it
    names them. A hidden middle step is never redrawn as a direct call."""
    w = make_page()
    pg = w.open(url(server, f"#pipeline=query&mode=live&scenario=normal&level={level}&visibility=all"))
    real_edges = {e["edge_id"]: e for e in FLOW["edges"]}
    model = pg.evaluate("""() => AX.view().edges.map(e => ({id: e.id, from: e.from, to: e.to,
        sources: e.sources, abbreviated: e.abbreviated, kind: e.kind}))""")
    members = {g["group_id"]: set(g["member_occurrence_ids"]) for g in groups_at("query", level)}
    assert model
    for e in model:
        assert e["sources"], e
        for sid in e["sources"]:
            assert sid in real_edges, sid
            src = real_edges[sid]
            # the real endpoints must live inside the groups the display edge connects
            assert src["from"] in members[e["from"]], (e["id"], sid)
            assert src["to"] in members[e["to"]], (e["id"], sid)
            assert src["kind"] == e["kind"]
        assert e["from"] != e["to"]                                  # internal calls are never drawn as edges
    # the UI exposes the original path for an abbreviated edge
    abbr = [e for e in model if e["abbreviated"]]
    assert abbr, "the summary levels are expected to abbreviate at least one edge"
    target = abbr[0]
    pg.evaluate("id => document.querySelector('[data-edge-id=\"' + id + '\"]')"
                ".dispatchEvent(new MouseEvent('click', {bubbles: true}))", target["id"])
    pg.wait_for_timeout(200)
    body = pg.locator("#ax-detail-body").inner_text()
    assert "축약 연결선" in body
    assert pg.locator("#ax-edge-origin").count() == 1
    for sid in target["sources"]:
        assert sid in body, sid                                      # original edge ids are printed
    clean(w)


def test_imp05b_no_display_edge_invents_a_call(make_page, server):
    """A -> B -> C must not become A -> C: with B hidden inside a group, that group is still drawn."""
    w = make_page()
    pg = w.open(url(server, "#pipeline=query&mode=live&scenario=normal&level=1&visibility=all"))
    # is_regulation() is hidden inside the retrieval group at level 1
    host = pg.evaluate("() => AX.view().nodeOf['is-regulation']")
    assert host == "q1.retrieval"
    assert pg.locator('[data-node-id="q1.retrieval"]').count() == 1    # the containing group is on screen
    # query() calls route() which calls is_regulation(); at level 1 the api-entry group reaches the
    # retrieval group, and the edge still carries the real edge ids
    e = pg.evaluate("""() => AX.view().edges.filter(x => x.from === 'q1.api-entry' && x.to === 'q1.retrieval')
        .map(x => ({sources: x.sources, kind: x.kind}))""")
    assert e, "the real call from the API group into the retrieval group must be drawn"
    flat = [s for x in e for s in x["sources"]]
    assert "e-route-call" in flat or "e-retrieve-call" in flat
    assert "e-isreg-call" not in flat                                 # an internal call is not re-exported
    clean(w)


# ---------------------------------------------------------------- UI-IMP-06
def test_imp06_group_expand_and_collapse(make_page, server):
    """UI-IMP-06: a summary group opens to its real functions, by button and by keyboard."""
    w = make_page()
    pg = w.open(url(server, "#pipeline=query&mode=fixture&scenario=normal&level=1"))
    toggle = pg.locator('[data-expand="q1.lcel"]')
    assert toggle.get_attribute("aria-expanded") == "false"
    assert pg.locator('[data-member]').count() == 0
    toggle.click(); pg.wait_for_timeout(200)
    assert pg.locator('[data-expand="q1.lcel"]').get_attribute("aria-expanded") == "true"
    members = pg.evaluate("() => [...document.querySelectorAll('[data-member]')].map(e => e.dataset.member)")
    expected = [g for g in groups_at("query", 1) if g["group_id"] == "q1.lcel"][0]["member_occurrence_ids"]
    assert members == expected
    # a member row opens that real function
    pg.locator('[data-member="build-prompt-input"]').click(); pg.wait_for_timeout(200)
    assert "node=build-prompt-input" in pg.evaluate("location.hash")
    assert "build_prompt_input" in pg.locator("#ax-detail-body").inner_text()
    # keyboard collapse
    pg.locator('[data-expand="q1.lcel"]').focus()
    pg.keyboard.press("Enter"); pg.wait_for_timeout(200)
    assert pg.locator('[data-expand="q1.lcel"]').get_attribute("aria-expanded") == "false"
    assert pg.locator('[data-member]').count() == 0
    clean(w)


def test_imp06b_expand_from_the_detail_panel(make_page, server):
    w = make_page()
    pg = w.open(url(server, "#pipeline=query&mode=fixture&scenario=normal&level=1&group=q1.retrieval"))
    assert pg.evaluate("AX.state().sel.type") == "group"
    pg.click("#ax-group-expand"); pg.wait_for_timeout(200)
    assert pg.locator('[data-member]').count() == len(
        [g for g in groups_at("query", 1) if g["group_id"] == "q1.retrieval"][0]["member_occurrence_ids"])
    pg.click("#ax-group-detail"); pg.wait_for_timeout(250)           # "Level 3 상세 보기"
    assert pg.evaluate("AX.state().level") == 3
    assert "node=retrieve" in pg.evaluate("location.hash")
    clean(w)


# ---------------------------------------------------------------- UI-IMP-07
def test_imp07_selection_survives_level_changes(make_page, server):
    """UI-IMP-07: a function selected in detail stays represented by its group in the summary, and
    comes back when the detail level is restored."""
    w = make_page()
    pg = w.open(url(server, "#pipeline=query&mode=fixture&scenario=normal&level=3&node=build-prompt-input"))
    assert "ax-hl" in pg.locator('[data-occ-id="build-prompt-input"]').get_attribute("class")
    pg.click("#ax-level-1"); wait_js(pg, "AX.state().level", 1)
    assert pg.evaluate("AX.state().sel.id") == "build-prompt-input"   # the intent is kept
    assert "ax-hl" in pg.locator('[data-node-id="q1.lcel"]').get_attribute("class")   # group stands in
    assert "그룹 안에 묶여 있습니다" in pg.locator("#ax-detail-body").inner_text()
    assert pg.locator("#ax-host-note").count() == 1
    pg.click("#ax-level-3"); wait_js(pg, "AX.state().level", 3)
    assert "ax-hl" in pg.locator('[data-occ-id="build-prompt-input"]').get_attribute("class")
    assert "node=build-prompt-input" in pg.evaluate("location.hash")
    clean(w)


def test_imp07b_mode_and_scenario_survive_level_changes(make_page, server):
    w = make_page()
    pg = w.open(url(server, "#pipeline=query&mode=live&scenario=output-invalid&level=3"))
    before = pg.evaluate("() => ({m: AX.state().mode, s: AX.state().scenario, p: AX.state().pipeline})")
    pg.click("#ax-level-1"); wait_js(pg, "AX.state().level", 1)
    assert pg.evaluate("() => ({m: AX.state().mode, s: AX.state().scenario, p: AX.state().pipeline})") == before
    clean(w)


# ---------------------------------------------------------------- UI-IMP-08
@pytest.mark.parametrize("level", [1, 2, 3])
def test_imp08_bidirectional_highlight_at_every_level(make_page, server, level):
    """UI-IMP-08: block -> functions and function -> blocks, at all three levels."""
    w = make_page()
    pg = w.open(url(server, f"#pipeline=query&mode=live&scenario=normal&level={level}"))
    pg.click('[data-block-id="bb.engine.langchain"]')
    assert pg.locator(".ax-node.ax-hl").count() >= 1
    assert "block=bb.engine.langchain" in pg.evaluate("location.hash")
    pg.keyboard.press("Escape")
    node = pg.locator(".ax-node").first
    node.click(); pg.wait_for_timeout(150)
    assert pg.locator(".ax-block.ax-hl").count() >= 1                 # reverse direction
    assert pg.locator("#ax-detail-body").inner_text().strip()
    clean(w)


# ---------------------------------------------------------------- UI-IMP-09 / 10
def test_imp09_detail_panel_contents_and_independent_scrolling(make_page, server):
    """UI-IMP-09: the right-hand panel carries the required fields and scrolls on its own."""
    w = make_page()
    pg = w.open(url(server, "#pipeline=query&mode=live&scenario=normal&level=3&node=generate-answer"))
    body = pg.locator("#ax-detail-body")
    text = body.inner_text()
    for field in ["주요 기능", "실행 위치", "입력", "출력", "호출자", "피호출자", "실행 조건",
                  "Building Block", "강의안 절", "소스", "검증 상태"]:
        assert field in text, field
    assert pg.locator("#ax-src-link").count() == 1
    assert pg.evaluate("() => { const d = document.getElementById('ax-detail-body');"
                       " return getComputedStyle(d).overflowY; }") in ("auto", "scroll")
    # the blocks pane and the detail panel are separate scroll areas
    assert pg.evaluate("() => !document.getElementById('ax-detail-body').contains(document.getElementById('ax-right-vp'))")
    # no selection -> the learning summary for this pipeline and mode
    pg.click("#ax-detail-close"); pg.wait_for_timeout(150)
    assert pg.locator("#ax-detail-intro").count() == 1
    assert "이 경로의 학습 단계" in pg.locator("#ax-detail-body").inner_text()
    clean(w)


def test_imp09b_group_detail_fields(make_page, server):
    w = make_page()
    pg = w.open(url(server, "#pipeline=query&mode=live&scenario=normal&level=1&group=q1.retrieval"))
    text = pg.locator("#ax-detail-body").inner_text()
    for field in ["주요 역할", "대표 함수", "내부에 포함된 함수 수", "내부 함수 목록",
                  "관련 외부 서비스", "관련 Building Block", "내부 함수 공개 소스"]:
        assert field in text, field
    assert "15개" in text                                             # the retrieval group's real size
    assert pg.locator("#ax-detail-body a[href^='" + REPO + "']").count() >= 5
    clean(w)


def test_imp10_popup_still_available_and_draggable(make_page, server):
    """UI-IMP-10: the floating popup is kept; it is opened on demand and can be collapsed away."""
    w = make_page()
    pg = w.open(url(server, "#pipeline=query&mode=fixture&scenario=normal&level=3&node=ask"))
    assert pg.locator("#ax-pop").is_visible()                         # deep link still opens it
    pg.keyboard.press("Escape")
    assert pg.locator("#ax-pop").is_hidden()
    pg.click("#ax-detail-pop")
    assert pg.locator("#ax-pop").is_visible()
    assert "ask" in pg.locator("#ax-pop-title").inner_text()
    head = pg.locator(".ax-pop-head").bounding_box()
    pg.mouse.move(head["x"] + 60, head["y"] + 10); pg.mouse.down()
    pg.mouse.move(head["x"] + 160, head["y"] + 110, steps=5); pg.mouse.up()
    assert pg.locator("#ax-pop").bounding_box()["x"] > head["x"] + 50
    pg.click("#ax-pop-close"); assert pg.locator("#ax-pop").is_hidden()
    pg.click("#ax-detail-collapse")
    assert pg.locator("#ax-detail-body").is_hidden()
    pg.click("#ax-detail-collapse")
    assert pg.locator("#ax-detail-body").is_visible()
    clean(w)


# ---------------------------------------------------------------- UI-IMP-11 / 12
def test_imp11_active_path_only_versus_full_path(make_page, server):
    """UI-IMP-11: hiding the unexecuted functions must not hide a conditional branch's meaning."""
    w = make_page()
    pg = w.open(url(server, "#pipeline=query&mode=fixture&scenario=normal&level=3&visibility=all"))
    full = pg.locator(".ax-node").count()
    assert pg.locator(".ax-node.ax-inactive").count() > 0              # grey/dashed unexecuted functions
    pg.click("#ax-vis-active"); pg.wait_for_timeout(200)
    active = pg.locator(".ax-node").count()
    assert active < full
    assert pg.locator(".ax-node.ax-inactive").count() == 0
    assert "visibility=active" in pg.evaluate("location.hash")
    # the LIVE-only branch is gone from the drawing but still explained by the data behind the group
    assert pg.locator('[data-occ-id="check-live-access"]').count() == 0
    pg.click("#ax-vis-all"); pg.wait_for_timeout(200)
    assert pg.locator(".ax-node").count() == full
    assert pg.locator('[data-occ-id="check-live-access"]').count() == 1
    clean(w)


def test_imp11b_summary_group_still_reports_a_hidden_conditional_branch(make_page, server):
    """FIXTURE does not run the LIVE access check, but the group that contains it still says so."""
    w = make_page()
    pg = w.open(url(server, "#pipeline=query&mode=fixture&scenario=normal&level=1&group=q1.api-entry"))
    text = pg.locator("#ax-detail-body").inner_text()
    assert "check_live_access" in text
    assert "LIVE" in text
    clean(w)


def test_imp12_levels_follow_mode_and_scenario(make_page, server):
    """UI-IMP-12: each mode/scenario shows the right groups at each level."""
    w = make_page()
    pg = w.open(url(server, "#level=1"))
    for mode, scenario, must_show, must_hide in [
        ("fixture", "normal", ["q1.lcel"], ["q1.ext-chat", "q1.ext-db"]),
        ("live", "normal", ["q1.ext-chat", "q1.ext-db", "q1.ext-embed"], []),
        ("mock", "normal", ["q1.retrieval"], ["q1.lcel", "q1.ext-chat"]),
        ("live", "http-403", ["q1.api-entry"], ["q1.lcel", "q1.ext-chat"]),
    ]:
        pg.evaluate("h => { location.hash = h }", f"#pipeline=query&mode={mode}&scenario={scenario}&level=1")
        wait_js(pg, "AX.state().mode", mode.upper())
        pg.wait_for_timeout(120)
        drawn = set(pg.evaluate("() => [...document.querySelectorAll('.ax-node')].map(e => e.dataset.nodeId)"))
        for g in must_show:
            assert g in drawn, (mode, scenario, g)
        for g in must_hide:
            assert g not in drawn, (mode, scenario, g)
    clean(w)


# ---------------------------------------------------------------- UI-IMP-13 / 14
def test_imp13_step_demo_per_level(make_page, server):
    """UI-IMP-13: the summary replays group by group, the detail level step by step, and switching
    level keeps the position in the original execution order."""
    w = make_page()
    pg = w.open(url(server, "#pipeline=query&mode=live&scenario=normal&level=3"))
    detail_steps = pg.evaluate("AX.steps().length")
    pg.click("#ax-next"); pg.click("#ax-next"); pg.click("#ax-next")
    assert pg.evaluate("AX.state().step") == 2
    src = pg.evaluate("AX.state().srcStep")
    assert src == 2                                                    # detail step == original step
    pg.click("#ax-level-1"); wait_js(pg, "AX.state().level", 1)
    summary_steps = pg.evaluate("AX.steps().length")
    assert 0 < summary_steps < detail_steps
    st = pg.evaluate("() => AX.steps()[AX.state().step]")
    assert st["first"] <= src <= st["last"], (st, src)                 # same place in the original order
    label = pg.locator("#ax-step-label").inner_text()
    assert label.startswith("단계 ") and "원본" in label                # shows the original range too
    assert pg.locator(".ax-edge.ax-step").count() == 1
    pg.click("#ax-reset")
    assert pg.evaluate("AX.state().step") == -1
    clean(w)


def test_imp14_play_speed(make_page, server):
    """UI-IMP-14: 0.5x / 1x / 2x change the interval and do not break an already running replay."""
    w = make_page()
    pg = w.open(url(server, "#pipeline=query&mode=fixture&scenario=normal&level=1"))
    assert [o.strip() for o in pg.locator("#ax-speed option").all_inner_texts()] == ["0.5배", "1배", "2배"]
    pg.select_option("#ax-speed", "2600"); assert pg.evaluate("AX.state().playMs") == 2600
    pg.select_option("#ax-speed", "650"); assert pg.evaluate("AX.state().playMs") == 650
    pg.evaluate("AX.setPlaySpeed(30)")
    pg.click("#ax-play")
    assert pg.evaluate("AX.state().playing") is True
    n = pg.evaluate("AX.steps().length")
    wait_js(pg, "AX.state().playing", False, timeout=n * 0.03 + 5)
    assert pg.evaluate("AX.state().step") == n - 1
    # changing the level while stopped keeps things consistent
    pg.click("#ax-level-2"); wait_js(pg, "AX.state().level", 2)
    assert pg.evaluate("AX.state().playing") is False
    clean(w)


# ---------------------------------------------------------------- UI-IMP-15
def test_imp15_minimap_navigates(make_page, server):
    """UI-IMP-15: the mini map shows the viewport and clicking it moves the flow."""
    w = make_page()
    pg = w.open(url(server, "#pipeline=query&mode=live&scenario=normal&level=1"))
    assert pg.locator("#ax-minimap").is_hidden()                       # level 1 fits one screen
    pg.click("#ax-level-3"); wait_js(pg, "AX.state().level", 3)
    assert pg.locator("#ax-minimap").is_visible()                      # levels 2-3 scroll: map on
    assert pg.locator("#ax-minimap-toggle").get_attribute("aria-pressed") == "true"
    pg.click("#ax-minimap-toggle")                                     # user choice wins from here on
    assert pg.locator("#ax-minimap").is_hidden()
    pg.click("#ax-level-2"); wait_js(pg, "AX.state().level", 2)
    assert pg.locator("#ax-minimap").is_hidden()
    pg.click("#ax-minimap-toggle")
    assert pg.locator("#ax-minimap").is_visible()
    assert pg.locator("#ax-minimap .ax-mm-view").count() == 1
    before = pg.evaluate("document.getElementById('ax-left-vp').scrollTop")
    box = pg.locator("#ax-minimap svg").bounding_box()
    pg.mouse.click(box["x"] + box["width"] / 2, box["y"] + box["height"] * 0.85)
    pg.wait_for_timeout(250)
    after = pg.evaluate("document.getElementById('ax-left-vp').scrollTop")
    assert after > before, (before, after)
    pg.click("#ax-minimap-toggle")
    assert pg.locator("#ax-minimap").is_hidden()
    clean(w)


# ---------------------------------------------------------------- UI-IMP-16 / 17
def test_imp16_level_deep_links(make_page, server):
    """UI-IMP-16: level and visibility travel in the hash, and survive reload and history."""
    w = make_page()
    for lv in (1, 2, 3):
        pg = w.open(url(server, f"#pipeline=query&mode=fixture&scenario=normal&level={lv}"))
        assert pg.evaluate("AX.state().level") == lv
        pg.reload(); pg.wait_for_selector("html[data-ax-ready='1']")
        assert pg.evaluate("AX.state().level") == lv
    hist = make_page()                                                # fresh history for back/forward
    hp = hist.open(url(server, "#pipeline=query&mode=fixture&scenario=normal&level=1"))
    hp.click("#ax-level-3"); wait_js(hp, "AX.state().level", 3)
    hp.go_back(); wait_js(hp, "AX.state().level", 1)
    assert "level=1" in hp.evaluate("location.hash")
    hp.go_forward(); wait_js(hp, "AX.state().level", 3)
    clean(hist)
    # group deep link, and a visibility override
    pg = w.open(url(server, "#pipeline=query&mode=live&scenario=normal&level=1&group=q1.lcel&visibility=all"))
    assert pg.evaluate("AX.state().sel.id") == "q1.lcel"
    assert pg.evaluate("AX.state().visibility") == "all"
    assert "ax-hl" in pg.locator('[data-node-id="q1.lcel"]').get_attribute("class")
    clean(w)


def test_imp16b_bad_level_and_group_values_are_safe(make_page, server):
    w = make_page()
    pg = w.open(url(server, "#pipeline=query&level=9"))
    assert pg.evaluate("AX.state().level") in (1, 2, 3)
    assert "알 수 없는 상세도" in pg.locator("#ax-toast").inner_text()
    pg = w.open(url(server, "#pipeline=query&group=does-not-exist"))
    assert "찾을 수 없습니다" in pg.locator("#ax-toast").inner_text()
    assert pg.locator(".ax-node").count() > 0
    pg = w.open(url(server, "#pipeline=query&level=2&visibility=nonsense"))
    assert pg.evaluate("AX.state().visibility") in ("active", "all")
    assert pg.locator(".ax-node").count() > 0
    clean(w)


def test_imp17_links_written_before_this_release_still_work(make_page, server):
    """UI-IMP-17: lecture material links have no level= — they must still land on the element."""
    w = make_page()
    legacy = [
        ("#pipeline=query&mode=fixture&scenario=normal&node=build-prompt-input", "build-prompt-input"),
        ("#pipeline=query&mode=live&scenario=normal&node=chatopenai-invoke", "chatopenai-invoke"),
        ("#pipeline=query&mode=live&scenario=normal&node=verify-identity", "verify-identity"),
        ("#pipeline=exec-compare&mode=fixture&scenario=normal&node=x-batch", "x-batch"),
    ]
    for h, occ in legacy:
        pg = w.open(url(server, h))
        assert pg.evaluate("AX.state().sel.id") == occ, h
        # the deep link opens at a level that actually draws the element
        assert pg.locator(f'[data-occ-id="{occ}"]').count() == 1, h
        assert "ax-hl" in pg.locator(f'[data-occ-id="{occ}"]').get_attribute("class"), h
        assert pg.locator("#ax-pop").is_visible(), h
    for h, edge in [("#pipeline=query&mode=live&scenario=normal&edge=e-chat-req", "e-chat-req"),
                    ("#pipeline=query&mode=fixture&scenario=normal&edge=e-post", "e-post")]:
        pg = w.open(url(server, h))
        assert pg.evaluate("AX.state().sel.id") == edge, h
        assert pg.locator(f'[data-edge-id="{edge}"]').count() == 1, h
    pg = w.open(url(server, "#pipeline=query&mode=live&scenario=normal&block=bb.engine.langchain"))
    assert pg.evaluate("AX.state().sel.id") == "bb.engine.langchain"
    assert pg.locator(".ax-block.ax-hl").count() >= 1
    # a step deep link keeps working
    pg = w.open(url(server, "#pipeline=query&mode=fixture&scenario=normal&level=3&step=5"))
    assert pg.evaluate("AX.state().step") == 4
    clean(w)


# ---------------------------------------------------------------- UI-IMP-18 / 19
def test_imp18_label_readability(make_page, server):
    """UI-IMP-18: names are set in a readable size, wrap instead of shrinking, and the full name is
    reachable on hover and on keyboard focus."""
    w = make_page()
    pg = w.open(url(server, "#pipeline=query&mode=live&scenario=normal&level=3"))
    sizes = pg.evaluate("""() => { const n = document.querySelector('.ax-node-text'), k = document.querySelector('.ax-node-kind');
        return {name: parseFloat(getComputedStyle(n).fontSize), kind: parseFloat(getComputedStyle(k).fontSize),
                weight: getComputedStyle(n).fontWeight}; }""")
    assert sizes["name"] >= 12.5, sizes
    assert sizes["kind"] < sizes["name"], sizes                        # name and description differ in size
    assert int(sizes["weight"]) >= 600, sizes
    # long names use two lines rather than being cut to nothing
    assert pg.evaluate("""() => [...document.querySelectorAll('.ax-node')]
        .some(g => g.querySelectorAll('.ax-node-text').length === 2)""")
    # keyboard focus exposes the full name
    node = pg.locator('[data-occ-id="search-personal"]')
    node.focus(); pg.wait_for_timeout(200)
    tip = pg.locator("#ax-tip")
    assert tip.is_visible()
    assert "search_personal_schema(conn, settings, vector)" in tip.inner_text()
    # the stage bands label the logical sections
    titles = pg.evaluate("() => [...document.querySelectorAll('.ax-stage-title')].map(t => t.textContent)")
    assert len(titles) == 6 and titles[0].startswith("1.") and titles[-1].startswith("6.")
    clean(w)


@pytest.mark.parametrize("vp", list(VIEWPORTS))
def test_imp19_external_services_are_visible_without_scrolling(make_page, server, browser, vp):
    """UI-IMP-19: at Level 1 the three areas (browser / FastAPI / external services) are on screen
    together, with the Building Blocks, without horizontal scrolling."""
    w = make_page(*VIEWPORTS[vp])
    pg = w.open(url(server, "#pipeline=query&mode=live&scenario=normal&level=1"))
    pg.wait_for_timeout(250)
    assert pg.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
    left = pg.locator("#ax-left-vp")
    assert pg.evaluate("() => { const v = document.getElementById('ax-left-vp');"
                       " return v.scrollWidth <= v.clientWidth + 1; }"), "level 1 must fit the pane width"
    # all three lanes drawn, and the external services among them
    assert pg.locator(".ax-lane-bg").count() == 3
    for ext in ("q1.ext-db", "q1.ext-embed", "q1.ext-chat"):
        assert pg.locator(f'[data-node-id="{ext}"]').count() == 1, ext
    if VIEWPORTS[vp][0] >= 1366:
        lb, rb = left.bounding_box(), pg.locator("#ax-right-vp").bounding_box()
        assert lb["x"] < rb["x"]                                        # flow and blocks side by side
        assert pg.locator("#ax-detail-body").is_visible()               # and the detail panel below them
        # the whole level-1 flow fits vertically too
        assert pg.evaluate("() => { const v = document.getElementById('ax-left-vp');"
                           " return v.scrollHeight <= v.clientHeight + 2; }")
    if SHOTS:
        pg.screenshot(path=str(Path(SHOTS) / f"{browser.channel_name}-L1-{vp}.png"))
    clean(w)


# ---------------------------------------------------------------- UI-IMP-20
def test_imp20_standalone_matches_the_web_version(make_page, server):
    """UI-IMP-20: the single-file build has the same data and the same level behaviour."""
    web = make_page()
    wp = web.open(url(server, "#pipeline=query&mode=live&scenario=normal&level=1"))
    web_counts = wp.evaluate("""() => { const out = {};
        for (const lv of AX.levels()) { const v = AX.buildView('query', lv); out[lv] = [v.nodes.length, v.edges.length]; }
        return out; }""")
    web_abs = wp.evaluate("() => JSON.stringify(AX.data().abs)")

    sa = make_page(1366, 768, origin=False)
    sp = sa.open((ARCH / "chapter02" / "standalone.html").resolve().as_uri()
                 + "#pipeline=query&mode=live&scenario=normal&level=1")
    assert sp.evaluate("AX.state().level") == 1
    sa_counts = sp.evaluate("""() => { const out = {};
        for (const lv of AX.levels()) { const v = AX.buildView('query', lv); out[lv] = [v.nodes.length, v.edges.length]; }
        return out; }""")
    assert sa_counts == web_counts
    assert sp.evaluate("() => JSON.stringify(AX.data().abs)") == web_abs
    assert json.loads(web_abs) == ABS
    # level switching, grouping, detail panel and the mini map all work offline
    sp.click("#ax-level-2"); wait_js(sp, "AX.state().level", 2)
    assert sp.locator(".ax-node").count() > 0
    sp.click("#ax-level-1"); wait_js(sp, "AX.state().level", 1)
    sp.locator('[data-expand="q1.lcel"]').click(); sp.wait_for_timeout(200)
    assert sp.locator("[data-member]").count() > 1
    sp.locator('[data-member="chain-invoke"]').click(); sp.wait_for_timeout(200)
    assert "chain.invoke" in sp.locator("#ax-detail-title").get_attribute("title")
    assert "라이브러리 호출" in sp.locator("#ax-detail-body").inner_text()
    sp.click("#ax-minimap-toggle"); assert sp.locator("#ax-minimap").is_visible()
    sp.click("#ax-next"); assert sp.evaluate("AX.state().step") >= 0
    assert [u for u in sa.requests if not u.startswith(("file:", "data:"))] == []
    assert sa.errors == [], sa.errors
    clean(web)


# ---------------------------------------------------------------- UI-IMP-21 / 22 / 23
def test_imp21_public_source_links_survive_grouping(make_page, server):
    """UI-IMP-21: every published source link is still reachable, including from inside a group."""
    fm = json.loads((ARCH / "chapter02" / "public_function_map.json").read_text(encoding="utf-8"))
    public = {s["symbol_id"]: s["source"]["url"] for s in fm["symbols"] if s["source"]["status"] == "PUBLIC_VERIFIED"}
    assert len(public) == 57
    commit = json.loads((ARCH / "chapter02" / "public_release.json").read_text(encoding="utf-8"))["public_source"]["commit"]
    w = make_page()
    pg = w.open(url(server, "#pipeline=query&mode=live&scenario=normal&level=1"))
    hrefs = set()
    for g in groups_at("query", 1):
        pg.evaluate("id => { location.hash = location.hash.replace(/&group=[^&]*/, '') + '&group=' + id; }", g["group_id"])
        wait_js(pg, "AX.state().sel.id", g["group_id"])
        pg.wait_for_timeout(100)
        hrefs |= set(pg.evaluate("() => [...document.querySelectorAll('#ax-detail-body a')].map(a => a.href)"))
    github = {h for h in hrefs if h.startswith(REPO)}
    assert github, "group panels must expose the public sources of their members"
    for h in github:
        assert commit in h, h
        assert h in set(public.values()), h
    # and every link opens safely
    assert pg.evaluate("() => [...document.querySelectorAll('#ax-detail-body a')]"
                       ".every(a => a.rel === 'noopener noreferrer' && a.target === '_blank')")
    clean(w)


def test_imp22_no_external_requests_in_any_level(make_page, server):
    """UI-IMP-22: the page never calls a model, embedding API, database or LangSmith."""
    w = make_page()
    pg = w.open(url(server, "#level=1"))
    for pipeline in PIPELINES:
        for lv in (1, 2, 3):
            pg.evaluate("h => { location.hash = h }", f"#pipeline={pipeline}&level={lv}")
            wait_js(pg, "AX.state().level", lv)
            pg.wait_for_timeout(60)
    pg.click("#ax-level-1")
    pg.locator('[data-expand]').first.click()
    pg.click("#ax-minimap-toggle"); pg.click("#ax-next"); pg.click("#ax-play"); pg.click("#ax-play")
    assert w.external() == [], w.external()
    same_origin = [u for u in w.requests if u.startswith(server)]
    assert all(re.search(r"/architecture/", u) for u in same_origin), same_origin
    clean(w)


def test_imp23_no_console_or_runtime_errors_across_the_ui(make_page, server):
    """UI-IMP-23: exercising every control leaves the console clean."""
    w = make_page()
    pg = w.open(url(server, "#level=1"))
    for lv in (1, 2, 3):
        pg.click(f"#ax-level-{lv}"); pg.wait_for_timeout(120)
        pg.click("#ax-vis-all"); pg.click("#ax-vis-active"); pg.wait_for_timeout(80)
        pg.click("#ax-next"); pg.click("#ax-prev"); pg.click("#ax-reset")
    for p in PIPELINES:
        pg.click(f'[data-pipeline={p}]' if p.isalnum() else f'[data-pipeline="{p}"]'); pg.wait_for_timeout(120)
    pg.click('[data-pipeline="query"]')
    for mode in ("MOCK", "FIXTURE", "LIVE"):
        pg.click(f'[data-mode="{mode}"]'); pg.wait_for_timeout(80)
    pg.click("#ax-minimap-toggle"); pg.click("#ax-reset-view")
    pg.click("#ax-help"); pg.keyboard.press("Escape")
    pg.click("#ax-standalone"); pg.keyboard.press("Escape")
    pg.click("#ax-verify"); pg.keyboard.press("Escape")
    pg.click("#ax-compare"); pg.keyboard.press("Escape")
    pg.click("#ax-left-focus"); pg.keyboard.press("Escape")
    pg.click("#ax-detail-collapse"); pg.click("#ax-detail-collapse")
    clean(w)


# ---------------------------------------------------------------- UI-IMP-24
@pytest.mark.parametrize("h", ["#level=1", "#level=2", "#pipeline=query&mode=live&scenario=normal&level=3&visibility=all",
                               "#pipeline=observability&level=1"])
def test_imp24_axe_wcag21aa_at_every_level(make_page, server, h):
    w = make_page()
    pg = w.open(url(server, h))
    pg.evaluate("() => document.querySelectorAll('[data-expand]').forEach("
                "e => e.dispatchEvent(new MouseEvent('click', {bubbles: true})))")
    pg.wait_for_timeout(300)
    tags = {"runOnly": {"type": "tag", "values": ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"]}}
    res = Axe().run(pg, options=tags)
    v = []
    for x in res.response["violations"]:
        # A finding on an element scrolled below the pane fold has to be confirmed on screen.
        # axe asks the browser which text of an element is visible; for a node past the fold it can
        # get only some of the node's <text> runs, and then compares the accessible name against
        # that fragment - so label-in-name findings there depend on the scroll position rather than
        # on the markup. A real defect is still there once the element is in view, so re-run the
        # same rule on each reported element after scrolling to it and keep only what survives.
        survivors = []
        for nd in x["nodes"]:
            sel = nd["target"][0]
            pg.evaluate("(s) => { const e = document.querySelector(s);"
                        " if (e) e.scrollIntoView({block: 'center', inline: 'center'}); }", sel)
            pg.wait_for_timeout(60)
            # scoped to the reported element on purpose: the question is whether *this* element
            # is still at fault once it is in view. None of the wcag2a/2aa/21a/21aa rules is
            # page-level (heading-order, region and landmark-* are best-practice, outside these
            # tags), so no finding can escape by being about the document rather than a node.
            again = Axe().run(pg, context=sel, options={"runOnly": {"type": "rule", "values": [x["id"]]}})
            if any(y["id"] == x["id"] for y in again.response["violations"]):
                survivors.append(sel)
        if survivors:
            v.append((x["id"], x["impact"], survivors))
    assert v == [], v


def test_imp24b_keyboard_reaches_levels_groups_and_members(make_page, server):
    w = make_page()
    pg = w.open(url(server, "#pipeline=query&mode=fixture&scenario=normal&level=1"))
    pg.locator("#ax-level-2").focus(); pg.keyboard.press("Enter")
    wait_js(pg, "AX.state().level", 2)
    pg.click("#ax-level-1"); wait_js(pg, "AX.state().level", 1)
    node = pg.locator('[data-node-id="q1.lcel"]')
    node.focus(); pg.keyboard.press("+"); pg.wait_for_timeout(200)     # expand from the node itself
    assert pg.locator('[data-expand="q1.lcel"]').get_attribute("aria-expanded") == "true"
    pg.locator('[data-member="rag-prompt"]').focus(); pg.keyboard.press("Enter"); pg.wait_for_timeout(150)
    assert "node=rag-prompt" in pg.evaluate("location.hash")
    sp = pg.locator("#ax-vsplitter"); sp.focus()
    before = int(sp.get_attribute("aria-valuenow"))
    pg.keyboard.press("ArrowUp")
    assert int(sp.get_attribute("aria-valuenow")) < before
    pg.keyboard.press("End"); assert sp.get_attribute("aria-valuenow") == "80"
    clean(w)


# ---------------------------------------------------------------- UI-IMP-25
def test_imp25_building_blocks_are_identical_at_every_level(make_page, server):
    """UI-IMP-25: the lecture SVG is untouched — same 16 blocks, pixel-identical in the neutral state."""
    w = make_page(1920, 1080)
    markup = {}
    for lv in (1, 2, 3):
        pg = w.open(url(server, f"#pipeline=query&mode=fixture&scenario=normal&level={lv}"))
        pg.uncheck("#ax-badges")                                        # overlays off: the original drawing
        pg.wait_for_timeout(250)
        assert pg.locator("#ax-right-vp [data-block-id]").count() == 16
        # the lecture drawing itself, without the state overlay and without the fit-to-pane sizing
        markup[lv] = pg.evaluate("""() => { const s = document.getElementById('ax-right-vp').querySelector('svg').cloneNode(true);
            s.querySelectorAll('.ax-badges').forEach(n => n.remove());
            s.removeAttribute('width'); s.removeAttribute('height');
            return s.outerHTML; }""")
    assert markup[1] == markup[2] == markup[3], "the Building Block drawing must not depend on the level"
    assert markup[1].count("data-block-id") == 16
    # the block ids, titles and learning colours come straight from the published SVG
    svg = (ARCH / "chapter02" / "figures" / "building_blocks.svg").read_text(encoding="utf-8")
    ids = set(re.findall(r'data-block-id="([^"]+)"', svg))
    pg = w.open(url(server, "#level=1"))
    assert set(pg.evaluate("() => [...document.querySelectorAll('#ax-right-vp [data-block-id]')]"
                           ".map(e => e.dataset.blockId)")) == ids
    # state badges are readable and carry a tooltip
    assert pg.evaluate("() => parseFloat(getComputedStyle(document.querySelector('.ax-badge text')).fontSize)") >= 11.5
    assert pg.evaluate("() => [...document.querySelectorAll('[data-exec-for]')]"
                       ".every(g => (g.querySelector('title').textContent || '').includes('실행 상태')))".replace(")))", "))"))
    pg.uncheck("#ax-badges")
    assert pg.locator(".ax-badges").is_hidden()
    pg.check("#ax-badges")
    assert pg.locator(".ax-badges").is_visible()
    clean(w)


def test_imp11c_selecting_a_hidden_function_offers_the_full_path(make_page, server):
    """STEP 09 verification list: selecting a function the current scenario does not run must still
    explain it, and offer the way to see it on the diagram."""
    w = make_page()
    pg = w.open(url(server, "#pipeline=query&mode=mock&scenario=normal&level=1&node=chatopenai-invoke"))
    assert pg.locator("#ax-not-drawn").count() == 1
    assert "ChatOpenAI" in pg.locator("#ax-detail-title").get_attribute("title")
    pg.click("#ax-show-all"); pg.wait_for_timeout(250)
    assert pg.evaluate("AX.state().visibility") == "all"
    assert pg.locator('[data-node-id="q1.lcel"]').count() == 1
    assert pg.locator("#ax-not-drawn").count() == 0
    pg = w.open(url(server, "#pipeline=query&mode=live&scenario=normal&level=3&node=chatopenai-invoke"))
    assert pg.locator("#ax-not-drawn").count() == 0                   # drawn: no hint
    clean(w)
