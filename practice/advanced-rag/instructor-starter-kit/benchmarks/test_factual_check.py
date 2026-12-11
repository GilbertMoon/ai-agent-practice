"""
Offline check of the synthetic B2 answer validator (lesson17_extension.synthetic_factual_check).

Run as a script: python test_factual_check.py  -> exit 0 only when every case matches.
Importing this file runs nothing (pytest-safe). No model call, no DB.
"""

import sys
from pathlib import Path

BENCHMARK_DIR = Path(__file__).resolve().parent
STARTER_KIT_DIR = BENCHMARK_DIR.parent
REPO_ROOT = STARTER_KIT_DIR.parents[2]

CHAPTER_DIR = (
    REPO_ROOT
    / "book"
    / "lessons"
    / "advanced-rag"
    / "chapter02"
)

sys.path.insert(0, str(CHAPTER_DIR))

from lesson17_extension import (  # noqa: E402
    Answer,
    synthetic_factual_check,
)

CASES = [
    ("8개", True),
    ("8개입니다.", True),
    ("안전대는 8개입니다.", True),
    ("안전대 실제 수량은 8개입니다.", True),
    ("안전대의 실제 수량은 총 8개입니다.", True),
    ("근거에 따르면 안전대는 8개입니다.", True),
    ("실제 수량은 8개입니다.", True),
    ("안전대는 99개입니다.", False),
    ("안전대는 8개가 아닙니다.", False),
    ("안전대는 8개 또는 10개입니다.", False),
]


def main():

    matched = 0
    mismatched = 0

    print("\n===== ENCODING CHECK =====")

    # 이 파일이 UTF-8 로 저장되어 한글 사례가 깨지지 않았는지 확인한다
    # (cp949 등으로 저장되면 읽기 단계에서 UnicodeDecodeError 가 난다).
    source = Path(__file__).read_text(encoding="utf-8")
    assert "안전대는 8개 또는 10개입니다." in source

    print("UTF-8 ENCODING: PASS")

    print("\n===== FACTUAL CHECK =====")

    for text, expected in CASES:

        answer = Answer(
            answer=text,
            sources=["FALL-01"],
            abstained=False,
        )

        actual = synthetic_factual_check(answer)

        if expected == actual:
            matched += 1
            status = "MATCH"
        else:
            mismatched += 1
            status = "MISMATCH"

        print(
            f"Expected={expected!s:5} | "
            f"Actual={actual!s:5} | "
            f"{status:8} | "
            f"{text}"
        )

    print("\n===== FINAL SUMMARY =====")

    print("TOTAL:", len(CASES))
    print("MATCH:", matched)
    print("MISMATCH:", mismatched)

    print("MODE=FIXTURE")
    print("MODEL_API_CALLS=0")
    print("DB_WRITES=0")

    print("FACTUAL CHECK:", "PASS" if mismatched == 0 else "FAIL")

    return 0 if mismatched == 0 else 1


if __name__ == "__main__":

    raise SystemExit(main())
