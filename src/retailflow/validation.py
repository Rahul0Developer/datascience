"""Module 3 — Data quality validation engine.

Rows either pass to Silver-valid (optionally flagged for review) or enter
quarantine with explicit, machine-readable rejection reasons. No silent drops.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd


QUARANTINE_RULES: tuple[str, ...] = (
    "missing_invoice", "missing_stock_code", "invalid_quantity",
    "invalid_price", "invalid_invoice_date", "negative_price",
    "zero_price", "duplicate_line_item", "cancellation_positive_qty",
)
REVIEW_RULES: tuple[str, ...] = (
    "future_invoice_date", "missing_customer_id",
    "unknown_transaction_type", "zero_price_adjustment",
)


@dataclass(frozen=True)
class ValidationResult:
    valid: pd.DataFrame
    quarantined: pd.DataFrame
    rule_counts: dict[str, int]


def _current_date_horizon() -> pd.Timestamp:
    """Return the local calendar date at validation time."""
    return pd.Timestamp.now().normalize()


def _reason_series(index, reasons_per_row: list[list[str]]) -> pd.Series:
    return pd.Series([";".join(r) for r in reasons_per_row], index=index, dtype="string")


def validate_data(
    df: pd.DataFrame,
    *,
    date_horizon: pd.Timestamp | None = None,
) -> ValidationResult:
    """Split a cleaned frame into valid and quarantined partitions.

    The input must follow retailflow.cleaning.SILVER_COLUMNS. Duplicate
    detection is deterministic and keeps the earliest source row (_row_num).
    """
    required = {
        "invoice", "stock_code", "quantity", "price", "invoice_date",
        "customer_id", "transaction_type", "line_key", "_batch_id", "_row_num",
    }
    missing = sorted(required.difference(df.columns))
    if missing:
        raise ValueError(f"Validation input is missing required columns: {missing}")

    # Evaluate the default at call time so a stale calendar constant does not
    # flag legitimate transactions from a later year as future-dated. Pass an
    # explicit horizon when a run needs a reproducible fixed cutoff.
    date_horizon = (
        _current_date_horizon()
        if date_horizon is None
        else pd.Timestamp(date_horizon)
    )

    n = len(df)
    quarantine_reasons: list[list[str]] = [[] for _ in range(n)]
    review_reasons: list[list[str]] = [[] for _ in range(n)]
    rule_counts: dict[str, int] = {r: 0 for r in QUARANTINE_RULES + REVIEW_RULES}

    def fire(rule: str, mask, bucket: list[list[str]]) -> None:
        if isinstance(mask, pd.Series):
            arr = mask.fillna(False).to_numpy(dtype=bool)
        else:
            arr = np.asarray(mask, dtype=bool)
        if len(arr) != n:
            raise ValueError(f"Rule {rule} returned {len(arr)} flags for {n} rows")
        rule_counts[rule] += int(arr.sum())
        for i in np.flatnonzero(arr):
            bucket[i].append(rule)

    inv = df["invoice"].astype("string")
    fire("missing_invoice", df["invoice"].isna(), quarantine_reasons)
    fire("missing_stock_code", df["stock_code"].isna(), quarantine_reasons)
    fire("invalid_quantity", df["quantity"].isna(), quarantine_reasons)

    price_raw = pd.to_numeric(df["price"], errors="coerce").to_numpy(dtype=float, na_value=np.nan)
    known_price = np.isfinite(price_raw)
    price = pd.Series(price_raw, index=df.index)
    fire("invalid_price", ~known_price, quarantine_reasons)
    fire("invalid_invoice_date", df["invoice_date"].isna(), quarantine_reasons)
    fire("negative_price", known_price & (price < 0), quarantine_reasons)

    # Zero-price stock write-offs are valid business events, not sales.
    # Keep negative-quantity adjustments and flag them for review; quarantine
    # other zero-price lines because free-gift/pricing intent is ambiguous.
    is_adjustment = df["transaction_type"].astype("string").eq("adjustment")
    zero_price = known_price & (price == 0)
    exempt_writeoff = is_adjustment & df["quantity"].notna() & (df["quantity"] < 0)
    fire("zero_price", zero_price & ~exempt_writeoff, quarantine_reasons)

    is_cancellation = inv.str.startswith("C").fillna(False)
    bad_cancellation = is_cancellation & df["quantity"].notna() & (df["quantity"] > 0)
    fire("cancellation_positive_qty", bad_cancellation, quarantine_reasons)

    # Build the duplicate mask in the ORIGINAL dataframe row order. The
    # sorted frame is used only to decide which source row is the first one.
    ordered = df.assign(_validation_position=np.arange(n)).sort_values(
        ["_batch_id", "_row_num"], kind="stable"
    )
    duplicate_positions = ordered.loc[
        ordered.duplicated(subset=["_batch_id", "line_key"], keep="first"),
        "_validation_position",
    ].to_numpy(dtype=int)
    duplicate_mask = np.zeros(n, dtype=bool)
    duplicate_mask[duplicate_positions] = True
    fire("duplicate_line_item", duplicate_mask, quarantine_reasons)

    fire(
        "future_invoice_date",
        df["invoice_date"].notna() & (df["invoice_date"] > date_horizon),
        review_reasons,
    )
    fire("missing_customer_id", df["customer_id"].isna(), review_reasons)
    fire("unknown_transaction_type", df["transaction_type"].eq("unknown"), review_reasons)
    fire("zero_price_adjustment", exempt_writeoff, review_reasons)

    q_reason = _reason_series(df.index, quarantine_reasons)
    r_reason = _reason_series(df.index, review_reasons)
    is_quarantined = q_reason.ne("")

    out = df.copy()
    out["rejection_reasons"] = q_reason
    out["review_reasons"] = r_reason
    out["needs_review"] = r_reason.ne("")

    return ValidationResult(
        valid=out.loc[~is_quarantined].copy(),
        quarantined=out.loc[is_quarantined].copy(),
        rule_counts=rule_counts,
    )
