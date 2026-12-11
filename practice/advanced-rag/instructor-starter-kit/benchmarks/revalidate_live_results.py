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

    # 기본값은 원본 옆 <원본>_revalidated.json 이다. 커밋된 results/ 파일을
    # 덮어쓰지 않으려면 --out 으로 로컬 경로를 지정한다.
    parser.add_argument(
        "--out",
        default=None,
    )

    args = parser.parse_args()

    # 기록된 답변에 cp949 로 표현할 수 없는 문자가 있어도 중단되지 않게 한다.
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="backslashreplace")

    report_path = Path(args.report).resolve()

    report = json.loads(
        report_path.read_text(encoding="utf-8")
    )

    if report.get("evidence") != EVIDENCE:
        print("EVIDENCE MISMATCH: HOLD")
        return 2

    # 이 스크립트는 live_benchmark 보고서(measurements: 방식별 dict) 전용이다.
    # stream 보고서(measurements: list)는 지원하지 않는다.
    if not isinstance(report.get("measurements"), dict):
        print("UNSUPPORTED_REPORT: HOLD (live_benchmark report expected)")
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

            if (
                model_response is None
                and response.get("failed_stage") == "API_CALL"
            ):

                # 모델 응답 자체가 없던 호출(예: async RuntimeError)
                unavailable += 1
                new_status = "NO_RESPONSE"

            elif model_response is None:

                # 응답은 왔지만 구조화 출력 등에서 실패해 답변이 없는 경우:
                # 재검증할 수 없으므로 실패로 센다(NO_RESPONSE 로 숨기지 않음).
                new_status = "FAIL"
                error_type = "MissingModelResponse"
                failed += 1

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
                    model_response.get("answer"),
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

    # Any report, not only the 2026-12-11 11:30 run: every recorded model
    # response must pass the current validator and none may regress.
    # Requests without a response (e.g. the async RuntimeError) cannot be
    # revalidated; they are counted as NO_RESPONSE and keep ASYNC_RUNTIME HOLD.
    # (For live_benchmark_result_20261211_113050_287067.json the counts are
    # 24 total / 21 pass / 0 fail / 3 no response / 5 recovered / 0 regressed.)
    validator_pass = (

        total > 0

        and passed == total - unavailable

        and failed == 0

        and regressed == 0
    )

    validator_status = (
        "PASS" if validator_pass else "FAIL"
    )

    summary = {

        "mode": "OFFLINE_REVALIDATION",

        "source_report": report_path.name,  # file name only: no local path in shared output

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

    result_path = (
        Path(args.out).resolve()
        if args.out
        else report_path.with_name(
            report_path.stem
            + "_revalidated.json"
        )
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