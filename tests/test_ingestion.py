from __future__ import annotations

import pandas as pd
import pytest

from retailflow.ingestion import SchemaViolationError, ingest_file


def test_ingestion_is_content_addressed_and_repeatable(tmp_path, bronze_factory):
    source = tmp_path / "retail.csv"
    bronze_factory([{"Invoice": "1001"}]).to_csv(source, index=False)
    output = tmp_path / "bronze"

    first = ingest_file(source, output)
    second = ingest_file(source, output)

    assert first[0].batch_id == second[0].batch_id
    stored = pd.read_parquet(first[0].bronze_path)
    assert len(stored) == 1
    assert stored.iloc[0]["invoice"] == "1001"


def test_missing_source_column_fails_with_actionable_error(tmp_path):
    source = tmp_path / "bad.csv"
    pd.DataFrame({"Invoice": ["1001"]}).to_csv(source, index=False)
    with pytest.raises(SchemaViolationError, match="missing required column"):
        ingest_file(source, tmp_path / "bronze")


def test_missing_file_fails_before_creating_batch(tmp_path):
    with pytest.raises(FileNotFoundError, match="Source file not found"):
        ingest_file(tmp_path / "missing.csv", tmp_path / "bronze")


def test_header_only_csv_creates_zero_row_batch(tmp_path, bronze_factory):
    source = tmp_path / "empty.csv"
    bronze_factory([]).to_csv(source, index=False)
    batches = ingest_file(source, tmp_path / "bronze")
    assert len(batches) == 1
    assert batches[0].rows_ingested == 0


def test_fractional_quantity_is_preserved_as_invalid_for_silver_quarantine(
    tmp_path, bronze_factory
):
    source = tmp_path / "fractional-quantity.csv"
    bronze_factory([{"Invoice": "1001", "Quantity": 2.5}]).to_csv(source, index=False)

    batches = ingest_file(source, tmp_path / "bronze")
    stored = pd.read_parquet(batches[0].bronze_path)

    assert batches[0].rows_ingested == 1
    assert pd.isna(stored.loc[0, "quantity"])
