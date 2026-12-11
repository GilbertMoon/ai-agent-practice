"""Chapter 02 Explorer — edge and arrowhead rendering (UI v1.2, EDGE-01..20).

The lines carry as much of the lesson as the boxes do: which function calls which, which way the
data travels, what is a return, what is conditional, and what the run is doing right now. These
tests pin the things a projector in a lecture room makes or breaks.

Runs in every channel of AX_CHANNELS (real Chrome and Edge).
"""
import io
import json
import re

import pytest
from axpaths import ARCH, VIEWPORTS
from PIL import Image

CH = "/architecture/chapter02/"
FLOW = json.loads((ARCH / "chapter02" / "public_execution_flow.json").read_text(encoding="utf-8"))
OCC = {o["occurrence_id"]: o for o in FLOW["occurrences"]}
EDGE = {e["edge_id"]: e for e in FLOW["edges"]}
KINDS = sorted({e["kind"] for e in FLOW["edges"]})
# the palette the lesson teaches; the diagram, the legend and this table must agree
PALETTE = {
    "DIRECT_CALL": "rgb(51, 65, 85)", "HTTP_REQUEST": "rgb(37, 99, 235)", "HTTP_RESPONSE": "rgb(37, 99, 235)",
    "EXTERNAL_REQUEST": "rgb(124, 58, 237)", "EXTERNAL_RESPONSE": "rgb(124, 58, 237)",
    "DB_CONNECT": "rgb(15, 118, 110)", "DB_QUERY": "rgb(15, 118, 110)", "DB_RESPONSE": "rgb(15, 118, 110)",
    "DATA_TRANSFER": "rgb(100, 116, 139)", "CALLBACK": "rgb(14, 116, 144)", "CONDITIONAL": "rgb(180, 83, 9)",
    "ERROR": "rgb(220, 38, 38)", "STATE_UPDATE": "rgb(190, 24, 93)", "RENDER": "rgb(190, 24, 93)",
}


def url(server, h=""):
    return server + CH + h


def clean(w):
    assert w.errors == [], w.errors
    assert w.external() == [], w.external()


def wait_js(pg, expr, want, timeout=5.0):
    import time
    end = time.time() + timeout
    while time.time() < end:
        if pg.evaluate("() => " + expr) == want:
            return
        pg.wait_for_timeout(25)
    raise AssertionError(f"{expr} != {want!r} (got {pg.evaluate('() => ' + expr)!r})")


def painted_stroke_px(pg):
    """Width of the ink actually painted for an edge, in device pixels.

    `getComputedStyle().strokeWidth` returns the *specified* value, which does not change when the
    diagram is scaled - so asserting on it cannot tell a non-scaling stroke from one that has
    thinned away to a fraction of a pixel. This samples the rendered pixels instead: it finds a
    horizontal stretch of line with nothing else drawn on it, screenshots thin columns across that
    stretch and counts the dark rows.
    """
    pt = pg.evaluate("""() => {
        const pane = document.getElementById('ax-left-vp');
        // boxes, labels and step badges are dark too: sample only where the line is alone
        const obstacles = () => [...document.querySelectorAll(
            '.ax-nodes .ax-node-box, .ax-edge-label, .ax-edge-step, .ax-stage-title')].map(r => {
            const b = r.getBoundingClientRect();
            return {l: b.left - 6, r: b.right + 6, t: b.top - 6, b: b.bottom + 6}; });
        // every flat run of every drawn line, in user space, longest first
        const runs = [];
        document.querySelectorAll('.ax-edges > .ax-edge:not(.ax-inactive) .ax-edge-line').forEach(p => {
            const L = p.getTotalLength();
            let start = null, prev = null;
            for (let t = 0; t <= 1.0001; t += 0.004) {
                const a = p.getPointAtLength(L * Math.min(1, t));
                const flat = prev && Math.abs(a.y - prev.y) < 0.01 && Math.abs(a.x - prev.x) > 0.001;
                if (flat && start === null) start = prev;
                if ((!flat || t > 0.999) && start !== null) {
                    runs.push({p: p, lo: Math.min(start.x, prev.x), hi: Math.max(start.x, prev.x),
                               y: prev.y, len: Math.abs(prev.x - start.x), atEnd: t > 0.999});
                    start = null;
                }
                prev = a;
            }
        });
        runs.sort((a, b) => b.len - a.len);
        // Take the first run with a clear stretch, not only the longest one: a label lying across
        // the longest run must not end the search, or the sample vanishes exactly where the
        // measurement matters.
        for (const run of runs.slice(0, 60)) {
            // bring the middle of the run into the middle of the pane, whatever the zoom
            const m0 = run.p.getScreenCTM(), r0 = pane.getBoundingClientRect();
            pane.scrollLeft += ((run.lo + run.hi) / 2 * m0.a + m0.e) - (r0.left + r0.width / 2);
            pane.scrollTop += (run.y * m0.d + m0.f) - (r0.top + r0.height / 2);
            const m = run.p.getScreenCTM(), r = pane.getBoundingClientRect(), bx = obstacles();
            const lo = run.lo * m.a + m.e, hi = run.hi * m.a + m.e, y = run.y * m.d + m.f;
            if (!(y > r.top + 10 && y < r.bottom - 10)) continue;
            const keep = (x) => x > r.left + 12 && x < r.right - 12
                && !bx.some(b => x > b.l && x < b.r && y > b.t && y < b.b);
            // an arrowhead adds up to 12px of ink, but only where the path itself ends;
            // a run in the middle of a path needs clearing only of the corner it turns
            const inset = run.atEnd ? 12 : 5;
            let a2 = null, b2 = null;
            for (let x = lo + inset; x <= hi - inset; x += 2) {
                if (keep(x)) { if (a2 === null) a2 = x; b2 = x; }
                else if (b2 !== null && b2 - a2 >= 6) break;
                else { a2 = null; b2 = null; }
            }
            if (a2 !== null && b2 - a2 >= 6) return {lo: a2, hi: b2, y: y};
        }
        return null; }""")
    if not pt:
        return None
    half, lo, hi = 12, pt["lo"], pt["hi"]
    widths = []
    for i in range(9):                                     # several columns: most lines are dashed
        x = lo + (hi - lo) * i / 8.0
        clip = {"x": max(0, x - 1), "y": max(0, pt["y"] - half), "width": 3, "height": half * 2}
        img = Image.open(io.BytesIO(pg.screenshot(clip=clip))).convert("RGB")
        col = [img.getpixel((img.width // 2, y)) for y in range(img.height)]
        lum = [0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2] for c in col]
        background = sorted(lum[:4] + lum[-4:])[3]
        ink = background - 35
        mid = len(lum) // 2
        if lum[mid] >= ink:
            found = next((mid + o for o in (1, -1, 2, -2) if lum[mid + o] < ink), None)
            if found is None:
                continue                                   # landed in a gap of a dashed line
            mid = found
        width = 1
        for d in (1, -1):
            j = mid + d
            while 0 <= j < len(lum) and lum[j] < ink:
                width += 1
                j += d
        widths.append(width)
    if not widths:
        return 0
    widths.sort()
    return widths[len(widths) // 2]


ALL_NON_SCALING = {"line": "non-scaling-stroke", "halo": "non-scaling-stroke",
                   "hit": "non-scaling-stroke"}


def stroke_scaling(pg):
    """Whether each edge path is set to keep its stroke width in screen pixels.

    Pairs with painted_stroke_px: this is deterministic and pins the mechanism, the pixel sample
    confirms the mechanism actually reaches the screen.
    """
    return pg.evaluate("""() => {
        const pick = sel => { const e = document.querySelector(sel);
            return e ? getComputedStyle(e).vectorEffect : null; };
        return { line: pick('.ax-edges > .ax-edge .ax-edge-line'),
                 halo: pick('.ax-edges > .ax-edge .ax-edge-halo'),
                 hit: pick('.ax-edges > .ax-edge .ax-edge-hit') }; }""")


def metrics(pg):
    return pg.evaluate("""() => {
        const z = parseFloat(document.getElementById('ax-left-zoom').textContent) / 100;
        const L = document.querySelector('.ax-edge:not(.ax-inactive) .ax-edge-line');
        const m = document.getElementById('ax-l-arrow'), ml = document.getElementById('ax-l-arrow-lg');
        const lw = parseFloat(getComputedStyle(L).strokeWidth);
        const head = mk => +mk.getAttribute('markerWidth')
            * (mk.getAttribute('markerUnits') === 'userSpaceOnUse' ? 1 : lw) * z;
        return { zoom: z, line: lw,
          hit: parseFloat(getComputedStyle(document.querySelector('.ax-edge-hit')).strokeWidth),
          arrow: head(m), arrowLg: head(ml) }; }""")


# ---------------------------------------------------------------- EDGE-01
def test_edge01_every_kind_has_its_own_colour_and_line_style(make_page, server):
    """EDGE-01: each edge kind keeps the colour and dash the legend promises, at every level."""
    w = make_page()
    seen = set()
    for level in (1, 2, 3):
        pg = w.open(url(server, f"#pipeline=query&mode=live&scenario=normal&level={level}&visibility=all"))
        drawn = pg.evaluate("""() => [...document.querySelectorAll('.ax-edge:not(.ax-inactive)')].map(g => ({
            kind: g.dataset.kind,
            stroke: getComputedStyle(g.querySelector('.ax-edge-line')).stroke,
            dash: getComputedStyle(g.querySelector('.ax-edge-line')).strokeDasharray }))""")
        assert drawn
        for d in drawn:
            assert d["kind"] in PALETTE, d["kind"]
            assert d["stroke"] == PALETTE[d["kind"]], (level, d)
            seen.add(d["kind"])
        # colour is never the only cue: returns, conditionals and errors are dashed
        for d in drawn:
            if d["kind"] in ("CONDITIONAL", "ERROR", "CALLBACK", "DB_CONNECT") or d["kind"].endswith("RESPONSE") \
               or d["kind"] == "DATA_TRANSFER":
                assert d["dash"] not in ("none", ""), d
    assert len(seen) >= 10, sorted(seen)
    clean(w)


def test_edge01b_legend_matches_the_lines_it_explains(make_page, server):
    """A legend that drifts from the diagram teaches the wrong thing, so it reads the same table."""
    w = make_page()
    pg = w.open(url(server, "#pipeline=query&mode=live&scenario=normal&level=3&visibility=all"))
    legend = pg.evaluate("""() => [...document.querySelectorAll('#ax-flow-legend [data-legend]')].map(s => ({
        kind: s.dataset.legend, stroke: getComputedStyle(s.querySelector('path')).stroke,
        dash: getComputedStyle(s.querySelector('path')).strokeDasharray }))""")
    assert len(legend) >= 8
    for item in legend:
        assert item["stroke"] == PALETTE[item["kind"]], item
        # A dash can depend on the direction as well as the kind, and a kind may be drawn in
        # both directions, so collect what every edge of that kind actually draws. The swatch shows
        # one of them; what it must never show is a pattern no edge of that kind uses. Chapter 02
        # has no kind drawn in only the RETURN direction, so this guard is for the chapters whose
        # data will differ.
        drawn = pg.evaluate("""k => [...document.querySelectorAll(
            '.ax-edges > .ax-edge[data-kind="' + k + '"]:not(.ax-inactive) .ax-edge-line')]
            .map(g => getComputedStyle(g).stroke + ' | ' + getComputedStyle(g).strokeDasharray)""",
            item["kind"])
        if drawn:
            assert item["stroke"] + " | " + item["dash"] in drawn, (item, sorted(set(drawn)))
    assert pg.locator("#ax-sel-legend").count() == 1          # the selection cue is explained too
    clean(w)


# ---------------------------------------------------------------- EDGE-02
@pytest.mark.parametrize("level", [1, 2, 3])
def test_edge02_arrowheads_are_large_enough_and_point_the_right_way(make_page, server, level):
    """EDGE-02: the head says which way execution goes; it must be visible and must not sit inside
    the box it points at."""
    w = make_page()
    pg = w.open(url(server, f"#pipeline=query&mode=live&scenario=normal&level={level}"))
    m = metrics(pg)
    assert 9 <= m["arrow"] <= 12.5, m
    assert m["arrowLg"] > m["arrow"], m
    # every drawn edge has a head, and it is one of the four shared markers
    heads = pg.evaluate("""() => [...document.querySelectorAll('.ax-edges > .ax-edge:not(.ax-inactive) .ax-edge-line')]
        .map(p => getComputedStyle(p).markerEnd)""")
    assert heads and all(h.startswith("url(") for h in heads), heads[:3]
    # The head lands on the target node's border, never inside it. What matters is where the
    # arrow's *tip* is drawn, not where the path stops: the marker's refX decides how far past the
    # path end the glyph reaches, so a refX change can bury a whole head inside the box while the
    # endpoint stays innocently on the border.
    inside = pg.evaluate("""() => { let bad = [];
        const boxes = [...document.querySelectorAll('.ax-node .ax-node-box')].map(r => ({
          x: +r.getAttribute('x'), y: +r.getAttribute('y'),
          w: +r.getAttribute('width'), h: +r.getAttribute('height')}));
        document.querySelectorAll('.ax-edges > .ax-edge:not(.ax-inactive) .ax-edge-line').forEach(p => {
          const L = p.getTotalLength(), end = p.getPointAtLength(L);
          const ref = p.getPointAtLength(Math.max(0, L - 3));
          const len = Math.hypot(end.x - ref.x, end.y - ref.y) || 1;
          const ux = (end.x - ref.x) / len, uy = (end.y - ref.y) / len;
          const u = (getComputedStyle(p).markerEnd || '').match(/#([^)"']+)/);
          const mk = u && document.getElementById(u[1]);
          if (!mk) { bad.push(p.parentNode.dataset.edgeId + ':no-marker'); return; }
          const vb = (mk.getAttribute('viewBox') || '0 0 10 10').trim().split(/[ ,]+/).map(Number);
          const span = (vb[2] - vb[0]) || 10;
          const unit = mk.getAttribute('markerUnits') === 'userSpaceOnUse'
            ? 1 : parseFloat(getComputedStyle(p).strokeWidth);
          // every glyph here puts its tip at the right edge of the viewBox
          const reach = (span - +mk.getAttribute('refX'))
            * (+mk.getAttribute('markerWidth') / span) * unit;
          const tip = {x: end.x + ux * reach, y: end.y + uy * reach};
          boxes.forEach(b => {
            [end, tip].forEach(pt => {
              if (pt.x > b.x + 2 && pt.x < b.x + b.w - 2 && pt.y > b.y + 2 && pt.y < b.y + b.h - 2)
                bad.push(p.parentNode.dataset.edgeId); }); }); });
        return [...new Set(bad)]; }""")
    assert inside == [], inside
    # the head points the way the path runs: the last segment's direction decides it
    wrong = pg.evaluate("""() => { let bad = [];
        document.querySelectorAll('.ax-edges > .ax-edge:not(.ax-inactive) .ax-edge-line').forEach(p => {
          const L = p.getTotalLength(); if (L < 4) return;
          const a = p.getPointAtLength(L - 3), b = p.getPointAtLength(L);
          if (Math.abs(a.x - b.x) < 0.01 && Math.abs(a.y - b.y) < 0.01) bad.push(p.parentNode.dataset.edgeId); });
        return bad; }""")
    assert wrong == [], wrong                                  # a zero-length tail has no direction
    clean(w)


def test_edge02b_arrowhead_colour_follows_its_own_line(make_page, server):
    """The v1.1 build drew a highlighted line in orange but left the head in the kind colour."""
    w = make_page()
    pg = w.open(url(server, "#pipeline=query&mode=live&scenario=normal&level=3&edge=e-chat-req"))
    r = pg.evaluate("""() => { const g = document.querySelector('[data-edge-id="e-chat-req"]');
        const L = g.querySelector('.ax-edge-line');
        const id = getComputedStyle(L).markerEnd.replace(/^url\\(\"?|\"?\\)$/g, '');
        return { line: getComputedStyle(L).stroke,
                 headFill: getComputedStyle(document.querySelector(id + ' path')).fill,
                 halo: parseFloat(getComputedStyle(g.querySelector('.ax-edge-halo')).opacity) }; }""")
    assert r["headFill"] == "context-stroke"                   # paints with the line it belongs to
    assert r["line"] == PALETTE["EXTERNAL_REQUEST"]            # selection keeps the kind colour
    assert r["halo"] > 0.2                                     # selection is shown by the halo
    clean(w)


# ---------------------------------------------------------------- EDGE-03 / 04 / 05
def test_edge03_selecting_a_function_emphasises_its_real_connections(make_page, server):
    """EDGE-03: the callers and callees of the chosen function stand out; nothing else does."""
    w = make_page()
    pg = w.open(url(server, "#pipeline=query&mode=live&scenario=normal&level=3&node=retrieve"))
    pg.keyboard.press("Escape")
    pg.wait_for_timeout(200)
    real = {e["edge_id"] for e in FLOW["edges"] if e["from"] == "retrieve" or e["to"] == "retrieve"}
    shown = set(pg.evaluate("() => [...document.querySelectorAll('.ax-edges > .ax-edge.ax-hl2')].map(g => g.dataset.edgeId)"))
    assert shown <= real, shown - real                         # never emphasise a call that is not there
    assert shown                                               # and do emphasise the ones that are
    r = pg.evaluate("""() => { const on = document.querySelector('.ax-edge.ax-hl2 .ax-edge-line');
        const off = document.querySelector('.ax-edge:not(.ax-hl):not(.ax-hl2):not(.ax-step) .ax-edge-line');
        return { on: parseFloat(getComputedStyle(on).strokeWidth), onOp: +getComputedStyle(on).opacity,
                 off: parseFloat(getComputedStyle(off).strokeWidth), offOp: +getComputedStyle(off).opacity }; }""")
    assert r["on"] > r["off"], r
    assert r["onOp"] == 1 and 0.2 <= r["offOp"] <= 0.45, r      # dimmed, still legible as context
    clean(w)


def test_edge03b_highlight_scope_can_follow_the_whole_run(make_page, server):
    """STEP 03.3: an optional whole-path scope, kept in the detail panel rather than the toolbar."""
    w = make_page()
    for level, sid in [(2, "query.fixture.normal"), (3, "query.fixture.normal")]:
        # level 3 defaults to visibility=all, which is where the scenario filter used to be skipped
        pg = w.open(url(server, f"#pipeline=query&mode=fixture&scenario=normal&level={level}&node=retrieve"))
        pg.keyboard.press("Escape"); pg.wait_for_timeout(200)
        direct = pg.evaluate("""() => document.querySelectorAll('.ax-edges > .ax-edge.ax-hl2').length""")
        pg.click("#ax-scope-path"); pg.wait_for_timeout(300)
        total = pg.evaluate("() => document.querySelectorAll('.ax-edges > .ax-edge').length")
        walked = pg.evaluate("""() => { const sc = AX.data().flow.scenarios.find(
                s => s.scenario_id === AX.state().scenario);
            const act = new Set(sc.edge_ids), out = [];
            document.querySelectorAll('.ax-edges > .ax-edge.ax-hl2:not(.ax-inactive)').forEach(g => {
                const d = AX.view().edge[g.dataset.edgeId];
                out.push([g.dataset.edgeId, d.sources.some(x => act.has(x))]); });
            return out; }""")
        assert len(walked) > direct, (level, len(walked), direct)
        for eid, ran in walked:
            assert ran, (level, eid)                           # never lights a path this run skips
        if level == 3:
            # the detail level draws unexecuted branches too, so the walk must be a proper subset.
            # (At level 2 the diagram already shows only the executed path, so reaching all of it
            # is the correct answer, not a bug.)
            assert len(walked) < total, (level, len(walked), total)
        pg.click("#ax-scope-direct"); pg.wait_for_timeout(250)
        assert pg.evaluate("""() => document.querySelectorAll('.ax-edges > .ax-edge.ax-hl2').length""") == direct
    clean(w)


def test_edge04_edge_selection_and_release(make_page, server):
    """EDGE-04: selecting an edge emphasises it; clearing restores every line to its base state."""
    w = make_page()
    pg = w.open(url(server, "#pipeline=query&mode=live&scenario=normal&level=3"))
    base = metrics(pg)["line"]
    pg.evaluate("""() => document.querySelector('[data-edge-id="e-post"]')
        .dispatchEvent(new MouseEvent('click', {bubbles: true}))""")
    pg.wait_for_timeout(250)
    sel = pg.evaluate("""() => { const g = document.querySelector('[data-edge-id="e-post"]');
        return { cls: g.getAttribute('class'), w: parseFloat(getComputedStyle(g.querySelector('.ax-edge-line')).strokeWidth),
                 halo: parseFloat(getComputedStyle(g.querySelector('.ax-edge-halo')).opacity) }; }""")
    assert "ax-hl" in sel["cls"] and sel["w"] > base and sel["halo"] > 0.2, sel
    assert pg.evaluate("() => document.querySelector('.ax-flow-svg').classList.contains('ax-dim-others')")
    pg.keyboard.press("Escape"); pg.wait_for_timeout(250)
    assert not pg.evaluate("() => document.querySelector('.ax-flow-svg').classList.contains('ax-dim-others')")
    assert pg.evaluate("""() => [...document.querySelectorAll('.ax-edge:not(.ax-inactive) .ax-edge-line')]
        .every(p => +getComputedStyle(p).opacity === 1)""")
    clean(w)


def test_edge05_building_block_lights_the_execution_path(make_page, server):
    """EDGE-05: picking a block on the right emphasises the functions AND the lines between them."""
    w = make_page()
    pg = w.open(url(server, "#pipeline=query&mode=live&scenario=normal&level=3"))
    pg.click('[data-block-id="bb.engine.langchain"]')
    pg.wait_for_timeout(250)
    assert pg.locator(".ax-node.ax-hl").count() >= 3
    lit = pg.evaluate("() => document.querySelectorAll('.ax-edges > .ax-edge.ax-hl, .ax-edges > .ax-edge.ax-hl2').length")
    assert lit >= 3, lit
    inner = set(pg.evaluate("() => [...document.querySelectorAll('.ax-edges > .ax-edge.ax-hl')].map(g => g.dataset.edgeId)"))
    nodes = set(pg.evaluate("() => [...document.querySelectorAll('.ax-node.ax-hl')].map(g => g.dataset.nodeId)"))
    for eid in inner:
        e = pg.evaluate("id => ({f: AX.view().edge[id].from, t: AX.view().edge[id].to})", eid)
        assert e["f"] in nodes and e["t"] in nodes, (eid, e)    # both ends really belong to the block
    clean(w)


# ---------------------------------------------------------------- EDGE-06 / 07
@pytest.mark.parametrize("level", [1, 2, 3])
def test_edge06_lines_stay_readable_through_zoom_and_pan(make_page, server, level):
    """EDGE-06: a line must never thin away as the diagram is scaled, nor swamp the boxes."""
    w = make_page()
    pg = w.open(url(server, f"#pipeline=query&mode=live&scenario=normal&level={level}"))
    # The claim this release rests on: the ink keeps its width on screen while the diagram is
    # scaled. The specified CSS width cannot show that - it reads the same either way - so pin the
    # mechanism at every checkpoint and measure the painted pixels before and after scaling up.
    assert stroke_scaling(pg) == ALL_NON_SCALING, stroke_scaling(pg)
    base = painted_stroke_px(pg)
    assert base and 1.5 <= base <= 5, (base, metrics(pg))
    seen = []
    for _ in range(5):
        pg.click("#ax-left-zout")
    pg.wait_for_timeout(250); seen.append(metrics(pg))
    assert stroke_scaling(pg) == ALL_NON_SCALING, stroke_scaling(pg)
    for _ in range(10):
        pg.click("#ax-left-zin")
    pg.wait_for_timeout(250); seen.append(metrics(pg))
    assert stroke_scaling(pg) == ALL_NON_SCALING, stroke_scaling(pg)
    zoomed = painted_stroke_px(pg)
    # a stroke that scaled with the diagram would be several times thicker here
    assert zoomed and zoomed <= base + 2, (base, zoomed, metrics(pg))
    pg.click("#ax-left-fit"); pg.wait_for_timeout(300); seen.append(metrics(pg))
    assert stroke_scaling(pg) == ALL_NON_SCALING, stroke_scaling(pg)
    assert seen[0]["zoom"] < seen[1]["zoom"], seen
    for m in seen:
        # these pin the *specified* widths, i.e. the constants in the stylesheet; whether that
        # width survives to the screen is what the pixel and vectorEffect checks above decide
        assert 1.8 <= m["line"] <= 2.6, m
        assert 11.5 <= m["hit"] <= 16.5, m
        # the head shrinks with the boxes once the diagram is tiny, but never vanishes
        assert 5.5 <= m["arrow"] <= 12.5, m
    clean(w)


def test_edge07_fit_to_screen_keeps_heads_and_lines(make_page, server):
    """EDGE-07: the view everyone uses on a projector."""
    w = make_page(1920, 1080)
    pg = w.open(url(server, "#pipeline=query&mode=live&scenario=normal&level=1"))
    pg.click("#ax-left-fit"); pg.wait_for_timeout(350)
    m = metrics(pg)
    assert 1.8 <= m["line"] <= 2.6 and 8 <= m["arrow"] <= 12.5, m
    assert stroke_scaling(pg) == ALL_NON_SCALING, stroke_scaling(pg)
    painted = painted_stroke_px(pg)
    assert painted and 1.5 <= painted <= 5, (painted, m)
    # On this screen the whole diagram already fits, so fitting it *enlarges* it, and a stroke that
    # scaled with the diagram would look identical here. Scaling up is the direction that tells the
    # two apart, so measure the ink again after zooming in.
    for _ in range(10):
        pg.click("#ax-left-zin")
    pg.wait_for_timeout(300)
    assert metrics(pg)["zoom"] > m["zoom"] * 1.5, (m, metrics(pg))
    zoomed = painted_stroke_px(pg)
    assert zoomed and zoomed <= painted + 2, (painted, zoomed, metrics(pg))
    assert stroke_scaling(pg) == ALL_NON_SCALING, stroke_scaling(pg)
    pg.click("#ax-left-fit"); pg.wait_for_timeout(300)
    assert pg.evaluate("""() => { const v = document.getElementById('ax-left-vp');
        return v.scrollWidth <= v.clientWidth + 1 && v.scrollHeight <= v.clientHeight + 2; }""")
    assert pg.evaluate("() => document.querySelectorAll('.ax-edge:not(.ax-inactive)').length") > 0
    clean(w)


# ---------------------------------------------------------------- EDGE-08 / 09
def test_edge08_level_policy(make_page, server):
    """EDGE-08: fewer, heavier lines in the summary; everything in the detail view."""
    w = make_page()
    counts = {}
    for level in (1, 2, 3):
        pg = w.open(url(server, f"#pipeline=query&mode=live&scenario=normal&level={level}"))
        counts[level] = pg.evaluate("() => document.querySelectorAll('.ax-edges > .ax-edge:not(.ax-inactive)').length")
        assert pg.evaluate("() => document.querySelectorAll('.ax-edge-halo').length") == \
            pg.evaluate("() => document.querySelectorAll('.ax-edge').length")
    assert counts[1] < counts[2] < counts[3], counts
    # the detail level still draws every original edge of the pipeline
    pg = w.open(url(server, "#pipeline=query&level=3&visibility=all"))
    drawn = set(pg.evaluate("() => [...document.querySelectorAll('.ax-edges > .ax-edge')].map(g => g.dataset.edgeId)"))
    want = {e["edge_id"] for e in FLOW["edges"] if OCC[e["from"]]["pipeline_id"] == "query"}
    assert want <= drawn, sorted(want - drawn)[:5]
    clean(w)


@pytest.mark.parametrize("level", [1, 2])
def test_edge09_abbreviated_edges_keep_their_original_links(make_page, server, level):
    """EDGE-09: the merged lines still name the real edges they stand for, and look different."""
    w = make_page()
    pg = w.open(url(server, f"#pipeline=query&mode=live&scenario=normal&level={level}&visibility=all"))
    model = pg.evaluate("""() => AX.view().edges.map(e => ({id: e.id, abbr: e.abbreviated, src: e.sources}))""")
    abbr = [e for e in model if e["abbr"]]
    assert abbr
    for e in model:
        for sid in e["src"]:
            assert sid in EDGE, sid
    head = pg.evaluate("""id => { const p = document.querySelector('[data-edge-id="' + id + '"] .ax-edge-line');
        return p ? p.dataset.head : null; }""", abbr[0]["id"])
    assert head == "open"                                      # a hollow head marks an abbreviation
    plain = [e for e in model if not e["abbr"]]
    if plain:
        assert pg.evaluate("""id => { const p = document.querySelector('[data-edge-id="' + id + '"] .ax-edge-line');
            return p ? p.dataset.head : null; }""", plain[0]["id"]) == "arrow"
    clean(w)


# ---------------------------------------------------------------- EDGE-10 / 11
def test_edge10_data_labels_come_from_the_published_data(make_page, server):
    """EDGE-10: a label on a line must be text the data contract actually carries."""
    w = make_page()
    pg = w.open(url(server, "#pipeline=query&mode=live&scenario=normal&level=3"))
    labels = pg.evaluate("""() => [...document.querySelectorAll('.ax-edge:not(.ax-inactive)')]
        .map(g => { const t = g.querySelector('.ax-edge-label'); return t ? [g.dataset.edgeId, t.textContent] : null; })
        .filter(Boolean)""")
    assert labels
    for eid, text in labels:
        real = (EDGE[eid]["label"] or "")
        assert text.rstrip("…") == "" or real.startswith(text.rstrip("…")), (eid, text, real)
    # and the labels can be turned off for a clean projection
    pg.uncheck("#ax-edge-labels"); pg.wait_for_timeout(200)
    assert pg.evaluate("() => [...document.querySelectorAll('.ax-edge-label')].every(t => !t.getClientRects().length)")
    pg.check("#ax-edge-labels"); pg.wait_for_timeout(200)
    assert pg.evaluate("() => [...document.querySelectorAll('.ax-edge-label')].some(t => t.getClientRects().length)")
    clean(w)


def test_edge11_click_target_is_generous_and_does_not_steal_node_clicks(make_page, server):
    """EDGE-11: a 2px line needs a wider invisible target, but the boxes must still win their own."""
    w = make_page()
    pg = w.open(url(server, "#pipeline=query&mode=live&scenario=normal&level=3"))
    m = metrics(pg)
    assert m["hit"] >= 11.5 and m["hit"] >= m["line"] * 4, m
    # clicking in the middle of a node selects the node, not a line crossing it
    pg.evaluate("""() => document.querySelector('[data-occ-id="retrieve"]')
        .dispatchEvent(new MouseEvent('click', {bubbles: true}))""")
    pg.wait_for_timeout(250)
    assert pg.evaluate("AX.state().sel.type") == "occ"
    assert pg.evaluate("AX.state().sel.id") == "retrieve"
    # and the hit path really follows the visible line
    assert pg.evaluate("""() => [...document.querySelectorAll('.ax-edge')].every(g =>
        g.querySelector('.ax-edge-hit').getAttribute('d') === g.querySelector('.ax-edge-line').getAttribute('d'))""")
    # hovering a line reports it
    p = pg.evaluate("""() => { const p = document.querySelector('[data-edge-id="e-post"] .ax-edge-line');
        p.scrollIntoView({block: 'center', inline: 'center'});
        const L = p.getTotalLength(), pt = p.getPointAtLength(L * 0.5), m = p.getScreenCTM();
        return {x: pt.x * m.a + m.e, y: pt.y * m.d + m.f}; }""")
    pg.mouse.move(p["x"], p["y"]); pg.wait_for_timeout(250)
    assert pg.locator("#ax-tip").is_visible()
    # and it is generous in use, not only in the stylesheet: 5px off the line is outside the ~2px
    # of ink but inside the hit band, and must still report the edge
    pg.mouse.move(4, 4); pg.wait_for_timeout(120)
    pg.mouse.move(p["x"], p["y"] + 5); pg.wait_for_timeout(250)
    assert pg.locator("#ax-tip").is_visible(), "the click target is only as wide as the ink"
    clean(w)


# ---------------------------------------------------------------- EDGE-12..15
def test_edge12_the_current_step_is_unmistakable(make_page, server):
    """EDGE-12: during the demo, exactly one line is the step being explained."""
    w = make_page()
    pg = w.open(url(server, "#pipeline=query&mode=live&scenario=normal&level=3"))
    base = metrics(pg)["line"]
    pg.click("#ax-next"); pg.click("#ax-next"); pg.wait_for_timeout(300)
    assert pg.locator(".ax-edges > .ax-edge.ax-step").count() == 1
    r = pg.evaluate("""() => { const g = document.querySelector('.ax-edge.ax-step');
        const d = AX.view().edge[g.dataset.edgeId];
        return { w: parseFloat(getComputedStyle(g.querySelector('.ax-edge-line')).strokeWidth),
                 halo: parseFloat(getComputedStyle(g.querySelector('.ax-edge-halo')).opacity),
                 stroke: getComputedStyle(g.querySelector('.ax-edge-line')).stroke,
                 kind: g.dataset.kind,
                 from: d.from, to: d.to,
                 fromLit: !!document.querySelector('[data-node-id="' + d.from + '"].ax-step'),
                 toLit: !!document.querySelector('[data-node-id="' + d.to + '"].ax-step'),
                 block: document.querySelectorAll('.ax-block.ax-step').length }; }""")
    assert r["w"] > base and r["halo"] > 0.3, r
    # the orange is an outline laid over the line, not a repaint of it: the kind colour has to
    # survive, or a student can no longer tell an external call from a DB query while it runs
    assert r["stroke"] == PALETTE[r["kind"]], r
    assert r["fromLit"] and r["toLit"], r                       # source and destination both shown
    assert r["block"] >= 1, r                                   # and the lecture block it belongs to
    clean(w)


def test_edge12b_the_raised_copy_is_paint_only(make_page, server):
    """EDGE-12b: an emphasised line is lifted above the others by painting it again in a decorative
    layer. The copy has to be indistinguishable to the eye and invisible to everything else - it
    must not be focusable, must not answer `.ax-edge` or `[data-edge-id]` queries, and must not
    take clicks, or every emphasis would double the tab stops and the screen-reader output."""
    w = make_page()
    pg = w.open(url(server, "#pipeline=query&mode=live&scenario=normal&level=2"))
    tabs_before = pg.evaluate("() => document.querySelectorAll('[tabindex]').length")
    eid = pg.evaluate("() => document.querySelector('.ax-edges > .ax-edge').dataset.edgeId")
    pg.click(f'[data-edge-id="{eid}"]')
    pg.mouse.move(4, 4)        # off the line: :hover outranks the selected rule and would mask it
    pg.wait_for_timeout(300)
    r = pg.evaluate("""() => {
        const top = document.querySelector('.ax-edges-top');
        const kids = [...top.children];
        const wide = e => e ? parseFloat(getComputedStyle(e).strokeWidth) : null;
        return {
          painted: kids.length,
          allGhosts: kids.every(g => g.matches('.ax-ghost:not(.ax-edge)')),
          layerHidden: top.getAttribute('aria-hidden'),
          pointerEvents: getComputedStyle(top).pointerEvents,
          focusable: top.querySelectorAll('[tabindex], [role], a, button').length,
          identified: top.querySelectorAll('[data-edge-id], [data-kind], [id]').length,
          hits: top.querySelectorAll('.ax-edge-hit').length,
          axEdges: top.querySelectorAll('.ax-edge').length,
          ghostLine: wide(top.querySelector('.ax-ghost.ax-hl .ax-edge-line')),
          realLine: wide(document.querySelector('.ax-edges > .ax-edge.ax-hl .ax-edge-line')),
          ghostHalo: wide(top.querySelector('.ax-ghost.ax-hl .ax-edge-halo')),
          realHalo: wide(document.querySelector('.ax-edges > .ax-edge.ax-hl .ax-edge-halo')),
        }; }""")
    assert r["painted"] > 0, r                          # it really is painting something
    assert r["allGhosts"], r
    assert r["layerHidden"] == "true" and r["pointerEvents"] == "none", r
    assert r["focusable"] == 0 and r["identified"] == 0 and r["hits"] == 0 and r["axEdges"] == 0, r
    # the copy exists to lift the emphasis above crossing lines, so it must be drawn at the
    # emphasised width - at base width the outer edge of the emphasis stays buried
    assert r["ghostLine"] == r["realLine"], r
    assert r["ghostHalo"] == r["realHalo"], r
    # and the page gained no new tab stops from the emphasis
    assert pg.evaluate("() => document.querySelectorAll('[tabindex]').length") == tabs_before
    assert pg.evaluate(f'() => document.querySelectorAll(\'[data-edge-id="{eid}"]\').length') == 1
    clean(w)


def test_edge13_autoplay_animates_the_direction_of_travel(make_page, server):
    """EDGE-13: a moving dash shows which way the data goes, only on the current step."""
    w = make_page()
    pg = w.open(url(server, "#pipeline=query&mode=fixture&scenario=normal&level=2"))
    pg.evaluate("AX.setPlaySpeed(400)")
    pg.click("#ax-play"); pg.wait_for_timeout(300)
    assert pg.evaluate("AX.state().playing") is True
    r = pg.evaluate("""() => { const g = document.querySelector('.ax-edge.ax-step');
        const f = g.querySelector('.ax-edge-flow'); const cs = getComputedStyle(f);
        const others = [...document.querySelectorAll('.ax-edge:not(.ax-step) .ax-edge-flow')]
          .every(o => +getComputedStyle(o).opacity === 0);
        return { anim: cs.animationName, op: +cs.opacity, onlyCurrent: others,
                 sameGeometry: f.getAttribute('d') === g.querySelector('.ax-edge-line').getAttribute('d') }; }""")
    assert r["anim"] == "ax-flow" and r["op"] > 0.5 and r["onlyCurrent"] and r["sameGeometry"], r
    pg.click("#ax-play"); pg.wait_for_timeout(200)
    assert pg.evaluate("AX.state().playing") is False
    clean(w)


def test_edge14_pause_and_reset_stop_the_animation(make_page, server):
    """EDGE-14: nothing keeps moving once the demo is stopped or rewound."""
    w = make_page()
    pg = w.open(url(server, "#pipeline=query&mode=fixture&scenario=normal&level=2"))
    pg.click("#ax-next"); pg.click("#ax-next"); pg.wait_for_timeout(250)
    assert pg.locator(".ax-edge.ax-step").count() == 1
    pg.click("#ax-reset"); pg.wait_for_timeout(250)
    assert pg.evaluate("AX.state().step") == -1
    assert pg.locator(".ax-edge.ax-step").count() == 0
    assert pg.evaluate("""() => [...document.querySelectorAll('.ax-edge-flow')]
        .every(f => +getComputedStyle(f).opacity === 0)""")
    # changing level or scenario mid-demo leaves nothing animating either
    pg.click("#ax-next"); pg.wait_for_timeout(150)
    pg.click("#ax-level-3"); wait_js(pg, "AX.state().level", 3)
    assert pg.locator(".ax-edge.ax-step").count() <= 1
    pg.click("#ax-reset"); pg.wait_for_timeout(200)
    assert pg.evaluate("""() => [...document.querySelectorAll('.ax-edge-flow')]
        .every(f => +getComputedStyle(f).opacity === 0)""")
    clean(w)


def test_edge15_reduced_motion_swaps_movement_for_a_static_cue(make_page, server, browser):
    """EDGE-15: readers who ask for less motion still get the step marked, just without movement."""
    ctx = browser.new_context(viewport={"width": 1600, "height": 900}, reduced_motion="reduce")
    pg = ctx.new_page()
    pg.goto(server + CH + "#pipeline=query&mode=fixture&scenario=normal&level=2")
    pg.wait_for_selector("html[data-ax-ready='1']")
    pg.click("#ax-next"); pg.click("#ax-next"); pg.wait_for_timeout(300)
    r = pg.evaluate("""() => { const g = document.querySelector('.ax-edge.ax-step');
        return { anim: getComputedStyle(g.querySelector('.ax-edge-flow')).animationName,
                 width: parseFloat(getComputedStyle(g.querySelector('.ax-edge-line')).strokeWidth),
                 halo: parseFloat(getComputedStyle(g.querySelector('.ax-edge-halo')).opacity) }; }""")
    assert r["anim"] == "none", r
    assert r["width"] >= 4 and r["halo"] > 0.3, r               # the static emphasis is still there
    ctx.close()


# ---------------------------------------------------------------- EDGE-16..20
def test_edge16_unexecuted_edges_stay_quiet(make_page, server):
    """EDGE-16: lines this run does not take are present but clearly secondary."""
    w = make_page()
    pg = w.open(url(server, "#pipeline=query&mode=fixture&scenario=normal&level=3&visibility=all"))
    r = pg.evaluate("""() => { const off = document.querySelector('.ax-edge.ax-inactive .ax-edge-line');
        const on = document.querySelector('.ax-edge:not(.ax-inactive) .ax-edge-line');
        return { off: parseFloat(getComputedStyle(off).strokeWidth), offColour: getComputedStyle(off).stroke,
                 on: parseFloat(getComputedStyle(on).strokeWidth),
                 label: document.querySelector('.ax-edge.ax-inactive .ax-edge-label') ?
                   getComputedStyle(document.querySelector('.ax-edge.ax-inactive .ax-edge-label')).display : 'none' }; }""")
    assert r["off"] < r["on"], r
    assert r["label"] == "none", r
    assert r["offColour"] not in PALETTE.values(), r            # greyed out, not a kind colour
    clean(w)


def test_edge17_existing_deep_links_still_land(make_page, server):
    """EDGE-17: the lecture links written against earlier releases keep working."""
    w = make_page()
    for h, kind, ident in [
        ("#pipeline=query&mode=fixture&scenario=normal&node=build-prompt-input", "occ", "build-prompt-input"),
        ("#pipeline=query&mode=live&scenario=normal&edge=e-chat-req", "edge", "e-chat-req"),
        ("#pipeline=query&mode=live&scenario=normal&block=bb.engine.langchain", "block", "bb.engine.langchain"),
        ("#pipeline=query&mode=live&scenario=normal&level=3&step=5", None, None),
    ]:
        pg = w.open(url(server, h))
        if kind:
            assert pg.evaluate("AX.state().sel.type") == kind, h
            assert pg.evaluate("AX.state().sel.id") == ident, h
        else:
            assert pg.evaluate("AX.state().srcStep") == 4, h
        assert pg.evaluate("() => document.querySelectorAll('.ax-edge').length") > 0, h
    clean(w)


def test_edge18_standalone_renders_the_same_edges(make_page, server):
    """EDGE-18: the offline single file gets the same lines, heads and metrics."""
    web = make_page()
    wp = web.open(url(server, "#pipeline=query&mode=live&scenario=normal&level=2"))
    wm = metrics(wp)
    wk = wp.evaluate("""() => [...document.querySelectorAll('.ax-edge')].map(g =>
        g.dataset.edgeId + '|' + g.dataset.kind + '|' +
        getComputedStyle(g.querySelector('.ax-edge-line')).stroke).sort()""")
    sa = make_page(1366, 768, origin=False)
    sp = sa.open((ARCH / "chapter02" / "standalone.html").resolve().as_uri()
                 + "#pipeline=query&mode=live&scenario=normal&level=2")
    sm = metrics(sp)
    sk = sp.evaluate("""() => [...document.querySelectorAll('.ax-edge')].map(g =>
        g.dataset.edgeId + '|' + g.dataset.kind + '|' +
        getComputedStyle(g.querySelector('.ax-edge-line')).stroke).sort()""")
    assert sk == wk
    assert abs(sm["line"] - wm["line"]) < 0.35, (sm, wm)
    assert sp.locator("#ax-flow-legend [data-legend]").count() == wp.locator("#ax-flow-legend [data-legend]").count()
    sp.click("#ax-next"); sp.wait_for_timeout(250)
    assert sp.locator(".ax-edge.ax-step").count() == 1
    assert [u for u in sa.requests if not u.startswith(("file:", "data:"))] == []
    assert sa.errors == [], sa.errors
    clean(web)


def test_edge19_original_execution_data_is_untouched(make_page, server):
    """EDGE-19: this release changes how lines look, never what they claim."""
    w = make_page()
    pg = w.open(url(server, "#pipeline=query&level=3&visibility=all"))
    drawn = pg.evaluate("""() => [...document.querySelectorAll('.ax-edges > .ax-edge')].map(g => {
        const d = AX.view().edge[g.dataset.edgeId];
        return {id: g.dataset.edgeId, kind: d.kind, from: d.from, to: d.to, sources: d.sources}; })""")
    for d in drawn:
        assert d["sources"] == [d["id"]], d                     # detail level: one real edge each
        real = EDGE[d["id"]]
        assert d["kind"] == real["kind"] and d["from"] == real["from"] and d["to"] == real["to"], d
    assert len(drawn) == len([e for e in FLOW["edges"] if OCC[e["from"]]["pipeline_id"] == "query"])
    clean(w)


@pytest.mark.parametrize("vp", list(VIEWPORTS))
def test_edge20_no_console_errors_or_outside_requests(make_page, server, vp):
    """EDGE-20: exercising the new rendering leaves the console clean and the network silent."""
    w = make_page(*VIEWPORTS[vp])
    pg = w.open(url(server, "#pipeline=query&mode=live&scenario=normal&level=1"))
    for level in (1, 2, 3):
        pg.click(f"#ax-level-{level}"); pg.wait_for_timeout(180)
        pg.click("#ax-left-zin"); pg.click("#ax-left-zout"); pg.click("#ax-left-fit")
        pg.click("#ax-next"); pg.click("#ax-prev"); pg.click("#ax-reset")
    pg.uncheck("#ax-edge-labels"); pg.check("#ax-edge-labels")
    pg.click("#ax-vis-all"); pg.click("#ax-vis-active")
    clean(w)
