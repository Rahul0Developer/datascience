from __future__ import annotations

import pandas as pd

from retailflow.cleaning import clean_data
from retailflow.gold import (
    country_sales_summary,
    daily_sales_summary,
    dim_customer,
    dim_product,
    fact_sales,
)


def make_silver():
    raw = pd.DataFrame([
        {"Invoice": "1001", "StockCode": "P1", "Description": "Widget", "Quantity": 2,
         "InvoiceDate": "2011-01-01 10:00:00", "Price": 10.0, "Customer ID": "10", "Country": "UK"},
        {"Invoice": "C1001", "StockCode": "P1", "Description": "Widget", "Quantity": -1,
         "InvoiceDate": "2011-01-01 11:00:00", "Price": 10.0, "Customer ID": "10", "Country": "UK"},
        {"Invoice": "1002", "StockCode": "POST", "Description": "Postage", "Quantity": 1,
         "InvoiceDate": "2011-01-02 10:00:00", "Price": 2.0, "Customer ID": None, "Country": "UK"},
    ])
    canonical = raw.rename(columns={
        "Invoice": "invoice", "StockCode": "stock_code",
        "Description": "description", "Quantity": "quantity",
        "InvoiceDate": "invoice_date", "Price": "price",
        "Customer ID": "customer_id", "Country": "country",
    })
    return clean_data(canonical.assign(
        _source_file="fixture.csv", _source_sheet="fixture", _batch_id="b1",
        _ingested_at=pd.Timestamp("2011-01-01"), _row_num=[1, 2, 3],
    )).assign(needs_review=[False, False, True])


def test_fact_sales_signed_revenue_and_special_code_retained():
    fact = fact_sales(make_silver())
    assert fact["revenue"].tolist() == [20.0, -10.0, 2.0]
    assert fact["is_special_stock_code"].tolist() == [False, False, True]
    assert fact["country"].tolist() == ["UK", "UK", "UK"]


def test_product_dimension_excludes_special_stock_codes():
    products = dim_product(make_silver())
    assert products["product_id"].tolist() == ["P1"]
    assert products.iloc[0]["total_revenue"] == 10.0


def test_daily_summary_separates_sales_cancellations_and_adjustments():
    daily = daily_sales_summary(make_silver()).set_index("sales_date")
    day = pd.Timestamp("2011-01-01").date()
    assert daily.loc[day, "gross_sales"] == 20.0
    assert daily.loc[day, "cancellation_revenue"] == -10.0
    assert daily.loc[day, "net_sales"] == 10.0


def test_customer_dimension_omits_unknown_customer():
    customers = dim_customer(make_silver())
    assert customers["customer_id"].tolist() == ["10"]


def test_country_summary_reconciles_net_sales():
    summary = country_sales_summary(make_silver())
    assert summary.loc[0, "net_sales"] == 12.0



def test_country_summary_includes_gross_sales_for_unknown_country():
    silver = make_silver()
    silver.loc[0, "country"] = pd.NA

    summary = country_sales_summary(silver)
    unknown_country = summary.loc[summary["country"].isna()].iloc[0]

    assert unknown_country["gross_sales"] == 20.0
    assert unknown_country["net_sales"] == 20.0
