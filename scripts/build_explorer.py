"""Generate the public Explorer artifact from the same Olist release as ingestion."""

import csv
import json
import sqlite3
from pathlib import Path

from sqlalchemy.dialects.postgresql import dialect

from agentic_data_analyst.business_metadata import BUSINESS_METADATA
from agentic_data_analyst.ingestion import LOAD_SPECS
from agentic_data_analyst.models import Base

ROOT = Path(__file__).resolve().parents[1]
BUSINESS = ("orders", "customers", "order_payments", "products", "order_items")
# Each query starts at the grain of the measure. Payments and items never join.
CHARTS = [
    (
        "Orders",
        "Monthly orders",
        "All statuses, grouped by purchase month. Months without records are omitted.",
        "SELECT substr(order_purchase_timestamp,1,7) month, count(*) orders FROM orders GROUP BY 1 ORDER BY 1",
    ),
    (
        "Orders",
        "Orders by status",
        "One record per order across all statuses.",
        "SELECT order_status, count(*) orders FROM orders GROUP BY 1 ORDER BY 2 DESC",
    ),
    (
        "Orders",
        "Orders by customer state",
        "All orders, located by the customer record on the order.",
        "SELECT customer_state, count(*) orders FROM orders JOIN customers USING(customer_id) GROUP BY 1 ORDER BY 2 DESC",
    ),
    (
        "Customers",
        "Customers by state",
        "Distinct customer_unique_id within each state. A shopper may appear in several states.",
        "SELECT customer_state, count(DISTINCT customer_unique_id) customers FROM customers GROUP BY 1 ORDER BY 2 DESC",
    ),
    (
        "Customers",
        "Top customer cities",
        "Ten city and state pairs with the most distinct shoppers. City spellings follow the source.",
        "SELECT customer_city || ', ' || customer_state city, count(DISTINCT customer_unique_id) customers FROM customers GROUP BY 1 ORDER BY 2 DESC,1 LIMIT 10",
    ),
    (
        "Payments",
        "Payment method distribution",
        "Count of payment records. An order can have several payments.",
        "SELECT payment_type, count(*) payments FROM order_payments GROUP BY 1 ORDER BY 2 DESC",
    ),
    (
        "Payments",
        "Payment value by method",
        "Sum of payment values in Brazilian reais.",
        "SELECT payment_type, round(sum(payment_value),2) payment_value FROM order_payments GROUP BY 1 ORDER BY 2 DESC",
    ),
    (
        "Payments",
        "Payment value by state",
        "Total BRL paid, attributed to the customer state on the order.",
        "SELECT customer_state, round(sum(payment_value),2) payment_value FROM order_payments JOIN orders USING(order_id) JOIN customers USING(customer_id) GROUP BY 1 ORDER BY 2 DESC",
    ),
    (
        "Payments",
        "Monthly payment value",
        "Total BRL paid on orders purchased in each recorded month.",
        "SELECT substr(order_purchase_timestamp,1,7) month, round(sum(payment_value),2) payment_value FROM order_payments JOIN orders USING(order_id) GROUP BY 1 ORDER BY 1",
    ),
    (
        "Products",
        "Largest catalog categories",
        "Top ten named categories by number of catalog products.",
        "SELECT product_category_name, count(*) products FROM products WHERE product_category_name IS NOT NULL GROUP BY 1 ORDER BY 2 DESC,1 LIMIT 10",
    ),
    (
        "Products",
        "Top categories by merchandise sales",
        "Top ten named categories by summed item price in BRL, excluding freight.",
        "SELECT product_category_name, round(sum(price),2) sales FROM order_items JOIN products USING(product_id) WHERE product_category_name IS NOT NULL GROUP BY 1 ORDER BY 2 DESC,1 LIMIT 10",
    ),
    (
        "Products",
        "Item price distribution",
        "Number of sold items in each price band (BRL). Upper bounds are exclusive.",
        """SELECT CASE WHEN price < 50 THEN 'Under 50' WHEN price < 100 THEN '50–100'
     WHEN price < 250 THEN '100–250' WHEN price < 500 THEN '250–500' ELSE '500+' END price_band,
     count(*) items FROM order_items GROUP BY 1 ORDER BY min(price)""",
    ),
    (
        "Sellers",
        "Sellers by state",
        "Seller records grouped by state from the Olist seller source file.",
        "SELECT seller_state, count(*) sellers FROM sellers GROUP BY 1 ORDER BY 2 DESC",
    ),
    (
        "Reviews & delivery",
        "Review scores",
        "All scored review records from the Olist review file. Reviews apply to orders.",
        "SELECT review_score || CASE WHEN review_score = '1' THEN ' star' ELSE ' stars' END rating, count(*) reviews FROM reviews GROUP BY 1 ORDER BY 1",
    ),
    (
        "Reviews & delivery",
        "Average delivery duration",
        "Mean elapsed days from purchase to customer delivery for orders with both timestamps.",
        "SELECT round(avg(julianday(order_delivered_customer_date)-julianday(order_purchase_timestamp)),2) delivery_days FROM orders",
    ),
    (
        "Reviews & delivery",
        "Actual and estimated delivery by state",
        "Mean elapsed days from purchase, using only orders with actual and estimated delivery timestamps.",
        """SELECT customer_state,
     round(avg(julianday(order_delivered_customer_date)-julianday(order_purchase_timestamp)),2) actual_days,
     round(avg(julianday(order_estimated_delivery_date)-julianday(order_purchase_timestamp)),2) estimated_days
     FROM orders JOIN customers USING(customer_id) WHERE order_delivered_customer_date IS NOT NULL
     AND order_estimated_delivery_date IS NOT NULL GROUP BY 1 ORDER BY 2 DESC""",
    ),
]


def build():
    db = sqlite3.connect(":memory:")
    db.row_factory = sqlite3.Row
    tables = []
    for spec in LOAD_SPECS:
        if spec.table not in BUSINESS:
            continue
        model = Base.metadata.tables[spec.table]
        fields = [f"{c.name} {c.type}" for c in model.columns]
        db.execute(f"CREATE TABLE {spec.table} ({', '.join(fields)})")
        with (ROOT / "data/raw" / spec.filename).open(
            encoding="utf-8", newline=""
        ) as stream:
            reader = csv.reader(stream)
            header = [name.replace("_lenght", "_length") for name in next(reader)]
            if tuple(header) != spec.columns or list(model.columns.keys()) != header:
                raise ValueError(f"Unexpected column order in {spec.filename}")
            db.executemany(
                f"INSERT INTO {spec.table} VALUES ({','.join('?' for _ in fields)})",
                ([value or None for value in row] for row in reader),
            )
        tables.append(
            {
                "name": spec.table,
                "description": BUSINESS_METADATA[f"public.{spec.table}"].purpose,
                "rows": db.execute(f"SELECT count(*) FROM {spec.table}").fetchone()[0],
                "columns": [
                    {"name": c.name, "type": c.type.compile(dialect=dialect())}
                    for c in model.columns
                ],
                "relationships": sorted(
                    f"{fk.parent.name} → {fk.target_fullname}"
                    for fk in model.foreign_keys
                ),
            }
        )
    for table, source, field in [
        ("sellers", "sellers", "seller_state"),
        ("reviews", "order_reviews", "review_score"),
    ]:
        db.execute(f"CREATE TABLE {table} ({field} TEXT NOT NULL)")
        with (ROOT / f"data/raw/olist_{source}_dataset.csv").open(
            encoding="utf-8", newline=""
        ) as stream:
            db.executemany(
                f"INSERT INTO {table} VALUES (?)",
                ((r[field],) for r in csv.DictReader(stream)),
            )
    charts = []
    for group, title, note, query in CHARTS:
        cursor = db.execute(query)
        charts.append(
            {
                "group": group,
                "title": title,
                "note": note,
                "result": {
                    "columns": [c[0] for c in cursor.description],
                    "rows": [dict(row) for row in cursor],
                },
            }
        )
    counts = {t["name"]: t["rows"] for t in tables}
    metrics = {
        "Total orders": counts["orders"],
        "Payment records": counts["order_payments"],
        "Customers": db.execute(
            "SELECT count(DISTINCT customer_unique_id) FROM customers"
        ).fetchone()[0],
        "Sellers": db.execute("SELECT count(*) FROM sellers").fetchone()[0],
        "Products": counts["products"],
        "Customer states": db.execute(
            "SELECT count(DISTINCT customer_state) FROM customers"
        ).fetchone()[0],
        "Business tables": len(tables),
    }
    db.close()
    return {"metrics": metrics, "tables": tables, "charts": charts}


if __name__ == "__main__":
    (ROOT / "frontend/src/explorer.json").write_text(
        json.dumps(build(), ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
