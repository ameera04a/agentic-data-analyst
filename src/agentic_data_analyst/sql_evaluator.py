import time
from decimal import Decimal, InvalidOperation
from typing import Any

from agentic_data_analyst.analyst_graph import (
    build_analyst_graph,
)
from agentic_data_analyst.graph_state import (
    initial_analyst_state,
)
from agentic_data_analyst.tools.sql_execution import (
    ExecuteSqlArgs,
    SqlExecutionTool,
)
from agentic_data_analyst.sql_eval_cases import SQL_EVAL_CASES


def values_match(
    actual: Any,
    expected: Any,
) -> bool:
    if actual is None or expected is None:
        return actual is expected

    if isinstance(actual, bool) or isinstance(
        expected, bool
    ):
        return actual == expected

    try:
        actual_number = Decimal(str(actual))
        expected_number = Decimal(str(expected))
    except InvalidOperation:
        return actual == expected

    if not (
        actual_number.is_finite()
        and expected_number.is_finite()
    ):
        return actual_number == expected_number

    difference = abs(actual_number - expected_number)

    tolerance = max(
        Decimal("0.000001"),
        abs(expected_number) * Decimal("0.000001"),
    )

    return difference <= tolerance


def results_match(
    actual: dict[str, Any],
    expected: dict[str, Any],
) -> bool:
    if actual.get("is_error") or expected.get("is_error"):
        return False

    if actual.get("truncated") or expected.get("truncated"):
        return False

    actual_rows = actual["rows"]
    expected_rows = expected["rows"]

    actual_rows = sorted(
        actual_rows,
        key=lambda row: str(
            row.get("payment_type", "")
        ),
    )

    expected_rows = sorted(
        expected_rows,
        key=lambda row: str(
            row.get("payment_type", "")
        ),
    )

    if len(actual_rows) != len(expected_rows):
        return False

    for actual_row, expected_row in zip(
        actual_rows,
        expected_rows,
    ):
        actual_values = list(actual_row.values())
        expected_values = list(expected_row.values())

        if len(actual_values) != len(expected_values):
            return False

        for actual_value, expected_value in zip(
            actual_values,
            expected_values,
        ):
            if not values_match(
                actual_value,
                expected_value,
            ):
                return False

    return True


def evaluate_case(
    case: dict[str, str],
    graph: Any,
    sql_tool: SqlExecutionTool,
    reference_result: dict[str, Any],
) -> dict[str, Any]:
    start_time = time.perf_counter()

    initial_state = initial_analyst_state(
        case["question"]
    )

    result = graph.invoke(initial_state)

    latency_seconds = (
        time.perf_counter() - start_time
    )

    agent_result = result["query_result"]

    execution_success = not agent_result["is_error"]

    correct = results_match(
        agent_result,
        reference_result,
    )

    return {
        "id": case["id"],
        "execution_success": execution_success,
        "correct": correct,
        "retry_count": result["retry_count"],
        "latency_seconds": round(
            latency_seconds, 2
        ),
        "generated_sql": result["generated_sql"],
        "final_answer": result["final_answer"],
        "error": agent_result.get("error"),
    }


def evaluate_agent() -> dict[str, Any]:
    graph = build_analyst_graph()
    sql_tool = SqlExecutionTool()

    # Validate all reference queries before the benchmark.
    reference_results = {}

    for case in SQL_EVAL_CASES:
        reference = sql_tool.execute(
            ExecuteSqlArgs(
                sql=case["reference_sql"]
            )
        )

        if reference.get("is_error") or reference.get(
            "truncated"
        ):
            raise RuntimeError(
                "Reference query failed or was truncated "
                f"for case: {case['id']}"
            )

        reference_results[case["id"]] = reference

    case_results = []

    for case in SQL_EVAL_CASES:
        print(f"Evaluating: {case['id']}")

        start_time = time.perf_counter()

        try:
            result = evaluate_case(
                case,
                graph,
                sql_tool,
                reference_results[case["id"]],
            )
        except Exception as exc:
            result = {
                "id": case["id"],
                "execution_success": False,
                "correct": False,
                "retry_count": 0,
                "latency_seconds": round(
                    time.perf_counter() - start_time,
                    2,
                ),
                "generated_sql": "",
                "final_answer": "",
                "error": type(exc).__name__,
            }

        case_results.append(result)

    total = len(case_results)

    successful = sum(
        result["execution_success"]
        for result in case_results
    )

    correct = sum(
        result["correct"]
        for result in case_results
    )

    retries = sum(
        result["retry_count"] > 0
        for result in case_results
    )

    average_latency = (
        sum(
            result["latency_seconds"]
            for result in case_results
        ) / total
        if total
        else 0.0
    )

    return {
        "total_cases": total,
        "execution_success_rate": (
            successful / total if total else 0.0
        ),
        "result_accuracy": (
            correct / total if total else 0.0
        ),
        "retry_rate": (
            retries / total if total else 0.0
        ),
        "average_latency_seconds": round(
            average_latency, 2
        ),
        "cases": case_results,
    }