from decimal import Decimal
from types import SimpleNamespace

import pytest

from agentic_data_analyst.sql_eval_cases import SQL_EVAL_CASES
from agentic_data_analyst.sql_evaluator import comparison_error, evaluate_case

CASES = {case["id"]: case for case in SQL_EVAL_CASES}


def result(columns, *values):
    return {
        "is_error": False,
        "truncated": False,
        "columns": columns,
        "rows": [dict(zip(columns, row, strict=True)) for row in values],
        "returned_row_count": len(values),
    }


@pytest.mark.parametrize(
    ("case_id", "values"),
    [
        ("orders_by_status", [("shipped", 15), ("delivered", 30)]),
        ("payments_by_type", [("credit_card", "90.50"), ("voucher", "20.00")]),
    ],
)
def test_unordered_cases_ignore_row_order_and_aliases(case_id, values):
    case = CASES[case_id]
    assert case["row_order"] == "unordered"
    columns = [rule["reference_column"] for rule in case["columns"]]
    expected = result(columns, *values)
    actual = result(["label", "quantity"], *reversed(values))

    assert comparison_error(actual, expected, case) is None


def test_unordered_duplicate_rows_keep_multiplicity_and_column_pairing():
    case = CASES["payments_by_type"]
    columns = ["payment_type", "total_payment"]
    expected = result(columns, ("card", "20"), ("card", "20"), ("cash", "10"))
    reordered = result(columns, ("cash", "10.00"), ("card", "20.0"), ("card", "20"))
    wrong_multiplicity = result(columns, ("card", "20"), ("cash", "10"), ("cash", "10"))
    wrong_pairing = result(columns, ("card", "10"), ("card", "20"), ("cash", "20"))

    assert comparison_error(reordered, expected, case) is None
    for actual in (wrong_multiplicity, wrong_pairing):
        assert comparison_error(actual, expected, case) == (
            "Unordered rows differ in values or duplicate counts"
        )


def test_unordered_rows_with_same_label_can_be_reordered():
    case = CASES["payments_by_type"]
    columns = ["payment_type", "total_payment"]
    expected = result(columns, ("card", "10"), ("card", "20"))
    actual = result(columns, ("card", "20"), ("card", "10"))

    assert comparison_error(actual, expected, case) is None


@pytest.mark.parametrize(
    ("case_id", "limit", "tie_key"),
    [
        ("top_payment_methods", 3, "payment type"),
        ("top_customer_states", 5, "customer state"),
        ("top_product_categories", 5, "product category name"),
    ],
)
def test_ranked_cases_require_descending_order_and_alphabetical_ties(
    case_id, limit, tie_key
):
    case = CASES[case_id]
    assert case["row_order"] == "ordered"
    assert "descending order" in case["question"]
    assert f"breaking ties alphabetically by {tie_key}" in case["question"]
    columns = [rule["reference_column"] for rule in case["columns"]]
    values = [("Zulu", "60"), ("Alpha", "50"), ("Beta", "50"), ("X", "40"), ("Y", "30")]
    values = values[:limit]
    expected = result(columns, *values)

    assert comparison_error(result(["name", "amount"], *values), expected, case) is None
    assert comparison_error(result(columns, *reversed(values)), expected, case)
    swapped_ties = [values[0], values[2], values[1], *values[3:]]
    assert comparison_error(result(columns, *swapped_ties), expected, case)
    wrong_cutoff = result(columns, *values[:-1], ("ZZZ", values[-1][1]))
    assert comparison_error(wrong_cutoff, expected, case)


@pytest.mark.parametrize(
    ("case_id", "actual_value", "expected_value", "matches"),
    [
        ("orders_count", 1_000_000, 1_000_000, True),
        ("orders_count", 1_000_001, 1_000_000, False),
        ("delivered_orders", True, 1, False),
        ("delivered_orders", "1", 1, False),
        ("total_payments", "42420000.1000", "42420000.10", True),
        ("total_payments", "42420000.11", "42420000.10", False),
        ("total_payments", None, None, True),
        ("total_payments", None, "0", False),
    ],
)
def test_counts_and_monetary_totals_compare_exactly(
    case_id, actual_value, expected_value, matches
):
    case = CASES[case_id]
    columns = [case["columns"][0]["reference_column"]]
    expected = result(columns, (expected_value,))
    actual = result(["alias"], (actual_value,))

    assert (comparison_error(actual, expected, case) is None) is matches


@pytest.mark.parametrize("actual_value", ["NaN", "sNaN", "Infinity", "not a number", True])
def test_rejects_invalid_monetary_values(actual_value):
    expected = result(["total_payment"], ("1",))
    actual = result(["alias"], (actual_value,))

    assert "expected a finite decimal number" in comparison_error(
        actual, expected, CASES["total_payments"]
    )


@pytest.mark.parametrize("actual_label", ["1", 1, " 001"])
def test_text_labels_are_compared_exactly(actual_label):
    case = CASES["orders_by_status"]
    expected = result(["order_status", "order_count"], ("001", 2))
    actual = result(["status", "count"], (actual_label, 2))

    assert comparison_error(actual, expected, case)


@pytest.mark.parametrize("case_id", ["items_per_order", "average_payment_per_order"])
def test_averages_use_inclusive_absolute_tolerance(case_id):
    case = CASES[case_id]
    rule = case["columns"][0]
    assert rule["abs_tolerance"] == Decimal("0.000001")
    expected = result([rule["reference_column"]], ("1000000",))

    for value in ("1000000.000001", "999999.999999"):
        assert comparison_error(result(["alias"], (value,)), expected, case) is None
    for value in (
        "1000000.0000011",
        "999999.9999989",
        "1000000.01",
        "1000000.00000100000000000000000000000001",
        "999999.99999899999999999999999999999999",
        None,
    ):
        assert comparison_error(result(["alias"], (value,)), expected, case)


@pytest.mark.parametrize("values", [[], [("1.0",), ("1.0",)]])
def test_average_reference_must_produce_one_row(values):
    case = CASES["items_per_order"]
    expected = result(["average_items"], *values)
    actual = result(["alias"], ("1.0",))

    assert comparison_error(actual, expected, case) == (
        "Reference result: average comparisons require a single reference row"
    )


def test_uses_columns_metadata_for_projection_order():
    case = CASES["orders_by_status"]
    expected = result(["order_status", "order_count"], ("shipped", 15))
    actual = result(["label", "quantity"], ("shipped", 15))
    actual["rows"] = [{"quantity": 15, "label": "shipped"}]

    assert comparison_error(actual, expected, case) is None
    actual["columns"].reverse()
    assert "expected a text label" in comparison_error(actual, expected, case)


def test_empty_results_still_require_the_correct_column_count():
    case = CASES["orders_by_status"]
    expected = result(["order_status", "order_count"])

    assert comparison_error(result(["label", "quantity"]), expected, case) is None
    assert comparison_error(result(["label"]), expected, case) == (
        "Agent result: expected 2 columns, got 1"
    )


def test_rejects_extra_projection_columns_even_with_matching_values():
    case = CASES["orders_by_status"]
    expected = result(["order_status", "order_count"], ("shipped", 15))
    actual = result(["label", "quantity", "extra"], ("shipped", 15, 15))

    assert comparison_error(actual, expected, case) == (
        "Agent result: expected 2 columns, got 3"
    )


def test_reference_projection_must_match_configured_names_and_order():
    case = CASES["orders_by_status"]
    expected = result(["order_count", "order_status"], (15, "shipped"))
    actual = result(["label", "quantity"], ("shipped", 15))

    assert comparison_error(actual, expected, case) == (
        "Reference result: reference columns do not match the configured order and names"
    )


@pytest.mark.parametrize(
    ("changes", "reason"),
    [
        ({"columns": ["name", "name"]}, "duplicate column names"),
        ({"columns": None}, "missing or invalid columns metadata"),
        ({"columns": ["label", 1]}, "missing or invalid columns metadata"),
        ({"rows": None}, "missing or invalid rows list"),
        ({"rows": [[15, "shipped"]]}, "row 1 does not match the columns metadata"),
        ({"rows": [{"label": "shipped"}]}, "row 1 does not match the columns metadata"),
        (
            {"rows": [{"label": "shipped", "different": 15}]},
            "row 1 does not match the columns metadata",
        ),
        ({"returned_row_count": 2}, "returned_row_count does not match the rows list"),
        ({"returned_row_count": True}, "returned_row_count does not match the rows list"),
        ({"is_error": 0}, "missing or invalid is_error flag"),
        ({"truncated": "false"}, "missing or invalid truncated flag"),
        ({"truncated": True}, "SQL result was truncated"),
    ],
)
def test_rejects_malformed_or_truncated_results(changes, reason):
    case = CASES["orders_by_status"]
    expected = result(["order_status", "order_count"], ("shipped", 15))
    actual = result(["label", "quantity"], ("shipped", 15)) | changes

    assert comparison_error(actual, expected, case) == f"Agent result: {reason}"


@pytest.mark.parametrize(
    ("missing", "reason"),
    [
        ("is_error", "missing or invalid is_error flag"),
        ("truncated", "missing or invalid truncated flag"),
        ("columns", "missing or invalid columns metadata"),
        ("rows", "missing or invalid rows list"),
        ("returned_row_count", "returned_row_count does not match the rows list"),
    ],
)
def test_requires_result_metadata(missing, reason):
    expected = result(["order_count"], (5,))
    actual = result(["alias"], (5,))
    del actual[missing]

    assert comparison_error(actual, expected, CASES["orders_count"]) == (
        f"Agent result: {reason}"
    )


def test_rejects_an_incomplete_result_with_a_successful_execution():
    case = CASES["orders_by_status"]
    expected = result(["order_status", "order_count"], ("shipped", 15), ("pending", 5))
    actual = result(["label", "quantity"], ("shipped", 15))

    assert comparison_error(actual, expected, case) == "Expected 2 rows, got 1"


@pytest.mark.parametrize(
    ("changes", "reason"),
    [
        ({"truncated": True}, "SQL result was truncated"),
        ({"columns": ["duplicate", "duplicate"]}, "duplicate column names"),
        ({"is_error": True, "error": "SQL execution failed."}, "SQL execution failed."),
    ],
)
def test_reports_invalid_references(changes, reason):
    case = CASES["orders_by_status"]
    expected = result(["order_status", "order_count"], ("shipped", 15)) | changes
    actual = result(["label", "quantity"], ("shipped", 15))

    assert comparison_error(actual, expected, case) == f"Reference result: {reason}"


@pytest.mark.parametrize(
    ("actual", "execution_success", "error"),
    [
        (result(["alias"], (5,)), True, None),
        (result(["alias"], (5,)) | {"truncated": True}, True, "SQL result was truncated"),
        ({"is_error": True, "error": "Query timed out."}, False, "Query timed out."),
        (None, False, "expected a SQL result dictionary"),
    ],
)
def test_case_report_records_comparison_failures(actual, execution_success, error):
    case = CASES["orders_count"]
    expected = result(["order_count"], (5,))

    def invoke(state):
        assert state["question"] == case["question"]
        return state | {"query_result": actual, "generated_sql": "SELECT COUNT(*)"}

    report = evaluate_case(case, SimpleNamespace(invoke=invoke), expected)

    assert report["execution_success"] is execution_success
    assert report["correct"] is (error is None)
    assert report["error"] == (f"Agent result: {error}" if error else None)
