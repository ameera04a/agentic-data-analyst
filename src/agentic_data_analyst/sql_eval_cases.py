from decimal import Decimal
from typing import Literal, TypedDict


class ExactColumn(TypedDict):
    reference_column: str
    kind: Literal["count", "money", "text"]


class AverageColumn(TypedDict):
    reference_column: str
    kind: Literal["average"]
    abs_tolerance: Decimal


ColumnRule = ExactColumn | AverageColumn


class SqlEvalCase(TypedDict):
    id: str
    question: str
    reference_sql: str
    row_order: Literal["ordered", "unordered"]
    columns: tuple[ColumnRule, ...]


SQL_EVAL_CASES: list[SqlEvalCase] = [
    {
        "id": "orders_count",
        "row_order": "unordered",
        "columns": (
            {"reference_column": "order_count", "kind": "count"},
        ),
        "question": (
            "How many orders are in the dataset?"
        ),
        "reference_sql": """
            SELECT COUNT(*) AS order_count
            FROM public.orders
        """,
    },
    {
        "id": "total_payments",
        "row_order": "unordered",
        "columns": (
            {"reference_column": "total_payment", "kind": "money"},
        ),
        "question": (
            "What is the total payment value "
            "across all orders?"
        ),
        "reference_sql": """
            SELECT SUM(payment_value) AS total_payment
            FROM public.order_payments
        """,
    },
    {
        "id": "delivered_orders",
        "row_order": "unordered",
        "columns": (
            {"reference_column": "delivered_count", "kind": "count"},
        ),
        "question": (
            "How many orders have a delivered status?"
        ),
        "reference_sql": """
            SELECT COUNT(*) AS delivered_count
            FROM public.orders
            WHERE order_status = 'delivered'
        """,
    },
    {
        "id": "orders_by_status",
        "row_order": "unordered",
        "columns": (
            {"reference_column": "order_status", "kind": "text"},
            {"reference_column": "order_count", "kind": "count"},
        ),
        "question": (
            "How many orders belong to each "
            "order status?"
        ),
        "reference_sql": """
            SELECT
                order_status,
                COUNT(*) AS order_count
            FROM public.orders
            GROUP BY order_status
            ORDER BY order_status
        """,
    },
    {
        "id": "payments_by_type",
        "row_order": "unordered",
        "columns": (
            {"reference_column": "payment_type", "kind": "text"},
            {"reference_column": "total_payment", "kind": "money"},
        ),
        "question": (
            "What is the total payment value "
            "for each payment type?"
        ),
        "reference_sql": """
            SELECT
                payment_type,
                SUM(payment_value) AS total_payment
            FROM public.order_payments
            GROUP BY payment_type
            ORDER BY payment_type
        """,
    },
    {
        "id": "top_payment_methods",
        "row_order": "ordered",
        "columns": (
            {"reference_column": "payment_type", "kind": "text"},
            {"reference_column": "total_payment", "kind": "money"},
        ),
        "question": (
            "Which three payment types have "
            "the highest total payment value? List them in descending "
            "order by total payment value, breaking ties alphabetically "
            "by payment type."
        ),
        "reference_sql": """
            SELECT
                payment_type,
                SUM(payment_value) AS total_payment
            FROM public.order_payments
            GROUP BY payment_type
            ORDER BY total_payment DESC, payment_type
            LIMIT 3
        """,
    },
    {
        "id": "top_customer_states",
        "row_order": "ordered",
        "columns": (
            {"reference_column": "customer_state", "kind": "text"},
            {"reference_column": "total_payment", "kind": "money"},
        ),
        "question": (
            "Which five customer states have "
            "the highest total payment value? List them in descending "
            "order by total payment value, breaking ties alphabetically "
            "by customer state."
        ),
        "reference_sql": """
            SELECT
                c.customer_state,
                SUM(p.payment_value) AS total_payment
            FROM public.customers AS c
            JOIN public.orders AS o
                ON c.customer_id = o.customer_id
            JOIN public.order_payments AS p
                ON o.order_id = p.order_id
            GROUP BY c.customer_state
            ORDER BY total_payment DESC, c.customer_state
            LIMIT 5
        """,
    },
    {
        "id": "items_per_order",
        "row_order": "unordered",
        "columns": (
            {
                "reference_column": "average_items",
                "kind": "average",
                "abs_tolerance": Decimal("0.000001"),
            },
        ),
        "question": (
            "What is the average number of "
            "items per order that has at least "
            "one order item?"
        ),
        "reference_sql": """
            SELECT AVG(item_count) AS average_items
            FROM (
                SELECT
                    order_id,
                    COUNT(*) AS item_count
                FROM public.order_items
                GROUP BY order_id
            ) AS order_counts
        """,
    },
    {
        "id": "top_product_categories",
        "row_order": "ordered",
        "columns": (
            {"reference_column": "product_category_name", "kind": "text"},
            {"reference_column": "total_item_price", "kind": "money"},
        ),
        "question": (
            "Which five product categories have "
            "the highest total item price, "
            "excluding freight? List them in descending order by total "
            "item price, breaking ties alphabetically by product category "
            "name."
        ),
        "reference_sql": """
            SELECT
                p.product_category_name,
                SUM(oi.price) AS total_item_price
            FROM public.order_items AS oi
            JOIN public.products AS p
                ON oi.product_id = p.product_id
            WHERE p.product_category_name IS NOT NULL
            GROUP BY p.product_category_name
            ORDER BY total_item_price DESC,
                     p.product_category_name
            LIMIT 5
        """,
    },
    {
        "id": "average_payment_per_order",
        "row_order": "unordered",
        "columns": (
            {
                "reference_column": "average_payment",
                "kind": "average",
                "abs_tolerance": Decimal("0.000001"),
            },
        ),
        "question": (
            "What is the average total payment "
            "value per order with recorded payments?"
        ),
        "reference_sql": """
            SELECT AVG(order_payment) AS average_payment
            FROM (
                SELECT
                    order_id,
                    SUM(payment_value) AS order_payment
                FROM public.order_payments
                GROUP BY order_id
            ) AS payment_totals
        """,
    },
]
