from __future__ import annotations

import sqlite3
from pathlib import Path

import pandas as pd
import pytest

pytest.importorskip("streamlit")

from streamlit.testing.v1 import AppTest


def test_streamlit_dashboard_renders_from_gold_sqlite(tmp_path, monkeypatch):
    database = tmp_path / "retailflow.db"
    fact = pd.DataFrame(
        {
            "invoice_id": ["10001", "C10001"],
            "product_id": ["P-01", "P-01"],
            "customer_id": ["12345", "12345"],
            "country": ["United Kingdom", "United Kingdom"],
            "transaction_date": ["2011-01-01 10:00:00", "2011-01-01 11:00:00"],
            "quantity": [2, -1],
            "unit_price": [5.0, 5.0],
            "revenue": [10.0, -5.0],
            "transaction_type": ["sale", "cancellation"],
            "is_special_stock_code": [False, False],
            "needs_review": [False, True],
            "_batch_id": ["batch-a", "batch-a"],
        }
    )
    customers = pd.DataFrame(
        {
            "customer_id": ["12345"],
            "country": ["United Kingdom"],
            "first_transaction_date": ["2011-01-01"],
            "last_transaction_date": ["2011-01-01"],
            "total_orders": [1],
            "total_net_revenue": [5.0],
        }
    )
    products = pd.DataFrame(
        {
            "product_id": ["P-01"],
            "description": ["Sample product"],
            "total_quantity": [1],
            "total_revenue": [5.0],
            "order_count": [2],
        }
    )
    with sqlite3.connect(database) as connection:
        fact.to_sql("fact_sales", connection, index=False, if_exists="replace")
        customers.to_sql("dim_customer", connection, index=False, if_exists="replace")
        products.to_sql("dim_product", connection, index=False, if_exists="replace")

    monkeypatch.setenv("RETAILFLOW_SQLITE_PATH", str(database))
    app_path = (
        Path(__file__).resolve().parents[1]
        / "src"
        / "retailflow"
        / "dashboard.py"
    )
    app = AppTest.from_file(str(app_path)).run()

    assert not app.exception
    assert any(element.value == "RetailFlow Analytics" for element in app.title)
