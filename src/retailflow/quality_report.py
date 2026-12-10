"""Module 7 — Measured data-quality reporting.

Every number written here comes from actual pipeline execution on the frames
passed in; nothing is estimated or hardcoded. Output shape is stable JSON so CI
artifacts, the Streamlit monitor, and ADF activity outputs can all consume it.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import pandas as pd


@dataclass
class QualityReport:
    batch_id: str
    rows_ingested: int
    rows_valid: int
    rows_quarantined: int
    rule_counts: dict[str, int] = field(default_factory=dict)
    null_rates: dict[str, float] = field(default_factory=dict)
    duplicate_rows_removed: int = 0
    review_flagged: int = 0
    duration_s: float | None = None
    status: str = "success"
    error: str | None = None

    def to_dict(self) -> dict[str, Any]:
        assert self.rows_valid + self.rows_quarantined == self.rows_ingested, (
            f"Row conservation violated for batch {self.batch_id}: "
            f"{self.rows_valid} valid + {self.rows_quarantined} quarantined "
            f"!= {self.rows_ingested} ingested"
        )
        d = self.__dict__.copy()
        d["acceptance_rate"] = round(self.rows_valid / self.rows_ingested, 6) if self.rows_ingested else None
        return d


def build_report(
    *,
    batch_id: str,
    bronze: pd.DataFrame,
    result_rule_counts: dict[str, int],
    valid: pd.DataFrame,
    quarantined: pd.DataFrame,
    duration_s: float | None = None,
) -> QualityReport:
    """Compute metrics strictly from the provided frames."""
    n = len(bronze)
    text_cols = [c for c in ("invoice", "stock_code", "description", "customer_id", "country") if c in bronze.columns]
    null_rates = {c: round(float(bronze[c].isna().mean()), 6) for c in text_cols} if n else {}
    for c in ("quantity", "price", "invoice_date"):
        if c in bronze.columns and n:
            null_rates[c] = round(float(pd.to_numeric(bronze[c], errors="coerce").isna().mean())
                                  if c != "invoice_date"
                                  else float(pd.to_datetime(bronze[c], errors="coerce").isna().mean()), 6)
    return QualityReport(
        batch_id=batch_id,
        rows_ingested=n,
        rows_valid=len(valid),
        rows_quarantined=len(quarantined),
        rule_counts=dict(result_rule_counts),
        null_rates=null_rates,
        duplicate_rows_removed=int(result_rule_counts.get("duplicate_line_item", 0)),
        review_flagged=int(valid["needs_review"].sum()) if len(valid) and "needs_review" in valid else 0,
        duration_s=duration_s,
    )
