from __future__ import annotations

import sqlite3

import pandas as pd

from retailflow.config import Settings
from retailflow.pipeline import load_gold_to_sqlite, read_bronze, run_silver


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
