"""
STEP 10-7
Offline Tool Calling security validation.
"""

from pydantic import ValidationError

from live_tool_calling import execute_tool


TEST_CASES = [
    (
        "NORMAL_ARGUMENTS",
        "calculate_shortage",
        {"required": 10, "available": 8},
        None,
        2,
    ),
    (
        "SUFFICIENT_STOCK",
        "calculate_shortage",
        {"required": 8, "available": 10},
        None,
        0,
    ),
    (
        "NEGATIVE_REQUIRED",
        "calculate_shortage",
        {"required": -10, "available": 8},
        ValidationError,
        None,
    ),
    (
        "NEGATIVE_AVAILABLE",
        "calculate_shortage",
        {"required": 10, "available": -8},
        ValidationError,
        None,
    ),
    (
        "STRING_ARGUMENT",
        "calculate_shortage",
        {"required": "10", "available": 8},
        ValidationError,
        None,
    ),
    (
        "FLOAT_ARGUMENT",
        "calculate_shortage",
        {"required": 10.5, "available": 8},
        ValidationError,
        None,
    ),
    (
        "BOOLEAN_ARGUMENT",
        "calculate_shortage",
        {"required": True, "available": 8},
        ValidationError,
        None,
    ),
    (
        "MISSING_ARGUMENT",
        "calculate_shortage",
        {"required": 10},
        ValidationError,
        None,
    ),
    (
        "EXTRA_ARGUMENT",
        "calculate_shortage",
        {
            "required": 10,
            "available": 8,
            "admin": True,
        },
        ValidationError,
        None,
    ),
    (
        "UNKNOWN_TOOL",
        "unregistered_tool",
        {"required": 10, "available": 8},
        ValueError,
        None,
    ),
]


def main():

    passed = 0

    print("\n===== TOOL SECURITY TEST =====")

    for label, name, args, expected_error, shortage in TEST_CASES:

        success = False

        try:

            result, elapsed_ms = execute_tool(
                name,
                args,
            )

            if expected_error is None:

                success = (
                    result["shortage"] == shortage
                    and result["required"] == args["required"]
                    and result["available"] == args["available"]
                    and result["sufficient"] == (shortage == 0)
                )

        except Exception as error:

            success = (
                expected_error is not None
                and isinstance(error, expected_error)
            )

            if label == "UNKNOWN_TOOL":

                success = (
                    success
                    and str(error) == "UNKNOWN_TOOL"
                )

        if success:
            passed += 1

        print(
            f"{label}: "
            f"{'PASS' if success else 'FAIL'}"
        )

    total = len(TEST_CASES)

    print("\n===== FINAL SUMMARY =====")

    print("TOTAL:", total)
    print("PASS:", passed)
    print("FAIL:", total - passed)

    print("MODEL_API_CALLS: 0")
    print("DB_WRITES: 0")

    print(
        "TOOL SECURITY TEST:",
        "PASS" if passed == total else "FAIL",
    )

    return 0 if passed == total else 1


if __name__ == "__main__":
    raise SystemExit(main())