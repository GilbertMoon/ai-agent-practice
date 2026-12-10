"""Build chapter02/standalone.html: HTML + CSS + JS + JSON + SVG in one file (plan §11).

Deterministic: same inputs -> byte-identical output (no timestamps, fixed order, LF newlines).
JSON is embedded in <script type="application/json"> with <, >, &, U+2028, U+2029 escaped and read with
JSON.parse(textContent). CSP allows only the hashed inline script/style and no network connections.

usage: python architecture/scripts/build_standalone.py [--check]
"""
import base64
import hashlib
import json
import re
import sys
from pathlib import Path

ARCH = Path(__file__).resolve().parents[1]
CH = ARCH / "chapter02"
OUT = CH / "standalone.html"
DATA_FILES = [("release", "public_release.json"), ("fm", "public_function_map.json"), ("flow", "public_execution_flow.json"),
              ("blocks", "public_building_blocks.json"), ("change", "public_change_summary.json"),
              ("abs", "public_abstraction.json")]
SCRIPTS = ["abstraction.js", "explorer.js"]


def read(p):
    return Path(p).read_text(encoding="utf-8")


def embed_json(obj):
    s = json.dumps(obj, ensure_ascii=False, separators=(",", ":"), sort_keys=False)
    return (s.replace("&", "\\u0026").replace("<", "\\u003c").replace(">", "\\u003e")
             .replace("\u2028", "\\u2028").replace("\u2029", "\\u2029"))


def csp_hash(text):
    return "'sha256-" + base64.b64encode(hashlib.sha256(text.encode("utf-8")).digest()).decode() + "'"


def bundle():
    data = {"chapters": json.loads(read(ARCH / "chapters.json"))}
    for key, name in DATA_FILES:
        data[key] = json.loads(read(CH / name))
    data["svgText"] = read(CH / "figures" / "building_blocks.svg")
    return data


def build():
    css = read(ARCH / "shared" / "explorer.css")
    scripts = [read(ARCH / "shared" / n) for n in SCRIPTS]
    if any("</script" in j.lower() for j in scripts) or "</style" in css.lower():
        raise SystemExit("asset contains a closing tag")
    page = read(CH / "index.html")
    data = embed_json(bundle())
    csp = ("default-src 'none'; script-src " + " ".join(csp_hash(j) for j in scripts) + "; style-src " + csp_hash(css) +
           "; connect-src 'none'; img-src data:; base-uri 'none'; form-action 'none'")
    page = re.sub(r'<meta http-equiv="Content-Security-Policy" content="[^"]*">',
                  lambda m: '<meta http-equiv="Content-Security-Policy" content="' + csp + '">', page)
    page = page.replace('<link rel="stylesheet" href="../shared/explorer.css">', "<style>" + css + "</style>")
    # the JSON data block comes first; both engines read it on DOMContentLoaded
    page = page.replace('<script src="../shared/abstraction.js"></script>',
                        '<script type="application/json" id="ax-data">' + data + "</script>\n<script>" + scripts[0] + "</script>")
    page = page.replace('<script src="../shared/explorer.js"></script>', "<script>" + scripts[1] + "</script>")
    page = page.replace('<body data-root="../" data-data-base="./">', '<body data-standalone="1">')
    page = page.replace("<title>", "<title>[독립 HTML] ", 1)
    if "../shared/" in page or 'src="' in page.split("<script>")[0].split("<body")[1]:
        raise SystemExit("standalone still references external assets")
    return page.replace("\r\n", "\n")


def main():
    page = build()
    if "--check" in sys.argv:
        ok = OUT.exists() and OUT.read_text(encoding="utf-8") == page
        print("STANDALONE_UP_TO_DATE" if ok else "STANDALONE_STALE: run build_standalone.py")
        return 0 if ok else 1
    OUT.write_text(page, encoding="utf-8", newline="\n")
    print(json.dumps({"bytes": len(page.encode("utf-8")), "sha256": hashlib.sha256(page.encode("utf-8")).hexdigest()}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
