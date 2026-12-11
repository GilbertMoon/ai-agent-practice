"""Add neutral type badges to the Chapter 03 building-block map (Chapter 03 only).

The progress maps of all ten chapters are static SVGs (no shared generator). This script reads the
original Chapter 03 map from the commit that introduced it, so the output is deterministic and
re-running it is safe. Other chapters' maps are never read or written.

Changes made to the original:
  * a small neutral badge (white pill, grey border) in the top-right corner of each of the 16 blocks
  * block title / subtitle moved down (+13 / +12 px) so they never touch the badge
  * one legend line under the existing legend that explains what the badge means

Everything else (16 blocks, 4 tiers, learning-progress colours, header, focus bar, legend) is unchanged.

usage: python tools/build_ch03_progress_badges.py [--check]
"""
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TARGET = "images/advanced-rag/chapter03/advanced_rag_ch03_00_progress.svg"
BASE_COMMIT = "24c3784"  # docs: unify ten chapter architecture maps (original Chapter 03 map)

# Badge = technical type or the technology this course uses to implement the block.
# It is not a claim that the concept belongs exclusively to that product/framework.
BADGES = {
    "React / Vercel": "UI / Cloud",
    "FastAPI": "Framework",
    "LLM API": "OpenAI",
    "AgentOps": "Practice",
    "LangChain": "Framework",
    "Retriever": "LangChain",
    "Advanced RAG": "Technique",
    "LangGraph": "Framework",
    "Checkpoint": "LangGraph",
    "Agent": "LC / LG",
    "Harness": "Pattern",
    "Multi-Agent / MCP": "Pattern / Protocol",
    "PDF · Embedding": "Pipeline",
    "Supabase · pgvector": "DB Platform",
    "LangSmith": "Platform",
    "GitHub · CI": "Platform",
}

FONT = "Pretendard, Noto Sans KR, Malgun Gothic, sans-serif"
BADGE_FILL, BADGE_STROKE, BADGE_TEXT = "#ffffff", "#b7c0cb", "#3f4b59"
BADGE_FONT_SIZE, BADGE_H, BADGE_PAD = 11.5, 17, 8
TITLE_SHIFT, SUBTITLE_SHIFT = 13, 12

# Label advance width (px) at 600 11.5px, letter-spacing 0.2px, measured in Chromium canvas.
# Noto Sans KR is the widest of the font stack (Pretendard/Malgun Gothic are equal or narrower),
# so the pill fits whichever font the viewer has.
LABEL_WIDTH = {
    "UI / Cloud": 58.9, "Framework": 66.2, "OpenAI": 42.7, "Practice": 47.2, "LangChain": 62.0,
    "Technique": 60.3, "LangGraph": 63.9, "LC / LG": 41.3, "Pattern": 43.2, "Pattern / Protocol": 103.9,
    "Pipeline": 48.0, "DB Platform": 71.5, "Platform": 51.6,
}

BLOCK_RE = re.compile(
    r'(<rect x="(\d+)" y="(\d+)" width="246" height="80" rx="10" fill="#[0-9a-f]{6}" '
    r'stroke="#[0-9a-f]{6}" stroke-width="[\d.]+"/>)'
    r'(<text x="\d+" y=")(\d+)(" font-size="21"[^>]*>)([^<]*)(</text>)'
    r'(<text x="\d+" y=")(\d+)(" font-size="17"[^>]*>[^<]*</text>)'
)


def badge(x: int, y: int, label: str) -> str:
    w = round(LABEL_WIDTH[label] + 2 * BADGE_PAD)
    right = x + 246 - 6
    bx, by = right - w, y + 5
    return (f'<g class="type-badge" data-badge="{label}">'
            f'<rect x="{bx}" y="{by}" width="{w}" height="{BADGE_H}" rx="8.5" fill="{BADGE_FILL}" '
            f'stroke="{BADGE_STROKE}" stroke-width="1"/>'
            f'<text x="{bx + w / 2:g}" y="{by + 12.2:g}" font-size="{BADGE_FONT_SIZE}" font-weight="600" '
            f'fill="{BADGE_TEXT}" text-anchor="middle" letter-spacing="0.2">{label}</text></g>')


def transform(svg: str) -> str:
    seen = []

    def repl(m: re.Match) -> str:
        rect, x, y = m.group(1), int(m.group(2)), int(m.group(3))
        title = m.group(7)
        if title not in BADGES:
            raise SystemExit(f"unexpected block title: {title!r}")
        seen.append(title)
        t_y = int(m.group(5)) + TITLE_SHIFT
        s_y = int(m.group(10)) + SUBTITLE_SHIFT
        return (rect + m.group(4) + str(t_y) + m.group(6) + title + m.group(8)
                + m.group(9) + str(s_y) + m.group(11) + badge(x, y, BADGES[title]))

    out = BLOCK_RE.sub(repl, svg)
    if sorted(seen) != sorted(BADGES):
        raise SystemExit(f"expected 16 blocks, matched {len(seen)}: {seen}")

    legend = (f'<g class="badge-legend"><rect x="36" y="692" width="44" height="17" rx="8.5" fill="{BADGE_FILL}" '
              f'stroke="{BADGE_STROKE}" stroke-width="1"/><text x="58" y="704.5" font-size="11" font-weight="600" '
              f'fill="{BADGE_TEXT}" text-anchor="middle">Badge</text>'
              f'<text x="90" y="705" font-size="15" font-weight="400" fill="#586575" text-anchor="start">'
              f'이 과정의 구현 기술 또는 기술 유형 · 개념의 독점 소속을 뜻하지 않음 · LC = LangChain, LG = LangGraph'
              f'</text></g>')
    out = out.replace("</g></svg>", legend + "</g></svg>", 1)
    out = out.replace('aria-label="Chapter 3 architecture learning map"',
                      'aria-label="Chapter 3 architecture learning map with technology type badges"', 1)
    return out


def main() -> None:
    base = subprocess.run(["git", "show", f"{BASE_COMMIT}:{TARGET}"], cwd=ROOT, check=True,
                          capture_output=True).stdout.decode("utf-8")
    new = transform(base)
    path = ROOT / TARGET
    if "--check" in sys.argv:
        current = path.read_text(encoding="utf-8")
        if current != new:
            raise SystemExit(f"{TARGET} is out of date; run: python tools/build_ch03_progress_badges.py")
        print("OK", TARGET)
        return
    path.write_text(new, encoding="utf-8", newline="")
    print("wrote", TARGET)


if __name__ == "__main__":
    main()
