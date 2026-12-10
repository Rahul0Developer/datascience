# ADR-0001: Local-first medallion pipeline on Parquet + SQLite; Azure deferred

- Status: Accepted (2026-12-11)
- Deciders: data engineering (solo implementation)

## Context

RetailFlow must process the UCI Online Retail II dataset (~1.07M rows across two
sheets, 45 MB XLSX) through Bronze/Silver/Gold layers with data-quality
quarantine, tests, and CI. The development machine is constrained (this sandbox:
2 GB RAM, 2 CPUs, ~9 GB free disk; target laptop: 8 GB RAM, no GPU). The job
target also requires demonstrable PySpark and Azure (ADLS Gen2, Databricks,
ADF, Azure SQL) capability. Cloud resources cost money and cannot be verified
from CI.

## Decision

1. **Local-first.** All correctness work (ingestion, cleaning, validation,
   quarantine, Gold aggregation, tests) runs locally on small samples plus a
   full-dataset smoke run. No cloud deployment is claimed unless actually
   performed and evidenced.
2. **Storage format.** Bronze/Silver/Gold layers are partitioned Apache Parquet
   under `data/{bronze,silver,gold}` — columnar, schema-carrying, directly
   readable by both pandas and Spark, and trivially mappable to ADLS Gen2 paths
   later (`retailflow/bronze/...`).
3. **SQL engine = SQLite** locally (stdlib, zero-install), with analytics SQL
   kept portable so it can run against Azure SQL with minimal edits. Gold tables
   are loaded into SQLite for reproducible analytical queries.
4. **Optional PySpark cleaning parity.** The Bronze-to-Silver cleaning adapter
   mirrors the pandas reference on a small fixture and runs in a dedicated CI
   job with Java 17. PySpark remains an optional extra. The adapter uses Python
   UDFs for transaction classification and exact line-key formatting; Spark-
   native validation and Gold aggregation remain future work. The default CI
   matrix skips the optional parity test when PySpark is not installed.
5. **Deterministic, idempotent batches.** Batch IDs are content-addressed
   (SHA-256 of the source file), so re-uploading the same file produces the same
   batch ID and reruns overwrite identical outputs instead of duplicating data.
   A manifest records every batch and its row counts.
6. **Azure integration is documentation + thin adapter code** (config-driven
   paths, env-var credentials) landing after local correctness is proven.

## Consequences

- (+) Zero cloud cost during development; everything is testable in CI.
- (+) Content-addressed batches make "same file arrives twice" and "pipeline
  crashed halfway" scenarios deterministic and safe.
- (−) Parquet+SQLite is not a real lakehouse; the repo must clearly state that
  Databricks/ADLS execution is documented-and-ready, not verified, unless a
  deployment is actually performed.
- (−) Spark-parity coverage depends on Spark being installed; CI marks those
  tests as skipped, never silently passing.
