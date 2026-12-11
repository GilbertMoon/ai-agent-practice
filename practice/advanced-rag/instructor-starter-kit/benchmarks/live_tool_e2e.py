"""
Chapter 02 - LIVE Tool Calling E2E

1. LLM selects a tool
2. Application validates arguments
3. Python executes the tool
4. ToolMessage returns execution result
5. LLM generates final answer

Maximum model calls: 2
Offline by default.
Explicit approval required.
"""

import argparse
import json
import os
import re
import sys

from pathlib import Path
from datetime import datetime
from time import perf_counter

from langchain_core.messages import (
    SystemMessage,
    HumanMessage,
    ToolMessage,
)

from langchain_openai import ChatOpenAI
from langsmith import tracing_context

from live_tool_calling import (
    calculate_shortage,
    execute_tool,
    ShortageInput,
    TOOL_REGISTRY,
    ENV_FILE,
    preflight,
)


# ==================================================
# 1. 실험 설정
# ==================================================

QUESTION = (
    "안전대 10개가 필요한데 "
    "현재 재고가 8개입니다. "
    "몇 개가 부족한가요?"
)

SYSTEM_PROMPT = (
    "당신은 교육용 안전관리 AI입니다. "
    "주어진 수량은 교육용 합성 데이터입니다. "
    "부족 수량 계산에는 등록된 도구를 사용하세요. "
    "도구 실행 결과가 반환되기 전에는 "
    "최종 계산 결과를 확정하지 마세요. "
    "도구 실행 결과가 반환되면 해당 결과만 사용하여 "
    "부족 수량을 한국어 한 문장으로 답변하세요."
)

EXPECTED_ARGS = {
    "required": 10,
    "available": 8,
}

EXPECTED_RESULT = {
    "required": 10,
    "available": 8,
    "shortage": 2,
    "sufficient": False,
}


# ==================================================
# 2. 토큰 사용량 검증
# ==================================================

def validate_usage(response):

    usage = response.usage_metadata

    if not usage:
        raise ValueError("USAGE_MISSING")

    for key in (
        "input_tokens",
        "output_tokens",
        "total_tokens",
    ):

        if usage.get(key) is None:
            raise ValueError("USAGE_INCOMPLETE")

    return usage


# ==================================================
# 3. Tool Call 검증
# ==================================================

def validate_call(response):

    if response.invalid_tool_calls:
        raise ValueError("INVALID_TOOL_CALL")

    if len(response.tool_calls) != 1:
        raise ValueError("EXPECTED_ONE_TOOL_CALL")

    call = response.tool_calls[0]

    if call["name"] not in TOOL_REGISTRY:
        raise ValueError("UNKNOWN_TOOL")

    if call["name"] != "calculate_shortage":
        raise ValueError("WRONG_TOOL")

    if not call.get("id"):
        raise ValueError("MISSING_TOOL_CALL_ID")

    validated = ShortageInput.model_validate(
        call["args"]
    )

    if validated.model_dump() != EXPECTED_ARGS:
        raise ValueError("WRONG_ARGUMENT_VALUES")

    return call


# ==================================================
# 4. 최종 답변 텍스트 추출
# ==================================================

def extract_text(response):

    content = response.content

    if isinstance(content, str):
        return content.strip()

    parts = []

    if isinstance(content, list):

        for item in content:

            if isinstance(item, str):
                parts.append(item)

            elif isinstance(item, dict):

                if item.get("type") in (
                    "text",
                    "output_text",
                ):

                    value = item.get("text", "")

                    if isinstance(value, str):
                        parts.append(value)

    return "".join(parts).strip()


# ==================================================
# 5. 최종 답변 검증
# ==================================================

def validate_final_answer(text):
    """Conservative check for this single synthetic question only (shortage = 2).

    Not a general semantic evaluator. Accepts a few known sentence shapes, e.g.
    "안전대는 2개 부족합니다.", "부족 수량은 2개입니다.", or a bare "2개입니다.".
    Rejects other quantities, negations and extra clauses, and a sentence whose
    subject is the harness but does not say it is short ("안전대는 2개입니다." states
    a count, not a shortage). Some correct paraphrases are also rejected
    (false rejection is preferred to false acceptance).
    """

    text = text.strip()

    pattern = (
        r"(?:안전대\s*(?:는|가|의)?\s*)?"
        r"(?:(?:부족한\s*수량|부족\s*수량)"
        r"\s*(?:은|는|이|가)\s*)?"
        r"(?:총\s*)?"
        r"(?:2|두)\s*개"
        r"\s*(?:가|입니다)?\s*"
        r"(?:부족합니다|부족하다|부족|입니다)?"
        r"[.!]?"
    )

    if not re.fullmatch(pattern, text):
        return False

    # "안전대는/가/의 2개입니다" would otherwise pass: with the harness as the
    # subject, the sentence must state the shortage itself.
    if text.startswith("안전대") and "부족" not in text:
        return False

    return True


# ==================================================
# 6. 결과 저장
# ==================================================

def save_report(report):

    timestamp = datetime.now().strftime(
        "%Y%m%d_%H%M%S_%f"
    )

    path = (
        Path(__file__).resolve().parent
        / f"live_tool_e2e_result_{timestamp}.json"
    )

    path.write_text(
        json.dumps(
            report,
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    print("RESULT_FILE:", path)


# ==================================================
# 7. LIVE E2E 실행
# ==================================================

def live(approved=False):

    if not approved:

        print("LIVE HOLD: approval required")
        return 2

    # 모델 답변의 비 cp949 문자(예: em dash)로 콘솔 출력이 중단되어
    # 유료 실행 결과를 잃지 않도록 인코딩 불가 문자는 이스케이프한다.
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="backslashreplace")

    if not preflight(str(ENV_FILE)):
        return 2

    model = None

    report = {
        "model": os.environ["CHAT_MODEL"],
        "max_model_calls": 2,
        "model_call_attempts": 0,
        "tool_executions": 0,
        "db_writes": 0,
        "question": QUESTION,
        "status": "FAIL",
    }

    stage = "MODEL_INIT"

    try:

        with tracing_context(enabled=False):

            model = ChatOpenAI(
                model=os.environ["CHAT_MODEL"],
                api_key=os.environ["OPENAI_API_KEY"],
                base_url="https://api.openai.com/v1",
                max_retries=0,
                timeout=20,
                max_tokens=400,
            )

            model_with_tools = model.bind_tools(
                [calculate_shortage],
                tool_choice="auto",
            )

            messages = [
                SystemMessage(content=SYSTEM_PROMPT),
                HumanMessage(content=QUESTION),
            ]

            print("\n===== LIVE TOOL CALLING E2E =====")

            print("MODEL:", os.environ["CHAT_MODEL"])
            print("MAX_MODEL_CALLS: 2")
            print("TRACING: OFF")
            print("QUESTION:", QUESTION)

            total_start = perf_counter()

            # --------------------------------------
            # LLM CALL 1
            # --------------------------------------

            stage = "TOOL_SELECTION"

            print("\n===== LLM CALL 1 =====")

            start = perf_counter()

            report["model_call_attempts"] += 1

            first_response = model_with_tools.invoke(
                messages
            )

            llm1_ms = (
                perf_counter() - start
            ) * 1000

            report["llm1_ms"] = llm1_ms

            report["llm1_usage"] = (
                first_response.usage_metadata
            )

            usage1 = validate_usage(first_response)

            print(
                "LLM1_LATENCY_MS:",
                round(llm1_ms, 2),
            )

            print(
                "LLM1_USAGE:",
                json.dumps(usage1),
            )

            print(
                "TOOL_CALLS:",
                json.dumps(
                    first_response.tool_calls,
                    ensure_ascii=False,
                    indent=2,
                ),
            )

            call = validate_call(first_response)

            report["tool_call"] = call

            print("TOOL_SELECTION: PASS")
            print("ARGUMENT_VALIDATION: PASS")

            # --------------------------------------
            # 실제 Python Tool 실행
            # --------------------------------------

            stage = "TOOL_EXECUTION"

            print("\n===== PYTHON TOOL EXECUTION =====")

            report["tool_executions"] += 1

            result, tool_ms = execute_tool(
                call["name"],
                call["args"],
            )

            report["tool_result"] = result
            report["tool_execution_ms"] = tool_ms

            if result != EXPECTED_RESULT:
                raise ValueError("WRONG_TOOL_RESULT")

            print(
                "TOOL_RESULT:",
                json.dumps(
                    result,
                    ensure_ascii=False,
                ),
            )

            print(
                "TOOL_EXECUTION_MS:",
                round(tool_ms, 4),
            )

            print("TOOL_EXECUTION: PASS")
            print("TOOL_RESULT_VALIDATION: PASS")

            # --------------------------------------
            # ToolMessage 생성
            # --------------------------------------

            stage = "TOOL_MESSAGE"

            tool_message = ToolMessage(
                content=json.dumps(
                    result,
                    ensure_ascii=False,
                ),
                name=call["name"],
                tool_call_id=call["id"],
            )

            # 생성 직후 방어 점검(구성상 항상 같다). 두 번째 호출에 같은 ID 가 실제로
            # 전달되는지는 tests/test_benchmarks_offline.py 의 e01 이 검증한다.
            if tool_message.tool_call_id != call["id"]:
                raise ValueError("CALL_ID_MISMATCH")

            report["tool_message"] = (
                tool_message.model_dump(mode="json")
            )

            print("\n===== TOOL MESSAGE =====")

            print(
                json.dumps(
                    report["tool_message"],
                    ensure_ascii=False,
                    indent=2,
                )
            )

            print("TOOL_MESSAGE: PASS")

            # 실제 모델의 원본 응답 객체를 유지
            messages.append(first_response)
            messages.append(tool_message)

            # --------------------------------------
            # LLM CALL 2
            # --------------------------------------

            stage = "FINAL_ANSWER"

            print("\n===== LLM CALL 2 =====")

            # 최종 답변 단계에서는 추가 Tool 호출 차단
            final_model = model.bind_tools(
                [calculate_shortage],
                tool_choice="none",
            )

            start = perf_counter()

            report["model_call_attempts"] += 1

            final_response = final_model.invoke(
                messages
            )

            llm2_ms = (
                perf_counter() - start
            ) * 1000

            total_ms = (
                perf_counter() - total_start
            ) * 1000

            report["llm2_ms"] = llm2_ms
            report["total_ms"] = total_ms

            report["llm2_usage"] = (
                final_response.usage_metadata
            )

            usage2 = validate_usage(final_response)

            print(
                "LLM2_LATENCY_MS:",
                round(llm2_ms, 2),
            )

            print(
                "LLM2_USAGE:",
                json.dumps(usage2),
            )

            if (
                final_response.tool_calls
                or final_response.invalid_tool_calls
            ):
                raise ValueError(
                    "UNEXPECTED_ADDITIONAL_TOOL_CALL"
                )

            answer = extract_text(final_response)

            report["final_answer"] = answer

            print("FINAL_ANSWER:", answer)

            if not validate_final_answer(answer):
                raise ValueError("FINAL_ANSWER_MISMATCH")

            print("FINAL_ANSWER_VALIDATION: PASS")

            # --------------------------------------
            # 실제 토큰 사용량 집계
            # --------------------------------------

            stage = "SUMMARY"

            totals = {}

            for key in (
                "input_tokens",
                "output_tokens",
                "total_tokens",
            ):

                totals[key] = usage1[key] + usage2[key]

            reasoning_values = [

                usage.get(
                    "output_token_details", {}
                ).get("reasoning")

                for usage in (usage1, usage2)
            ]

            totals["reasoning_tokens"] = (

                sum(reasoning_values)

                if all(
                    isinstance(value, int)
                    for value in reasoning_values
                )

                else None
            )

            report["total_usage"] = totals

            report["cost"] = "NOT_CALCULATED"

            report["status"] = "PASS"

            print("\n===== FINAL SUMMARY =====")

            print("LLM1_MS:", round(llm1_ms, 2))
            print("TOOL_MS:", round(tool_ms, 4))
            print("LLM2_MS:", round(llm2_ms, 2))
            print("TOTAL_MS:", round(total_ms, 2))

            print(
                "TOTAL_TOKEN_USAGE:",
                json.dumps(totals),
            )

    except Exception as error:

        report["failed_stage"] = stage
        report["error_type"] = type(error).__name__

        print("FAILED_STAGE:", stage)
        print("ERROR_TYPE:", type(error).__name__)

    finally:

        if model is not None:

            try:

                model.root_client.close()

                print("SYNC_CLIENT_CLOSE: PASS")

            except Exception:

                print("SYNC_CLIENT_CLOSE: NOT_VERIFIED")

        print(
            "MODEL_CALL_ATTEMPTS:",
            report["model_call_attempts"],
        )

        print(
            "TOOL_EXECUTIONS:",
            report["tool_executions"],
        )

        print("DB_WRITES: 0")

        save_report(report)

        print(
            "LIVE TOOL E2E:",
            report["status"],
        )

    return 0 if report["status"] == "PASS" else 1


# ==================================================
# 8. CLI
# ==================================================

def main():

    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--approved",
        action="store_true",
    )

    args = parser.parse_args()

    return live(args.approved)


if __name__ == "__main__":

    raise SystemExit(main())