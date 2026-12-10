from __future__ import annotations

import pandas as pd
import pytest

import retailflow.validation as validation
from retailflow.cleaning import clean_data
from retailflow.validation import validate_data


SOURCE_TO_CANONICAL = {
    "Invoice": "invoice", "StockCode": "stock_code",
    "Description": "description", "Quantity": "quantity",
    "InvoiceDate": "invoice_date", "Price": "price",
    "Customer ID": "customer_id", "Country": "country",
}


def to_bronze(source: pd.DataFrame) -> pd.DataFrame:
    """Match the canonical Bronze schema emitted by the ingestion module."""
    return source.rename(columns=SOURCE_TO_CANONICAL).assign(
        _source_file="fixture.csv",
        _source_sheet="fixture",
        _batch_id="test-batch",
        _ingested_at=pd.Timestamp("2011-01-01"),
        _row_num=range(1, len(source) + 1),
    )


def validate(source):
    return validate_data(clean_data(to_bronze(source)))


def test_zero_price_negative_adjustment_is_kept_for_review(bronze_factory):
    result = validate(bronze_factory([{
        "Invoice": "A100", "StockCode": "CHECK", "Quantity": -3, "Price": 0.0,
    }]))
    assert len(result.valid) == 1
    assert result.quarantined.empty
    row = result.valid.iloc[0]
    assert row["transaction_type"] == "adjustment"
    assert bool(row["needs_review"])
    assert "zero_price_adjustment" in row["review_reasons"]
    assert result.rule_counts["zero_price"] == 0


def test_zero_price_positive_quantity_is_quarantined(bronze_factory):
    result = validate(bronze_factory([{"Quantity": 1, "Price": 0.0}]))
    assert result.valid.empty
    assert len(result.quarantined) == 1
    assert "zero_price" in result.quarantined.iloc[0]["rejection_reasons"]


def test_missing_customer_is_reviewed_not_deleted(bronze_factory):
    result = validate(bronze_factory([{"Customer ID": None}]))
    assert len(result.valid) == 1
    assert result.quarantined.empty
    assert bool(result.valid.iloc[0]["needs_review"])
    assert "missing_customer_id" in result.valid.iloc[0]["review_reasons"]


def test_positive_quantity_cancellation_is_quarantined(bronze_factory):
    result = validate(bronze_factory([{"Invoice": "C10001", "Quantity": 2}]))
    assert result.valid.empty
    assert "cancellation_positive_qty" in result.quarantined.iloc[0]["rejection_reasons"]


def test_duplicate_keeps_earliest_source_row_even_if_input_is_shuffled(bronze_factory):
    rows = bronze_factory([
        {"Invoice": "10002", "Quantity": 4, "_row_marker": "later"},
        {"Invoice": "10002", "Quantity": 4, "_row_marker": "earlier"},
    ])
    rows.loc[0, "InvoiceDate"] = "2011-01-01 10:00:00"
    rows.loc[1, "InvoiceDate"] = "2011-01-01 10:00:00"
    bronze = to_bronze(rows).assign(_row_num=[2, 1])
    result = validate_data(clean_data(bronze))
    assert len(result.valid) == 1
    assert len(result.quarantined) == 1
    assert int(result.valid.iloc[0]["_row_num"]) == 1
    assert int(result.quarantined.iloc[0]["_row_num"]) == 2
    assert result.rule_counts["duplicate_line_item"] == 1


def test_row_conservation_and_overlapping_rule_counts(bronze_factory):
    result = validate(bronze_factory([
        {"Invoice": None, "StockCode": None, "Quantity": None, "Price": -1},
        {"Invoice": "10003", "Customer ID": None},
    ]))
    assert len(result.valid) + len(result.quarantined) == 2
    assert result.rule_counts["missing_invoice"] == 1
    assert result.rule_counts["missing_stock_code"] == 1
    assert result.rule_counts["invalid_quantity"] == 1
    assert result.rule_counts["negative_price"] == 1


def test_validation_rejects_incomplete_contract():
    with pytest.raises(ValueError, match="missing required columns"):
        validate_data(pd.DataFrame({"invoice": ["1"]}))


def test_duplicate_detection_is_safe_with_non_unique_dataframe_index(bronze_factory):
    source = bronze_factory([
        {"Invoice": "10004", "Quantity": 2},
        {"Invoice": "10004", "Quantity": 2},
    ])
    source.loc[1, "InvoiceDate"] = source.loc[0, "InvoiceDate"]
    bronze = to_bronze(source)
    bronze.index = [7, 7]

    result = validate_data(clean_data(bronze))

    assert len(result.valid) == 1
    assert len(result.quarantined) == 1
    assert int(result.valid.iloc[0]["_row_num"]) == 1
    assert int(result.quarantined.iloc[0]["_row_num"]) == 2


def test_identical_lines_in_different_batches_are_not_cross_deduplicated(bronze_factory):
    source = bronze_factory([
        {"Invoice": "10005", "Quantity": 2},
        {"Invoice": "10005", "Quantity": 2},
    ])
    bronze = to_bronze(source).assign(_batch_id=["batch-a", "batch-b"])
    bronze = bronze.assign(_row_num=[1, 1])

    result = validate_data(clean_data(bronze))

    assert len(result.valid) == 2
    assert result.quarantined.empty
    assert result.rule_counts["duplicate_line_item"] == 0


def test_future_date_rule_accepts_an_explicit_reproducible_horizon(bronze_factory):
    source = bronze_factory([{"InvoiceDate": "2026-01-02 00:00:00"}])
    cleaned = clean_data(to_bronze(source))

    result = validate_data(cleaned, date_horizon=pd.Timestamp("2026-01-01"))

    assert len(result.valid) == 1
    assert bool(result.valid.iloc[0]["needs_review"])
    assert "future_invoice_date" in result.valid.iloc[0]["review_reasons"]


def test_default_future_date_horizon_uses_current_date(bronze_factory, monkeypatch):
    monkeypatch.setattr(
        validation,
        "_current_date_horizon",
        lambda: pd.Timestamp("2026-12-11"),
    )
    source = bronze_factory([{"InvoiceDate": "2026-06-01 00:00:00"}])
    cleaned = clean_data(to_bronze(source))

    result = validate_data(cleaned)

    assert len(result.valid) == 1
    assert not bool(result.valid.iloc[0]["needs_review"])
