"""
Chapter 02 - Lesson 17.5
LIVE Model Performance Benchmark v3

Features:
- invoke / batch / async
- Persistent asyncio event loop
- Structured output validation
- Source validation
- Synthetic factual validation
- Detailed error evidence
- Token usage
- JSON report
- Explicit LIVE approval

No database writes.
"""

import sys
import os
import re
import asyncio
import json
import argparse

from pathlib import Path
from time import perf_counter
from statistics import median
from datetime import datetime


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

ENV_FILE = STARTER_KIT_DIR / ".env"

sys.path.insert(0, str(CHAPTER_DIR))


# ==================================================
# 2. 기존 Chapter 02 실습 코드 재사용
# ==================================================

from lesson17_extension import (
    PROMPT,
    Answer,
    QUESTION,
    EVIDENCE,
    payload,
    preflight,
    validate_sources,
    synthetic_factual_check,
)

from langchain_openai import ChatOpenAI
from langsmith import tracing_context


# ==================================================
# 3. 성능 측정 설정
# ==================================================

BENCHMARK_VERSION = "3.0"

N = 2
REPEAT = 3

MAX_CONCURRENCY = 2
TIMEOUT = 20
MAX_TOKENS = 400

METHOD_COUNT = 3

MAX_MODEL_CALLS = (
    N * (REPEAT + 1) * METHOD_COUNT
)


# ==================================================
# 4. 안전한 오류 메시지
# ==================================================

def safe_error_message(error):

    # 네트워크 오류 메시지에는 민감한 정보가
    # 포함될 수 있으므로 원문 전체를 저장하지 않는다.

    message = str(error).lower()

    known_errors = (
        (
            "event loop is closed",
            "Event loop is closed",
        ),
        (
            "different event loop",
            "Bound to a different event loop",
        ),
        (
            "different loop",
            "Bound to a different event loop",
        ),
        (
            "already running",
            "Event loop already running",
        ),
        (
            "timeout",
            "Request timeout",
        ),
        (
            "rate limit",
            "Rate limit encountered",
        ),
        (
            "parsing error",
            "Structured output parsing error",
        ),
        (
            "parsed response is missing",
            "Parsed response is missing",
        ),
        (
            "unknown evidence id",
            "Unknown evidence ID",
        ),
        (
            "synthetic factual check failed",
            "Synthetic factual check failed",
        ),
    )

    for pattern, description in known_errors:

        if pattern in message:

            return description

    return "Details withheld for safety"


# ==================================================
# 5. 응답 상세 검증
# ==================================================

def inspect(results):

    errors = 0
    input_tokens = 0
    output_tokens = 0
    usage_missing = 0

    response_details = []

    for idx, r in enumerate(results, start=1):

        print(f"\n--- RESPONSE {idx} ---")

        detail = {

            "response_index": idx,

            "api_status": "NOT_VERIFIED",

            "structured_output": "NOT_VERIFIED",

            "source_validation": "NOT_VERIFIED",

            "factual_validation": "NOT_VERIFIED",

            "usage": None,

            "model_response": None,

            "raw_response": None,

            "failed_stage": None,

            "error_type": None,

            "error_message": None,

            "status": "FAIL",
        }

        # ------------------------------------------
        # 5-1. API 호출 오류 검증
        # ------------------------------------------

        if isinstance(r, Exception):

            errors += 1
            usage_missing += 1

            detail["api_status"] = "FAIL"
            detail["failed_stage"] = "API_CALL"

            detail["error_type"] = (
                type(r).__name__
            )

            detail["error_message"] = (
                safe_error_message(r)
            )

            print(
                "API_ERROR:",
                detail["error_type"],
            )

            print(
                "ERROR_MESSAGE:",
                detail["error_message"],
            )

            print("RESPONSE_VALIDATION: FAIL")

            response_details.append(detail)

            continue

        if not isinstance(r, dict):

            errors += 1
            usage_missing += 1

            detail["failed_stage"] = (
                "RESPONSE_CONTRACT"
            )

            detail["error_type"] = "TypeError"

            detail["error_message"] = (
                "Unexpected response type"
            )

            print("RESPONSE_CONTRACT: FAIL")

            response_details.append(detail)

            continue

        detail["api_status"] = "PASS"

        print("API_CALL: PASS")

        # ------------------------------------------
        # 5-2. 원시 모델 응답 기록
        # ------------------------------------------

        raw = r.get("raw")

        if raw is not None:

            raw_content = getattr(
                raw,
                "content",
                None,
            )

            detail["raw_response"] = raw_content

            print(
                "RAW_RESPONSE:",
                json.dumps(
                    raw_content,
                    ensure_ascii=False,
                    default=str,
                ),
            )

        # ------------------------------------------
        # 5-3. 실제 토큰 사용량 확인
        # ------------------------------------------

        usage = getattr(
            raw,
            "usage_metadata",
            None,
        )

        if (
            usage is not None
            and "input_tokens" in usage
            and "output_tokens" in usage
        ):

            input_tokens += usage["input_tokens"]

            output_tokens += usage["output_tokens"]

            detail["usage"] = dict(usage)

            print(
                "TOKEN_USAGE:",
                json.dumps(
                    usage,
                    ensure_ascii=False,
                ),
            )

        else:

            usage_missing += 1

            print("TOKEN_USAGE: NOT_AVAILABLE")

        # ------------------------------------------
        # 5-4. 구조화 출력 검증
        # ------------------------------------------

        stage = "STRUCTURED_OUTPUT"

        try:

            if r.get("parsing_error") is not None:

                parsing_error = r["parsing_error"]

                detail["parsing_error_type"] = (
                    type(parsing_error).__name__
                )

                print(
                    "PARSING_ERROR_TYPE:",
                    detail["parsing_error_type"],
                )

                raise ValueError("Parsing error")

            if r.get("parsed") is None:

                raise ValueError(
                    "Parsed response is missing"
                )

            answer = Answer.model_validate(
                r["parsed"]
            )

            detail["model_response"] = (
                answer.model_dump(mode="json")
            )

            detail["structured_output"] = "PASS"

            print(
                "MODEL_RESPONSE:",
                answer.model_dump_json(),
            )

            print("STRUCTURED_OUTPUT: PASS")

            # --------------------------------------
            # 5-5. 출처 검증
            # --------------------------------------

            stage = "SOURCE_VALIDATION"

            answer = validate_sources(
                answer,
                EVIDENCE,
            )

            detail["source_validation"] = "PASS"

            print("SOURCE_VALIDATION: PASS")

            # --------------------------------------
            # 5-6. 개선된 정답 검증기 재사용
            # --------------------------------------

            stage = "FACTUAL_VALIDATION"

            factual_result = (
                synthetic_factual_check(answer)
            )

            detail["factual_validation"] = (
                "PASS" if factual_result else "FAIL"
            )

            print(
                "FACTUAL_VALIDATION:",
                factual_result,
            )

            if not factual_result:

                raise ValueError(
                    "Synthetic factual check failed"
                )

            detail["status"] = "PASS"

            print("RESPONSE_VALIDATION: PASS")

        except Exception as error:

            errors += 1

            detail["failed_stage"] = stage

            detail["error_type"] = (
                type(error).__name__
            )

            detail["error_message"] = (
                safe_error_message(error)
            )

            if stage == "STRUCTURED_OUTPUT":

                detail["structured_output"] = "FAIL"

            elif stage == "SOURCE_VALIDATION":

                detail["source_validation"] = "FAIL"

            elif stage == "FACTUAL_VALIDATION":

                detail["factual_validation"] = "FAIL"

            print(
                "FAILED_STAGE:",
                stage,
            )

            print(
                "ERROR_TYPE:",
                detail["error_type"],
            )

            print(
                "ERROR_MESSAGE:",
                detail["error_message"],
            )

            print("RESPONSE_VALIDATION: FAIL")

        response_details.append(detail)

    return (
        errors,
        input_tokens,
        output_tokens,
        usage_missing,
        response_details,
    )


# ==================================================
# 6. 전체 토큰 사용량 집계
# ==================================================

def calculate_total_usage(
    warmup_records,
    records,
):

    measured_records = [

        row

        for rows in records.values()

        for row in rows
    ]

    warmup_input = sum(
        r["input_tokens"]
        for r in warmup_records
    )

    warmup_output = sum(
        r["output_tokens"]
        for r in warmup_records
    )

    measured_input = sum(
        r["input_tokens"]
        for r in measured_records
    )

    measured_output = sum(
        r["output_tokens"]
        for r in measured_records
    )

    all_records = (
        warmup_records + measured_records
    )

    return {

        "warmup_input_tokens": warmup_input,

        "warmup_output_tokens": warmup_output,

        "measured_input_tokens": measured_input,

        "measured_output_tokens": measured_output,

        "total_input_tokens": (
            warmup_input + measured_input
        ),

        "total_output_tokens": (
            warmup_output + measured_output
        ),

        "total_tokens": (
            warmup_input
            + warmup_output
            + measured_input
            + measured_output
        ),

        "usage_missing": sum(
            r["usage_missing"]
            for r in all_records
        ),
    }


# ==================================================
# 7. 측정 결과 저장
# ==================================================

def save_report(
    warmup_records,
    records,
    summary,
    status,
    async_loop_ids,
    stop_reason=None,
):

    total_usage = calculate_total_usage(
        warmup_records,
        records,
    )

    recorded_requests = sum(

        len(row["response_details"])

        for row in warmup_records

    ) + sum(

        len(row["response_details"])

        for rows in records.values()

        for row in rows
    )

    loop_count = len(set(async_loop_ids))

    report = {

        "benchmark_version": BENCHMARK_VERSION,

        "timestamp": (
            datetime.now()
            .astimezone()
            .isoformat()
        ),

        "mode": "LIVE",

        "model": os.environ.get(
            "CHAT_MODEL",
            "UNKNOWN",
        ),

        "workload": N,

        "repeat": REPEAT,

        "max_concurrency": MAX_CONCURRENCY,

        "timeout_seconds": TIMEOUT,

        "max_output_tokens": MAX_TOKENS,

        "max_model_calls": MAX_MODEL_CALLS,

        "recorded_requests": recorded_requests,

        "tracing": False,

        "async_strategy": "asyncio.Runner",

        "async_loop_ids": async_loop_ids,

        "async_loop_count": loop_count,

        "async_loop_reuse_verified": (
            len(async_loop_ids) == REPEAT + 1
            and loop_count == 1
        ),

        "question": QUESTION,

        "evidence": EVIDENCE,

        "warmup": warmup_records,

        "measurements": records,

        "summary": summary,

        "total_usage": total_usage,

        "cost": "NOT_CALCULATED",

        "status": status,

        "stop_reason": stop_reason,
    }

    result_file = BENCHMARK_DIR / (

        "live_benchmark_v3_result_"

        + datetime.now().strftime(
            "%Y%m%d_%H%M%S_%f"
        )

        + ".json"
    )

    result_file.write_text(

        json.dumps(
            report,
            ensure_ascii=False,
            indent=2,
            default=str,
        ),

        encoding="utf-8",
    )

    print("\n===== TOTAL TOKEN USAGE =====")

    print(
        json.dumps(
            total_usage,
            indent=2,
        )
    )

    print("\n===== ASYNC LOOP VALIDATION =====")

    print(
        "ASYNC_LOOP_IDS:",
        async_loop_ids,
    )

    print(
        "ASYNC_LOOP_COUNT:",
        loop_count,
    )

    print(
        "ASYNC_LOOP_REUSE:",
        (
            "PASS"
            if report["async_loop_reuse_verified"]
            else "NOT_VERIFIED"
        ),
    )

    print(
        "\nRECORDED_REQUESTS:",
        recorded_requests,
    )

    print(
        "RESULT_FILE:",
        result_file,
    )

    if stop_reason:

        print(
            "STOP_REASON:",
            stop_reason,
        )

    print(
        "\nLIVE BENCHMARK:",
        status,
    )

    return result_file


# ==================================================
# 8. 오프라인 이벤트 루프 자체 검증
# ==================================================

def test_async_runner():

    loop_ids = []

    async def sample():

        loop_id = id(
            asyncio.get_running_loop()
        )

        loop_ids.append(loop_id)

        await asyncio.sleep(0)

        return "PASS"

    print("\n===== OFFLINE ASYNC RUNNER TEST =====")

    with asyncio.Runner() as runner:

        for idx in range(REPEAT + 1):

            result = runner.run(sample())

            print(
                f"RUN={idx + 1}",
                f"LOOP_ID={loop_ids[-1]}",
                f"RESULT={result}",
            )

    loop_count = len(set(loop_ids))

    passed = (

        len(loop_ids) == REPEAT + 1

        and loop_count == 1
    )

    print("ASYNC_LOOP_COUNT:", loop_count)

    print(
        "ASYNC_RUNNER_TEST:",
        "PASS" if passed else "FAIL",
    )

    print("MODEL_API_CALLS: 0")
    print("DB_WRITES: 0")

    return 0 if passed else 1


# ==================================================
# 9. LIVE Benchmark 실행
# ==================================================

def main():

    parser = argparse.ArgumentParser()

    parser.add_argument(

        "--approved",

        action="store_true",

        help="Explicit approval for LIVE model calls",
    )

    parser.add_argument(

        "--test-async",

        action="store_true",

        help="Offline asyncio.Runner lifecycle test",
    )

    args = parser.parse_args()

    # ----------------------------------------------
    # 9-1. 오프라인 이벤트 루프 테스트
    # ----------------------------------------------

    if args.test_async:

        return test_async_runner()

    # ----------------------------------------------
    # 9-2. LIVE 승인 확인
    # ----------------------------------------------

    if not args.approved:

        print("LIVE HOLD: approval required")

        return 2

    # ----------------------------------------------
    # 9-3. LIVE 환경 사전 점검
    # ----------------------------------------------

    # 모델 답변의 비 cp949 문자(예: em dash)로 콘솔 출력이 중단되어
    # 유료 실행 결과를 잃지 않도록 인코딩 불가 문자는 이스케이프한다.
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="backslashreplace")

    if not preflight(str(ENV_FILE)):

        print("PREFLIGHT HOLD")

        return 2

    # ----------------------------------------------
    # 9-4. 실제 모델 연결
    # ----------------------------------------------

    model = ChatOpenAI(

        model=os.environ["CHAT_MODEL"],

        api_key=os.environ["OPENAI_API_KEY"],

        base_url="https://api.openai.com/v1",

        max_retries=0,

        timeout=TIMEOUT,

        max_tokens=MAX_TOKENS,
    )

    # ----------------------------------------------
    # 9-5. LCEL Chain 구성
    # ----------------------------------------------

    chain = PROMPT | model.with_structured_output(

        Answer,

        method="json_schema",

        strict=True,

        include_raw=True,
    )

    inputs = [

        payload(
            QUESTION,
            EVIDENCE,
        )

        for _ in range(N)
    ]

    summary = []

    warmup_records = []

    records = {

        "invoke": [],

        "batch": [],

        "async": [],
    }

    async_loop_ids = []

    stop_reason = None

    # ----------------------------------------------
    # 9-6. invoke
    # ----------------------------------------------

    def safe_invoke(x):

        try:

            return chain.invoke(x)

        except Exception as error:

            return error

    # ----------------------------------------------
    # 9-7. async
    # ----------------------------------------------

    async def async_run():

        current_loop = asyncio.get_running_loop()

        loop_id = id(current_loop)

        async_loop_ids.append(loop_id)

        print(
            "ASYNC_LOOP_ID:",
            loop_id,
        )

        semaphore = asyncio.Semaphore(
            MAX_CONCURRENCY
        )

        async def run_one(x):

            async with semaphore:

                return await chain.ainvoke(x)

        return await asyncio.gather(

            *(
                run_one(x)
                for x in inputs
            ),

            return_exceptions=True,
        )

    # ----------------------------------------------
    # 9-8. 실행 조건 출력
    # ----------------------------------------------

    # 실행 중 예외(예: 콘솔 인코딩 오류)가 나도 부분 결과를 저장하고
    # HTTP 클라이언트를 닫는다.
    try:

        print("\n===== LIVE BENCHMARK V3 =====")

        print("VERSION:", BENCHMARK_VERSION)

        print("MODEL:", os.environ["CHAT_MODEL"])

        print("WORKLOAD:", N)

        print("REPEAT:", REPEAT)

        print("MAX_CONCURRENCY:", MAX_CONCURRENCY)

        print("MAX_MODEL_CALLS:", MAX_MODEL_CALLS)

        print("TIMEOUT_SECONDS:", TIMEOUT)

        print("MAX_OUTPUT_TOKENS:", MAX_TOKENS)

        print("ASYNC_STRATEGY: asyncio.Runner")

        print("TRACING: OFF")

        print("QUESTION:", QUESTION)

        print(
            "EVIDENCE:",
            json.dumps(
                EVIDENCE,
                ensure_ascii=False,
            ),
        )

        # ==============================================
        # 10. 단일 asyncio Runner 생성
        # ==============================================

        with tracing_context(enabled=False):

            with asyncio.Runner() as runner:

                print(
                    "RUNNER_CREATED:",
                    id(runner.get_loop()),
                )

                # --------------------------------------
                # 실행 방식 정의
                # --------------------------------------

                methods = {

                    "invoke": lambda: [

                        safe_invoke(x)

                        for x in inputs
                    ],

                    "batch": lambda: chain.batch(

                        inputs,

                        config={
                            "max_concurrency":
                                MAX_CONCURRENCY
                        },

                        return_exceptions=True,
                    ),

                    "async": lambda: runner.run(
                        async_run()
                    ),
                }

                # --------------------------------------
                # 개별 측정 공통 함수
                # --------------------------------------

                def run_measurement(
                    name,
                    fn,
                    round_number=None,
                ):

                    start = perf_counter()

                    try:

                        results = fn()

                    except Exception as error:

                        # 외부 호출 여부가 불명확하므로
                        # 추가 재시도를 수행하지 않는다.

                        results = [
                            error for _ in range(N)
                        ]

                    elapsed = (
                        perf_counter() - start
                    ) * 1000

                    (
                        errors,
                        it,
                        ot,
                        missing,
                        response_details,

                    ) = inspect(results)

                    row = {

                        "method": name,

                        "total_ms": round(
                            elapsed,
                            2,
                        ),

                        "throughput": round(

                            (N - errors)
                            / max(
                                elapsed / 1000,
                                0.000001,
                            ),

                            3,
                        ),

                        "errors": errors,

                        "input_tokens": it,

                        "output_tokens": ot,

                        "total_tokens": it + ot,

                        "usage_missing": missing,

                        "response_details": (
                            response_details
                        ),
                    }

                    if round_number is not None:

                        row["round"] = round_number

                    return row

                # ======================================
                # 11. WARMUP
                # ======================================

                print("\n===== WARMUP =====")

                for name, fn in methods.items():

                    print(
                        f"\n===== WARMUP: {name} ====="
                    )

                    row = run_measurement(
                        name,
                        fn,
                    )

                    warmup_records.append(row)

                    print(
                        "\nWARMUP_SUMMARY:",
                        json.dumps(
                            row,
                            ensure_ascii=False,
                            default=str,
                        ),
                    )

                    if (
                        row["errors"]
                        or row["usage_missing"]
                    ):

                        stop_reason = (
                            f"WARMUP_FAILED_{name}"
                        )

                        print(
                            "WARMUP FAIL: benchmark stopped"
                        )

                        break

                # ======================================
                # 12. 반복 성능 측정
                # ======================================

                if stop_reason is None:

                    print("\nWARMUP: PASS")

                    print("\n===== MEASUREMENT =====")

                    for i in range(REPEAT):

                        # 실행 순서 편향 완화

                        names = list(methods)

                        names = (
                            names[i:] + names[:i]
                        )

                        for name in names:

                            print(

                                f"\n===== ROUND {i + 1}: "

                                f"{name} ====="
                            )

                            row = run_measurement(

                                name,

                                methods[name],

                                round_number=i + 1,
                            )

                            records[name].append(row)

                            print(

                                "\nMEASUREMENT_SUMMARY:",

                                json.dumps(
                                    row,
                                    ensure_ascii=False,
                                    default=str,
                                ),
                            )

                # --------------------------------------
                # Runner 종료 전 확인
                # --------------------------------------

                print(
                    "\nRUNNER_FINAL_LOOP_ID:",
                    id(runner.get_loop()),
                )

                print(
                    "ASYNC_LOOP_IDS:",
                    async_loop_ids,
                )

                # --------------------------------------
                # 비동기 HTTP 클라이언트 정리
                # --------------------------------------

                async def close_async_client():

                    client = getattr(
                        model,
                        "root_async_client",
                        None,
                    )

                    if client is not None:

                        try:

                            await client.close()

                            print(
                                "ASYNC_CLIENT_CLOSE: PASS"
                            )

                        except Exception as error:

                            print(

                                "ASYNC_CLIENT_CLOSE:",

                                type(error).__name__,
                            )

                    else:

                        print(
                            "ASYNC_CLIENT_CLOSE: NOT_AVAILABLE"
                        )

                runner.run(
                    close_async_client()
                )

            print("RUNNER_CLOSED: PASS")

    except Exception as error:

        print("UNEXPECTED_ERROR:", type(error).__name__)

        # 이미 기록된 실패 원인(예: WARMUP_FAILED_*)은 덮어쓰지 않고 뒤에 덧붙인다.
        stop_reason = (
            (stop_reason + "+" if stop_reason else "")
            + "UNEXPECTED_ERROR_"
            + type(error).__name__
        )

    finally:

        # ----------------------------------------------
        # 동기 HTTP 클라이언트 정리
        # ----------------------------------------------

        sync_client = getattr(
            model,
            "root_client",
            None,
        )

        if sync_client is not None:

            try:

                sync_client.close()

                print("SYNC_CLIENT_CLOSE: PASS")

            except Exception as error:

                print(
                    "SYNC_CLIENT_CLOSE:",
                    type(error).__name__,
                )

    # ==============================================
    # 13. 워밍업 실패 결과 저장
    # ==============================================

    if stop_reason is not None:

        save_report(

            warmup_records,

            records,

            summary,

            status="FAIL",

            async_loop_ids=async_loop_ids,

            stop_reason=stop_reason,
        )

        return 1

    # ==============================================
    # 14. 실행 방식별 통계 계산
    # ==============================================

    for name, rows in records.items():

        if not rows:

            continue

        summary.append({

            "method": name,

            "median_ms": round(

                median(

                    r["total_ms"]

                    for r in rows
                ),

                2,
            ),

            "median_throughput": round(

                median(

                    r["throughput"]

                    for r in rows
                ),

                3,
            ),

            "error_rate_pct": round(

                sum(

                    r["errors"]

                    for r in rows
                )

                / (N * len(rows))

                * 100,

                2,
            ),

            "input_tokens": sum(

                r["input_tokens"]

                for r in rows
            ),

            "output_tokens": sum(

                r["output_tokens"]

                for r in rows
            ),

            "total_tokens": sum(

                r["total_tokens"]

                for r in rows
            ),

            "usage_missing": sum(

                r["usage_missing"]

                for r in rows
            ),

            "completed_rounds": len(rows),
        })

    # ==============================================
    # 15. 최종 측정 결과 출력
    # ==============================================

    print("\n===== FINAL SUMMARY =====")

    for row in summary:

        print(
            json.dumps(
                row,
                ensure_ascii=False,
            )
        )

    # ==============================================
    # 16. 이벤트 루프 재사용 검증
    # ==============================================

    async_loop_pass = (

        len(async_loop_ids) == REPEAT + 1

        and len(set(async_loop_ids)) == 1
    )

    print(
        "\nASYNC_LOOP_VALIDATION:",
        "PASS" if async_loop_pass else "FAIL",
    )

    # ==============================================
    # 17. 최종 PASS / FAIL 검증
    # ==============================================

    passed = (

        async_loop_pass

        and len(summary) == METHOD_COUNT

        and len(warmup_records) == METHOD_COUNT

        and all(

            r["error_rate_pct"] == 0

            and r["usage_missing"] == 0

            and r["completed_rounds"] == REPEAT

            for r in summary
        )

        and all(

            r["errors"] == 0

            and r["usage_missing"] == 0

            for r in warmup_records
        )

        and all(

            len(row["response_details"]) == N

            for rows in records.values()

            for row in rows
        )
    )

    status = "PASS" if passed else "FAIL"

    # ==============================================
    # 18. 최종 결과 파일 저장
    # ==============================================

    save_report(

        warmup_records,

        records,

        summary,

        status=status,

        async_loop_ids=async_loop_ids,

        stop_reason=(

            None

            if passed

            else "MEASUREMENT_VALIDATION_FAILED"
        ),
    )

    return 0 if passed else 1


# ==================================================
# 19. 프로그램 진입점
# ==================================================

if __name__ == "__main__":

    raise SystemExit(main())