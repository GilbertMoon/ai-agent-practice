"""Chapter 04 Explorer — browser E2E. Every test runs in each channel of AX_CHANNELS.

Covers: every scenario of the three pipelines at Level 1 / 2 / 3, per-step pre-computed results, deep links,
link targets, desktop and narrow mobile widths, zero console errors, zero external requests, file:// standalone.
"""
import json
import os
import re

import pytest
from axe_playwright_python.sync_playwright import Axe
from axpaths import ARCH, VIEWPORTS

CH = "/architecture/chapter04/"
SHOTS = os.environ.get("AX_SHOT_DIR")
FLOW = json.loads((ARCH / "chapter04" / "public_execution_flow.json").read_text(encoding="utf-8"))
FM = {s["symbol_id"]: s for s in json.loads((ARCH / "chapter04" / "public_function_map.json").read_text(encoding="utf-8"))["symbols"]}
OCC = {o["occurrence_id"]: o for o in FLOW["occurrences"]}
VERDICT_KO = {"PASS": "PASS", "HOLD": "보류", "INFO": "정보", "SKIP": "생략"}


def url(server, h=""):
    return server + CH + h


def clean(w):
    assert w.errors == [], w.errors
    assert w.external() == [], w.external()


def go(pg, h):
    pg.evaluate("h => { location.hash = h }", h)
    pg.wait_for_timeout(60)


@pytest.mark.parametrize("vp", list(VIEWPORTS))
def test_loads_at_resolution(make_page, server, browser, vp):
    w = make_page(*VIEWPORTS[vp])
    pg = w.open(url(server))
    assert pg.evaluate("AX.state().pipeline") == "query"
    assert pg.locator(".ax-block").count() == 35
    assert pg.locator("#ax-precomputed").is_visible()
    if SHOTS:
        pg.screenshot(path=os.path.join(SHOTS, f"ch04-{browser.channel_name}-{vp}.png"))
    clean(w)


def test_every_scenario_at_every_level(make_page, server):
    w = make_page()
    pg = w.open(url(server))
    for sc in FLOW["scenarios"]:
        for lv in (1, 2, 3):
            go(pg, f"#pipeline={sc['pipeline_id']}&mode=fixture&scenario={sc['scenario_key']}&level={lv}")
            st = pg.evaluate("AX.state()")
            assert (st["pipeline"], st["mode"], st["scenario"], st["level"]) == (sc["pipeline_id"], "FIXTURE", sc["scenario_id"], lv)
            assert pg.locator(".ax-node").count() > 0
            if lv == 3:
                assert pg.locator(".ax-edge:not(.ax-inactive)").count() == len(set(sc["edge_ids"])), sc["scenario_id"]
            if sc.get("step_details"):
                assert pg.locator("#ax-step-summary li").count() == len(sc["step_details"]), sc["scenario_id"]
                assert pg.locator("#ax-precomputed").count() == 1
            body = pg.locator("#ax-detail-body").inner_text()
            assert sc["label"] in body and "재현 명령" in body
    clean(w)


def test_each_step_shows_its_result(make_page, server):
    """Level 3, every executed step of a few representative scenarios: input, output, verdict, next, lecture STEP."""
    w = make_page()
    pg = w.open(url(server))
    for sid in ("query.fixture.rerank", "query.fixture.conflict", "query.fixture.no-filter-leak", "query.fixture.evaluation",
                "indexing.fixture.normal", "deep-agents.fixture.normal", "deep-agents.fixture.limit-model-calls"):
        sc = next(s for s in FLOW["scenarios"] if s["scenario_id"] == sid)
        for sd in sc["step_details"]:
            go(pg, f"#pipeline={sc['pipeline_id']}&mode=fixture&scenario={sc['scenario_key']}&level=3&node={sd['occurrence_id']}")
            box = pg.locator("#ax-detail-body #ax-step-detail")
            assert box.count() == 1, (sid, sd["occurrence_id"])
            text = box.inner_text()
            assert sd["output"][:30] in text and VERDICT_KO[sd["verdict"]] in text, (sid, sd["occurrence_id"])
            assert box.get_attribute("data-verdict") == sd["verdict"]
            for t in sd.get("tables", []):
                assert t["title"] in text
            src = FM[OCC[sd["occurrence_id"]]["symbol_id"]]["source"]
            if src["status"] == "PUBLIC_PENDING":
                path = pg.locator("#ax-detail-body .ax-srcpath").first.inner_text()
                assert src["path"] in path and f"L{src['start_line']}" in path
    assert pg.locator("#ax-detail-body a[href*='github.com']").count() == 0
    clean(w)


DEEP = [
    ("#pipeline=query&mode=fixture&scenario=rerank&level=3&node=q-rerank", "query", 3, "q-rerank", "재정렬 전 → 후"),
    ("#pipeline=query&mode=fixture&scenario=hybrid&level=3&node=q-rrf", "query", 3, "q-rrf", "RRF 결합"),
    ("#pipeline=query&mode=fixture&scenario=conflict&level=3&node=q-covers", "query", 3, "q-covers", "같은 단위의 다른 값"),
    ("#pipeline=query&mode=fixture&scenario=prompt-injection&level=3&node=q-injection", "query", 3, "q-injection", "X-UPLOAD"),
    ("#pipeline=query&mode=fixture&scenario=evaluation&level=3&node=q-metrics", "query", 3, "q-metrics", "손계산"),
    ("#pipeline=deep-agents&mode=fixture&scenario=normal&level=3&node=d-reverify", "deep-agents", 3, "d-reverify", "SUFFICIENT"),
    ("#pipeline=deep-agents&mode=fixture&scenario=limit-model-calls&level=3&node=d-budget-exceeded", "deep-agents", 3,
     "d-budget-exceeded", "MAX_MODEL_CALLS"),
    ("#pipeline=indexing&mode=fixture&scenario=concept-gap&level=3&node=i-concepts", "indexing", 3, "i-concepts", "P-7731"),
]


@pytest.mark.parametrize("h,pipe,lv,node,needle", DEEP)
def test_deep_links_open_the_step(make_page, server, h, pipe, lv, node, needle):
    w = make_page()
    pg = w.open(url(server, h))
    st = pg.evaluate("AX.state()")
    assert (st["pipeline"], st["level"], st["sel"]) == (pipe, lv, {"type": "occ", "id": node})
    assert needle in pg.locator("#ax-detail-body #ax-step-detail").inner_text()
    pg.reload()
    pg.wait_for_selector("html[data-ax-ready='1']")
    assert pg.evaluate("AX.state().sel") == {"type": "occ", "id": node}
    clean(w)


def test_group_deep_link_lists_member_results(make_page, server):
    w = make_page()
    pg = w.open(url(server, "#pipeline=query&mode=fixture&scenario=rerank&level=1&group=q1.fuse"))
    assert pg.evaluate("AX.state().level") == 1
    body = pg.locator("#ax-detail-body").inner_text()
    assert "rerank()" in body and "PASS" in body
    clean(w)


def test_link_targets_resolve(make_page, server):
    w = make_page()
    pg = w.open(url(server, "#pipeline=query&mode=fixture&scenario=normal&level=1"))
    hrefs = pg.evaluate("[...document.querySelectorAll('a[href]')].map(a => a.href)")
    assert hrefs
    for h in hrefs:
        if h.startswith(server):
            assert pg.request.get(h.split("#")[0]).status == 200, h
        else:
            assert re.match("^https:" + r"//(github\.com/GilbertMoon/ai-agent-practice|python\.langchain\.com)/", h), h
    for page in ("index.html", "chapter04/standalone.html", "chapter03/", "chapter02/"):
        assert pg.request.get(server + "/architecture/" + page).status == 200, page
    clean(w)


@pytest.mark.parametrize("h", ["#pipeline=query&mode=fixture&scenario=compound&level=2",
                               "#pipeline=deep-agents&mode=fixture&scenario=guard-bad-tool&level=1",
                               "#pipeline=indexing&mode=fixture&scenario=normal&level=3&node=i-docs"])
def test_narrow_mobile(make_page, server, browser, h):
    w = make_page(390, 844)
    pg = w.open(url(server, h))
    assert pg.locator(".ax-node").count() > 0 and pg.locator("#ax-precomputed").is_visible()
    overflow = pg.evaluate("document.documentElement.scrollWidth - window.innerWidth")
    assert overflow <= 1, overflow
    if SHOTS:
        pg.screenshot(path=os.path.join(SHOTS, f"ch04-{browser.channel_name}-mobile-{h.split('scenario=')[1].split('&')[0]}.png"),
                      full_page=True)
    clean(w)


def test_static_notice_and_no_requests(make_page, server):
    w = make_page()
    pg = w.open(url(server, "#pipeline=deep-agents&mode=fixture&scenario=normal&level=1"))
    text = pg.locator("body").inner_text()
    assert "사전 계산" in text and "요청도 보내지 않습니다" in text
    clean(w)


@pytest.mark.parametrize("h", ["#pipeline=query&mode=fixture&scenario=conflict&level=2",
                               "#pipeline=deep-agents&mode=fixture&scenario=normal&level=3&node=d-limits",
                               "#pipeline=indexing&mode=fixture&scenario=normal&level=1"])
def test_standalone_offline(make_page, browser, h):
    w = make_page(origin=False)
    pg = w.open((ARCH / "chapter04" / "standalone.html").resolve().as_uri() + h)
    st = pg.evaluate("AX.state()")
    assert st["pipeline"] == re.search(r"pipeline=([^&]+)", h).group(1)
    assert pg.locator("#ax-precomputed").count() == 1
    if "node=" in h:
        assert pg.locator("#ax-step-detail table").count() >= 1
    if SHOTS:
        pg.screenshot(path=os.path.join(SHOTS, f"ch04-{browser.channel_name}-standalone-{st['pipeline']}.png"))
    clean(w)


@pytest.mark.parametrize("h", ["#pipeline=query&mode=fixture&scenario=rerank&level=2&node=q-rerank",
                               "#pipeline=deep-agents&mode=fixture&scenario=normal&level=1"])
def test_axe_wcag_aa(make_page, server, h):
    w = make_page()
    pg = w.open(url(server, h))
    res = Axe().run(pg, options={"runOnly": {"type": "tag", "values": ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"]}})
    assert res.response["violations"] == [], [(v["id"], [n["target"] for n in v["nodes"]][:3]) for v in res.response["violations"]]
    clean(w)
