"""Module 2 — Cleaning / normalization (Bronze -> canonical pre-validation frame).

Purely syntactic standardization; no records are dropped here. Business
validation lives in retailflow.validation so that every rejection has a single,
testable owner and an explicit reason string.

Documented transformations:
  * description: strip whitespace, collapse internal runs of spaces, title-case?
    -> NO case change (retailer uses caps deliberately); only whitespace fixed.
  * country: strip whitespace.
  * transaction_type classification from measured source conventions:
      - invoice starts with 'C'            -> 'cancellation'  (verified: always qty<0)
      - invoice starts with 'A'            -> 'adjustment'    ('A…' manual adjustments)
      - quantity < 0 otherwise             -> 'adjustment'    (CHECK/DAMAGED/?? rows)
      - quantity > 0                       -> 'sale'
      - quantity == 0                      -> 'unknown'       (review)
  * is_special_stock_code: POST/C2/M/D/B style codes excluded from product
    analytics but retained in the fact table (documented in data contract).
  * line_key: deterministic hash of (invoice, stock_code, quantity, price,
    invoice_date) used for duplicate detection. Description is deliberately NOT
    part of the key: measured evidence shows the same physical line item can
    appear with differently-spelled descriptions (e.g. "BUNTING , SPOTTY" vs
    "SPOTTY BUNTING", invoice 554084), while legitimate repeats of
    (invoice, stock_code) differ in quantity/price/timestamp and therefore do
    not collide.
"""

from __future__ import annotations

import hashlib

import pandas as pd

#: Silver column order after cleaning (before validation adds flags/reasons).
SILVER_COLUMNS: tuple[str, ...] = (
    "invoice",
    "stock_code",
    "description",
    "quantity",
    "invoice_date",
    "price",
    "customer_id",
    "country",
    "transaction_type",
    "is_special_stock_code",
    "line_key",
    "_source_file",
    "_source_sheet",
    "_batch_id",
    "_ingested_at",
    "_row_num",
)


def classify_transaction(invoice: str | None, quantity) -> str:
    """Business-event classification from verified source conventions."""
    inv = (invoice or "").upper()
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


def clean_data(bronze: pd.DataFrame, special_stock_codes: tuple[str, ...] = ("POST", "C2", "M", "D", "B")) -> pd.DataFrame:
    """Normalize a Bronze frame into the canonical pre-validation Silver frame.

    Never drops rows; never invents values. Unparseable numerics/dates stay NA
    so the validation engine can quarantine them with a precise reason.
    """
    df = bronze.copy()

    # --- text normalization -------------------------------------------------
    for col in ("invoice", "stock_code", "country"):
        df[col] = (
            df[col]
            .astype("string")
            .str.strip()
            .replace({"": pd.NA})
        )
    df["description"] = (
        df["description"]
        .astype("string")
        .str.replace(r"\s+", " ", regex=True)  # collapse doubled spaces/newlines
        .str.strip()
        .replace({"": pd.NA})
    )

    # --- numeric / temporal coercion (lossless where possible) --------------
    df["quantity"] = pd.to_numeric(df["quantity"], errors="coerce").astype("Int64")
    df["price"] = pd.to_numeric(df["price"], errors="coerce").astype("Float64")
    df["invoice_date"] = pd.to_datetime(df["invoice_date"], errors="coerce")
    df["customer_id"] = df["customer_id"].astype("string").str.strip().replace({"": pd.NA, "nan": pd.NA})

    # --- business classification --------------------------------------------
    df["transaction_type"] = [
        classify_transaction(inv, qty)
        for inv, qty in zip(df["invoice"], df["quantity"], strict=True)
    ]
    specials = {s.upper() for s in special_stock_codes}
    df["is_special_stock_code"] = df["stock_code"].isin(specials).fillna(False).astype(bool)
    df["line_key"] = df.apply(compute_line_key, axis=1)

    return df[list(SILVER_COLUMNS)]
