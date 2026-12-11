"""Paths and helpers shared by the Explorer tests."""
import json
import sys
from pathlib import Path

ARCH = Path(__file__).resolve().parents[1]
ROOT = ARCH.parent
if str(ARCH / "scripts") not in sys.path:
    sys.path.insert(0, str(ARCH / "scripts"))
VIEWPORTS = {"2560x1440": (2560, 1440), "1920x1080": (1920, 1080), "1366x768": (1366, 768), "narrow-390x844": (390, 844)}


def load(p):
    return json.loads(Path(p).read_text(encoding="utf-8"))
