"""Module 3 — Data quality validation engine.

Every rule produces either:
  * a QUARANTINE outcome (row excluded from Silver-valid, written with an
    explicit machine-readable reason), or
  * a REVIEW flag (row kept in Silver-valid but marked needs_review + why).

No row is ever silently dropped: valid + quarantined == input rows.

Rule catalogue (IDs are stable; see docs/data_quality_rules.md):
  R01 missing_invoice          quarantine
  R02 missing_stock_code       quarantine
  R03 invalid_quantity         quarantine (null/non-numeric quantity)
  R04 invalid_price            quarantine (null/NaN/inf price)
  R05 invalid_invoice_date     quarantine (unparseable date)
  R06 negative_price           quarantine (retail unit price must be >= 0)
  R07 zero_price               quarantine (pricing error / free-gift ambiguity)
  R08 duplicate_line_item      quarantine (line_key repeat; first occurrence kept)
  R09 future_invoice_date      review flag   (beyond dataset horizon check)
  R10 missing_customer_id      review flag   (guest/unknown; never deleted)
  R11 unknown_transaction_type review flag   (quantity == 0 etc.)
  R12 cancellation_positive_qty quarantine  (violates verified C-convention)
  R13 zero_price_adjustment    review flag   (see exemption below)

R07 exemption (engineering decision, evidence-based): measured on the sample
batch, 570 of 812 rows rejected by R07 were non-cancellation adjustments with
negative quantity and price == 0.0 — stock write-offs (CHECK/DAMAGED/THROWN
AWAY). They carry exactly zero revenue impact, and the business principle
"returns/adjustments are valid events, not corrupt data" applies to them. Such
rows are therefore EXEMPT from R07, kept in Silver-valid, and flagged for
review via R13 instead. Positive-quantity zero-price rows remain quarantined
(ambiguous free-gift/pricing error), so revenue totals are unchanged by this
rule either way (verified: exempted rows contribute 0.0 to line_revenue).

Duplicate policy (documented): duplicates are detected on line_key =
hash(invoice, stock_code, quantity, price, invoice_date). The FIRST occurrence
by (_batch_id, _row_num) is kept. Legitimate repeats of the same product within
an invoice have different quantity/price/timestamp and are NOT removed
(measured: 9,694 such combos exist in the source, so a looser key would corrupt
revenue).
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

#: horizon used by R09; dataset max measured 2011-12-09. Configurable per run.
DEFAULT_DATE_HORIZON = pd.Timestamp("2026-01-01")

QUARANTINE_RULES: tuple[str, ...] = (
    "missing_invoice",
    "missing_stock_code",
    "invalid_quantity",
    "invalid_price",
    "invalid_invoice_date",
    "negative_price",
    "zero_price",
    "duplicate_line_item",
    "cancellation_positive_qty",
)

REVIEW_RULES: tuple[str, ...] = (
    "future_invoice_date",
    "missing_customer_id",
    "unknown_transaction_type",
    "zero_price_adjustment",
)


@dataclass(frozen=True)
class ValidationResult:
    valid: pd.DataFrame        # silver-clean rows (with needs_review flags)
    quarantined: pd.DataFrame  # rejected rows with rejection_reasons
    rule_counts: dict[str, int]  # rule -> number of rows it fired on (overlapping counts)


def _reason_series(index, reasons_per_row: list[list[str]]) -> pd.Series:
    return pd.Series([";".join(r) for r in reasons_per_row], index=index, dtype="string")


def validate_data(
    df: pd.DataFrame,
    *,
    date_horizon: pd.Timestamp = DEFAULT_DATE_HORIZON,
) -> ValidationResult:
    """Split a cleaned frame into valid and quarantined partitions.

    Input must follow retailflow.cleaning.SILVER_COLUMNS. Deterministic: given
    the same input (including _batch_id/_row_num), output is identical.
    """
    n = len(df)
    quarantine_reasons: list[list[str]] = [[] for _ in range(n)]
    review_reasons: list[list[str]] = [[] for _ in range(n)]
    rule_counts: dict[str, int] = {r: 0 for r in QUARANTINE_RULES + REVIEW_RULES}

    def fire(rule: str, mask, bucket: list[list[str]]) -> None:
        if isinstance(mask, pd.Series):
            arr = mask.fillna(False).to_numpy(dtype=bool)
        else:  # numpy boolean array (NaNs already resolved by caller)
            arr = np.asarray(mask, dtype=bool)
        count = int(arr.sum())
        if count:
            rule_counts[rule] += count
            for i in np.flatnonzero(arr):
                bucket[i].append(rule)

    inv = df["invoice"].astype("string")

    # ---- hard failures -----------------------------------------------------
    fire("missing_invoice", df["invoice"].isna(), quarantine_reasons)
    fire("missing_stock_code", df["stock_code"].isna(), quarantine_reasons)
    fire("invalid_quantity", df["quantity"].isna(), quarantine_reasons)
    price_raw = pd.to_numeric(df["price"], errors="coerce").to_numpy(dtype=float, na_value=np.nan)
    fire("invalid_price", np.isnan(price_raw) | np.isinf(price_raw), quarantine_reasons)
    fire("invalid_invoice_date", df["invoice_date"].isna(), quarantine_reasons)

    known_price = ~np.isnan(price_raw) & np.isfinite(price_raw)
    price = pd.Series(price_raw, index=df.index)
    fire("negative_price", known_price & (price < 0), quarantine_reasons)

    # R07 with documented exemption: negative-quantity adjustment rows at
    # price == 0 are legitimate stock write-offs (zero revenue impact). They
    # bypass R07 and are surfaced via the R13 review flag instead. Positive-
    # quantity zero-price rows stay quarantined (free-gift / pricing ambiguity).
    is_adjustment = df["transaction_type"].astype("string").eq("adjustment")
    zero_price_mask = known_price & (price == 0)
    exempt_writeoff = is_adjustment & df["quantity"].notna() & (df["quantity"] < 0)
    fire("zero_price", zero_price_mask & ~exempt_writeoff, quarantine_reasons)

    # Verified convention violation: 'C' invoices must carry negative quantity.
    is_c = inv.str.startswith("C").fillna(False)
    bad_cancel = is_c & df["quantity"].notna() & (df["quantity"] > 0)
    fire("cancellation_positive_qty", bad_cancel, quarantine_reasons)

    # ---- duplicates: keep first occurrence by (_batch_id, _row_num) --------
    order = df.sort_values(["_batch_id", "_row_num"], kind="stable")
    is_dup = order["line_key"].duplicated(keep="first")  # True on later copies
    dup_positions = pd.Series(is_dup.to_numpy(dtype=bool), index=order.index)
    fire("duplicate_line_item", dup_positions, quarantine_reasons)

    # ---- review flags ------------------------------------------------------
    fire("future_invoice_date", df["invoice_date"].notna() & (df["invoice_date"] > date_horizon), review_reasons)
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

    quarantined = out.loc[is_quarantined].copy()
    valid = out.loc[~is_quarantined].copy()

    return ValidationResult(valid=valid, quarantined=quarantined, rule_counts=rule_counts)
