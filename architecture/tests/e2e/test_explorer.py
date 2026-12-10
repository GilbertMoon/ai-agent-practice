"""Chapter 02 Explorer — browser E2E (plan §16, STEP 09). Every test runs in each channel of AX_CHANNELS."""
import json
import os
from pathlib import Path

import pytest
from axe_playwright_python.sync_playwright import Axe
from axpaths import ARCH, VIEWPORTS


CH = "/architecture/chapter02/"
SHOTS = os.environ.get("AX_SHOT_DIR")


def url(server, h=""):
    return server + CH + h


def wait_js(pg, expr, want, timeout=5.0):
    """Poll without wait_for_function: the page CSP forbids eval, which wait_for_function needs."""
    import time
    end = time.time() + timeout
    while time.time() < end:
        if pg.evaluate("() => " + expr) == want:
            return
        pg.wait_for_timeout(25)
    raise AssertionError(f"{expr} != {want!r}")


def edge_point(pg, edge_id):
    """Screen point on the edge's line (the group's bbox centre is usually empty space)."""
    return pg.evaluate("""id => { const p = document.querySelector('[data-edge-id="' + id + '"] .ax-edge-line');
        p.scrollIntoView({block: 'center', inline: 'center'});
        const L = p.getTotalLength(), pt = p.getPointAtLength(L * 0.5), m = p.getScreenCTM();
        return {x: pt.x * m.a + m.e, y: pt.y * m.d + m.f}; }""", edge_id)


def clean(w):
    assert w.errors == [], w.errors
    assert w.external() == [], w.external()


@pytest.mark.parametrize("vp", list(VIEWPORTS))
def test_loads_at_resolution(make_page, server, browser, vp):
    w = make_page(*VIEWPORTS[vp])
    pg = w.open(url(server, "#level=3"))
    left, right = pg.locator("#ax-left-vp"), pg.locator("#ax-right-vp")
    assert left.is_visible() and right.is_visible()
    assert pg.locator(".ax-node").count() > 10 and pg.locator("[data-block-id]").count() == 16
    lb, rb = left.bounding_box(), right.bounding_box()
    if VIEWPORTS[vp][0] >= 1366:
        assert abs(lb["y"] - rb["y"]) < 2 and lb["x"] < rb["x"]          # side-by-side
        assert 0.45 < lb["width"] / (lb["width"] + rb["width"]) < 0.62    # ~55/45
        assert pg.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
    else:
        assert rb["y"] > lb["y"]                                           # stacked on narrow screens
    if SHOTS:
        pg.screenshot(path=str(Path(SHOTS) / f"{browser.channel_name}-{vp}.png"))
    clean(w)


def test_deep_link_node_popup_and_refresh(make_page, server):
    w = make_page()
    pg = w.open(url(server, "#pipeline=query&mode=fixture&scenario=normal&node=build-prompt-input"))
    assert pg.locator("#ax-pop").is_visible()
    assert pg.locator('[data-occ-id="build-prompt-input"]').get_attribute("class").count("ax-hl") >= 1
    assert pg.locator(".ax-block.ax-hl").count() >= 1                    # node -> block
    pg.reload(); pg.wait_for_selector("html[data-ax-ready='1']")
    assert "node=build-prompt-input" in pg.evaluate("location.hash") and pg.locator("#ax-pop").is_visible()
    clean(w)


def test_block_click_highlights_functions(make_page, server):
    w = make_page()
    pg = w.open(url(server, "#pipeline=query&mode=live&scenario=normal&level=3"))
    pg.click('[data-block-id="bb.engine.langchain"]')
    assert "block=bb.engine.langchain" in pg.evaluate("location.hash")
    assert pg.locator(".ax-node.ax-hl").count() >= 3                     # block -> functions
    assert pg.locator("#ax-detail-body").inner_text().strip()            # detail panel: the default view
    pg.click("#ax-detail-pop")                                           # floating popup: still available
    assert pg.locator("#ax-pop-body").inner_text().strip()
    pg.keyboard.press("Escape"); assert pg.locator("#ax-pop").is_hidden()
    clean(w)


def test_edge_click_and_hover_tooltip(make_page, server):
    w = make_page()
    pg = w.open(url(server, "#pipeline=query&mode=live&scenario=normal&level=3"))
    p = edge_point(pg, "e-post")
    pg.mouse.move(p["x"], p["y"]); pg.wait_for_timeout(200)
    assert pg.locator("#ax-tip").is_visible()
    pg.mouse.click(p["x"], p["y"])
    assert "edge=e-post" in pg.evaluate("location.hash")
    assert pg.locator("#ax-detail-body").inner_text().strip()
    pg.click("#ax-detail-pop"); assert pg.locator("#ax-pop").is_visible()
    clean(w)


def test_back_forward_restores_state(make_page, server):
    w = make_page()
    pg = w.open(url(server, "#pipeline=query&mode=fixture&scenario=normal"))
    pg.click('[data-mode="LIVE"]'); assert "mode=live" in pg.evaluate("location.hash")
    pg.click('[data-pipeline="observability"]'); assert "pipeline=observability" in pg.evaluate("location.hash")
    pg.go_back(); pg.wait_for_timeout(200)
    assert "pipeline=query" in pg.evaluate("location.hash") and pg.evaluate("AX.state().mode") == "LIVE"
    pg.go_back(); pg.wait_for_timeout(200)
    assert pg.evaluate("AX.state().mode") == "FIXTURE"
    pg.go_forward(); pg.wait_for_timeout(200)
    assert pg.evaluate("AX.state().mode") == "LIVE"
    clean(w)


def test_every_pipeline_mode_scenario_renders(make_page, server):
    w = make_page()
    pg = w.open(url(server))
    flow = json.loads((ARCH / "chapter02" / "public_execution_flow.json").read_text(encoding="utf-8"))
    seen = 0
    for sc in flow["scenarios"]:
        for m in sc["modes"]:
            pg.evaluate("h => { location.hash = h }", f"#pipeline={sc['pipeline_id']}&mode={m.lower()}&scenario={sc['scenario_key']}&level=3")
            wait_js(pg, "AX.state().scenario", sc["scenario_id"])
            assert pg.locator("#ax-toast").is_hidden() or "찾을 수 없" not in pg.locator("#ax-toast").inner_text()
            active = pg.evaluate("document.querySelectorAll('.ax-edge:not(.ax-inactive)').length")
            assert active >= len(set(sc["edge_ids"])) - 0, sc["scenario_id"]
            seen += 1
    assert seen >= 20
    clean(w)


def test_unknown_hash_shows_note(make_page, server):
    w = make_page()
    pg = w.open(url(server, "#pipeline=query&mode=fixture&node=does-not-exist&release=ch02-r9"))
    assert pg.locator("#ax-toast").is_visible() and "찾을 수 없습니다" in pg.locator("#ax-toast").inner_text()
    clean(w)


def test_step_demo_and_autoplay(make_page, server):
    w = make_page()
    pg = w.open(url(server, "#pipeline=query&mode=live&scenario=normal&level=3"))
    n = pg.evaluate("AX.data().flow.scenarios.find(s => s.scenario_id === AX.state().scenario).edge_ids.length")
    pg.click("#ax-next"); pg.click("#ax-next")
    assert pg.locator("#ax-step-label").inner_text().startswith("단계 2 /") and "step=2" in pg.evaluate("location.hash")
    assert pg.locator(".ax-edge.ax-step").count() == 1 and pg.locator(".ax-edge.ax-visited").count() == 1
    pg.click("#ax-prev"); assert pg.locator("#ax-step-label").inner_text().startswith("단계 1 /")
    pg.evaluate("AX.setPlaySpeed(30)"); pg.click("#ax-play")
    wait_js(pg, "AX.state().playing", False, timeout=n * 0.03 + 5)
    assert pg.evaluate("AX.state().step") == n - 1
    pg.click("#ax-reset"); assert pg.evaluate("AX.state().step") == -1
    clean(w)


def test_splitter_zoom_fit_focus_fullscreen(make_page, server):
    w = make_page()
    pg = w.open(url(server))
    sp = pg.locator("#ax-splitter"); sp.focus()
    pg.keyboard.press("ArrowRight"); assert sp.get_attribute("aria-valuenow") == "57"
    pg.keyboard.press("End"); assert sp.get_attribute("aria-valuenow") == "75"
    pg.keyboard.press("Home"); assert sp.get_attribute("aria-valuenow") == "25"
    b = sp.bounding_box(); pg.mouse.move(b["x"] + 2, b["y"] + 200); pg.mouse.down(); pg.mouse.move(960, b["y"] + 200, steps=5); pg.mouse.up()
    assert 45 <= int(sp.get_attribute("aria-valuenow")) <= 55
    z0 = pg.locator("#ax-right-zoom").inner_text()
    pg.click("#ax-right-zin"); assert pg.locator("#ax-right-zoom").inner_text() != z0
    pg.click("#ax-right-zout"); pg.click("#ax-right-zout")
    pg.click("#ax-right-fit")
    fits = pg.evaluate("""() => { const v = document.getElementById('ax-right-vp'), s = v.querySelector('svg');
        return s.getBoundingClientRect().width <= v.clientWidth + 1 && s.getBoundingClientRect().height <= v.clientHeight + 1
            && v.scrollWidth <= v.clientWidth + 1 && v.scrollHeight <= v.clientHeight + 1; }""")
    assert fits, "fit must show the whole block diagram without scrolling"
    pg.click("#ax-left-focus"); assert pg.evaluate("document.body.classList.contains('ax-focus-left')")
    assert pg.locator("#ax-right-vp").is_hidden()
    pg.keyboard.press("Escape"); assert not pg.evaluate("document.body.classList.contains('ax-focus-left')")
    pg.click("#ax-full"); pg.wait_for_timeout(300)
    assert pg.evaluate("!!document.fullscreenElement || document.body.classList.contains('ax-pseudo-full')")
    clean(w)


def test_compare_first_release(make_page, server):
    w = make_page()
    pg = w.open(url(server))
    pg.click("#ax-compare")
    assert pg.locator("#ax-compare-first").is_visible() and "최초 릴리스" in pg.locator("#ax-compare-first").inner_text()
    clean(w)


def test_compare_engine_with_synthetic_release(make_page, server):
    """SYNTHETIC: a fabricated r0->r1 change summary is injected to exercise the comparison UI; no real data claim."""
    w = make_page()
    real = json.loads((ARCH / "chapter02" / "public_change_summary.json").read_text(encoding="utf-8"))
    syn = dict(real, previous_release="ch02-r0", first_release=False, evidence_status="SYNTHETIC", unchanged_count=5,
               added=[{"id": "build-prompt-input", "type": "OCCURRENCE", "label": "SYNTHETIC added"}],
               changed=[{"id": "bb.engine.langchain", "type": "BLOCK", "label": "SYNTHETIC changed", "change": "implementation_state"}],
               removed=[{"id": "gone", "type": "EDGE", "label": "SYNTHETIC removed"}], note="SYNTHETIC")
    w.page.route("**/public_change_summary.json", lambda r: r.fulfill(status=200, content_type="application/json",
                                                                       body=json.dumps(syn, ensure_ascii=False)))
    pg = w.open(url(server))
    pg.click("#ax-compare")
    body = pg.locator("#ax-pop-body")
    assert "추가 1건" in body.inner_text() and "제거 1건" in body.inner_text()
    body.locator('[data-compare="추가"] button, [data-compare="추가"] a').first.click()
    assert "node=build-prompt-input" in pg.evaluate("location.hash")
    d = pg.evaluate("""() => { const a = AX.data(); const b = JSON.parse(JSON.stringify(a));
        b.flow.edges.push({edge_id:'syn-new', kind:'DIRECT_CALL', from:'ask', to:'ask', label:'x'});
        b.blocks.blocks[0].implementation_state = 'PARTIAL'; b.fm.symbols.pop();
        return AX.computeDiff(a, b); }""")
    assert [x["id"] for x in d["added"]] == ["syn-new"]
    assert any(x["type"] == "BLOCK" and "implementation_state" in x["change"] for x in d["changed"])
    assert len([x for x in d["removed"] if x["type"] == "SYMBOL"]) == 1
    clean(w)


def test_keyboard_navigation(make_page, server):
    w = make_page()
    pg = w.open(url(server, "#level=3"))
    blk = pg.locator('[data-block-id="bb.engine.retriever"]')
    blk.focus(); pg.keyboard.press("Enter")
    assert "block=bb.engine.retriever" in pg.evaluate("location.hash")
    pg.click("#ax-detail-pop"); assert pg.locator("#ax-pop").is_visible()
    assert pg.evaluate("document.activeElement.id") == "ax-pop-close"
    pg.keyboard.press("Escape")
    assert pg.evaluate("document.activeElement.getAttribute('data-block-id')") == "bb.engine.retriever"
    node = pg.locator('[data-occ-id="ask"]'); node.focus(); pg.keyboard.press(" ")
    assert "node=ask" in pg.evaluate("location.hash")
    clean(w)


@pytest.mark.parametrize("h", ["", "#pipeline=query&mode=live&scenario=normal&node=build-prompt-input"])
def test_axe_wcag21aa(make_page, server, h):
    w = make_page()
    pg = w.open(url(server, h))
    res = Axe().run(pg, options={"runOnly": {"type": "tag", "values": ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"]}})
    v = [(x["id"], x["impact"], len(x["nodes"])) for x in res.response["violations"]]
    assert v == [], v


def test_axe_index_page(make_page, server):
    w = make_page()
    w.page.goto(server + "/architecture/")
    res = Axe().run(w.page, options={"runOnly": {"type": "tag", "values": ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"]}})
    assert res.response["violations"] == [], [x["id"] for x in res.response["violations"]]
    assert w.page.locator('a[href="chapter02/"]').count() >= 1
    clean(w)


def test_standalone_over_file_url(make_page):
    w = make_page(1366, 768, origin=False)
    pg = w.open((ARCH / "chapter02" / "standalone.html").resolve().as_uri() + "#pipeline=query&mode=live&scenario=normal&level=3&block=bb.engine.langchain")
    assert pg.locator(".ax-node.ax-hl").count() >= 3
    assert [u for u in w.requests if not u.startswith(("file:", "data:"))] == []
    pg.click('[data-pipeline="observability"]'); pg.click("#ax-next")
    assert w.errors == [], w.errors


def test_public_source_link_pinned_to_release_commit(make_page, server):
    w = make_page()
    pg = w.open(url(server, "#pipeline=query&mode=fixture&scenario=normal&node=build-prompt-input"))
    rel = pg.evaluate("AX.data().release.public_source")
    a = pg.locator("#ax-src-link")
    assert rel and a.is_visible()
    href = a.get_attribute("href")
    assert href.startswith("https://github.com/GilbertMoon/ai-agent-practice/blob/" + rel["commit"] + "/completed-examples/")
    assert a.get_attribute("rel") == "noopener noreferrer"
    clean(w)                                                                # link shown, never fetched by the page


def test_malformed_hash_keeps_page_usable(make_page, server):
    w = make_page()
    pg = w.open(url(server, "#pipeline=query&level=3&node=%E0%A4%A"))
    assert pg.locator(".ax-node").count() > 10
    assert "잘못된 주소 형식" in pg.locator("#ax-toast").inner_text()
    pg.evaluate("location.hash = '#pipeline=query&mode=live&edge=%E0%A4%A'"); pg.wait_for_timeout(200)
    assert pg.evaluate("AX.state().mode") == "LIVE"
    clean(w)


def test_observability_is_labelled_as_real_langsmith_path(make_page, server):
    w = make_page()
    pg = w.open(url(server, "#pipeline=observability"))
    assert pg.evaluate("AX.state().mode") == "LIVE"
    strip = pg.locator("#ax-strip").inner_text()
    assert "실제 LangSmith" in strip and "설명용" not in strip
    assert pg.locator('[data-pipeline="observability"]').get_attribute("aria-pressed") == "true"
    clean(w)
