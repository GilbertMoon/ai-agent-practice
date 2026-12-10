"""Chapter 03 Explorer — browser E2E. Every test runs in each channel of AX_CHANNELS."""
import json
import os

import pytest
from axe_playwright_python.sync_playwright import Axe
from axpaths import ARCH, VIEWPORTS

CH = "/architecture/chapter03/"
SHOTS = os.environ.get("AX_SHOT_DIR")
FLOW = json.loads((ARCH / "chapter03" / "public_execution_flow.json").read_text(encoding="utf-8"))


def url(server, h=""):
    return server + CH + h


def clean(w):
    assert w.errors == [], w.errors
    assert w.external() == [], w.external()


@pytest.mark.parametrize("vp", list(VIEWPORTS))
def test_loads_at_resolution(make_page, server, browser, vp):
    w = make_page(*VIEWPORTS[vp])
    pg = w.open(url(server))
    assert pg.evaluate("AX.state().pipeline") == "query"
    assert pg.locator(".ax-block").count() == 18
    if SHOTS:
        pg.screenshot(path=os.path.join(SHOTS, f"ch03-{browser.channel_name}-{vp}.png"))
    clean(w)


def test_levels_and_pipelines(make_page, server):
    w = make_page()
    pg = w.open(url(server, "#pipeline=query&mode=live&scenario=normal"))
    counts = {}
    for lv in ("1", "2", "3"):
        pg.click(f"#ax-level-{lv}")
        assert pg.evaluate("AX.state().level") == int(lv)
        counts[lv] = pg.locator(".ax-node").count()
    assert counts["1"] < counts["2"] < counts["3"] == 65
    pg.click('[data-pipeline="indexing"]')
    assert "pipeline=indexing" in pg.evaluate("location.hash")
    assert pg.locator(".ax-node").count() == 42
    clean(w)


def test_every_scenario_renders(make_page, server):
    w = make_page()
    pg = w.open(url(server))
    for sc in FLOW["scenarios"]:
        for m in sc["modes"]:
            pg.evaluate("h => { location.hash = h }",
                        f"#pipeline={sc['pipeline_id']}&mode={m.lower()}&scenario={sc['scenario_key']}&level=3")
            pg.wait_for_timeout(60)
            st = pg.evaluate("AX.state()")
            assert (st["pipeline"], st["mode"], st["scenario"]) == (sc["pipeline_id"], m, sc["scenario_id"])
            assert pg.locator(".ax-edge:not(.ax-inactive)").count() == len(set(sc["edge_ids"]))
    clean(w)


def test_not_public_source_has_no_link(make_page, server):
    w = make_page()
    pg = w.open(url(server, "#pipeline=query&mode=fixture&scenario=normal&level=3&node=build-context"))
    body = pg.locator("#ax-detail-body").inner_text()
    assert "NOT_PUBLIC" in body and "소스 링크를 제공하지 않습니다" in body
    assert pg.locator("#ax-detail-body a[href*='github.com']").count() == 0
    clean(w)


def test_live_is_marked_not_verified(make_page, server):
    w = make_page()
    pg = w.open(url(server, "#pipeline=indexing&mode=live&scenario=normal&level=1"))
    assert "NOT_VERIFIED" in pg.locator("body").inner_text()
    clean(w)


def test_standalone_offline(make_page):
    w = make_page(origin=False)
    pg = w.open((ARCH / "chapter03" / "standalone.html").resolve().as_uri()
                + "#pipeline=indexing&mode=fixture&scenario=duplicate&level=2")
    assert pg.evaluate("AX.state().pipeline") == "indexing" and pg.evaluate("AX.state().level") == 2
    clean(w)


def test_axe_wcag_aa(make_page, server):
    w = make_page()
    pg = w.open(url(server, "#pipeline=query&mode=live&scenario=normal&level=2"))
    res = Axe().run(pg, options={"runOnly": {"type": "tag", "values": ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"]}})
    assert res.response["violations"] == [], [v["id"] for v in res.response["violations"]]
    clean(w)
