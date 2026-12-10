"""Optional Streamlit dashboard for RetailFlow's SQLite Gold tables.

Run with:
    python -m pip install -e ".[dashboard]"
    streamlit run src/retailflow/dashboard.py
"""

from __future__ import annotations

import os
import sqlite3
from pathlib import Path

import pandas as pd

from retailflow.config import load_settings


TABLE_NAMES = (
    "fact_sales",
    "dim_customer",
    "dim_product",
    "daily_sales_summary",
    "country_sales_summary",
)


def load_dashboard_data(database_path: str | Path) -> dict[str, pd.DataFrame]:
    """Load available Gold tables from a SQLite database without requiring Streamlit."""
    path = Path(database_path)
    if not path.is_file():
        raise FileNotFoundError(f"RetailFlow SQLite database not found: {path}")

    with sqlite3.connect(path) as connection:
        available = {
            row[0]
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
        }
        return {
            table: pd.read_sql_query(f'SELECT * FROM "{table}"', connection)
            if table in available
            else pd.DataFrame()
            for table in TABLE_NAMES
        }


def enrich_fact_sales(
    fact_sales: pd.DataFrame,
    dim_customer: pd.DataFrame,
) -> pd.DataFrame:
    """Attach customer country to fact rows for dashboard filtering."""
    fact = fact_sales.copy()
    if "country" in fact.columns:
        return fact
    if {"customer_id", "country"}.issubset(dim_customer.columns):
        countries = dim_customer[["customer_id", "country"]].drop_duplicates("customer_id")
        return fact.merge(countries, on="customer_id", how="left", validate="many_to_one")
    fact["country"] = pd.NA
    return fact


def filter_fact_sales(
    fact_sales: pd.DataFrame,
    *,
    start_date=None,
    end_date=None,
    country: str | None = None,
    transaction_type: str | None = None,
) -> pd.DataFrame:
    """Apply dashboard filters to fact rows; None means no filter."""
    if fact_sales.empty:
        return fact_sales.copy()

    filtered = fact_sales.copy()
    dates = pd.to_datetime(filtered["transaction_date"], errors="coerce").dt.date
    if start_date is not None:
        filtered = filtered.loc[dates >= pd.Timestamp(start_date).date()]
        dates = dates.loc[filtered.index]
    if end_date is not None:
        filtered = filtered.loc[dates <= pd.Timestamp(end_date).date()]
    if country and country != "All":
        if country == "(unknown)":
            filtered = filtered.loc[filtered["country"].isna()]
        else:
            filtered = filtered.loc[filtered["country"] == country]
    if transaction_type and transaction_type != "All":
        filtered = filtered.loc[filtered["transaction_type"] == transaction_type]
    return filtered.copy()


def compute_kpis(fact_sales: pd.DataFrame) -> dict[str, float | int]:
    """Compute the project-defined revenue KPIs from filtered fact rows."""
    if fact_sales.empty:
        return {
            "net_revenue": 0.0,
            "gross_revenue": 0.0,
            "cancellation_revenue": 0.0,
            "adjustment_revenue": 0.0,
            "orders": 0,
            "customers": 0,
            "average_order_value": 0.0,
            "review_lines": 0,
        }

    revenue = pd.to_numeric(fact_sales["revenue"], errors="coerce").fillna(0)
    transaction_type = fact_sales["transaction_type"].astype("string")
    sale_invoices = fact_sales.loc[transaction_type.eq("sale"), "invoice_id"].nunique()
    net_revenue = float(revenue.sum())
    return {
        "net_revenue": round(net_revenue, 2),
        "gross_revenue": round(float(revenue.loc[transaction_type.eq("sale")].sum()), 2),
        "cancellation_revenue": round(float(revenue.loc[transaction_type.eq("cancellation")].sum()), 2),
        "adjustment_revenue": round(float(revenue.loc[transaction_type.eq("adjustment")].sum()), 2),
        "orders": int(sale_invoices),
        "customers": int(fact_sales["customer_id"].nunique(dropna=True)),
        "average_order_value": round(net_revenue / sale_invoices, 2) if sale_invoices else 0.0,
        "review_lines": int(fact_sales["needs_review"].fillna(False).astype(bool).sum()),
    }


def main() -> None:
    try:
        import streamlit as st
    except ImportError as exc:  # pragma: no cover - optional runtime dependency
        raise RuntimeError(
            "Streamlit is optional. Install it with python -m pip install -e .[dashboard]."
        ) from exc

    settings = load_settings()
    database = Path(os.environ.get("RETAILFLOW_SQLITE_PATH", str(settings.sqlite_path)))
    st.set_page_config(page_title="RetailFlow Analytics", page_icon="📊", layout="wide")
    st.title("RetailFlow Analytics")
    st.caption("Retail transaction quality and business performance")

    try:
        data = load_dashboard_data(database)
    except FileNotFoundError as exc:
        st.error(str(exc))
        st.info("Run the RetailFlow pipeline first to create the SQLite Gold database.")
        return

    fact = enrich_fact_sales(data["fact_sales"], data["dim_customer"])
    if fact.empty:
        st.info("The Gold fact table is empty. Run the pipeline with a source dataset.")
        return

    timestamps = pd.to_datetime(fact["transaction_date"], errors="coerce").dropna()
    min_date = timestamps.min().date()
    max_date = timestamps.max().date()
    st.sidebar.header("Filters")
    selected_range = st.sidebar.date_input(
        "Transaction date range",
        value=(min_date, max_date),
        min_value=min_date,
        max_value=max_date,
    )
    if isinstance(selected_range, (tuple, list)) and len(selected_range) == 2:
        start_date, end_date = selected_range
    elif isinstance(selected_range, (tuple, list)) and len(selected_range) == 1:
        start_date = end_date = selected_range[0]
    else:
        start_date, end_date = min_date, max_date

    countries = sorted(fact["country"].dropna().astype(str).unique().tolist())
    country_options = ["All", *countries]
    if fact["country"].isna().any():
        country_options.append("(unknown)")
    selected_country = st.sidebar.selectbox("Country", country_options)
    transaction_options = ["All", *sorted(fact["transaction_type"].dropna().astype(str).unique())]
    selected_type = st.sidebar.selectbox("Transaction type", transaction_options)

    filtered = filter_fact_sales(
        fact,
        start_date=start_date,
        end_date=end_date,
        country=selected_country,
        transaction_type=selected_type,
    )
    kpis = compute_kpis(filtered)

    columns = st.columns(4)
    columns[0].metric("Net revenue", f"£{kpis['net_revenue']:,.2f}")
    columns[1].metric("Gross sales", f"£{kpis['gross_revenue']:,.2f}")
    columns[2].metric("Sale orders", f"{kpis['orders']:,}")
    columns[3].metric("Average order value", f"£{kpis['average_order_value']:,.2f}")

    second_row = st.columns(4)
    second_row[0].metric("Customers", f"{kpis['customers']:,}")
    second_row[1].metric("Cancellation revenue", f"£{kpis['cancellation_revenue']:,.2f}")
    second_row[2].metric("Adjustment revenue", f"£{kpis['adjustment_revenue']:,.2f}")
    second_row[3].metric("Review lines", f"{kpis['review_lines']:,}")

    if filtered.empty:
        st.warning("No fact rows match the selected filters.")
        return

    chart_data = filtered.copy()
    chart_data["sales_date"] = pd.to_datetime(chart_data["transaction_date"]).dt.date
    daily = chart_data.groupby("sales_date", as_index=False).agg(
        net_revenue=("revenue", "sum"),
    )
    left, right = st.columns(2)
    with left:
        st.subheader("Daily net revenue")
        st.line_chart(daily.set_index("sales_date"))
    with right:
        st.subheader("Revenue by transaction type")
        type_totals = chart_data.groupby("transaction_type")["revenue"].sum().sort_values(ascending=False)
        st.bar_chart(type_totals)

    st.subheader("Top products")
    products = chart_data.loc[
        ~chart_data["is_special_stock_code"].fillna(False).astype(bool)
    ].groupby("product_id", as_index=False).agg(
        quantity=("quantity", "sum"),
        revenue=("revenue", "sum"),
    )
    descriptions = data["dim_product"]
    if not descriptions.empty and {"product_id", "description"}.issubset(descriptions.columns):
        products = products.merge(descriptions[["product_id", "description"]], on="product_id", how="left")
    if not products.empty:
        st.dataframe(
            products.sort_values("revenue", ascending=False).head(10),
            use_container_width=True,
            hide_index=True,
        )
    else:
        st.info("No standard product rows match the selected filters.")

    st.subheader("Rows requiring review")
    review = filtered.loc[filtered["needs_review"].fillna(False).astype(bool)]
    st.dataframe(
        review[
            [
                column for column in (
                    "invoice_id", "product_id", "customer_id", "transaction_date",
                    "transaction_type", "revenue", "_batch_id",
                )
                if column in review.columns
            ]
        ],
        use_container_width=True,
        hide_index=True,
    )


if __name__ == "__main__":
    main()
