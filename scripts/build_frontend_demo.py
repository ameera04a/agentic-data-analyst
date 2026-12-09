"""Build public aggregate snapshots offline from the local Olist release."""

import csv
import json
import sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TABLES = {
    "orders": ("orders", ["order_id", "customer_id", "order_purchase_timestamp"]),
    "customers": ("customers", ["customer_id", "customer_state"]),
    "order_payments": ("order_payments", ["order_id", "payment_type", "payment_value"]),
    "order_items": ("order_items", ["order_id", "product_id", "price"]),
    "products": ("products", ["product_id", "product_category_name"]),
}
REPORTS = [
    (
        "monthly",
        "Monthly order trends",
        "How did order volume change each month?",
        "SELECT substr(CAST(order_purchase_timestamp AS text), 1, 7) AS month, count(*) AS orders\nFROM orders\nGROUP BY 1 ORDER BY 1",
    ),
    (
        "states",
        "Payments by state",
        "Which customer states recorded the highest payment value?",
        "SELECT customer_state, round(sum(payment_value), 2) AS payment_value\nFROM order_payments JOIN orders USING (order_id) JOIN customers USING (customer_id)\nGROUP BY customer_state ORDER BY payment_value DESC",
    ),
    (
        "methods",
        "Payment methods",
        "How many payments used each payment method?",
        "SELECT payment_type, count(*) AS payments\nFROM order_payments GROUP BY payment_type ORDER BY payments DESC",
    ),
    (
        "categories",
        "Product category performance",
        "Which ten product categories sold the most items?",
        "SELECT product_category_name, count(*) AS items_sold\nFROM order_items JOIN products USING (product_id) WHERE product_category_name IS NOT NULL\nGROUP BY product_category_name ORDER BY items_sold DESC, product_category_name LIMIT 10",
    ),
    (
        "orders",
        "Total order count",
        "How many orders are in the Olist dataset?",
        "SELECT count(*) AS orders FROM orders",
    ),
]


def main():
    db = sqlite3.connect(":memory:")
    db.row_factory = sqlite3.Row
    for table, (source, fields) in TABLES.items():
        db.execute(f"CREATE TABLE {table} ({', '.join(fields)})")
        with (ROOT / f"data/raw/olist_{source}_dataset.csv").open(
            encoding="utf-8", newline=""
        ) as stream:
            db.executemany(
                f"INSERT INTO {table} VALUES ({', '.join('?' for _ in fields)})",
                (
                    [row[key] or None for key in fields]
                    for row in csv.DictReader(stream)
                ),
            )
    reports = []
    for slug, title, question, sql in REPORTS:
        rows = [dict(row) for row in db.execute(sql)]
        first = rows[0]
        if slug == "monthly":
            peak = max(rows, key=lambda r: r["orders"])
            answer = f"The highest monthly volume was {peak['orders']:,} orders in {peak['month']}. The series includes only months with recorded orders."
        elif slug == "orders":
            answer = f"The dataset contains {first['orders']:,} orders across all order statuses."
        else:
            label, value = first.values()
            answer = f"{label} ranks first with {value:,} {list(first)[1].replace('_', ' ')}."
        reports.append(
            {
                "id": slug,
                "title": title,
                "question": question,
                "generated_sql": sql,
                "answer": answer,
                "query_result": {
                    "columns": list(first),
                    "rows": rows,
                    "truncated": False,
                },
            }
        )
    output = ROOT / "frontend/src/demo.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(reports, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
