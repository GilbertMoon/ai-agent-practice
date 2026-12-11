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

from lesson17_extension import (
    Answer,
    synthetic_factual_check,
)

cases = [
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

matched = 0
mismatched = 0

print("\n===== ENCODING CHECK =====")

assert cases[0][0] == "8\uac1c"

print("UTF-8 ENCODING: PASS")

print("\n===== FACTUAL CHECK =====")

for text, expected in cases:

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

print("TOTAL:", len(cases))
print("MATCH:", matched)
print("MISMATCH:", mismatched)

print("MODE=FIXTURE")
print("MODEL_API_CALLS=0")
print("DB_WRITES=0")