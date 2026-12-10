# RetailFlow Data Contract — Online Retail II

Source: UCI Machine Learning Repository, *Online Retail II*
(https://archive.ics.uci.edu/dataset/502/online+retail+ii), CC BY 4.0.
A UK-based online retailer's transaction data. Two sheets:
`Year 2009-2010` and `Year 2010-2011` (openpyxl reports max_row 525,462 and
541,911 including headers; exact ingested counts are recorded per batch).

All findings below were measured from the actual file on 2026-12-11, not
assumed. See `docs/dataset_profile.md` for the profiling evidence.

## Source schema (as found, sheet `Year 2010-2011`)

| # | Source column  | Inferred type      | Nulls    | Notes (measured) |
|---|----------------|--------------------|----------|------------------|
| 1 | Invoice        | object (string)    | 0        | Numeric ids; `C…` prefix = cancellation (9,288 rows); `A…` = adjustment (3 rows) |
| 2 | StockCode      | object (string)    | 0        | Mixed numeric/alphanumeric; stored sometimes as int, sometimes str |
| 3 | Description    | object (string)    | 1,454    | Leading/trailing whitespace common; case inconsistent |
| 4 | Quantity       | int64              | 0        | Negative rows: 10,624 (9,288 C-cancellations, 1,336 non-C adjustments) |
| 5 | InvoiceDate    | datetime64[ns]     | 0        | Range 2010-12-01 08:26 → 2011-12-09 12:50 |
| 6 | Price          | float64            | 0        | Negative: 2 rows (`B` / "Adjust bad debt"); Zero: 2,515 rows (mostly gifts/errors) |
| 7 | Customer ID    | float64            | 135,080  | Float only because of nulls; true domain is integer customer number |
| 8 | Country        | object (string)    | 0        | 38 distinct; United Kingdom ≈ 91% |

Row count: 541,910. Exact full-row duplicates: 5,268. Line-item key duplicates
(`Invoice, StockCode, Quantity, Price, InvoiceDate`): 5,270 — the extra 2 come
from rows whose line-key matches but `Description` differs (e.g. invoice
554084 / 23298 "BUNTING , SPOTTY" vs "SPOTTY BUNTING"), treated as duplicates of
the same physical line item.

Same `(Invoice, StockCode)` appearing more than once legitimately: 9,694 combos
have >1 row, so **product-per-invoice alone is NOT a valid dedup key**; the key
must include quantity, price, and timestamp.

## Canonical (Bronze) schema

Column names normalized to snake_case; business values preserved verbatim except
`stock_code` cast to string (Excel mixes int and str) and `customer_id` cast to
int-as-string (avoids float artifacts like 17850.0).

| Column              | Type      | Origin |
|---------------------|-----------|--------|
| invoice             | string    | Invoice (trimmed) |
| stock_code          | string    | StockCode (cast to string, trimmed) |
| description         | string?   | Description |
| quantity            | int64     | Quantity |
| invoice_date        | timestamp | InvoiceDate |
| price               | float64   | Price |
| customer_id         | string?   | Customer ID (int-as-string; null stays null) |
| country             | string    | Country |
| _source_file        | string    | ingestion metadata |
| _source_sheet       | string    | ingestion metadata |
| _batch_id           | string    | sha256(file)[:16] |
| _ingested_at        | timestamp | UTC wall clock |
| _row_num            | int64     | 1-based position in source sheet |

## Business rules (Silver) — see docs/data_quality_rules.md for full table

Verified conventions driving these rules:

1. **Cancellations**: invoices starting with `C` always have negative quantity
   (measured: 0 positive-quantity C rows). Classified `transaction_type =
   'cancellation'`, kept.
2. **Non-C negative quantities** (1,336 rows, one per invoice, descriptions
   like CHECK/DAMAGED/THROWN AWAY/??): classified `adjustment`, kept but flagged
   `needs_review` — stock/accounting adjustments, not ordinary sales.
3. **Special stock codes** POST (postage, 1,257), C2 (carriage, 144), M
   (manual, 572), D (discount, 77), B (bad-debt adjust, 3): excluded from
   *product* analytics via `is_special_stock_code` flag, retained in fact rows.
4. **Null customer_id**: allowed (guest/unknown); flagged `needs_review`, never
   deleted (24.9% of rows would vanish otherwise).
5. **Zero price**: quarantined as `invalid_price_zero` (pricing errors/gifts
   dominate this group; excluding them keeps revenue arithmetic defensible).
6. **Negative price**: quarantined as `invalid_price_negative` (only 2 rows;
   "Adjust bad debt" accounting entries with invalid retail semantics).
7. **Duplicates**: exact line-item duplicates removed keeping first occurrence
   by `_row_num`; removals recorded in quarantine with reason `duplicate`.
8. **Missing required fields** (invoice/stock_code null or empty, unparseable
   date, non-finite numbers): quarantined with explicit reasons.

## Revenue definitions (Gold)

- `gross_revenue` = Σ(quantity × price) over rows with
  `transaction_type='sale'` (positive quantity, normal invoice).
- `return_cancellation_revenue` = Σ(quantity × price) over `cancellation` rows
  (negative by construction).
- `net_revenue` = gross_revenue + return_cancellation_revenue +
  adjustment_revenue (adjustments included in net, excluded from gross;
  documented choice).
- `average_order_value` = net_revenue / COUNT(DISTINCT invoice) among sale
  invoices. Definition documented and hand-checked in tests.

## Assumptions

- Sheet `Year 2009-2010` follows the same conventions (spot-checked at
  ingestion; deep profiling focused on 2010-2011).
- Timestamps are store-local (UK); no timezone conversion applied, documented.
- Redistribution: repo contains only a small derived CSV sample plus download
  instructions (CC BY 4.0 attribution in README).
