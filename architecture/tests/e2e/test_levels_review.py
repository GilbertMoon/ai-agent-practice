"""Regressions for the independent review findings (UI v1.1).

The review found that the group panel reported external service calls a scenario never makes, that
a lecture link with step= resolved against a level-local index, that a merged edge put a synthetic
id in the URL, and that a chapter without public_abstraction.json could not boot. Each is pinned
here, together with the scenario sweep whose absence let the first one through.
"""
import json
import re

import pytest
from axpaths import ARCH, VIEWPORTS

CH = "/architecture/chapter02/"
FLOW = json.loads((ARCH / "chapter02" / "public_execution_flow.json").read_text(encoding="utf-8"))
ABS = json.loads((ARCH / "chapter02" / "public_abstraction.json").read_text(encoding="utf-8"))
OCC = {o["occurrence_id"]: o for o in FLOW["occurrences"]}
EDGE = {e["edge_id"]: e for e in FLOW["edges"]}
QUERY_SCENARIOS = [(s, m) for s in FLOW["scenarios"] if s["pipeline_id"] == "query" for m in s["modes"]]
EXT_KINDS = ("EXTERNAL_REQUEST", "DB_QUERY", "DB_CONNECT")
KIND_KO = {"EXTERNAL_REQUEST": "외부 API 요청", "DB_QUERY": "SQL 요청", "DB_CONNECT": "DB 연결"}


def url(server, h=""):
    return server + CH + h


def wait_js(pg, expr, want, timeout=5.0):
    import time
    end = time.time() + timeout
    while time.time() < end:
        if pg.evaluate("() => " + expr) == want:
            return
        pg.wait_for_timeout(25)
    raise AssertionError(f"{expr} != {want!r} (got {pg.evaluate('() => ' + expr)!r})")


def groups(pipeline, level):
    pa = [p for p in ABS["pipelines"] if p["pipeline_id"] == pipeline][0]
    return [lv for lv in pa["levels"] if lv["level"] == level][0]["groups"]


def expected_external(scenario, pipeline):
    """Per group of EITHER derived level: the exact per-service breakdown of the external calls this
    scenario makes out of its own members, in the order the renderer walks the edges. Deliberately
    independent of which level is on screen - that is the claim under test."""
    pipe_edges = [e for e in FLOW["edges"] if OCC[e["from"]]["pipeline_id"] == pipeline]
    active = set(scenario["edge_ids"])
    out = {}
    for g in groups(pipeline, 1) + groups(pipeline, 2):
        inside = set(g["member_occurrence_ids"])
        tally, order = {}, []
        for e in pipe_edges:
            if e["from"] not in inside or e["to"] in inside or e["kind"] not in EXT_KINDS:
                continue
            key = OCC[e["to"]]["label"] + "|" + KIND_KO[e["kind"]]
            if key not in tally:
                tally[key] = 0
                order.append(key)
            if e["edge_id"] in active:
                tally[key] += 1
        out[g["group_id"]] = [f"{k}|{tally[k]}" for k in order if tally[k]]
    return out


# ---------------------------------------------------------------- C1
@pytest.mark.parametrize("level", [1, 2])
def test_group_panel_never_claims_a_call_the_scenario_does_not_make(make_page, server, level):
    """The strip says how many external calls a scenario makes. A group panel open on the same
    screen must not contradict it — that is what a student reads as 'this ran'."""
    w = make_page()
    pg = w.open(url(server, f"#pipeline=query&level={level}"))
    checked = 0
    for sc, mode in QUERY_SCENARIOS:
        if sc["kind"] != "EXECUTION":
            continue
        want = expected_external(sc, "query")
        # groups of the other derived level too: one can be reached by deep link or kept selected
        # across a level change, and its panel must still tell the truth
        for g in groups("query", 1) + groups("query", 2):
            gid = g["group_id"]
            pg.evaluate("h => { location.hash = h }",
                        f"#pipeline=query&mode={mode.lower()}&scenario={sc['scenario_key']}"
                        f"&level={level}&visibility=all&group={gid}")
            wait_js(pg, "AX.state().sel && AX.state().sel.id", gid)
            pg.wait_for_timeout(40)
            shown = pg.evaluate("() => [...document.querySelectorAll('#ax-detail-body .ax-extline[data-ext]')]"
                                ".map(e => e.dataset.ext).filter(Boolean)")
            mine = want[gid]
            # exact per-service breakdown, in order - not merely the same total
            assert shown == mine, (sc["scenario_id"], level, gid, shown, mine)
            if not mine:
                assert "호출 없음 (0회)" in pg.locator("#ax-detail-body").inner_text(), (sc["scenario_id"], gid)
            # and no entry is ever listed twice
            never = pg.evaluate("() => [...document.querySelectorAll('#ax-detail-body [data-ext-never]')]"
                                ".map(e => e.dataset.extNever)")
            assert len(never) == len(set(never)), (sc["scenario_id"], level, gid, never)
            checked += 1
    assert checked > 400, checked
    assert w.errors == [], w.errors
    assert w.external() == [], w.external()


def test_c1_mock_group_panel_agrees_with_the_zero_call_strip(make_page, server):
    """The exact screen the review reproduced: MOCK makes no external call at all."""
    w = make_page()
    pg = w.open(url(server, "#pipeline=query&mode=mock&scenario=normal&level=1&group=q1.retrieval"))
    assert "외부 호출(시나리오 기준): 0회" in pg.locator("#ax-strip").inner_text()
    panel = pg.locator("#ax-detail-body").inner_text()
    assert "호출 없음 (0회)" in panel.split("다른 모드")[0]
    assert "1회" not in panel.split("다른 모드")[0]
    assert "다른 모드·시나리오에서만" in panel       # the capability is still explained (plan STEP 05)
    assert "Supabase PostgreSQL" in panel
    # and the execution state is no longer "all of it ran"
    assert "15개 중 4개 실행" in panel
    assert w.errors == [], w.errors


# ---------------------------------------------------------------- M1
def test_step_deep_links_keep_meaning_the_original_execution_step(make_page, server):
    """Published links carry an index into the scenario's own edge order. That must not silently
    become a level-local display index."""
    w = make_page()
    sc = [s for s in FLOW["scenarios"] if s["scenario_id"] == "query.live.normal"][0]
    for step in (1, 5, 60, len(sc["edge_ids"])):
        want = sc["edge_ids"][step - 1]
        for level in ("", "&level=1", "&level=2", "&level=3"):
            pg = w.open(url(server, f"#pipeline=query&mode=live&scenario=normal{level}&step={step}"))
            assert pg.evaluate("AX.state().srcStep") == step - 1, (step, level)
            cur = pg.evaluate("() => AX.steps()[AX.state().step]")
            assert cur and cur["first"] <= step - 1 <= cur["last"], (step, level, cur)
            assert pg.evaluate("() => AX.state().level === 3") is (level == "&level=3")
            if level == "&level=3":
                assert cur["sources"] == [want], (step, cur)
            assert f"step={step}" in pg.evaluate("location.hash"), (step, level)
    # out of range: say so rather than dropping it silently
    pg = w.open(url(server, "#pipeline=query&mode=live&scenario=normal&step=999"))
    assert "없는 단계" in pg.locator("#ax-toast").inner_text()
    assert pg.evaluate("AX.state().step") == -1
    assert w.errors == [], w.errors


def test_stepping_writes_the_original_step_into_the_url(make_page, server):
    w = make_page()
    pg = w.open(url(server, "#pipeline=query&mode=live&scenario=normal&level=1"))
    pg.click("#ax-next"); pg.click("#ax-next"); pg.wait_for_timeout(150)
    src = pg.evaluate("AX.state().srcStep")
    assert f"step={src + 1}" in pg.evaluate("location.hash")
    # the same link reopened at the detail level lands on the same original edge
    pg2 = w.open(url(server, f"#pipeline=query&mode=live&scenario=normal&level=3&step={src + 1}"))
    assert pg2.evaluate("AX.state().srcStep") == src
    assert w.errors == [], w.errors


# ---------------------------------------------------------------- M2
def test_merged_edge_selection_is_portable_and_survives_a_level_change(make_page, server):
    """A merged edge has a synthetic, level-local id. It must never reach the URL or the state."""
    w = make_page()
    pg = w.open(url(server, "#pipeline=query&mode=live&scenario=normal&level=1"))
    did = pg.evaluate("() => (AX.view().edges.filter(e => e.sources.length > 1)[0] || {}).id")
    assert did and did.startswith("g:"), did
    sources = pg.evaluate("id => AX.view().edge[id].sources", did)
    pg.evaluate("id => document.querySelector('[data-edge-id=\"' + id + '\"]')"
                ".dispatchEvent(new MouseEvent('click', {bubbles: true}))", did)
    pg.wait_for_timeout(200)
    sel = pg.evaluate("AX.state().sel.id")
    assert sel in sources and not sel.startswith("g:"), sel
    assert "g%3A" not in pg.evaluate("location.hash") and "g:" not in pg.evaluate("location.hash")
    pg.click("#ax-level-3"); wait_js(pg, "AX.state().level", 3)
    assert pg.evaluate("AX.state().sel.id") == sel                   # selection survived
    assert pg.locator(f'[data-edge-id="{sel}"]').count() == 1        # and is drawn
    assert pg.locator("#ax-not-drawn").count() == 0                  # no dead end
    assert w.errors == [], w.errors


def test_an_internal_call_explains_itself_and_offers_the_detail_level(make_page, server):
    """Selecting an edge that this level folds into a group is a different situation from one the
    visibility filter hides; the panel must say which, and offer something that works."""
    w = make_page()
    pg = w.open(url(server, "#pipeline=query&mode=live&scenario=normal&level=1&edge=e-isreg-call"))
    note = pg.locator("#ax-not-drawn")
    assert note.count() == 1 and note.get_attribute("data-reason") == "level"
    assert "그룹 내부 호출" in note.inner_text()
    assert pg.locator("#ax-show-all").count() == 0                   # the no-op button is gone
    pg.click("#ax-show-detail"); wait_js(pg, "AX.state().level", 3)
    assert pg.locator('[data-edge-id="e-isreg-call"]').count() == 1
    assert pg.locator("#ax-not-drawn").count() == 0
    # the visibility case still reports the visibility reason
    pg = w.open(url(server, "#pipeline=query&mode=mock&scenario=normal&level=1&node=chatopenai-invoke"))
    assert pg.locator("#ax-not-drawn").get_attribute("data-reason") == "visibility"
    assert pg.locator("#ax-show-all").count() == 1
    assert w.errors == [], w.errors


# ---------------------------------------------------------------- M3
def test_a_chapter_without_group_definitions_still_works(make_page, server):
    """Chapters 03-10 ship their data first and their group definitions later. A missing
    public_abstraction.json must leave a working detail-level Explorer, not an error page."""
    w = make_page()
    w.page.route("**/public_abstraction.json", lambda r: r.fulfill(status=404, content_type="text/plain", body=""))
    pg = w.open(url(server))
    assert pg.evaluate("AX.levels()") == [3]
    assert pg.evaluate("AX.state().level") == 3
    assert pg.evaluate("AX.data().abs") is None
    assert pg.locator("[data-level]").count() == 1
    assert pg.locator(".ax-node").count() == 58                      # the full detail flow
    assert len(pg.locator("#ax-detail-body").inner_text()) > 50
    pg.click('[data-block-id="bb.engine.langchain"]')
    assert pg.locator(".ax-node.ax-hl").count() >= 3
    pg.click("#ax-next"); assert pg.evaluate("AX.state().step") == 0
    assert [e for e in w.errors if e.startswith("pageerror")] == [], w.errors


# ---------------------------------------------------------------- Mi1 / Mi2 / Mi8
def test_a_step_badge_that_stands_for_several_steps_says_so(make_page, server):
    w = make_page()
    pg = w.open(url(server, "#pipeline=query&mode=live&scenario=normal&level=1"))
    multi = pg.evaluate("""() => { const seen = {}, dup = [];
        AX.steps().forEach((s, i) => { if (seen[s.edge_id] !== undefined) dup.push(s.edge_id); else seen[s.edge_id] = i; });
        return dup; }""")
    assert multi, "level 1 is expected to reach some group more than once"
    eid = multi[0]
    badge = pg.evaluate("""id => { const g = document.querySelector('[data-edge-id="' + id + '"]');
        const idx = [...document.querySelectorAll('.ax-edge')].indexOf(g);
        return document.querySelectorAll('.ax-edge-step')[idx].querySelector('text').textContent; }""", eid)
    assert badge.endswith("+"), badge
    pg.evaluate("id => document.querySelector('[data-edge-id=\"' + id + '\"]')"
                ".dispatchEvent(new MouseEvent('click', {bubbles: true}))", eid)
    pg.wait_for_timeout(200)
    assert re.search(r"단계 \d+, \d+", pg.locator("#ax-detail-body").inner_text())
    # the current step is not also marked as already visited
    pg.click("#ax-next"); pg.wait_for_timeout(150)
    assert pg.evaluate("() => document.querySelectorAll('.ax-edge.ax-step.ax-visited').length") == 0
    assert w.errors == [], w.errors


def test_a_representative_that_is_not_a_function_is_not_called_one(make_page, server):
    """Six groups are represented by a decision or a data object; calling those 대표 함수 would
    teach the wrong thing."""
    w = make_page()
    pg = w.open(url(server, "#pipeline=query&mode=live&scenario=normal&level=2&group=q2.evidence"))
    text = pg.locator("#ax-detail-body").inner_text()
    assert "대표 요소" in text and "대표 함수" not in text
    pg = w.open(url(server, "#pipeline=query&mode=live&scenario=normal&level=2&group=q2.db"))
    assert "대표 함수" in pg.locator("#ax-detail-body").inner_text()
    assert w.errors == [], w.errors


def test_an_explicit_full_path_choice_survives_a_level_change(make_page, server):
    w = make_page()
    pg = w.open(url(server, "#pipeline=query&mode=fixture&scenario=normal&level=1"))
    assert pg.evaluate("AX.state().visibility") == "active"
    pg.click("#ax-vis-all"); pg.wait_for_timeout(150)
    pg.click("#ax-level-2"); wait_js(pg, "AX.state().level", 2)
    assert pg.evaluate("AX.state().visibility") == "all"             # the choice is kept
    pg.click("#ax-reset-view"); pg.wait_for_timeout(200)
    pg.click("#ax-level-1"); wait_js(pg, "AX.state().level", 1)
    assert pg.evaluate("AX.state().visibility") == "active"          # reset restores the default
    assert w.errors == [], w.errors


# ---------------------------------------------------------------- Mi9
def test_keyboard_activation_moves_focus_into_the_popup(make_page, server):
    """Restores the guarantee the popup-on-demand change moved off the keyboard path."""
    w = make_page()
    pg = w.open(url(server, "#level=3"))
    blk = pg.locator('[data-block-id="bb.engine.retriever"]')
    blk.focus(); pg.keyboard.press("Enter")
    assert "block=bb.engine.retriever" in pg.evaluate("location.hash")
    pg.locator("#ax-detail-pop").focus()
    pg.keyboard.press("Enter")                                        # keyboard only, no mouse
    assert pg.locator("#ax-pop").is_visible()
    assert pg.evaluate("document.activeElement.id") == "ax-pop-close"
    pg.keyboard.press("Escape")
    assert pg.locator("#ax-pop").is_hidden()
    assert pg.evaluate("document.activeElement.getAttribute('data-block-id')") == "bb.engine.retriever"
    assert w.errors == [], w.errors


# ---------------------------------------------------------------- C1 siblings
@pytest.mark.parametrize("level", [1, 2])
def test_merged_edge_labels_describe_only_this_scenario(make_page, server, level):
    """Same family as C1: a merged edge label counted every call it can ever stand for. In a
    scenario where one of three SQL statements runs, "외 2건" overstates what happened."""
    w = make_page()
    pg = w.open(url(server, f"#pipeline=query&level={level}"))
    checked = 0
    for sc, mode in QUERY_SCENARIOS:
        if sc["kind"] != "EXECUTION":
            continue
        pg.evaluate("h => { location.hash = h }",
                    f"#pipeline=query&mode={mode.lower()}&scenario={sc['scenario_key']}&level={level}")
        wait_js(pg, "AX.state().scenario", sc["scenario_id"])
        pg.wait_for_timeout(40)
        drawn = pg.evaluate("""() => { const out = [];
            document.querySelectorAll('.ax-edge:not(.ax-inactive)').forEach(g => {
              const t = g.querySelector('.ax-edge-label');
              if (t) out.push({id: g.dataset.edgeId, text: t.textContent}); });
            return out; }""")
        active = set(sc["edge_ids"])
        for d in drawn:
            srcs = pg.evaluate("id => AX.view().edge[id].sources", d["id"])
            ran = [x for x in srcs if x in active]
            assert ran, (sc["scenario_id"], d["id"])
            m = re.search(r"외 (\d+)건", d["text"])
            if m:
                assert int(m.group(1)) + 1 <= len(ran), (sc["scenario_id"], level, d["text"], len(ran))
            m2 = re.search(r"×(\d+)", d["text"])
            if m2:
                assert int(m2.group(1)) <= len(ran), (sc["scenario_id"], level, d["text"], len(ran))
            checked += 1
    assert checked > 80, checked          # ~107 labelled display edges per level across the scenarios
    assert w.errors == [], w.errors


def test_merged_edge_panel_marks_which_sources_ran(make_page, server):
    w = make_page()
    pg = w.open(url(server, "#pipeline=query&mode=live&scenario=http-503-db&level=1"))
    did = pg.evaluate("""() => (AX.view().edges.filter(e => e.kind === 'DB_QUERY' && e.sources.length > 1)[0] || {}).id""")
    assert did
    pg.evaluate("id => document.querySelector('[data-edge-id=\"' + id + '\"]')"
                ".dispatchEvent(new MouseEvent('click', {bubbles: true}))", did)
    pg.wait_for_timeout(200)
    origin = pg.locator("#ax-edge-origin").inner_text()
    assert "이 시나리오에서 실행" in origin and "미실행" in origin   # both states are shown
    assert w.errors == [], w.errors


def test_learning_steps_listed_are_the_ones_on_screen(make_page, server):
    """The no-selection panel listed stages that the active-path filter had removed."""
    w = make_page()
    pg = w.open(url(server, "#pipeline=query&mode=mock&scenario=http-422&level=1"))
    listed = pg.locator("#ax-detail-intro li").all_inner_texts()
    drawn = set(pg.evaluate("() => [...document.querySelectorAll('.ax-stage-title')].map(t => t.textContent)"))
    assert listed, "the panel must still teach the stages that are shown"
    for item in listed:
        assert any(item.startswith(d.split("…")[0][:6]) for d in drawn), (item, drawn)
    assert len(listed) == len(drawn)
    assert w.errors == [], w.errors


# ---------------------------------------------------------------- re-verification findings
def test_a_group_reports_the_same_calls_at_every_level(make_page, server):
    """N1: the panel read its counts off the current level's view, so a group opened from the other
    level claimed "호출 없음 (0회)" while the strip listed four external calls."""
    w = make_page()
    for gid, mode in [("q2.db", "live"), ("q2.embed", "live"), ("q2.search", "live"),
                      ("q2.chat-model", "live"), ("q1.retrieval", "live"), ("q1.lcel", "live"),
                      ("q1.retrieval", "mock")]:
        seen = set()
        for level in (1, 2, 3):
            pg = w.open(url(server, f"#pipeline=query&mode={mode}&scenario=normal"
                                    f"&level={level}&group={gid}"))
            shown = pg.evaluate("() => [...document.querySelectorAll('#ax-detail-body .ax-extline')]"
                                ".map(e => e.textContent).join(' / ')")
            seen.add(shown)
        assert len(seen) == 1, (gid, seen)          # identical wording whichever level is on screen
    # and the panel says plainly when the group belongs to another level
    pg = w.open(url(server, "#pipeline=query&mode=live&scenario=normal&level=1&group=q2.db"))
    assert pg.locator("#ax-group-elsewhere").count() == 1
    pg = w.open(url(server, "#pipeline=query&mode=live&scenario=normal&level=2&group=q2.db"))
    assert pg.locator("#ax-group-elsewhere").count() == 0
    assert w.errors == [], w.errors


def test_clicking_a_merged_edge_selects_a_source_this_scenario_ran(make_page, server):
    """N3: the id rewrite took sources[0] unconditionally, so on an error path a student clicking
    the lit arrow was carried to a sibling error edge - and shared that URL."""
    w = make_page()
    pg = w.open(url(server, "#pipeline=query&level=1"))
    checked = 0
    for sc, mode in QUERY_SCENARIOS:
        if sc["kind"] != "EXECUTION":
            continue
        for level in (1, 2):
            pg.evaluate("h => { location.hash = h }",
                        f"#pipeline=query&mode={mode.lower()}&scenario={sc['scenario_key']}&level={level}")
            wait_js(pg, "AX.state().scenario", sc["scenario_id"])
            pg.wait_for_timeout(40)
            merged = pg.evaluate("() => AX.view().edges.filter(e => e.sources.length > 1).map(e => e.id)")
            active_now = set(sc["edge_ids"])
            for did in merged:
                active = [x for x in pg.evaluate("id => AX.view().edge[id].sources", did) if x in active_now]
                if not active:
                    continue
                pg.evaluate("id => document.querySelector('[data-edge-id=\"' + id + '\"]')"
                            ".dispatchEvent(new MouseEvent('click', {bubbles: true}))", did)
                sel = pg.evaluate("AX.state().sel.id")
                assert sel in active, (sc["scenario_id"], level, did, active, sel)
                assert not sel.startswith("g:")
                checked += 1
    assert checked > 30, checked
    assert w.errors == [], w.errors


def test_in_panel_full_path_button_counts_as_an_explicit_choice(make_page, server):
    """N5: the element the student just asked to see vanished again on the next level change."""
    w = make_page()
    pg = w.open(url(server, "#pipeline=query&mode=mock&scenario=normal&level=3&visibility=active&node=db-connect"))
    assert pg.locator("#ax-not-drawn").get_attribute("data-reason") == "visibility"
    pg.click("#ax-show-all"); pg.wait_for_timeout(200)
    assert pg.locator('[data-occ-id="db-connect"]').count() == 1
    pg.click("#ax-level-1"); wait_js(pg, "AX.state().level", 1)
    assert pg.evaluate("AX.state().visibility") == "all"
    assert w.errors == [], w.errors


def test_group_tooltip_agrees_with_the_group_panel(make_page, server):
    """N6: hovering said "이 시나리오에서 실행" while the panel said 15개 중 4개 실행."""
    w = make_page()
    pg = w.open(url(server, "#pipeline=query&mode=mock&scenario=normal&level=1"))
    pg.locator('[data-node-id="q1.retrieval"]').hover(); pg.wait_for_timeout(250)
    assert "15개 중 4개 실행" in pg.locator("#ax-tip").inner_text()
    pg.locator('[data-node-id="q1.retrieval"]').click(); pg.wait_for_timeout(200)
    assert "15개 중 4개 실행" in pg.locator("#ax-detail-body").inner_text()
    assert w.errors == [], w.errors


def test_internal_calls_say_which_ran(make_page, server):
    """N7: the internal-call list had no executed marker, unlike the merged-edge source list."""
    w = make_page()
    pg = w.open(url(server, "#pipeline=query&mode=mock&scenario=normal&level=1&group=q1.retrieval"))
    inner = pg.locator("#ax-detail-body").inner_text().split("그룹 내부 호출")[1].split("관련 외부")[0]
    assert "· 실행" in inner and "· 미실행" in inner, inner[:200]
    assert w.errors == [], w.errors


def test_a_broken_abstraction_file_degrades_with_an_explanation(make_page, server):
    """N4: a 404 is an opt-out, but a failed or corrupt fetch used to be silent or fatal."""
    w = make_page()
    w.page.route("**/public_abstraction.json",
                 lambda r: r.fulfill(status=200, content_type="application/json", body="{ not json"))
    pg = w.open(url(server))
    assert pg.evaluate("AX.levels()") == [3]
    assert pg.locator(".ax-node").count() == 58                       # the page still works
    assert "학습 상세도" in pg.locator("#ax-toast").inner_text()        # and says why levels are missing
    assert [e for e in w.errors if e.startswith("pageerror")] == [], w.errors

    w2 = make_page()
    w2.page.route("**/public_abstraction.json", lambda r: r.fulfill(status=500, body=""))
    pg2 = w2.open(url(server))
    assert pg2.evaluate("AX.levels()") == [3]
    assert "학습 상세도" in pg2.locator("#ax-toast").inner_text()
