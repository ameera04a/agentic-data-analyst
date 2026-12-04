import time
from collections import Counter
from decimal import ROUND_UP, Decimal, DecimalException, InvalidOperation, localcontext
from typing import Any

from agentic_data_analyst.graph_state import (
    initial_analyst_state,
)
from agentic_data_analyst.sql_eval_cases import (
    SQL_EVAL_CASES,
    ColumnRule,
    SqlEvalCase,
)

ResultValue = str | int | Decimal | None
ResultRow = tuple[ResultValue, ...]


class _InvalidResult(ValueError):
    pass


def _normalize_value(
    value: Any,
    rule: ColumnRule,
) -> ResultValue:
    if value is None:
        return None

    kind = rule["kind"]
    if kind == "count":
        if type(value) is not int:
            raise _InvalidResult("expected an integer count")
        return value

    if kind == "text":
        if not isinstance(value, str):
            raise _InvalidResult("expected a text label")
        return value

    if isinstance(value, bool) or not isinstance(
        value, (str, int, float, Decimal)
    ):
        raise _InvalidResult("expected a finite decimal number")
    try:
        number = Decimal(str(value))
    except InvalidOperation as exc:
        raise _InvalidResult("expected a finite decimal number") from exc
    if not number.is_finite():
        raise _InvalidResult("expected a finite decimal number")
    return number


def _normalize_result(
    result: Any,
    case: SqlEvalCase,
    *,
    reference: bool = False,
) -> list[ResultRow]:
    if not isinstance(result, dict):
        raise _InvalidResult("expected a SQL result dictionary")
    if result.get("is_error") is True:
        error = result.get("error")
        raise _InvalidResult(
            error if isinstance(error, str) and error else "SQL execution failed"
        )
    if result.get("is_error") is not False:
        raise _InvalidResult("missing or invalid is_error flag")
    if result.get("truncated") is True:
        raise _InvalidResult("SQL result was truncated")
    if result.get("truncated") is not False:
        raise _InvalidResult("missing or invalid truncated flag")

    columns = result.get("columns")
    if not isinstance(columns, list) or any(
        not isinstance(name, str) or not name for name in columns
    ):
        raise _InvalidResult("missing or invalid columns metadata")
    column_names = set(columns)
    if len(column_names) != len(columns):
        raise _InvalidResult("duplicate column names")

    rules = case["columns"]
    if len(columns) != len(rules):
        raise _InvalidResult(f"expected {len(rules)} columns, got {len(columns)}")
    if reference and columns != [rule["reference_column"] for rule in rules]:
        raise _InvalidResult("reference columns do not match the configured order and names")

    rows = result.get("rows")
    if not isinstance(rows, list):
        raise _InvalidResult("missing or invalid rows list")
    count = result.get("returned_row_count")
    if type(count) is not int or count != len(rows):
        raise _InvalidResult("returned_row_count does not match the rows list")
    if reference and len(rows) != 1 and any(rule["kind"] == "average" for rule in rules):
        raise _InvalidResult("average comparisons require a single reference row")

    normalized = []
    for row_index, row in enumerate(rows, start=1):
        if not isinstance(row, dict) or row.keys() != column_names:
            raise _InvalidResult(f"row {row_index} does not match the columns metadata")
        values = []
        for column, rule in zip(columns, rules, strict=True):
            try:
                values.append(_normalize_value(row[column], rule))
            except _InvalidResult as exc:
                name = rule["reference_column"]
                raise _InvalidResult(f"row {row_index}, column {name}: {exc}") from exc
        normalized.append(tuple(values))
    return normalized


def comparison_error(
    actual: Any,
    expected: Any,
    case: SqlEvalCase,
) -> str | None:
    try:
        actual_rows = _normalize_result(actual, case)
    except _InvalidResult as exc:
        return f"Agent result: {exc}"
    try:
        expected_rows = _normalize_result(expected, case, reference=True)
    except _InvalidResult as exc:
        return f"Reference result: {exc}"

    if len(actual_rows) != len(expected_rows):
        return f"Expected {len(expected_rows)} rows, got {len(actual_rows)}"

    rules = case["columns"]
    if case["row_order"] == "unordered" and all(rule["kind"] != "average" for rule in rules):
        if Counter(actual_rows) != Counter(expected_rows):
            return "Unordered rows differ in values or duplicate counts"
        return None

    for index, (actual_row, expected_row) in enumerate(
        zip(actual_rows, expected_rows, strict=True), start=1
    ):
        for actual_value, expected_value, rule in zip(
            actual_row, expected_row, rules, strict=True
        ):
            if actual_value == expected_value:
                continue
            if (
                rule["kind"] == "average"
                and isinstance(actual_value, Decimal)
                and isinstance(expected_value, Decimal)
            ):
                try:
                    tolerance = rule["abs_tolerance"]
                    # Round away from zero to keep differences above the tolerance outside it.
                    with localcontext(rounding=ROUND_UP) as context:
                        context.prec = max(context.prec, len(tolerance.as_tuple().digits))
                        difference = (actual_value - expected_value).copy_abs()
                    if difference <= tolerance:
                        continue
                except DecimalException:
                    return (
                        f"Row {index}, column {rule['reference_column']}: "
                        "invalid average difference"
                    )
            return f"Row {index}, column {rule['reference_column']}: value differs"
    return None


def evaluate_case(
    case: SqlEvalCase,
    graph: Any,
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

    agent_result = result.get("query_result")

    execution_success = (
        isinstance(agent_result, dict) and agent_result.get("is_error") is False
    )

    error = comparison_error(
        agent_result,
        reference_result,
        case,
    )

    return {
        "id": case["id"],
        "execution_success": execution_success,
        "correct": error is None,
        "retry_count": result["retry_count"],
        "latency_seconds": round(
            latency_seconds, 2
        ),
        "generated_sql": result["generated_sql"],
        "final_answer": result["final_answer"],
        "error": error,
    }


def evaluate_agent() -> dict[str, Any]:
    from agentic_data_analyst.analyst_graph import build_analyst_graph
    from agentic_data_analyst.tools.sql_execution import (
        ExecuteSqlArgs,
        SqlExecutionTool,
    )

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

        try:
            _normalize_result(reference, case, reference=True)
        except _InvalidResult as exc:
            raise RuntimeError(f"Reference result for {case['id']}: {exc}") from exc

        reference_results[case["id"]] = reference

    case_results = []

    for case in SQL_EVAL_CASES:
        print(f"Evaluating: {case['id']}")

        start_time = time.perf_counter()

        try:
            result = evaluate_case(
                case,
                graph,
                reference_results[case["id"]],
            )
        except Exception as exc:  # noqa: BLE001 - Continue scoring the remaining cases.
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
