"""
STEP 10-5

Execute a previously recorded LIVE tool call.
Create ToolMessage with the original tool call ID.

Sources (no model call either way):
- default: results/live_tool_selection_record_20261211.json, the sanitized
  LIVE record committed to the repository (provider ID masked consistently)
- --log PATH: a raw local console log written by `live_tool_calling.py live`
  (UTF-8 or PowerShell UTF-16); never committed

MODEL_API_CALLS = 0
DB_WRITES = 0
"""

import argparse
import json
import re

from pathlib import Path
from time import perf_counter

from langchain_core.messages import ToolMessage

from live_tool_calling import (
    execute_tool,
    ShortageInput,
    TOOL_REGISTRY,
)


# ==================================================
# 1. 실제 LIVE Tool Calling 결과 불러오기
# ==================================================

RECORD_FILE = (
    Path(__file__).resolve().parent
    / "results"
    / "live_tool_selection_record_20261211.json"
)


def load_recorded_call(path=RECORD_FILE):

    record = json.loads(path.read_text(encoding="utf-8"))

    if record.get("status") != "PASS":

        raise ValueError("LIVE_SELECTION_NOT_PASSED")

    calls = record["tool_calls"]

    if len(calls) != 1:

        raise ValueError("EXPECTED_ONE_TOOL_CALL")

    return calls[0]


def load_tool_call(log_file):

    raw = Path(log_file).read_bytes()

    # PowerShell 로그 인코딩 대응
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):

        text = raw.decode("utf-16")

    else:

        text = raw.decode("utf-8-sig")

    if "LIVE TOOL SELECTION: PASS" not in text:

        raise ValueError("LIVE_SELECTION_NOT_PASSED")

    match = re.search(
        r"TOOL_CALLS:\s*",
        text,
    )

    if match is None:

        raise ValueError("TOOL_CALLS_NOT_FOUND")

    calls, _ = json.JSONDecoder().raw_decode(
        text[match.end():]
    )

    if len(calls) != 1:

        raise ValueError("EXPECTED_ONE_TOOL_CALL")

    return calls[0]


# ==================================================
# 2. Tool Call 검증
# ==================================================

def validate_tool_call(call):

    name = call["name"]

    if name not in TOOL_REGISTRY:

        raise ValueError("UNKNOWN_TOOL")

    if not call.get("id"):

        raise ValueError("MISSING_TOOL_CALL_ID")

    validated = ShortageInput.model_validate(
        call["args"]
    )

    if validated.model_dump() != {
        "required": 10,
        "available": 8,
    }:

        raise ValueError("WRONG_ARGUMENT_VALUES")

    return validated


# ==================================================
# 3. 실제 Tool 실행 및 ToolMessage 생성
# ==================================================

def main(argv=None):

    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--log",
        help="raw local console log of `live_tool_calling.py live`",
    )

    args = parser.parse_args(argv)

    print("\n===== STEP 10-5 =====")

    start = perf_counter()

    if args.log:

        call = load_tool_call(args.log)

        print("SOURCE: LIVE_LOG_RAW (local)")

    else:

        call = load_recorded_call()

        print("SOURCE: LIVE_RECORD_SANITIZED (tool call ID masked)")

    print("LIVE_RECORD_LOAD: PASS")

    print("TOOL_NAME:", call["name"])

    print("TOOL_CALL_ID:", call["id"])

    print(
        "TOOL_ARGUMENTS:",
        json.dumps(
            call["args"],
            ensure_ascii=False,
        ),
    )

    validated = validate_tool_call(call)

    print("TOOL_CALL_VALIDATION: PASS")

    # 실제 Python 함수 실행
    result, elapsed_ms = execute_tool(
        call["name"],
        validated.model_dump(),
    )

    print("\n===== TOOL EXECUTION =====")

    print(
        "TOOL_RESULT:",
        json.dumps(
            result,
            ensure_ascii=False,
        ),
    )

    print(
        "TOOL_EXECUTION_MS:",
        round(elapsed_ms, 4),
    )

    assert result == {
        "required": 10,
        "available": 8,
        "shortage": 2,
        "sufficient": False,
    }

    print("TOOL_EXECUTION: PASS")
    print("RESULT_VALIDATION: PASS")

    # 실제 실행 결과를 ToolMessage로 변환
    message = ToolMessage(
        content=json.dumps(
            result,
            ensure_ascii=False,
        ),
        name=call["name"],
        tool_call_id=call["id"],
    )

    print("\n===== TOOL MESSAGE =====")

    print(
        json.dumps(
            message.model_dump(mode="json"),
            ensure_ascii=False,
            indent=2,
        )
    )

    assert message.tool_call_id == call["id"]

    assert message.name == call["name"]

    assert json.loads(message.content) == result

    print("TOOL_MESSAGE_CREATION: PASS")
    print("TOOL_CALL_ID_MATCH: PASS")
    print("TOOL_MESSAGE_CONTENT: PASS")

    total_ms = (
        perf_counter() - start
    ) * 1000

    print("\n===== FINAL SUMMARY =====")

    print("TOTAL_LOCAL_MS:", round(total_ms, 4))
    print("MODEL_API_CALLS: 0")
    print("TOOL_EXECUTIONS: 1")
    print("DB_WRITES: 0")

    print("TOOL MESSAGE TEST: PASS")

    return 0


if __name__ == "__main__":

    raise SystemExit(main())