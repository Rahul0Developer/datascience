"""Pipeline orchestration (local reference implementation).

Run:  python -m retailflow.pipeline --source data/sample/online_retail_sample.csv
Optional flags:
  --sheets Year 2010-2011   restrict Excel sheets
  --skip-gold               stop after Silver/quarantine (partial-failure drill)
  --out reports/quality.json  write measured DQ report

Reliability properties:
  * Batch ids are content-addressed, so the same source can be replayed.
  * Silver and quarantine partitions are replaced only for batches processed
    in the current run; unrelated historical batches are preserved.
  * Empty results clear the processed batch's stale partition rather than
    leaving outdated rows behind.
  * The manifest is an append-only JSONL ledger of ingested batches.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
import time
from pathlib import Path

import pandas as pd

if __package__ in (None, ""):  # allow running with src/ on PYTHONPATH
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from retailflow.cleaning import clean_data
from retailflow.config import Settings, load_settings
from retailflow.gold import (
    country_sales_summary,
    daily_sales_summary,
    dim_customer,
    dim_product,
    fact_sales,
)
from retailflow.ingestion import (
    BatchInfo,
    append_manifest,
    ingest_file,
    load_manifest,
)
from retailflow.logging_conf import get_logger
from retailflow.quality_report import build_report
from retailflow.validation import validate_data

log = get_logger("retailflow.pipeline")


# ---------------------------------------------------------------------------
# Stage functions (each returns measured counts; all pure w.r.t. their inputs)
# ---------------------------------------------------------------------------

def run_bronze(source: Path | str, settings: Settings, sheets: list[str] | None = None) -> list[BatchInfo]:
    batches = ingest_file(source, settings.bronze_dir, sheets=sheets)
    append_manifest(settings.manifest_path, batches)
    return batches


def read_bronze(settings: Settings, batch_ids: set[str] | None = None) -> pd.DataFrame:
    frames = []
    root = Path(settings.bronze_dir)
    for p in sorted(root.glob("batch_id=*/part-*.parquet")):
        bid = p.parent.name.split("=", 1)[1]
        if batch_ids is not None and bid not in batch_ids:
            continue
        frames.append(pd.read_parquet(p))
    if not frames:
        return pd.DataFrame()
    return pd.concat(frames, ignore_index=True)


def run_silver(settings: Settings, batch_ids: set[str] | None = None) -> tuple[pd.DataFrame, pd.DataFrame, dict]:
    """Clean + validate everything currently in Bronze; deterministic overwrite."""
    bronze = read_bronze(settings, batch_ids)
    t0 = time.perf_counter()
    reports: dict[str, dict] = {}
    valid_parts, q_parts = [], []
    for batch_id, grp in (bronze.groupby("_batch_id") if len(bronze) else []):
        cleaned = clean_data(grp, settings.special_stock_codes)
        result = validate_data(cleaned)
        valid_parts.append(result.valid)
        q_parts.append(result.quarantined)
        rep = build_report(
            batch_id=batch_id,
            bronze=grp,
            result_rule_counts=result.rule_counts,
            valid=result.valid,
            quarantined=result.quarantined,
        )
        reports[batch_id] = rep.to_dict()
    valid = pd.concat(valid_parts, ignore_index=True) if valid_parts else pd.DataFrame()
    quarantined = pd.concat(q_parts, ignore_index=True) if q_parts else pd.DataFrame()

    processed_batch_ids = (
        set(bronze["_batch_id"].dropna().astype(str))
        if len(bronze) and "_batch_id" in bronze.columns
        else set()
    )
    _write_partitioned(
        valid, settings.silver_dir, key="_batch_id",
        replace_keys=processed_batch_ids,
    )
    _write_partitioned(
        quarantined, settings.quarantine_dir, key="_batch_id",
        replace_keys=processed_batch_ids,
    )
    duration = round(time.perf_counter() - t0, 3)
    log.info("silver complete", stage="silver", rows=len(valid), duration_s=duration)
    return valid, quarantined, {"reports": reports, "duration_s": duration}


def run_gold(settings: Settings) -> dict[str, pd.DataFrame]:
    """Rebuild ALL gold tables from the full current Silver layer.

    Gold is a derived view over every valid batch, so it is rebuilt wholesale on
    each run (cheap at this scale, and correct when new batches arrive). Empty
    frames are skipped by _write_partitioned's caller-safe branch below.
    """
    silver = pd.concat(
        [pd.read_parquet(p) for p in sorted(Path(settings.silver_dir).glob("**/*.parquet"))],
        ignore_index=True,
    ) if any(Path(settings.silver_dir).glob("**/*.parquet")) else pd.DataFrame()
    empty_schemas = {
        "fact_sales": [
            "invoice_id", "product_id", "customer_id", "country", "transaction_date",
            "quantity", "unit_price", "revenue", "transaction_type",
            "is_special_stock_code", "needs_review", "_batch_id",
        ],
        "dim_customer": [
            "customer_id", "country", "first_transaction_date",
            "last_transaction_date", "total_orders", "total_net_revenue",
        ],
        "dim_product": [
            "product_id", "description", "total_quantity", "total_revenue",
            "order_count",
        ],
        "daily_sales_summary": [
            "sales_date", "total_invoices", "total_units", "gross_sales",
            "cancellation_revenue", "adjustment_revenue", "net_sales",
            "return_cancellation_lines",
        ],
        "country_sales_summary": [
            "country", "total_invoices", "total_units", "gross_sales", "net_sales",
        ],
    }
    builders = {
        "fact_sales": fact_sales,
        "dim_customer": dim_customer,
        "dim_product": dim_product,
        "daily_sales_summary": daily_sales_summary,
        "country_sales_summary": country_sales_summary,
    }
    tables = {
        name: builder(silver) if not silver.empty else pd.DataFrame(columns=empty_schemas[name])
        for name, builder in builders.items()
    }
    for name, frame in tables.items():
        target = Path(settings.gold_dir) / name
        _write_partitioned(frame, target, key=None)
        log.info("gold table written", stage="gold", rows=len(frame), path=str(target))
    return tables


def load_gold_to_sqlite(tables: dict[str, pd.DataFrame], sqlite_path: Path) -> None:
    """Materialize Gold tables into SQLite for reproducible SQL analytics."""
    import sqlite3

    conn = sqlite3.connect(sqlite_path)
    try:
        for name, df in tables.items():
            out = df.copy()
            for c in out.columns:  # sqlite cannot store pandas NA-backed types directly
                if str(out[c].dtype) in ("string", "object") or hasattr(pd.Series([], dtype=out[c].dtype), "_mask"):
                    out[c] = out[c].astype(object).where(out[c].notna(), None)
            out.to_sql(name, conn, if_exists="replace", index=False)
        conn.commit()
    finally:
        conn.close()
    log.info("gold loaded to sqlite", stage="load", path=str(sqlite_path))


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _write_partitioned(
    df: pd.DataFrame,
    base: Path,
    key: str | None,
    *,
    replace_keys: set[str] | None = None,
) -> None:
    """Write deterministic Parquet outputs without deleting unrelated batches.

    With a partition key, only keys explicitly supplied in ``replace_keys``
    (or keys present in ``df`` when omitted) are replaced. A processed key with
    zero output rows has its old partition removed. Without a key, the target
    is a full-rebuild table and is cleared even when the new frame is empty.
    """
    base.mkdir(parents=True, exist_ok=True)
    if key is not None:
        if replace_keys is None:
            keys = (
                set(df[key].dropna().astype(str))
                if df is not None and len(df) and key in df.columns
                else set()
            )
        else:
            keys = {str(value) for value in replace_keys}

        for value in sorted(keys):
            part = base / f"{key}={value}"
            if df is None or df.empty or key not in df.columns:
                if part.exists():
                    for old_file in part.glob("*.parquet"):
                        old_file.unlink()
                    try:
                        part.rmdir()
                    except OSError:
                        pass
                continue
            mask = df[key].astype("string").eq(value).fillna(False)
            group = df.loc[mask]
            if group.empty:
                if part.exists():
                    for old_file in part.glob("*.parquet"):
                        old_file.unlink()
                    try:
                        part.rmdir()
                    except OSError:
                        pass
                continue

            # Write beside the target, then atomically replace the current file.
            # If Parquet serialization fails, the previous partition remains intact.
            part.mkdir(parents=True, exist_ok=True)
            fd, temp_name = tempfile.mkstemp(
                prefix=".part-", suffix=".parquet.tmp", dir=part
            )
            os.close(fd)
            temp_path = Path(temp_name)
            target_path = part / "part-000.parquet"
            try:
                group.to_parquet(temp_path, index=False)
                os.replace(temp_path, target_path)
            finally:
                temp_path.unlink(missing_ok=True)
            for old_file in part.glob("*.parquet"):
                if old_file != target_path:
                    old_file.unlink()
        return

    # Unpartitioned Gold tables are full rebuilds, including empty results.
    if df is None or df.empty:
        for old_file in base.glob("**/*.parquet"):
            old_file.unlink()
        return

    fd, temp_name = tempfile.mkstemp(
        prefix=".part-", suffix=".parquet.tmp", dir=base
    )
    os.close(fd)
    temp_path = Path(temp_name)
    target_path = base / "part-000.parquet"
    try:
        df.to_parquet(temp_path, index=False)
        os.replace(temp_path, target_path)
    finally:
        temp_path.unlink(missing_ok=True)

    for old_file in base.glob("**/*.parquet"):
        if old_file != target_path:
            old_file.unlink()


def run_pipeline(
    source: Path | str,
    settings: Settings,
    *,
    sheets: list[str] | None = None,
    skip_gold: bool = False,
) -> dict:
    """Full local pipeline. Returns a summary dict of measured metrics."""
    settings.ensure_dirs()
    t0 = time.perf_counter()
    batches = run_bronze(source, settings, sheets)
    batch_ids = {b.batch_id for b in batches}
    valid, quarantined, meta = run_silver(settings, batch_ids)
    summary = {
        "batches": [b.batch_id for b in batches],
        "rows_ingested": sum(b.rows_ingested for b in batches),
        "rows_valid": len(valid),
        "rows_quarantined": len(quarantined),
        "reports": meta["reports"],
    }
    if not skip_gold:
        tables = run_gold(settings)
        load_gold_to_sqlite(tables, Path(settings.sqlite_path))
        summary["gold_rows"] = {k: len(v) for k, v in tables.items()}
    summary["duration_s"] = round(time.perf_counter() - t0, 3)

    # record run metadata (append-only ledger line)
    with open(settings.manifest_path.parent / "runs.jsonl", "a", encoding="utf-8") as fh:
        fh.write(json.dumps(summary, default=str) + "\n")
    log.info("pipeline complete", stage="run", duration_s=summary["duration_s"])
    return summary


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="RetailFlow local pipeline")
    ap.add_argument("--source", required=True, help="path to .xlsx/.csv source file")
    ap.add_argument("--sheets", nargs="*", default=None, help="restrict Excel sheets by name")
    ap.add_argument("--config", default=None, help="path to pipeline.toml")
    ap.add_argument("--skip-gold", action="store_true")
    ap.add_argument(
        "--sync-adls",
        action="store_true",
        help="upload Parquet layers and manifests to ADLS Gen2 using environment credentials",
    )
    ap.add_argument("--out", default=None, help="write quality report JSON here")
    args = ap.parse_args(argv)

    settings = load_settings(args.config)
    try:
        summary = run_pipeline(args.source, settings, sheets=args.sheets, skip_gold=args.skip_gold)
    except Exception as exc:  # structured, actionable failure surface for ADF/orchestrators
        log.exception("pipeline failed", stage="run")
        print(json.dumps({"status": "failed", "error": str(exc)}), file=sys.stderr)
        return 1
    if args.sync_adls:
        try:
            from retailflow.azure_storage import sync_pipeline_outputs

            uploaded = sync_pipeline_outputs(settings)
            summary["adls_uploaded_files"] = len(uploaded)
        except Exception as exc:
            log.exception("ADLS sync failed", stage="adls")
            print(json.dumps({"status": "failed", "stage": "adls", "error": str(exc)}), file=sys.stderr)
            return 1
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(json.dumps(summary, indent=2, default=str))
    print(json.dumps({k: v for k, v in summary.items() if k != "reports"}, indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
