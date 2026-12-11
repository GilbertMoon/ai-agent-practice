"""
Chapter 02 - Tool Calling Lab

STEP 10-2: Tool definition
STEP 10-3: Offline execution validation
STEP 10-4: Live tool selection

Offline by default.
Explicit approval required for LIVE calls.
"""

import argparse
import json
import os
import sys

from pathlib import Path
from time import perf_counter

from pydantic import BaseModel, Field, ConfigDict

from langchain_core.tools import tool

from langchain_core.messages import (
    SystemMessage,
    HumanMessage,
)

from langchain_openai import ChatOpenAI
from langsmith import tracing_context


# ==================================================
# 1. 기존 실습 모듈 연결
# ==================================================

ROOT = Path(__file__).resolve().parents[4]

# Starter Kit .env (same file the other benchmarks use), independent of the current directory.
ENV_FILE = Path(__file__).resolve().parents[1] / ".env"

CHAPTER_DIR = (
    ROOT
    / "book"
    / "lessons"
    / "advanced-rag"
    / "chapter02"
)

sys.path.insert(0, str(CHAPTER_DIR))

from lesson17_extension import preflight


# ==================================================
# 2. Tool 입력 데이터 스키마
# ==================================================

class ShortageInput(BaseModel):

    model_config = ConfigDict(
        strict=True,
        extra="forbid",
    )

    required: int = Field(
        ge=0,
        description="필요한 안전대 수량",
    )

    available: int = Field(
        ge=0,
        description="현재 보유한 안전대 수량",
    )


# ==================================================
# 3. 실제 Python Tool 정의
# ==================================================

@tool(args_schema=ShortageInput)
def calculate_shortage(
    required: int,
    available: int,
) -> dict:
    """필요 수량과 현재 재고를 비교하여 부족 수량을 계산한다."""

    shortage = max(required - available, 0)

    return {
        "required": required,
        "available": available,
        "shortage": shortage,
        "sufficient": shortage == 0,
    }


# ==================================================
# 4. Tool 허용 목록
# ==================================================

TOOL_REGISTRY = {
    "calculate_shortage": calculate_shortage,
}


# ==================================================
# 5. 안전한 Tool 실행
# ==================================================

def execute_tool(name: str, args: dict):

    if name not in TOOL_REGISTRY:
        raise ValueError("UNKNOWN_TOOL")

    selected_tool = TOOL_REGISTRY[name]

    # 도구마다 자기 args_schema 로 검증한다(현재 등록 도구는 ShortageInput 하나).
    validated = selected_tool.args_schema.model_validate(args)

    with tracing_context(enabled=False):

        start = perf_counter()

        result = selected_tool.invoke(
            validated.model_dump()
        )

        elapsed_ms = (
            perf_counter() - start
        ) * 1000

    return result, elapsed_ms


# ==================================================
# 6. OFFLINE 검증
# ==================================================

def offline():

    print("\n===== TOOL DEFINITION =====")

    print("TOOL_NAME:", calculate_shortage.name)

    print(
        "TOOL_DESCRIPTION:",
        calculate_shortage.description,
    )

    print("\n===== TOOL INPUT SCHEMA =====")

    print(
        json.dumps(
            ShortageInput.model_json_schema(),
            ensure_ascii=False,
            indent=2,
        )
    )

    print("\n===== OFFLINE TOOL EXECUTION =====")

    result, elapsed_ms = execute_tool(
        "calculate_shortage",
        {
            "required": 10,
            "available": 8,
        },
    )

    print(
        "TOOL_RESULT:",
        json.dumps(result, ensure_ascii=False),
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

    print("TOOL_DEFINITION: PASS")
    print("TOOL_EXECUTION: PASS")
    print("RESULT_VALIDATION: PASS")

    print("MODEL_API_CALLS: 0")
    print("DB_WRITES: 0")

    print("OFFLINE TOOL TEST: PASS")

    return 0


# ==================================================
# 7. LIVE Tool Calling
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

    print("\n===== LIVE TOOL SELECTION =====")

    print("MODEL:", os.environ["CHAT_MODEL"])
    print("MAX_MODEL_CALLS: 1")
    print("TRACING: OFF")

    model = None
    calls = 0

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

            # Tool 정보를 모델에 전달
            # 특정 Tool을 강제로 선택하지 않음

            model_with_tools = model.bind_tools(
                [calculate_shortage],
                tool_choice="auto",
            )

            messages = [

                SystemMessage(
                    content=(
                        "당신은 교육용 안전관리 AI입니다. "
                        "주어진 수량은 교육용 합성 데이터입니다. "
                        "부족 수량 계산이 필요하면 "
                        "등록된 계산 도구를 사용하세요. "
                        "도구 실행 결과가 반환되기 전에는 "
                        "최종 계산 결과를 확정하지 마세요."
                    )
                ),

                HumanMessage(
                    content=(
                        "안전대 10개가 필요한데 "
                        "현재 재고가 8개입니다. "
                        "몇 개가 부족한가요?"
                    )
                ),
            ]

            print(
                "QUESTION:",
                messages[-1].content,
            )

            start = perf_counter()

            calls += 1

            response = model_with_tools.invoke(
                messages
            )

            elapsed_ms = (
                perf_counter() - start
            ) * 1000

        print(
            "LLM_LATENCY_MS:",
            round(elapsed_ms, 2),
        )

        print(
            "TOKEN_USAGE:",
            json.dumps(
                response.usage_metadata,
                ensure_ascii=False,
            ),
        )

        print(
            "RAW_CONTENT:",
            json.dumps(
                response.content,
                ensure_ascii=False,
            ),
        )

        tool_calls = response.tool_calls

        print(
            "TOOL_CALLS:",
            json.dumps(
                tool_calls,
                ensure_ascii=False,
                indent=2,
            ),
        )

        # ------------------------------------------
        # Tool 호출 형식 검증
        # ------------------------------------------

        if response.invalid_tool_calls:

            raise ValueError("INVALID_TOOL_CALL")

        if len(tool_calls) != 1:

            raise ValueError("EXPECTED_ONE_TOOL_CALL")

        call = tool_calls[0]

        # ------------------------------------------
        # Tool 이름 검증
        # ------------------------------------------

        if call["name"] != "calculate_shortage":

            raise ValueError("WRONG_TOOL")

        print("TOOL_SELECTION: PASS")

        # ------------------------------------------
        # Tool 호출 ID 검증
        # ------------------------------------------

        if not call.get("id"):

            raise ValueError("MISSING_TOOL_CALL_ID")

        print("TOOL_CALL_ID: PASS")

        # ------------------------------------------
        # Pydantic 입력 검증
        # ------------------------------------------

        validated = ShortageInput.model_validate(
            call["args"]
        )

        print("ARGUMENT_SCHEMA: PASS")

        if validated.model_dump() != {
            "required": 10,
            "available": 8,
        }:

            raise ValueError("WRONG_ARGUMENT_VALUES")

        print("ARGUMENT_VALUES: PASS")

        if not response.usage_metadata:

            raise ValueError("USAGE_MISSING")

        for key in (
            "input_tokens",
            "output_tokens",
            "total_tokens",
        ):

            if response.usage_metadata.get(key) is None:

                raise ValueError("USAGE_INCOMPLETE")

        print("TOKEN_USAGE_VALIDATION: PASS")

        print("LIVE TOOL SELECTION: PASS")

        return 0

    except Exception as error:

        print("ERROR_TYPE:", type(error).__name__)

        print("LIVE TOOL SELECTION: FAIL")

        return 1

    finally:

        if model is not None:

            try:

                model.root_client.close()

                print("SYNC_CLIENT_CLOSE: PASS")

            except Exception:

                print("SYNC_CLIENT_CLOSE: NOT_VERIFIED")

        print("MODEL_CALL_ATTEMPTS:", calls)

        print("TOOL_EXECUTIONS: 0")

        print("DB_WRITES: 0")


# ==================================================
# 8. CLI
# ==================================================

def main():

    parser = argparse.ArgumentParser()

    parser.add_argument(
        "mode",
        nargs="?",
        default="offline",
        choices=["offline", "live"],
    )

    parser.add_argument(
        "--approved",
        action="store_true",
    )

    args = parser.parse_args()

    if args.mode == "live":

        return live(args.approved)

    return offline()


if __name__ == "__main__":

    raise SystemExit(main())