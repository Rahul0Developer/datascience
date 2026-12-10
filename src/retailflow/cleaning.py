"""Module 2 — Cleaning / normalization (Bronze -> canonical pre-validation frame).

Purely syntactic standardization; no records are dropped here. Business
validation lives in retailflow.validation so that every rejection has a single,
testable owner and an explicit reason string.
"""

from __future__ import annotations

import hashlib

import pandas as pd

SILVER_COLUMNS: tuple[str, ...] = (
    "invoice", "stock_code", "description", "quantity", "invoice_date",
    "price", "customer_id", "country", "transaction_type",
    "is_special_stock_code", "line_key", "_source_file", "_source_sheet",
    "_batch_id", "_ingested_at", "_row_num",
)


def classify_transaction(invoice: str | None, quantity) -> str:
    """Classify an event; nullable pandas string values are treated as missing."""
    inv = "" if pd.isna(invoice) else str(invoice).upper()
    if pd.isna(quantity):
        return "unknown"
    q = int(quantity)
    if inv.startswith("C"):
        return "cancellation"
    if inv.startswith("A"):
        return "adjustment"
    if q > 0:
        return "sale"
    if q < 0:
        return "adjustment"
    return "unknown"


def compute_line_key(row: pd.Series) -> str:
    parts = (
        "" if pd.isna(row["invoice"]) else str(row["invoice"]),
        "" if pd.isna(row["stock_code"]) else str(row["stock_code"]),
        "" if pd.isna(row["quantity"]) else str(int(row["quantity"])),
        "" if pd.isna(row["price"]) else f"{float(row['price']):.4f}",
        "" if pd.isna(row["invoice_date"]) else pd.Timestamp(row["invoice_date"]).isoformat(),
    )
    return hashlib.sha1("|".join(parts).encode()).hexdigest()[:32]


def clean_data(
    bronze: pd.DataFrame,
    special_stock_codes: tuple[str, ...] = ("POST", "C2", "M", "D", "B"),
) -> pd.DataFrame:
    """Normalize Bronze without dropping rows or inventing values."""
    df = bronze.copy()

    for col in ("invoice", "stock_code", "country"):
        df[col] = df[col].astype("string").str.strip().replace({"": pd.NA})
    df["description"] = (
        df["description"].astype("string")
        .str.replace(r"\s+", " ", regex=True).str.strip().replace({"": pd.NA})
    )

    df["quantity"] = pd.to_numeric(df["quantity"], errors="coerce").astype("Int64")
    df["price"] = pd.to_numeric(df["price"], errors="coerce").astype("Float64")
    df["invoice_date"] = pd.to_datetime(df["invoice_date"], errors="coerce")
    df["customer_id"] = (
        df["customer_id"].astype("string").str.strip()
        .replace({"": pd.NA, "nan": pd.NA})
    )

    df["transaction_type"] = [
        classify_transaction(inv, qty)
        for inv, qty in zip(df["invoice"], df["quantity"], strict=True)
    ]
    specials = {s.upper() for s in special_stock_codes}
    df["is_special_stock_code"] = df["stock_code"].isin(specials).fillna(False).astype(bool)
    df["line_key"] = df.apply(compute_line_key, axis=1)
    return df[list(SILVER_COLUMNS)]
