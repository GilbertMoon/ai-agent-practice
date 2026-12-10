"""Explorer test suite (plan §16). Run: python -m pytest architecture/tests"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import axpaths  # noqa: E402,F401  (adds architecture/scripts to sys.path)
