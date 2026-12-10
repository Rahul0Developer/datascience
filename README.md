# RetailFlow

RetailFlow is a local-first retail data engineering pipeline that turns UCI
Online Retail II transaction files into auditable Bronze, Silver, quarantine,
and Gold datasets. It demonstrates Python, pandas, SQL, data contracts,
transaction-aware validation, Parquet, SQLite, and automated testing.

## Current implementation

- CSV and Excel ingestion with source-schema checks and content-addressed batch IDs.
- Bronze Parquet storage with source metadata and stable row numbers.
- Silver normalization, business-event classification, duplicate detection,
  rule-based validation, review flags, and quarantine reasons.
- Gold fact, customer, product, daily, and country aggregates.
- SQLite materialization and reproducible SQL analytics.
- Optional PySpark adapter for Bronze-to-Silver cleaning, checked against the pandas reference in a dedicated CI job.
- Optional ADLS Gen2 uploader for Parquet layers and run manifests using Azure Identity.
- Optional Streamlit dashboard for filtered Gold analytics and data-quality review.
- Pytest coverage for validation, revenue semantics, ingestion idempotency, and full sample-data execution.

Spark-native validation and Gold aggregation, Databricks, Data Factory,
dashboarding, and cloud deployment are planned extensions; they are not claimed
as deployed. The ADLS adapter is implemented but has not been tested against a
live Azure account.

## Requirements

- Python 3.11 or newer.
- Install dependencies:

```bash
python -m pip install -e ".[dev]"
```

## Run the sample pipeline

```bash
python -m retailflow.pipeline --source data/sample/online_retail_sample.csv --out reports/quality_run.json
```

The pipeline writes local Bronze/Silver/Gold Parquet partitions, a SQLite
analytics database, a batch manifest, and a measured JSON report. Generated
outputs are ignored by Git.

## Optional ADLS Gen2 output sync

Install the Azure extra and configure Azure Identity (for example, managed
identity, Azure CLI login, or a service principal through standard environment
variables). The target filesystem must already exist.

```powershell
python -m pip install -e ".[azure]"
az login
$env:RETAILFLOW_ADLS_ACCOUNT_URL = "https://<storage-account>.dfs.core.windows.net"
$env:RETAILFLOW_ADLS_FILESYSTEM = "<filesystem-name>"
$env:RETAILFLOW_ADLS_PREFIX = "retailflow"
python -m retailflow.pipeline --source data/sample/online_retail_sample.csv --sync-adls
```

The command uploads Bronze, Silver-valid, quarantine, Gold Parquet files, and
batch/run manifests. It does not create Azure resources or claim a live cloud
deployment.

## Optional PySpark cleaning parity

The pandas pipeline remains the reference implementation. An optional Spark
adapter mirrors Bronze-to-Silver cleaning and is compared against pandas in CI.
It uses Python UDFs for transaction classification and exact line-key parity;
it is not a fully Spark-native pipeline.

```bash
python -m pip install -e ".[spark]"
pytest -q tests/test_spark_parity.py
```

## Run tests

```bash
pytest -q
```

## Optional Streamlit dashboard

Install and launch the local dashboard after running the pipeline:

```powershell
python -m pip install -e ".[dashboard]"
streamlit run src/retailflow/dashboard.py
```

Set `RETAILFLOW_SQLITE_PATH` to use a database outside the default configured
location. The dashboard filters by date, country, and transaction type and
shows revenue KPIs, top products, and rows flagged for review.

## Query the Gold database

After a successful pipeline run, open `data/analytics/retailflow.db` with
SQLite. The query collection is in `sql/analytics.sql`; the reference DDL is
in `sql/create_tables.sql`.

## Dataset

The project uses [UCI Online Retail II](https://archive.ics.uci.edu/dataset/502/online+retail+ii).
The dataset is licensed under CC BY 4.0; retain attribution and review the
dataset page's current terms before redistribution. A small stratified sample
is included for tests and demos. The full source workbook is already present at
`data/raw/online_retail_II.xlsx` in the base repository; the pipeline can read
that workbook directly. Do not add duplicate source copies or generated outputs.

## Business semantics

Returns, cancellations, and stock adjustments are not automatically treated
as corrupt data. Read [the data contract](docs/data_contract.md) and
[data-quality rules](docs/data_quality_rules.md) before interpreting revenue.
The pipeline preserves rejection reasons and review flags; quality metrics
must come from actual execution rather than hardcoded claims.

## Repository layout

- `src/retailflow/`: pipeline implementation.
- `tests/`: unit and integration tests.
- `sql/`: portable Gold schema and business queries.
- `config/`: local, secret-free configuration.
- `docs/`: data contract, rules, and architecture decisions.
- `data/sample/`: small, derived demonstration sample.

## License and attribution

Dataset: Online Retail II, UCI Machine Learning Repository, CC BY 4.0.
Project code: see repository license file if/when one is added.
