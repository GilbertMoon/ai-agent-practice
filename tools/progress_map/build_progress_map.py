"""Render the Advanced RAG building-block map with technology-type badges.

All ten chapter maps (images/advanced-rag/chapterNN/advanced_rag_chNN_00_progress.svg) share one
layout: header, 4 tiers x 4 blocks (16 building blocks), "오늘의 핵심" bar and a legend. This tool
parses a chapter's ORIGINAL map (read from git at `source_commit`, so re-running is deterministic),
keeps every text and learning-progress colour, and redraws it with the shared rules in badges.json:

  * a neutral badge in the top-right corner of every block (label from `badges`, per-chapter
    `chapter_overrides` win), pill width computed from glyph_widths.json
  * taller blocks (80 -> 92 px) so title / subtitle sit below the badge row
  * one legend line that explains what a badge means

Only chapters listed in `enabled_chapters` are ever read or written.

usage:
  python tools/progress_map/build_progress_map.py [--chapter chapter03] [--check]
  python tools/progress_map/build_progress_map.py --check-copy chapter03 PATH   # verify a byte-identical copy
"""
import html
import json
import re
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
CONFIG = json.loads((HERE / "badges.json").read_text(encoding="utf-8"))
GLYPHS = json.loads((HERE / "glyph_widths.json").read_text(encoding="utf-8"))["widths"]

# Elements of the original template (see images/advanced-rag/chapter01..10, commit 24c3784).
HEADER_RE = re.compile(r'<rect width="1280" height="108" fill="(#[0-9a-f]{6})"/>'
                       r'<text [^>]*font-size="32"[^>]*fill="(#[0-9a-f]{6})"[^>]*>([^<]*)</text>'
                       r'<text [^>]*font-size="23"[^>]*fill="(#[0-9a-f]{6})"[^>]*>([^<]*)</text>')
TIER_RE = re.compile(r'<rect x="24" y="\d+" width="1232" height="100" rx="12" fill="(#[0-9a-f]{6})" stroke="(#[0-9a-f]{6})"/>'
                     r'<text [^>]*font-size="20" font-weight="700" fill="(#[0-9a-f]{6})"[^>]*>([^<]*)</text>')
BLOCK_RE = re.compile(r'<rect x="(\d+)" y="\d+" width="246" height="80" rx="10" fill="(#[0-9a-f]{6})" '
                      r'stroke="(#[0-9a-f]{6})" stroke-width="([\d.]+)"/>'
                      r'<text [^>]*font-size="21" font-weight="700" fill="(#[0-9a-f]{6})"[^>]*>([^<]*)</text>'
                      r'<text [^>]*font-size="17" font-weight="400" fill="(#[0-9a-f]{6})"[^>]*>([^<]*)</text>')
FOCUS_RE = re.compile(r'<rect x="24" y="\d+" width="1232" height="58" rx="10" fill="(#[0-9a-f]{6})"/>'
                      r'<text x="(\d+)" [^>]*font-size="21" font-weight="700" fill="(#[0-9a-f]{6})"[^>]*>([^<]*)</text>'
                      r'<text x="(\d+)" [^>]*font-size="23" font-weight="700" fill="(#[0-9a-f]{6})"[^>]*>([^<]*)</text>')
LEGEND_RE = re.compile(r'<rect x="(\d+)" y="\d+" width="17" height="17" rx="3" fill="(#[0-9a-f]{6})"/>'
                       r'<text x="(\d+)" [^>]*font-size="17" font-weight="400" fill="(#[0-9a-f]{6})"[^>]*>([^<]*)</text>')
NOTE_RE = re.compile(r'<text x="1245" [^>]*font-size="16" font-weight="400" fill="(#[0-9a-f]{6})" text-anchor="end">([^<]*)</text>')
SVG_RE = re.compile(r'<svg [^>]*aria-label="([^"]*)"><rect width="1280" height="720" fill="(#[0-9a-f]{6})"/>')


def esc(s: str) -> str:
    return html.escape(s, quote=False)


def badge_width(label: str) -> int:
    b = CONFIG["design"]["badge"]
    adv = sum(GLYPHS.get(ch, 0.75) for ch in label) * b["font_size"] + b["letter_spacing"] * len(label)
    return round(adv + 2 * b["pad_x"] + 0.4999)


def badges_for(chapter: str) -> dict:
    return {**CONFIG["badges"], **CONFIG["chapter_overrides"].get(chapter, {})}


def parse(svg: str) -> dict:
    def one(rx, what):
        m = rx.findall(svg)
        if len(m) != 1:
            raise SystemExit(f"template mismatch: expected 1 {what}, found {len(m)}")
        return m[0]

    tiers, blocks = TIER_RE.findall(svg), BLOCK_RE.findall(svg)
    legend, svgm = LEGEND_RE.findall(svg), one(SVG_RE, "svg root")
    if len(tiers) != 4 or len(blocks) != 16 or len(legend) != 3:
        raise SystemExit(f"template mismatch: tiers={len(tiers)} blocks={len(blocks)} legend={len(legend)}")
    return {"aria": svgm[0], "bg": svgm[1], "header": one(HEADER_RE, "header"), "tiers": tiers,
            "blocks": blocks, "focus": one(FOCUS_RE, "focus bar"), "legend": legend, "note": one(NOTE_RE, "note")}


def render(model: dict, chapter: str) -> str:
    d = CONFIG["design"]
    T, B, G = d["tier"], d["block"], d["badge"]
    font = d["font_family"]
    labels = badges_for(chapter)

    def text(x, y, size, weight, fill, s, anchor="start", extra=""):
        return (f'<text x="{x:g}" y="{y:g}" font-size="{size:g}" font-weight="{weight}" fill="{fill}" '
                f'text-anchor="{anchor}"{extra}>{esc(s)}</text>')

    def pill(right, top, label, cls):
        w = badge_width(label)
        if w > G["max_width"]:
            raise SystemExit(f"badge too wide ({w}px > {G['max_width']}): {label}")
        x = right - w
        return (f'<g class="{cls}" data-badge="{esc(label)}"><rect x="{x}" y="{top}" width="{w}" height="{G["height"]}" '
                f'rx="{G["height"] / 2:g}" fill="{G["fill"]}" stroke="{G["stroke"]}" stroke-width="1"/>'
                + text(x + w / 2, top + G["height"] / 2 + G["font_size"] * 0.36, G["font_size"], G["font_weight"], G["text"],
                       label, "middle", f' letter-spacing="{G["letter_spacing"]:g}"') + "</g>"), w

    W, H = d["canvas"]["width"], d["canvas"]["height"]
    hdr = model["header"]
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" role="img" '
           f'aria-label="{esc(model["aria"])} with technology type badges">',
           f'<rect width="{W}" height="{H}" fill="{model["bg"]}"/>', f'<g font-family="{font}">',
           f'<rect width="{W}" height="108" fill="{hdr[0]}"/>', text(36, 47, 32, 700, hdr[1], hdr[2]),
           text(36, 82, 23, 400, hdr[3], hdr[4])]
    for i, (fill, stroke, lfill, label) in enumerate(model["tiers"]):
        ty = T["first_y"] + i * (T["height"] + T["gap"])
        out.append(f'<rect x="{T["x"]}" y="{ty}" width="{T["width"]}" height="{T["height"]}" rx="{T["rx"]}" fill="{fill}" stroke="{stroke}"/>')
        out.append(text(T["label_x"], ty + T["label_baseline"], 20, 700, lfill, label))
        for bx, bfill, bstroke, bsw, tfill, title, sfill, sub in model["blocks"][4 * i:4 * i + 4]:
            bx, by, cx = int(bx), ty + B["offset_y"], int(bx) + B["width"] / 2
            if title not in labels:
                raise SystemExit(f"no badge defined for block: {title}")
            out.append(f'<g class="block" data-block="{esc(title)}">'
                       f'<rect x="{bx}" y="{by}" width="{B["width"]}" height="{B["height"]}" rx="{B["rx"]}" fill="{bfill}" '
                       f'stroke="{bstroke}" stroke-width="{bsw}"/>')
            out.append(text(cx, by + B["title_baseline"], 21, 700, tfill, title, "middle"))
            out.append(text(cx, by + B["subtitle_baseline"], 17, 400, sfill, sub, "middle"))
            out.append(pill(bx + B["width"] - G["inset_right"], by + G["inset_top"], labels[title], "type-badge")[0] + "</g>")
    f, fy = model["focus"], d["focus"]
    out.append(f'<rect x="24" y="{fy["y"]}" width="1232" height="{fy["height"]}" rx="10" fill="{f[0]}"/>')
    out.append(text(int(f[1]), fy["baseline"], 21, 700, f[2], f[3]))
    out.append(text(int(f[4]), fy["baseline"], 23, 700, f[5], f[6]))
    lg = d["legend"]
    for sx, sfill, tx, tfill, label in model["legend"]:
        out.append(f'<rect x="{sx}" y="{lg["swatch_y"]}" width="17" height="17" rx="3" fill="{sfill}"/>')
        out.append(text(int(tx), lg["baseline"], 17, 400, tfill, label))
    out.append(text(1245, lg["baseline"], 16, 400, model["note"][0], model["note"][1], "end"))
    bl = d["badge_legend"]
    sample, w = pill(36 + badge_width(CONFIG["legend"]["sample"]), bl["pill_y"], CONFIG["legend"]["sample"], "badge-legend")
    out.append(sample)
    out.append(text(36 + w + bl["text_x_gap"], bl["baseline"], bl["text_size"], 400, bl["text_fill"], CONFIG["legend"]["text"]))
    out.append("</g></svg>")
    return "".join(out)


def build(chapter: str) -> tuple[Path, str]:
    cfg = CONFIG["enabled_chapters"].get(chapter)
    if not cfg:
        raise SystemExit(f"{chapter} is not enabled in badges.json (enabled: {', '.join(CONFIG['enabled_chapters'])})")
    original = subprocess.run(["git", "show", f"{cfg['source_commit']}:{cfg['source']}"], cwd=ROOT, check=True,
                              capture_output=True).stdout.decode("utf-8")
    return ROOT / cfg["source"], render(parse(original), chapter)


def main(argv: list[str]) -> int:
    if "--check-copy" in argv:
        i = argv.index("--check-copy")
        chapter, copy = argv[i + 1], Path(argv[i + 2])
        _, svg = build(chapter)
        ok = copy.is_file() and copy.read_text(encoding="utf-8") == svg
        print(("COPY_UP_TO_DATE " if ok else "COPY_STALE ") + str(copy))
        return 0 if ok else 1
    chapters = [argv[argv.index("--chapter") + 1]] if "--chapter" in argv else list(CONFIG["enabled_chapters"])
    stale = []
    for ch in chapters:
        path, svg = build(ch)
        if "--check" in argv:
            if not path.is_file() or path.read_text(encoding="utf-8") != svg:
                stale.append(ch)
            continue
        path.write_text(svg, encoding="utf-8", newline="\n")
        print("wrote", path.relative_to(ROOT).as_posix())
    if "--check" in argv:
        print("PROGRESS_MAP_STALE: " + ", ".join(stale) if stale else "PROGRESS_MAP_UP_TO_DATE " + ", ".join(chapters))
        return 1 if stale else 0
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
