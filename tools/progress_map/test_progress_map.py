"""Offline checks for the building-block map badges (stdlib only; needs git history for source_commit).

run: python -m unittest -v tools/progress_map/test_progress_map.py
"""
import hashlib
import json
import re
import struct
import subprocess
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_progress_map as pm  # noqa: E402

BLOCK = re.compile(r'<g class="block" data-block="([^"]*)"><rect x="(\d+)" y="(\d+)" width="(\d+)" height="(\d+)" rx="\d+" '
                   r'fill="(#[0-9a-f]{6})" stroke="(#[0-9a-f]{6})" stroke-width="([\d.]+)"/>'
                   r'<text x="[\d.]+" y="([\d.]+)" [^>]*fill="(#[0-9a-f]{6})"[^>]*>([^<]*)</text>'
                   r'<text x="[\d.]+" y="([\d.]+)" [^>]*fill="(#[0-9a-f]{6})"[^>]*>([^<]*)</text>'
                   r'<g class="type-badge" data-badge="([^"]*)"><rect x="(\d+)" y="(\d+)" width="(\d+)" height="(\d+)"')


class ProgressMapTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cases = {}
        for ch, cfg in pm.CONFIG["enabled_chapters"].items():
            original = subprocess.run(["git", "show", f"{cfg['source_commit']}:{cfg['source']}"], cwd=pm.ROOT,
                                      check=True, capture_output=True).stdout.decode("utf-8")
            path, svg = pm.build(ch)
            cls.cases[ch] = (original, svg, path)

    def test_enabled_chapters_01_to_10(self):
        # Standard applies to every chapter that has a map; Chapter 00 has none (not_applicable).
        self.assertEqual(list(pm.CONFIG["enabled_chapters"]), [f"chapter{n:02d}" for n in range(1, 11)])
        self.assertIn("chapter00", pm.CONFIG["not_applicable"])
        with self.assertRaises(SystemExit):
            pm.build("chapter00")

    def test_committed_svg_is_up_to_date(self):
        for ch, (_, svg, path) in self.cases.items():
            self.assertEqual(path.read_text(encoding="utf-8"), svg, f"{ch}: run build_progress_map.py")

    def test_blocks_texts_and_learning_colours_preserved(self):
        for ch, (original, svg, _) in self.cases.items():
            src = pm.BLOCK_RE.findall(original)
            got = BLOCK.findall(svg)
            self.assertEqual(len(src), 16)
            self.assertEqual(len(got), 16)
            for (sx, fill, stroke, sw, tfill, title, sfill, sub), g in zip(src, got):
                self.assertEqual((g[0], g[1], g[5], g[6], g[7], g[9], g[10], g[12], g[13]),
                                 (title, sx, fill, stroke, sw, tfill, title, sfill, sub))
            for tier in pm.TIER_RE.findall(original):
                self.assertIn(f">{tier[3]}</text>", svg)
            for t in (pm.parse(original)["header"][2], pm.parse(original)["focus"][6], pm.parse(original)["note"][1]):
                self.assertIn(pm.esc(t), svg)

    def test_badge_labels_and_geometry(self):
        d = pm.CONFIG["design"]
        for ch, (_, svg, _) in self.cases.items():
            labels = pm.badges_for(ch)
            for g in BLOCK.findall(svg):
                title, bx, by, bw, bh = g[0], int(g[1]), int(g[2]), int(g[3]), int(g[4])
                badge, px, py, pw, ph = g[14], int(g[15]), int(g[16]), int(g[17]), int(g[18])
                self.assertEqual(pm.html.unescape(badge), labels[pm.html.unescape(title)])
                self.assertGreaterEqual(px, bx + 4, title)
                self.assertLessEqual(px + pw, bx + bw - 4, title)
                self.assertGreaterEqual(pw, pm.badge_width(pm.html.unescape(badge)))
                title_top = float(g[8]) - 21 * 0.76  # Latin cap/ascender ink of a 21px bold title
                self.assertGreaterEqual(title_top - (py + ph), d["min_gaps_px"]["badge_to_title"], title)
                self.assertLessEqual(float(g[11]) + 17 * 0.25, by + bh - d["min_gaps_px"]["text_to_block_edge"], title)

    def test_required_badges(self):
        b = pm.CONFIG["badges"]
        self.assertEqual(len(b), 16)
        self.assertEqual(b["Agent"], "LangChain / LangGraph")
        self.assertEqual(b["Supabase · pgvector"], "Platform / Extension")
        self.assertEqual(b["GitHub · CI"], "Platform / Practice")
        self.assertEqual(pm.CONFIG["design"]["badge"]["font_size"], 14)

    def test_all_original_texts_kept_in_order(self):
        # Independent of the renderer's parser: every <text> of the original survives, in the same order.
        any_text = re.compile(r"<text [^>]*>([^<]*)</text>")
        badge_groups = re.compile(r'<g class="(?:type-badge|badge-legend)"[^>]*>.*?</g>')
        legend_line = re.compile(r"<text [^>]*>" + re.escape(pm.CONFIG["legend"]["text"]) + "</text>")
        for ch, (original, svg, _) in self.cases.items():
            want = any_text.findall(original)
            stripped = legend_line.sub("", badge_groups.sub("", svg))
            self.assertEqual(any_text.findall(stripped), want, ch)
            self.assertEqual(len(badge_groups.findall(svg)), 17, ch)  # 16 block badges + legend sample
            for colour in set(re.findall(r'(?:fill|stroke)="(#[0-9a-f]{6})"', original)):
                self.assertIn(colour, svg, f"{ch}: colour {colour} lost")

    def test_png_rendered_from_current_svg(self):
        manifest = json.loads((pm.HERE / "png_manifest.json").read_text(encoding="utf-8"))["chapters"]
        self.assertEqual(sorted(manifest), sorted(pm.CONFIG["enabled_chapters"]))
        for ch, m in manifest.items():
            svg = (pm.ROOT / m["svg"]).read_bytes()
            self.assertEqual(hashlib.sha256(svg).hexdigest(), m["svg_sha256"], f"{ch}: re-render the PNG and update png_manifest.json")
            png = (pm.ROOT / m["png"]).read_bytes()
            self.assertEqual(png[:8], b"\x89PNG\r\n\x1a\n")
            self.assertEqual(list(struct.unpack(">II", png[16:24])), m["png_size"], ch)

    def test_explorer_frozen_copy_is_original(self):
        frozen = pm.ROOT / "images/advanced-rag/chapter02/explorer-source/advanced_rag_ch02_00_progress_r1.svg"
        original = subprocess.run(["git", "show", "24c3784:images/advanced-rag/chapter02/advanced_rag_ch02_00_progress.svg"],
                                  cwd=pm.ROOT, check=True, capture_output=True).stdout
        self.assertEqual(frozen.read_bytes(), original)

    def test_fits_canvas(self):
        d = pm.CONFIG["design"]
        T = d["tier"]
        last_tier_bottom = T["first_y"] + 4 * T["height"] + 3 * T["gap"]
        self.assertLess(last_tier_bottom, d["focus"]["y"])
        self.assertLess(d["focus"]["y"] + d["focus"]["height"], d["legend"]["swatch_y"])
        self.assertLessEqual(d["badge_legend"]["pill_y"] + d["badge"]["height"], d["canvas"]["height"] - 8)


if __name__ == "__main__":
    unittest.main()
