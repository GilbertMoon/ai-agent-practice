"""
Chapter 02 - Lesson 17.5
LIVE Streaming Benchmark

- First non-empty text chunk latency
- Total streaming latency
- Structured output validation
- Source and factual validation
- Actual token usage
- JSON evidence report

External calls require explicit approval.
"""

import sys
import os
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
# 2. 기존 실습 코드 재사용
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
# 3. 측정 설정
# ==================================================

WARMUP = 1
REPEAT = 3

TIMEOUT = 20
MAX_TOKENS = 400

MAX_MODEL_CALLS = WARMUP + REPEAT


# ==================================================
# 4. 실제 Streaming 측정
# ==================================================

def measure_stream(chain, phase, round_number):

    first_content_ms = None

    chunk_count = 0
    total_chunk_count = 0

    combined = None
    parts = []

    row = {
        "phase": phase,
        "round": round_number,
        "first_content_ms": None,
        "total_ms": None,
        "chunk_count": 0,
        "total_chunk_count": 0,
        "input_tokens": None,
        "output_tokens": None,
        "total_tokens": None,
        "usage": None,
        "model_response": None,
        "structured_output": "NOT_VERIFIED",
        "source_validation": "NOT_VERIFIED",
        "factual_validation": "NOT_VERIFIED",
        "failed_stage": None,
        "error_type": None,
        "status": "FAIL",
    }

    data = payload(
        QUESTION,
        EVIDENCE,
    )

    print(
        f"\n===== {phase} "
        f"ROUND {round_number} ====="
    )

    stage = "STREAM_CALL"

    start = perf_counter()

    try:

        for chunk in chain.stream(data):

            total_chunk_count += 1

            content = chunk.content

            if isinstance(content, str):

                text = content

            elif isinstance(content, list):

                text = "".join(

                    block.get("text", "")

                    for block in content

                    if isinstance(block, dict)

                    and block.get("type")
                    in ("text", "output_text")

                    and isinstance(
                        block.get("text"),
                        str,
                    )
                )

            else:

                text = ""

            if text:

                if (
                    first_content_ms is None
                    and text.strip()
                ):

                    first_content_ms = (
                        perf_counter() - start
                    ) * 1000

                parts.append(text)

                chunk_count += 1

            if combined is None:

                combined = chunk

            else:

                combined = combined + chunk

        total_ms = (
            perf_counter() - start
        ) * 1000

        row["first_content_ms"] = (
            round(first_content_ms, 2)
            if first_content_ms is not None
            else None
        )

        row["total_ms"] = round(total_ms, 2)

        row["chunk_count"] = chunk_count

        row["total_chunk_count"] = (
            total_chunk_count
        )

        print(
            "FIRST_CONTENT_MS:",
            row["first_content_ms"],
        )

        print(
            "TOTAL_MS:",
            row["total_ms"],
        )

        print(
            "CONTENT_CHUNKS:",
            chunk_count,
        )

        print(
            "TOTAL_CHUNKS:",
            total_chunk_count,
        )

        # ------------------------------------------
        # 실제 Token Usage
        # ------------------------------------------

        stage = "TOKEN_USAGE"

        usage = getattr(
            combined,
            "usage_metadata",
            None,
        )

        if usage is not None:

            row["usage"] = dict(usage)

            row["input_tokens"] = usage.get(
                "input_tokens"
            )

            row["output_tokens"] = usage.get(
                "output_tokens"
            )

            row["total_tokens"] = usage.get(
                "total_tokens"
            )

            print(
                "TOKEN_USAGE:",
                json.dumps(
                    usage,
                    ensure_ascii=False,
                ),
            )

        else:

            print("TOKEN_USAGE: NOT_AVAILABLE")

        # ------------------------------------------
        # Streaming 결과 복원
        # ------------------------------------------

        stage = "STREAM_CONTENT"

        if first_content_ms is None:

            raise ValueError(
                "No non-empty content chunk"
            )

        raw_text = "".join(parts)

        row["raw_response"] = raw_text

        print(
            "RAW_RESPONSE:",
            raw_text,
        )

        # ------------------------------------------
        # 구조화 출력 검증
        # ------------------------------------------

        stage = "STRUCTURED_OUTPUT"

        answer = Answer.model_validate_json(
            raw_text
        )

        row["model_response"] = (
            answer.model_dump(mode="json")
        )

        row["structured_output"] = "PASS"

        print("STRUCTURED_OUTPUT: PASS")

        # ------------------------------------------
        # 출처 검증
        # ------------------------------------------

        stage = "SOURCE_VALIDATION"

        answer = validate_sources(
            answer,
            EVIDENCE,
        )

        row["source_validation"] = "PASS"

        print("SOURCE_VALIDATION: PASS")

        # ------------------------------------------
        # 정답 검증
        # ------------------------------------------

        stage = "FACTUAL_VALIDATION"

        if not synthetic_factual_check(answer):

            raise ValueError(
                "Synthetic factual check failed"
            )

        row["factual_validation"] = "PASS"

        print("FACTUAL_VALIDATION: PASS")

        print(
            "MODEL_RESPONSE:",
            answer.model_dump_json(),
        )

        # ------------------------------------------
        # Usage 검증
        # ------------------------------------------

        stage = "TOKEN_USAGE"

        if any(

            row[key] is None

            for key in (
                "input_tokens",
                "output_tokens",
                "total_tokens",
            )
        ):

            raise ValueError(
                "Token usage is unavailable"
            )

        row["status"] = "PASS"

    except Exception as error:

        row["failed_stage"] = stage

        row["error_type"] = (
            type(error).__name__
        )

        if row["total_ms"] is None:

            row["total_ms"] = round(
                (perf_counter() - start) * 1000,
                2,
            )

        row["first_content_ms"] = (
            round(first_content_ms, 2)
            if first_content_ms is not None
            else None
        )

        row["chunk_count"] = chunk_count

        row["total_chunk_count"] = (
            total_chunk_count
        )

        row.setdefault(
            "raw_response",
            "".join(parts),
        )

        if stage == "STRUCTURED_OUTPUT":

            row["structured_output"] = "FAIL"

        elif stage == "SOURCE_VALIDATION":

            row["source_validation"] = "FAIL"

        elif stage == "FACTUAL_VALIDATION":

            row["factual_validation"] = "FAIL"

        print("FAILED_STAGE:", stage)

        print(
            "ERROR_TYPE:",
            type(error).__name__,
        )

    print(
        "STREAM_VALIDATION:",
        row["status"],
    )

    return row


# ==================================================
# 5. 결과 저장
# ==================================================

def save_report(warmup, measurements):

    rows = warmup + measurements

    valid_rows = [

        row

        for row in measurements

        if row["status"] == "PASS"
    ]

    usage_missing = sum(

        row["total_tokens"] is None

        for row in rows
    )

    total_input = sum(
        row["input_tokens"] or 0
        for row in rows
    )

    total_output = sum(
        row["output_tokens"] or 0
        for row in rows
    )

    passed = (

        len(warmup) == WARMUP

        and len(measurements) == REPEAT

        and all(
            row["status"] == "PASS"
            for row in rows
        )

        and usage_missing == 0
    )

    status = "PASS" if passed else "FAIL"

    summary = {

        "completed_measurements": (
            len(measurements)
        ),

        "successful_measurements": (
            len(valid_rows)
        ),

        "median_first_content_ms": (

            round(
                median(
                    r["first_content_ms"]
                    for r in valid_rows
                ),
                2,
            )

            if valid_rows

            else None
        ),

        "median_total_ms": (

            round(
                median(
                    r["total_ms"]
                    for r in valid_rows
                ),
                2,
            )

            if valid_rows

            else None
        ),

        "median_content_chunks": (

            median(
                r["chunk_count"]
                for r in valid_rows
            )

            if valid_rows

            else None
        ),

        "total_input_tokens": total_input,

        "total_output_tokens": total_output,

        "total_tokens": (
            total_input + total_output
        ),

        "usage_missing": usage_missing,

        "recorded_requests": len(rows),

        "status": status,
    }

    report = {

        "timestamp": (
            datetime.now()
            .astimezone()
            .isoformat()
        ),

        "mode": "LIVE_STREAM",

        "model": os.environ.get("CHAT_MODEL"),

        "question": QUESTION,

        "evidence": EVIDENCE,

        "warmup_count": WARMUP,

        "repeat": REPEAT,

        "max_model_calls": MAX_MODEL_CALLS,

        "timeout_seconds": TIMEOUT,

        "max_output_tokens": MAX_TOKENS,

        "tracing": False,

        "warmup": warmup,

        "measurements": measurements,

        "summary": summary,

        "cost": "NOT_CALCULATED",

        "status": status,
    }

    result_file = BENCHMARK_DIR / (

        "live_stream_result_"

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
        ),

        encoding="utf-8",
    )

    print("\n===== FINAL SUMMARY =====")

    print(
        json.dumps(
            summary,
            ensure_ascii=False,
            indent=2,
        )
    )

    print("\nRESULT_FILE:", result_file)

    print("LIVE STREAM BENCHMARK:", status)

    return 0 if passed else 1


# ==================================================
# 6. 메인 실행
# ==================================================

def main():

    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--approved",
        action="store_true",
    )

    args = parser.parse_args()

    if not args.approved:

        print("LIVE HOLD: approval required")

        return 2

    # 모델 답변의 비 cp949 문자(예: em dash)로 콘솔 출력이 중단되어
    # 유료 실행 결과를 잃지 않도록 인코딩 불가 문자는 이스케이프한다.
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="backslashreplace")

    if not preflight(str(ENV_FILE)):

        print("PREFLIGHT HOLD")

        return 2

    model = ChatOpenAI(

        model=os.environ["CHAT_MODEL"],

        api_key=os.environ["OPENAI_API_KEY"],

        base_url="https://api.openai.com/v1",

        max_retries=0,

        timeout=TIMEOUT,

        max_tokens=MAX_TOKENS,

        stream_usage=True,
    )

    # 구조화 출력 계약 유지
    # 실제 텍스트 조각의 도착 시간을 측정하기 위해
    # 최종 JSON 파싱은 Streaming 종료 후 수행

    schema = {

        "type": "json_schema",

        "json_schema": {

            "name": "Answer",

            "strict": True,

            "schema": Answer.model_json_schema(),
        },
    }

    chain = PROMPT | model.bind(
        response_format=schema
    )

    print("\n===== LIVE STREAM BENCHMARK =====")

    print("MODEL:", os.environ["CHAT_MODEL"])

    print("WARMUP:", WARMUP)

    print("REPEAT:", REPEAT)

    print("MAX_MODEL_CALLS:", MAX_MODEL_CALLS)

    print("TRACING: OFF")

    warmup = []

    measurements = []

    try:

        with tracing_context(enabled=False):

            # --------------------------------------
            # WARMUP
            # --------------------------------------

            for i in range(WARMUP):

                row = measure_stream(

                    chain,

                    phase="WARMUP",

                    round_number=i + 1,
                )

                warmup.append(row)

                if row["status"] != "PASS":

                    print(
                        "WARMUP FAIL: "
                        "benchmark stopped"
                    )

                    return save_report(
                        warmup,
                        measurements,
                    )

            # --------------------------------------
            # 실제 반복 측정
            # --------------------------------------

            for i in range(REPEAT):

                row = measure_stream(

                    chain,

                    phase="MEASUREMENT",

                    round_number=i + 1,
                )

                measurements.append(row)

    finally:

        client = getattr(
            model,
            "root_client",
            None,
        )

        if client is not None:

            try:

                client.close()

                print("SYNC_CLIENT_CLOSE: PASS")

            except Exception as error:

                print(
                    "SYNC_CLIENT_CLOSE:",
                    type(error).__name__,
                )

    return save_report(
        warmup,
        measurements,
    )


if __name__ == "__main__":

    raise SystemExit(main())