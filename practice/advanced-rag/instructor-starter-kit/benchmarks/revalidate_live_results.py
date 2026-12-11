"""
Chapter 02 - Lesson 17.5
Offline revalidation of recorded LIVE responses.

- No external API calls
- No DB writes
- Preserve original benchmark report
"""

import sys
import json
import argparse

from pathlib import Path


# ==================================================
# 1. 실행 경로 설정
# ==================================================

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


# ==================================================
# 2. 기존 검증기 재사용
# ==================================================

from lesson17_extension import (
    Answer,
    EVIDENCE,
    validate_sources,
    synthetic_factual_check,
)


# ==================================================
# 3. 저장된 응답 재검증
# ==================================================

def main():

    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--report",
        required=True,
    )

    args = parser.parse_args()

    report_path = Path(args.report).resolve()

    report = json.loads(
        report_path.read_text(encoding="utf-8")
    )

    if report.get("evidence") != EVIDENCE:
        print("EVIDENCE MISMATCH: HOLD")
        return 2

    records = []

    for row in report["warmup"]:
        records.append(("WARMUP", row))

    for rows in report["measurements"].values():
        for row in rows:
            records.append(("MEASUREMENT", row))

    total = 0
    passed = 0
    failed = 0
    unavailable = 0
    recovered = 0
    regressed = 0

    details = []

    print("\n===== OFFLINE REVALIDATION =====")

    print("MODEL:", report["model"])
    print("ORIGINAL_REPORT:", report_path)

    for phase, row in records:

        method = row["method"]
        round_number = row.get("round", 0)

        for response in row["response_details"]:

            total += 1

            old_status = response["status"]

            model_response = response.get(
                "model_response"
            )

            new_status = "NOT_VERIFIED"
            error_type = None

            if model_response is None:

                unavailable += 1
                new_status = "NO_RESPONSE"

            else:

                try:

                    answer = Answer.model_validate(
                        model_response
                    )

                    answer = validate_sources(
                        answer,
                        EVIDENCE,
                    )

                    factual_result = (
                        synthetic_factual_check(answer)
                    )

                    if not factual_result:
                        raise ValueError(
                            "Factual validation failed"
                        )

                    new_status = "PASS"
                    passed += 1

                except Exception as error:

                    new_status = "FAIL"
                    error_type = type(error).__name__

                    failed += 1

            if (
                old_status == "FAIL"
                and new_status == "PASS"
            ):

                recovered += 1

            if (
                old_status == "PASS"
                and new_status != "PASS"
            ):

                regressed += 1

            detail = {

                "phase": phase,

                "method": method,

                "round": round_number,

                "response_index": response[
                    "response_index"
                ],

                "old_status": old_status,

                "new_status": new_status,

                "model_response": model_response,

                "original_failed_stage": response.get(
                    "failed_stage"
                ),

                "original_error_type": response.get(
                    "error_type"
                ),

                "new_error_type": error_type,
            }

            details.append(detail)

            print(
                f"{phase:12} | "
                f"{method:6} | "
                f"ROUND={round_number} | "
                f"OLD={old_status:4} | "
                f"NEW={new_status}"
            )

            if model_response is not None:

                print(
                    "ANSWER:",
                    model_response["answer"],
                )

            if new_status == "NO_RESPONSE":

                print(
                    "ORIGINAL_ERROR:",
                    response.get("error_type"),
                )

    # ==============================================
    # 4. 최종 결과 집계
    # ==============================================

    print("\n===== FINAL SUMMARY =====")

    print("TOTAL_REQUESTS:", total)
    print("AVAILABLE_RESPONSES:", total - unavailable)
    print("VALIDATION_PASS:", passed)
    print("VALIDATION_FAIL:", failed)
    print("NO_RESPONSE:", unavailable)
    print("RECOVERED:", recovered)
    print("REGRESSED:", regressed)

    validator_pass = (

        total == 24

        and passed == 21

        and failed == 0

        and unavailable == 3

        and recovered == 5

        and regressed == 0
    )

    validator_status = (
        "PASS" if validator_pass else "FAIL"
    )

    summary = {

        "mode": "OFFLINE_REVALIDATION",

        "source_report": str(report_path),

        "model": report["model"],

        "total_requests": total,

        "available_responses": (
            total - unavailable
        ),

        "validation_pass": passed,

        "validation_fail": failed,

        "no_response": unavailable,

        "recovered": recovered,

        "regressed": regressed,

        "model_api_calls": 0,

        "db_writes": 0,

        "validator_status": validator_status,

        "async_status": (
            "HOLD" if unavailable else "NOT_VERIFIED"
        ),

        "details": details,
    }

    # ==============================================
    # 5. 재검증 결과 별도 저장
    # ==============================================

    result_path = report_path.with_name(
        report_path.stem
        + "_revalidated.json"
    )

    result_path.write_text(

        json.dumps(
            summary,
            ensure_ascii=False,
            indent=2,
        ),

        encoding="utf-8",
    )

    print("\nMODEL_API_CALLS: 0")
    print("DB_WRITES: 0")

    print("RESULT_FILE:", result_path)

    print(
        "VALIDATOR_REVALIDATION:",
        validator_status,
    )

    print(
        "ASYNC_RUNTIME:",
        "HOLD" if unavailable else "NOT_VERIFIED",
    )

    return 0 if validator_pass else 1


if __name__ == "__main__":

    raise SystemExit(main())