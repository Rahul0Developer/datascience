from __future__ import annotations

import sqlite3

import pandas as pd
import pytest

from retailflow.dashboard import (
    compute_kpis,
    enrich_fact_sales,
    filter_fact_sales,
    load_dashboard_data,
)


def make_fact():
    return pd.DataFrame(
        {
            "invoice_id": ["1001", "C1001", "A1002"],
            "product_id": ["P1", "P1", "P2"],
            "customer_id": ["10", "10", None],
            "transaction_date": [
                "2011-01-01 10:00:00",
                "2011-01-01 11:00:00",
                "2011-01-02 12:00:00",
            ],
            "country": ["UK", "UK", "France"],
            "quantity": [2, -1, -1],
            "revenue": [20.0, -10.0, -5.0],
            "transaction_type": ["sale", "cancellation", "adjustment"],
            "is_special_stock_code": [False, False, False],
            "needs_review": [False, True, True],
            "_batch_id": ["b1", "b1", "b2"],
        }
    )


def test_filter_fact_sales_applies_date_country_and_type():
    fact = make_fact()
    filtered = filter_fact_sales(
        fact,
        start_date="2011-01-01",
        end_date="2011-01-01",
        country="UK",
        transaction_type="cancellation",
    )

    assert filtered["invoice_id"].tolist() == ["C1001"]


def test_filter_fact_sales_can_select_unknown_country():
    fact = make_fact().assign(country=["UK", None, "France"])
    filtered = filter_fact_sales(fact, country="(unknown)")

    assert filtered["invoice_id"].tolist() == ["C1001"]


def test_compute_kpis_uses_project_revenue_definitions():
    kpis = compute_kpis(make_fact())

    assert kpis["gross_revenue"] == 20.0
    assert kpis["cancellation_revenue"] == -10.0
    assert kpis["adjustment_revenue"] == -5.0
    assert kpis["net_revenue"] == 5.0
    assert kpis["orders"] == 1
    assert kpis["customers"] == 1
    assert kpis["average_order_value"] == 5.0
    assert kpis["review_lines"] == 2


def test_compute_kpis_handles_empty_fact():
    assert compute_kpis(make_fact().iloc[0:0])["net_revenue"] == 0.0


def test_load_dashboard_data_reads_existing_gold_tables(tmp_path):
    database = tmp_path / "retailflow.db"
    fact = make_fact()
    with sqlite3.connect(database) as connection:
        fact.to_sql("fact_sales", connection, index=False, if_exists="replace")
        pd.DataFrame({"product_id": ["P1"], "description": ["Widget"]}).to_sql(
            "dim_product", connection, index=False, if_exists="replace"
        )

    data = load_dashboard_data(database)

    assert len(data["fact_sales"]) == 3
    assert data["dim_product"].iloc[0]["description"] == "Widget"
    assert data["daily_sales_summary"].empty


def test_load_dashboard_data_reports_missing_database(tmp_path):
    with pytest.raises(FileNotFoundError, match="SQLite database not found"):
        load_dashboard_data(tmp_path / "missing.db")


def test_enrich_fact_sales_joins_country_from_customer_dimension():
    fact = make_fact().drop(columns="country")
    customers = pd.DataFrame(
        {
            "customer_id": ["10"],
            "country": ["United Kingdom"],
        }
    )

    enriched = enrich_fact_sales(fact, customers)

    assert enriched["country"].iloc[:2].tolist() == [
        "United Kingdom",
        "United Kingdom",
    ]
    assert pd.isna(enriched["country"].iloc[2])
