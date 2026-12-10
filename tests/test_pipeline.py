from __future__ import annotations

import sqlite3
from pathlib import Path

import pandas as pd
import pytest

from retailflow.config import Settings
from retailflow.pipeline import (
    _write_partitioned,
    load_gold_to_sqlite,
    read_bronze,
    run_pipeline,
    run_silver,
)


def write_bronze(settings: Settings, batch_id: str, quantity) -> None:
    frame = pd.DataFrame(
        {
            "invoice": pd.Series(["10001"], dtype="string"),
            "stock_code": pd.Series(["P-01"], dtype="string"),
            "description": pd.Series(["Sample product"], dtype="string"),
            "quantity": pd.Series([quantity], dtype="Int64"),
            "invoice_date": pd.to_datetime(["2011-01-01 10:00:00"]),
            "price": pd.Series([5.0], dtype="Float64"),
            "customer_id": pd.Series(["12345"], dtype="string"),
            "country": pd.Series(["United Kingdom"], dtype="string"),
            "_source_file": pd.Series(["fixture.csv"], dtype="string"),
            "_source_sheet": pd.Series(["fixture"], dtype="string"),
            "_batch_id": pd.Series([batch_id], dtype="string"),
            "_ingested_at": pd.to_datetime(["2011-01-01"]),
            "_row_num": pd.Series([1], dtype="Int64"),
        }
    )
    target = settings.bronze_dir / f"batch_id={batch_id}"
    target.mkdir(parents=True, exist_ok=True)
    frame.to_parquet(target / "part-000.parquet", index=False)


def test_silver_rebuild_preserves_unprocessed_batch_partitions(tmp_path):
    settings = Settings(data_dir=tmp_path)
    settings.ensure_dirs()
    write_bronze(settings, "batch-a", 2)
    write_bronze(settings, "batch-b", 3)

    run_silver(settings, {"batch-a"})
    run_silver(settings, {"batch-b"})

    silver_files = sorted(settings.silver_dir.glob("_batch_id=*/part-*.parquet"))
    assert {path.parent.name for path in silver_files} == {
        "_batch_id=batch-a",
        "_batch_id=batch-b",
    }
    assert sum(len(pd.read_parquet(path)) for path in silver_files) == 2


def test_empty_valid_output_removes_stale_silver_partition(tmp_path):
    settings = Settings(data_dir=tmp_path)
    settings.ensure_dirs()
    write_bronze(settings, "batch-a", 2)
    run_silver(settings, {"batch-a"})
    assert list(settings.silver_dir.glob("_batch_id=batch-a/*.parquet"))

    write_bronze(settings, "batch-a", None)
    run_silver(settings, {"batch-a"})

    assert not list(settings.silver_dir.glob("_batch_id=batch-a/*.parquet"))
    quarantined = list(settings.quarantine_dir.glob("_batch_id=batch-a/*.parquet"))
    assert len(quarantined) == 1
    assert len(pd.read_parquet(quarantined[0])) == 1


def test_empty_batch_filter_reads_no_bronze_batches(tmp_path):
    settings = Settings(data_dir=tmp_path)
    settings.ensure_dirs()
    write_bronze(settings, "batch-a", 2)

    assert read_bronze(settings, set()).empty


def test_sqlite_empty_gold_table_replaces_stale_rows(tmp_path):
    database = tmp_path / "retailflow.db"
    initial = {"fact_sales": pd.DataFrame({"invoice_id": ["10001"], "revenue": [10.0]})}
    load_gold_to_sqlite(initial, database)
    empty = {"fact_sales": pd.DataFrame(columns=["invoice_id", "revenue"])}
    load_gold_to_sqlite(empty, database)

    with sqlite3.connect(database) as connection:
        assert connection.execute("SELECT COUNT(*) FROM fact_sales").fetchone()[0] == 0


def test_run_pipeline_end_to_end_on_repository_sample(tmp_path):
    source = (
        Path(__file__).resolve().parents[1]
        / "data"
        / "sample"
        / "online_retail_sample.csv"
    )
    assert source.is_file(), f"Repository sample dataset missing: {source}"
    expected_rows = len(pd.read_csv(source))

    settings = Settings(data_dir=tmp_path)
    summary = run_pipeline(source, settings)

    assert summary["rows_ingested"] == expected_rows
    assert summary["rows_valid"] + summary["rows_quarantined"] == expected_rows
    assert summary["gold_rows"]["fact_sales"] == summary["rows_valid"]
    assert settings.sqlite_path.is_file()
    assert list(settings.bronze_dir.glob("batch_id=*/part-*.parquet"))
    assert list(settings.silver_dir.glob("_batch_id=*/part-*.parquet"))

    with sqlite3.connect(settings.sqlite_path) as connection:
        fact_count = connection.execute("SELECT COUNT(*) FROM fact_sales").fetchone()[0]
        table_names = {
            row[0]
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
        }

    assert fact_count == summary["gold_rows"]["fact_sales"]
    assert {
        "fact_sales",
        "dim_customer",
        "dim_product",
        "daily_sales_summary",
        "country_sales_summary",
    }.issubset(table_names)


def test_partition_write_failure_preserves_previous_output(tmp_path, monkeypatch):
    base = tmp_path / "silver"
    old_frame = pd.DataFrame({"_batch_id": ["batch-a"], "value": [1]})
    _write_partitioned(old_frame, base, key="_batch_id")
    old_path = base / "_batch_id=batch-a" / "part-000.parquet"

    def fail_to_parquet(self, *args, **kwargs):
        raise OSError("simulated disk write failure")

    monkeypatch.setattr(pd.DataFrame, "to_parquet", fail_to_parquet)
    new_frame = pd.DataFrame({"_batch_id": ["batch-a"], "value": [2]})
    with pytest.raises(OSError, match="simulated disk write failure"):
        _write_partitioned(
            new_frame, base, key="_batch_id", replace_keys={"batch-a"}
        )

    assert old_path.is_file()
    assert pd.read_parquet(old_path)["value"].tolist() == [1]


def test_gold_write_failure_preserves_previous_output(tmp_path, monkeypatch):
    base = tmp_path / "gold" / "fact_sales"
    old_frame = pd.DataFrame({"invoice_id": ["10001"], "revenue": [10.0]})
    _write_partitioned(old_frame, base, key=None)
    old_path = base / "part-000.parquet"

    def fail_to_parquet(self, *args, **kwargs):
        raise OSError("simulated disk write failure")

    monkeypatch.setattr(pd.DataFrame, "to_parquet", fail_to_parquet)
    new_frame = pd.DataFrame({"invoice_id": ["10002"], "revenue": [20.0]})
    with pytest.raises(OSError, match="simulated disk write failure"):
        _write_partitioned(new_frame, base, key=None)

    assert old_path.is_file()
    assert pd.read_parquet(old_path)["invoice_id"].tolist() == ["10001"]


def test_header_only_source_creates_empty_gold_sqlite_tables(tmp_path):
    source = tmp_path / "empty.csv"
    pd.DataFrame(
        columns=[
            "Invoice", "StockCode", "Description", "Quantity",
            "InvoiceDate", "Price", "Customer ID", "Country",
        ]
    ).to_csv(source, index=False)

    settings = Settings(data_dir=tmp_path / "output")
    summary = run_pipeline(source, settings)

    assert summary["rows_ingested"] == 0
    assert summary["rows_valid"] == 0
    assert summary["rows_quarantined"] == 0
    assert all(count == 0 for count in summary["gold_rows"].values())

    with sqlite3.connect(settings.sqlite_path) as connection:
        count = connection.execute("SELECT COUNT(*) FROM fact_sales").fetchone()[0]
        tables = {
            row[0]
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
        }
    assert count == 0
    assert {
        "fact_sales",
        "dim_customer",
        "dim_product",
        "daily_sales_summary",
        "country_sales_summary",
    }.issubset(tables)


def test_all_quarantined_batch_still_materializes_empty_gold_tables(tmp_path, bronze_factory):
    source = tmp_path / "invalid.csv"
    bronze_factory([{"Quantity": "not-a-number"}]).to_csv(source, index=False)

    settings = Settings(data_dir=tmp_path / "output")
    summary = run_pipeline(source, settings)

    assert summary["rows_ingested"] == 1
    assert summary["rows_valid"] == 0
    assert summary["rows_quarantined"] == 1
    assert all(count == 0 for count in summary["gold_rows"].values())

    with sqlite3.connect(settings.sqlite_path) as connection:
        count = connection.execute("SELECT COUNT(*) FROM fact_sales").fetchone()[0]
    assert count == 0
    quarantine_files = list(settings.quarantine_dir.glob("_batch_id=*/part-*.parquet"))
    assert len(quarantine_files) == 1
    assert len(pd.read_parquet(quarantine_files[0])) == 1
