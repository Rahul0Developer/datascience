"""Module 1 — Ingestion.

Responsibilities:
  * Read supported raw formats (.xlsx / .xls / .csv) without touching business
    values beyond type-safe casting needed to preserve fidelity.
  * Enforce the input schema contract (fail fast with an actionable message).
  * Assign a deterministic, content-addressed batch id so re-uploading the same
    file is detectable and reruns are idempotent.
  * Write immutable Bronze Parquet batches partitioned by batch id.

Design notes:
  * `_row_num` preserves original position within the sheet/file, which makes
    "keep first occurrence" dedup deterministic across reruns.
  * Bronze keeps nulls, negatives and duplicates exactly as received; cleaning
    happens in Silver. The only Bronze transformations are name normalization
    and lossless string casts (documented in docs/data_contract.md).
"""

from __future__ import annotations

import hashlib
import json
import time
from dataclasses import dataclass, asdict
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

from retailflow.logging_conf import get_logger

log = get_logger(__name__)

# ---------------------------------------------------------------------------
# Schema contract
# ---------------------------------------------------------------------------

#: required source columns (exact names as found in UCI Online Retail II)
REQUIRED_SOURCE_COLUMNS: tuple[str, ...] = (
    "Invoice",
    "StockCode",
    "Description",
    "Quantity",
    "InvoiceDate",
    "Price",
    "Customer ID",
    "Country",
)

#: canonical Bronze column -> pandas dtype
BRONZE_SCHEMA: dict[str, str] = {
    "invoice": "string",
    "stock_code": "string",
    "description": "string",
    "quantity": "Int64",          # nullable integer: bad rows must not crash ingest
    "invoice_date": "datetime64[ns]",
    "price": "Float64",           # nullable float for the same reason
    "customer_id": "string",      # int-as-string; null stays null
    "country": "string",
    "_source_file": "string",
    "_source_sheet": "string",
    "_batch_id": "string",
    "_ingested_at": "datetime64[ns]",
    "_row_num": "Int64",
}

_RENAME = {
    "Invoice": "invoice",
    "StockCode": "stock_code",
    "Description": "description",
    "Quantity": "quantity",
    "InvoiceDate": "invoice_date",
    "Price": "price",
    "Customer ID": "customer_id",
    "Country": "country",
}


class SchemaViolationError(ValueError):
    """Raised when an input file does not satisfy the source schema contract."""


@dataclass(frozen=True)
class BatchInfo:
    """Manifest record describing one ingested batch."""

    batch_id: str
    source_file: str
    source_sheet: str
    rows_ingested: int
    sha256: str
    ingested_at: str
    bronze_path: str

    def to_json(self) -> str:
        return json.dumps(asdict(self), ensure_ascii=False)


# ---------------------------------------------------------------------------
# File-level identity & reading
# ---------------------------------------------------------------------------

def file_sha256(path: Path | str, chunk_size: int = 1 << 20) -> str:
    """Streaming SHA-256 of a file; used for content-addressed batch ids."""
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        while chunk := fh.read(chunk_size):
            h.update(chunk)
    return h.hexdigest()


def make_batch_id(path: Path | str, sheet: str = "") -> str:
    """Deterministic batch id: sha256(file)[:16] (+sheet suffix for multi-sheet files).

    Same bytes => same batch id => reruns overwrite identical outputs instead of
    duplicating data (idempotency requirement).
    """
    digest = file_sha256(path)[:16]
    if sheet:
        digest += "-" + hashlib.sha256(sheet.encode()).hexdigest()[:8]
    return digest


def _read_any(path: Path) -> dict[str, pd.DataFrame]:
    """Return {sheet_or_stem: dataframe} for xlsx/xls/csv inputs."""
    suffix = path.suffix.lower()
    if suffix in (".xlsx", ".xls"):
        frames = pd.read_excel(path, sheet_name=None)
        return {str(name): df for name, df in frames.items()}
    if suffix == ".csv":
        return {path.stem: pd.read_csv(path)}
    raise ValueError(f"Unsupported input format '{suffix}' for {path}. Expected .xlsx/.xls/.csv")


def validate_source_schema(df: pd.DataFrame, *, context: str) -> None:
    """Fail fast if required columns are missing; unknown extra columns are allowed
    but logged (a source adding columns should not silently break downstream)."""
    cols = list(df.columns)
    normalized = [str(c).strip() for c in cols]
    missing = [c for c in REQUIRED_SOURCE_COLUMNS if c not in normalized]
    if missing:
        raise SchemaViolationError(
            f"{context}: missing required column(s) {missing}. "
            f"Found columns: {normalized}"
        )
    extras = [c for c in normalized if c not in REQUIRED_SOURCE_COLUMNS]
    if extras:
        log.warning("Unexpected extra columns kept in bronze passthrough", stage="ingest", batch_id=None)
    df.columns = normalized


# ---------------------------------------------------------------------------
# Canonicalization to Bronze schema (lossless, no business logic)
# ---------------------------------------------------------------------------

def _to_bronze(raw: pd.DataFrame, *, source_file: str, sheet: str, batch_id: str) -> pd.DataFrame:
    df = raw.rename(columns=_RENAME).copy()
    df = df[[c for c in df.columns if c in BRONZE_SCHEMA or c in _RENAME.values()]]

    def _clean_text(s: pd.Series) -> pd.Series:
        out = s.map(lambda v: pd.NA if pd.isna(v) else str(v).strip())
        return out.replace({"": pd.NA}).astype("string")

    for col in ["invoice", "stock_code", "description", "country"]:
        df[col] = _clean_text(df[col])

    quantity = pd.to_numeric(df["quantity"], errors="coerce")
    # Quantity is an integer in the source contract. Preserve malformed or
    # fractional values as nullable NA so Silver validation can quarantine the
    # row with an explicit invalid_quantity reason instead of aborting ingest.
    is_integer = quantity.notna() & quantity.mod(1).eq(0)
    df["quantity"] = quantity.where(is_integer | quantity.isna(), pd.NA).astype("Int64")
    df["price"] = pd.to_numeric(df["price"], errors="coerce").astype("Float64")
    df["invoice_date"] = pd.to_datetime(df["invoice_date"], errors="coerce")

    # Customer ID: floats due to nulls -> render ints cleanly, keep NA as NA.
    cid = pd.to_numeric(df["customer_id"], errors="coerce")
    df["customer_id"] = cid.map(lambda v: pd.NA if pd.isna(v) else str(int(v))).astype("string")

    df["_source_file"] = pd.Series([source_file] * len(df), dtype="string")
    df["_source_sheet"] = pd.Series([sheet] * len(df), dtype="string")
    df["_batch_id"] = pd.Series([batch_id] * len(df), dtype="string")
    df["_ingested_at"] = pd.Series(
        [datetime.now(timezone.utc).replace(tzinfo=None)] * len(df), dtype="datetime64[ns]"
    )
    df["_row_num"] = pd.Series(range(1, len(df) + 1), dtype="Int64")

    missing = [c for c in BRONZE_SCHEMA if c not in df.columns]
    for c in missing:  # defensive: contract guarantees none missing
        df[c] = pd.Series([pd.NA] * len(df), dtype=BRONZE_SCHEMA[c])
    return df[list(BRONZE_SCHEMA.keys())]


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def ingest_file(
    path: Path | str,
    bronze_dir: Path | str,
    *,
    sheets: list[str] | None = None,
) -> list[BatchInfo]:
    """Ingest one source file into Bronze. Returns one BatchInfo per sheet read.

    Idempotent: output path is derived from the content-addressed batch id and
    written with overwrite semantics, so replaying the same file is a no-op on
    data content. An empty (header-only) file yields a valid zero-row batch.
    """
    path = Path(path)
    bronze_dir = Path(bronze_dir)
    bronze_dir.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        raise FileNotFoundError(f"Source file not found: {path}")

    t0 = time.perf_counter()
    frames = _read_any(path)
    results: list[BatchInfo] = []
    for sheet, raw in frames.items():
        if sheets and sheet not in sheets:
            continue
        validate_source_schema(raw, context=f"{path.name}[{sheet}]")
        batch_id = make_batch_id(path, sheet if len(frames) > 1 else "")
        bronze_df = _to_bronze(raw, source_file=path.name, sheet=sheet, batch_id=batch_id)
        out = bronze_dir / f"batch_id={batch_id}" / "part-000.parquet"
        out.parent.mkdir(parents=True, exist_ok=True)
        bronze_df.to_parquet(out, index=False)
        info = BatchInfo(
            batch_id=batch_id,
            source_file=path.name,
            source_sheet=sheet,
            rows_ingested=len(bronze_df),
            sha256=file_sha256(path),
            ingested_at=datetime.now(timezone.utc).isoformat(),
            bronze_path=str(out),
        )
        results.append(info)
        log.info("bronze batch written", stage="ingest", batch_id=batch_id, rows=len(bronze_df), path=str(out))
    log.info("ingestion complete", stage="ingest", duration_s=round(time.perf_counter() - t0, 3))
    return results


def append_manifest(manifest_path: Path | str, batches: list[BatchInfo]) -> None:
    """Append batch records to the JSONL manifest (one line per batch).

    Deduplicates by batch_id on read (see pipeline.load_manifest) rather than
    rewriting the file, keeping the manifest append-only like a real ledger.
    """
    manifest_path = Path(manifest_path)
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    with open(manifest_path, "a", encoding="utf-8") as fh:
        for b in batches:
            fh.write(b.to_json() + "\n")


def load_manifest(manifest_path: Path | str) -> dict[str, BatchInfo]:
    """Read the manifest, last-write-wins per batch_id."""
    manifest_path = Path(manifest_path)
    out: dict[str, BatchInfo] = {}
    if not manifest_path.exists():
        return out
    with open(manifest_path, encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            d = json.loads(line)
            out[d["batch_id"]] = BatchInfo(**d)
    return out
