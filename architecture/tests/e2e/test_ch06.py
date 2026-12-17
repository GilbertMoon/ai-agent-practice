"""Chapter 06 Explorer — browser E2E. Every test runs in each channel of AX_CHANNELS.

Covers: every scenario of the three pipelines at Level 1 / 2 / 3, every pre-computed step result, deep links used by the
lecture, link targets, desktop and narrow mobile widths, zero console errors, zero external requests, file:// standalone.
"""
import json
import os
import re

import pytest
from axe_playwright_python.sync_playwright import Axe
from axpaths import ARCH, VIEWPORTS

CH = "/architecture/chapter06/"
SHOTS = os.environ.get("AX_SHOT_DIR")
FLOW = json.loads((ARCH / "chapter06" / "public_execution_flow.json").read_text(encoding="utf-8"))
FM = {s["symbol_id"]: s for s in json.loads((ARCH / "chapter06" / "public_function_map.json").read_text(encoding="utf-8"))["symbols"]}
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


def link(s, level, node=None):
    return f"#pipeline={s['pipeline_id']}&mode=fixture&scenario={s['scenario_key']}&level={level}" + (f"&node={node}" if node else "")


@pytest.mark.parametrize("vp", list(VIEWPORTS))
def test_loads_at_resolution(make_page, server, browser, vp):
    w = make_page(*VIEWPORTS[vp])
    pg = w.open(url(server))
    assert pg.evaluate("AX.state().pipeline") == "query"
    assert pg.locator(".ax-block").count() == 32
    assert pg.locator("#ax-precomputed").is_visible()
    if SHOTS:
        pg.screenshot(path=os.path.join(SHOTS, f"ch06-{browser.channel_name}-{vp}.png"))
    clean(w)


def test_every_scenario_at_every_level(make_page, server):
    w = make_page()
    pg = w.open(url(server))
    for s in FLOW["scenarios"]:
        for lv in (1, 2, 3):
            go(pg, link(s, lv))
            st = pg.evaluate("AX.state()")
            assert (st["pipeline"], st["mode"], st["scenario"], st["level"]) == (s["pipeline_id"], "FIXTURE", s["scenario_id"], lv)
            assert pg.locator(".ax-node").count() > 0
            if lv == 3:
                assert pg.locator(".ax-edge:not(.ax-inactive)").count() == len(set(s["edge_ids"])), s["scenario_id"]
            assert pg.locator("#ax-step-summary li").count() == len(s["step_details"]), s["scenario_id"]
            body = pg.locator("#ax-detail-body").inner_text()
            assert s["label"] in body and "재현 명령" in body
    clean(w)


@pytest.mark.parametrize("pipeline", [p["pipeline_id"] for p in FLOW["pipelines"]])
def test_each_step_shows_its_result(make_page, server, pipeline):
    w = make_page()
    pg = w.open(url(server))
    for s in FLOW["scenarios"]:
        if s["pipeline_id"] != pipeline:
            continue
        for d in s["step_details"]:
            go(pg, link(s, 3, d["occurrence_id"]))
            box = pg.locator("#ax-detail-body #ax-step-detail")
            assert box.count() == 1, (s["scenario_id"], d["occurrence_id"])
            text = box.inner_text()
            assert d["output"][:30] in text and VERDICT_KO[d["verdict"]] in text, (s["scenario_id"], d["occurrence_id"])
            assert box.get_attribute("data-verdict") == d["verdict"]
            for t in d.get("tables", []):
                assert t["title"] in text
            src = FM[OCC[d["occurrence_id"]]["symbol_id"]]["source"]
            assert pg.locator(f"#ax-detail-body a[href='{src['url']}']").count() >= 1, src["url"]
    clean(w)


DEEP = [
    ("#pipeline=query&mode=fixture&scenario=normal&level=3&node=q-route-evidence", "query", "q-route-evidence", "다음 Node: generate"),
    ("#pipeline=query&mode=fixture&scenario=no-reset&level=3&node=q-open", "query", "q-open", "초기화를 일부러 껐다"),
    ("#pipeline=query&mode=fixture&scenario=fake-citation&level=3&node=q-validate", "query", "q-validate", "CITATION_NOT_ALLOWED"),
    ("#pipeline=indexing&mode=fixture&scenario=file-changed&level=3&node=i-review2", "indexing", "i-review2", "APPROVAL_STALE"),
    ("#pipeline=indexing&mode=fixture&scenario=decision-yes&level=3&node=i-resume", "indexing", "i-resume", "DECISION_INVALID"),
    ("#pipeline=checks&mode=fixture&scenario=mutation&level=3&node=c-mutate", "checks", "c-mutate", "keep_draft"),
    ("#pipeline=checks&mode=fixture&scenario=threads&level=3&node=c-owner", "checks", "c-owner", "THREAD_ACCESS_DENIED"),
]


@pytest.mark.parametrize("h,pipe,node,needle", DEEP)
def test_deep_links_open_the_step(make_page, server, h, pipe, node, needle):
    w = make_page()
    pg = w.open(url(server, h))
    st = pg.evaluate("AX.state()")
    assert (st["pipeline"], st["level"], st["sel"]) == (pipe, 3, {"type": "occ", "id": node})
    assert needle in pg.locator("#ax-detail-body #ax-step-detail").inner_text()
    pg.reload()
    pg.wait_for_selector("html[data-ax-ready='1']")
    assert pg.evaluate("AX.state().sel") == {"type": "occ", "id": node}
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
            assert re.match("^https:" + r"//github\.com/GilbertMoon/ai-agent-practice/", h), h
    for page in ("index.html", "chapter06/standalone.html", "chapter05/", "chapter04/", "chapter03/", "chapter02/"):
        assert pg.request.get(server + "/architecture/" + page).status == 200, page
    clean(w)


@pytest.mark.parametrize("h", ["#pipeline=query&mode=fixture&scenario=retrieve-error&level=2",
                               "#pipeline=indexing&mode=fixture&scenario=approve&level=3&node=i-embed",
                               "#pipeline=checks&mode=fixture&scenario=compare&level=1"])
def test_narrow_mobile(make_page, server, browser, h):
    w = make_page(390, 844)
    pg = w.open(url(server, h))
    assert pg.locator(".ax-node").count() > 0 and pg.locator("#ax-precomputed").is_visible()
    overflow = pg.evaluate("document.documentElement.scrollWidth - window.innerWidth")
    assert overflow <= 1, overflow
    if SHOTS:
        pg.screenshot(path=os.path.join(SHOTS, f"ch06-{browser.channel_name}-mobile-{h.split('scenario=')[1].split('&')[0]}.png"),
                      full_page=True)
    clean(w)


def test_static_notice(make_page, server):
    w = make_page()
    pg = w.open(url(server))
    text = pg.locator("body").inner_text()
    assert "사전 계산" in text and "요청도 보내지 않습니다" in text
    clean(w)


@pytest.mark.parametrize("h", ["#pipeline=query&mode=fixture&scenario=normal&level=3&node=q-state",
                               "#pipeline=indexing&mode=fixture&scenario=duplicate&level=2",
                               "#pipeline=checks&mode=fixture&scenario=matrix&level=1"])
def test_standalone_offline(make_page, h):
    w = make_page(origin=False)
    pg = w.open((ARCH / "chapter06" / "standalone.html").resolve().as_uri() + h)
    assert pg.evaluate("AX.state().pipeline") == re.search(r"pipeline=([^&]+)", h).group(1)
    assert pg.locator("#ax-precomputed").count() == 1
    if "node=" in h:
        assert pg.locator("#ax-step-detail table").count() >= 1
    clean(w)


@pytest.mark.parametrize("h", ["#pipeline=query&mode=fixture&scenario=normal&level=3&node=q-retrieve",
                               "#pipeline=checks&mode=fixture&scenario=mutation&level=1"])
def test_axe_wcag_aa(make_page, server, h):
    w = make_page()
    pg = w.open(url(server, h))
    res = Axe().run(pg, options={"runOnly": {"type": "tag", "values": ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"]}})
    assert res.response["violations"] == [], [(v["id"], [n["target"] for n in v["nodes"]][:3]) for v in res.response["violations"]]
    clean(w)
