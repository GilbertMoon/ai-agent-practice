"""standalone.html: reproducible, data-equal, self-contained (plan §11)."""
import json
import re
import subprocess
import sys

from axpaths import ARCH, ROOT, load

SA = ARCH / "chapter02" / "standalone.html"


def test_standalone_is_reproducible():
    r = subprocess.run([sys.executable, "architecture/scripts/build_standalone.py", "--check"], cwd=ROOT,
                       capture_output=True, text=True, encoding="utf-8")
    assert r.returncode == 0, r.stdout


def test_embedded_data_equals_public_files():
    html = SA.read_text(encoding="utf-8")
    m = re.search(r'<script type="application/json" id="ax-data">(.*?)</script>', html, re.S)
    data = json.loads(m.group(1))
    ch = ARCH / "chapter02"
    assert data["chapters"] == load(ARCH / "chapters.json")
    for key, name in [("release", "public_release.json"), ("fm", "public_function_map.json"), ("flow", "public_execution_flow.json"),
                      ("blocks", "public_building_blocks.json"), ("change", "public_change_summary.json")]:
        assert data[key] == load(ch / name), key
    assert data["svgText"] == (ch / "figures" / "building_blocks.svg").read_text(encoding="utf-8")


def test_no_external_references():
    html = SA.read_text(encoding="utf-8")
    head = html.split('<script type="application/json"')[0]
    assert not re.search(r'<(script|link|img|iframe)[^>]+(src|href)="(?!data:)', head)
    assert "connect-src 'none'" in html
    assert "../shared/" not in html
    assert "fetch(" not in html.split('id="ax-data">')[0]
