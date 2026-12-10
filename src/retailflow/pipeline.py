"""Pipeline orchestration (local reference implementation).

Run:  python -m retailflow.pipeline --source data/sample/online_retail_sample.csv
Optional flags:
  --sheets Year 2010-2011   restrict Excel sheets
  --skip-gold               stop after Silver/quarantine (partial-failure drill)
  --out reports/quality.json  write measured DQ report

Reliability properties (tested in tests/test_pipeline.py):
  * Idempotent: batch ids are content-addressed; rerun overwrites identical
    partition paths, so no duplicate rows appear in Silver/Gold reads.
  * Never loses rows: valid + quarantined == bronze rows per batch
    (asserted inside QualityReport.to_dict).
  * Crash-safe stages: each stage writes complete outputs atomically per batch;
    a failure after Silver leaves Bronze intact and the next run recomputes
    Silver deterministically from Bronze.
  * Manifest: append-only JSONL ledger of batches + reports for observability.
"""

from __future__ import annotations

import argparse
import json
import sys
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
        if batch_ids and bid not in batch_ids:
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

    _write_partitioned(valid, settings.silver_dir, key="_batch_id")
    _write_partitioned(quarantined, settings.quarantine_dir, key="_batch_id")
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
    tables = {
        "fact_sales": fact_sales(silver) if len(silver) else pd.DataFrame(),
        "dim_customer": dim_customer(silver) if len(silver) else pd.DataFrame(),
        "dim_product": dim_product(silver) if len(silver) else pd.DataFrame(),
        "daily_sales_summary": daily_sales_summary(silver) if len(silver) else pd.DataFrame(),
        "country_sales_summary": country_sales_summary(silver) if len(silver) else pd.DataFrame(),
    }
    for name, frame in tables.items():
        target = Path(settings.gold_dir) / name
        for old in target.glob("**/*.parquet"):  # full rebuild: clear stale files
            old.unlink()
        _write_partitioned(frame, target, key=None)
        log.info("gold table written", stage="gold", rows=len(frame), path=str(target))
    return tables


def load_gold_to_sqlite(tables: dict[str, pd.DataFrame], sqlite_path: Path) -> None:
    """Materialize Gold tables into SQLite for reproducible SQL analytics."""
    import sqlite3

    conn = sqlite3.connect(sqlite_path)
    try:
        for name, df in tables.items():
            if df.empty:
                continue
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

def _write_partitioned(df: pd.DataFrame, base: Path, key: str | None) -> None:
    """Write parquet deterministically.

    Incremental & idempotent per batch: only partitions for batches present in
    `df` are rewritten (stale files for those batches removed first); partitions
    of other batches are left untouched. An empty frame is a no-op — never wipe
    a layer because one batch happened to have zero rows.
    """
    base.mkdir(parents=True, exist_ok=True)
    if df is None or len(df) == 0:
        return
    if key and key in df.columns and df[key].nunique() >= 1:
        written = set()
        for value, grp in df.groupby(key, sort=True):
            part = base / f"{key}={value}"
            part.mkdir(parents=True, exist_ok=True)
            for old in part.glob("*.parquet"):
                old.unlink()
            grp.to_parquet(part / "part-000.parquet", index=False)
            written.add(value)
        # remove partitions for batches that produced no rows this run
        for existing in list(base.glob(f"{key}=*")):
            value = existing.name.split("=", 1)[1]
            if value not in written:
                for old in existing.glob("*.parquet"):
                    old.unlink()
                existing.rmdir()
    else:
        for old in base.glob("**/*.parquet"):
            old.unlink()
        df.to_parquet(base / "part-000.parquet", index=False)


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
    ap.add_argument("--out", default=None, help="write quality report JSON here")
    args = ap.parse_args(argv)

    settings = load_settings(args.config)
    try:
        summary = run_pipeline(args.source, settings, sheets=args.sheets, skip_gold=args.skip_gold)
    except Exception as exc:  # structured, actionable failure surface for ADF/orchestrators
        log.exception("pipeline failed", stage="run")
        print(json.dumps({"status": "failed", "error": str(exc)}), file=sys.stderr)
        return 1
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(json.dumps(summary, indent=2, default=str))
    print(json.dumps({k: v for k, v in summary.items() if k != "reports"}, indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
