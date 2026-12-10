"""Module 5 — Gold-layer analytics tables (built from Silver-valid rows).

Definitions (docs/data_contract.md) — hand-checked in tests/test_gold.py:
  * line_revenue        = quantity * price  (signed; cancellations/adjustments
                        carry negative quantities by construction)
  * gross_revenue       = Σ line_revenue where transaction_type == 'sale'
  * cancellation_revenue= Σ line_revenue where transaction_type == 'cancellation'
                        (negative number)
  * adjustment_revenue  = Σ line_revenue where transaction_type == 'adjustment'
  * net_revenue         = gross + cancellation + adjustment
  * average_order_value = net_revenue / distinct sale invoices
Special stock codes (POST/C2/M/D/B) are EXCLUDED from product-level tables
(dim_product, top products) but INCLUDED in invoice/revenue facts, because
postage is real revenue even though it is not a product. This choice is
documented and tested.
"""

from __future__ import annotations

import pandas as pd


def add_line_revenue(silver: pd.DataFrame) -> pd.DataFrame:
    df = silver.copy()
    qty = pd.to_numeric(df["quantity"], errors="coerce").astype(float)
    price = pd.to_numeric(df["price"], errors="coerce").astype(float)
    df["line_revenue"] = (qty * price).round(2)
    return df


def fact_sales(silver: pd.DataFrame) -> pd.DataFrame:
    """One row per validated line item — the analytic fact table."""
    df = add_line_revenue(silver)
    return pd.DataFrame(
        {
            "invoice_id": df["invoice"],
            "product_id": df["stock_code"],
            "customer_id": df["customer_id"],
            "country": df["country"],
            "transaction_date": df["invoice_date"],
            "quantity": df["quantity"],
            "unit_price": df["price"],
            "revenue": df["line_revenue"],
            "transaction_type": df["transaction_type"],
            "is_special_stock_code": df["is_special_stock_code"],
            "needs_review": df["needs_review"],
            "_batch_id": df["_batch_id"],
        }
    )


def dim_customer(silver: pd.DataFrame) -> pd.DataFrame:
    df = add_line_revenue(silver)
    known = df[df["customer_id"].notna()]
    if known.empty:
        return pd.DataFrame(
            columns=[
                "customer_id", "country", "first_transaction_date",
                "last_transaction_date", "total_orders", "total_net_revenue",
            ]
        )
    g = known.groupby("customer_id", dropna=False)
    out = pd.DataFrame(
        {
            "country": g["country"].agg(lambda s: s.mode().iat[0] if not s.mode().empty else None),
            "first_transaction_date": g["invoice_date"].min(),
            "last_transaction_date": g["invoice_date"].max(),
            "total_orders": g["invoice"].nunique(),
            "total_net_revenue": g["line_revenue"].sum().round(2),
        }
    ).reset_index()
    return out


def dim_product(silver: pd.DataFrame) -> pd.DataFrame:
    """Product rollup EXCLUDING special stock codes (postage/manual/discount...)."""
    df = add_line_revenue(silver)
    df = df[~df["is_special_stock_code"]]
    if df.empty:
        return pd.DataFrame(
            columns=["product_id", "description", "total_quantity", "total_revenue", "order_count"]
        )
    g = df.groupby("stock_code", dropna=False)
    out = pd.DataFrame(
        {
            # most frequent non-null description wins (descriptions vary in casing/typos)
            "description": g["description"].agg(
                lambda s: s.dropna().mode().iat[0] if not s.dropna().mode().empty else None
            ),
            "total_quantity": g["quantity"].sum(),
            "total_revenue": g["line_revenue"].sum().round(2),
            "order_count": g["invoice"].nunique(),
        }
    ).rename_axis("product_id").reset_index()
    return out


def daily_sales_summary(silver: pd.DataFrame) -> pd.DataFrame:
    df = add_line_revenue(silver)
    df["sales_date"] = pd.to_datetime(df["invoice_date"]).dt.date
    g = df.groupby("sales_date")
    sales = df[df["transaction_type"] == "sale"].groupby("sales_date")
    canc = df[df["transaction_type"] == "cancellation"].groupby("sales_date")
    adj = df[df["transaction_type"] == "adjustment"].groupby("sales_date")
    out = pd.DataFrame(
        {
            "total_invoices": g["invoice"].nunique(),
            "total_units": g["quantity"].sum(),
            "gross_sales": sales["line_revenue"].sum().round(2),
            "cancellation_revenue": canc["line_revenue"].sum().round(2),
            "adjustment_revenue": adj["line_revenue"].sum().round(2),
        }
    )
    out["net_sales"] = (
        out["gross_sales"].fillna(0)
        + out["cancellation_revenue"].fillna(0)
        + out["adjustment_revenue"].fillna(0)
    ).round(2)
    out["return_cancellation_lines"] = canc.size().reindex(out.index).fillna(0).astype(int)
    return out.rename_axis("sales_date").reset_index()


def country_sales_summary(silver: pd.DataFrame) -> pd.DataFrame:
    df = add_line_revenue(silver)
    g = df.groupby("country", dropna=False)
    out = pd.DataFrame(
        {
            "total_invoices": g["invoice"].nunique(),
            "total_units": g["quantity"].sum(),
            "gross_sales": (
                df[df["transaction_type"] == "sale"]
                .groupby("country", dropna=False)["line_revenue"]
                .sum()
                .round(2)
            ),
            "net_sales": g["line_revenue"].sum().round(2),
        }
    )
    return out.rename_axis("country").reset_index()
