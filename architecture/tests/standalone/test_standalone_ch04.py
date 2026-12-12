"""Chapter 04 standalone.html: data-equal and self-contained (plan §11)."""
import json
import re

from axpaths import ARCH, load

CH = ARCH / "chapter04"
SA = CH / "standalone.html"


def test_embedded_data_equals_public_files():
    html = SA.read_text(encoding="utf-8")
    data = json.loads(re.search(r'<script type="application/json" id="ax-data">(.*?)</script>', html, re.S).group(1))
    assert data["chapters"] == load(ARCH / "chapters.json")
    for key, name in [("release", "public_release.json"), ("fm", "public_function_map.json"),
                      ("flow", "public_execution_flow.json"), ("blocks", "public_building_blocks.json"),
                      ("change", "public_change_summary.json"), ("abs", "public_abstraction.json")]:
        assert data[key] == load(CH / name), key
    assert data["svgText"] == (CH / "figures" / "building_blocks.svg").read_text(encoding="utf-8")


def test_no_external_references():
    html = SA.read_text(encoding="utf-8")
    head = html.split('<script type="application/json"')[0]
    assert not re.search(r'<(script|link|img|iframe)[^>]+(src|href)="(?!data:)', head)
    assert "connect-src 'none'" in html and "../shared/" not in html
    assert "<title>[독립 HTML] Chapter 04" in html


def test_chapter_list_publishes_chapter04():
    ch = {c["chapter_id"]: c for c in load(ARCH / "chapters.json")["chapters"]}
    assert ch["ch04"] == {**ch["ch04"], "status": "PUBLISHED", "route": "chapter04/", "release_id": "ch04-r1"}
    index = (ARCH / "index.html").read_text(encoding="utf-8")
    assert 'href="chapter04/"' in index and 'href="chapter04/standalone.html"' in index
