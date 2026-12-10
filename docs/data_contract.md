# RetailFlow Data Contract — Online Retail II

Source: UCI Machine Learning Repository, [Online Retail II](https://archive.ics.uci.edu/dataset/502/online+retail+ii), CC BY 4.0. The source workbook contains the sheets `Year 2009-2010` and `Year 2010-2011`. Detailed profiling notes in this repository refer to the 2010-2011 sheet unless explicitly stated otherwise.

## Source schema

| Source column | Canonical column | Meaning |
|---|---|---|
| Invoice | invoice | Invoice / transaction identifier |
| StockCode | stock_code | Product or service identifier |
| Description | description | Source product description |
| Quantity | quantity | Signed quantity |
| InvoiceDate | invoice_date | Source transaction timestamp |
| Price | price | Unit price |
| Customer ID | customer_id | Customer identifier; may be null |
| Country | country | Customer country |

The source uses mixed numeric/alphanumeric stock codes, nullable customer IDs,
negative quantities, cancellations, manual adjustments, and zero-price lines.
Do not assume that every negative quantity is corrupt or that every zero-price
line has the same business meaning.

## Canonical Bronze schema

Column names are normalized to snake_case. Source values are preserved as
closely as practical while parsing quantity, price, and date into typed fields.
Ingestion metadata includes `_source_file`, `_source_sheet`, `_batch_id`,
`_ingested_at`, and 1-based `_row_num`.

## Silver business rules

1. Invoice IDs beginning with `C` are classified as cancellations. The
   profiled 2010-2011 sheet had no positive-quantity C-prefixed rows.
2. Non-C negative quantities are classified as adjustments and retained.
3. Null customer IDs are allowed and flagged for review.
4. Negative unit prices are quarantined for investigation.
5. Positive-quantity zero-price lines are quarantined because free-gift and
   pricing-error semantics cannot be distinguished safely from the row alone.
6. Negative-quantity adjustment lines with zero price are retained and flagged
   as `zero_price_adjustment`; they represent zero-value stock/accounting events.
7. Duplicate line keys are identified using invoice, stock code, quantity,
   price, and timestamp. The earliest source row is retained.
8. Special stock codes POST, C2, M, D, and B remain in facts but are excluded
   from product rollups.

See [data_quality_rules.md](data_quality_rules.md) for the executable rule
catalogue and revenue definitions.

## Gold revenue definitions

- `line_revenue` = quantity × unit price (signed).
- `gross_revenue` = sum of sale line revenue.
- `cancellation_revenue` = sum of cancellation line revenue.
- `adjustment_revenue` = sum of adjustment line revenue.
- `net_revenue` = gross + cancellation + adjustment revenue.
- `average_order_value` = net revenue / distinct sale invoices.

The AOV numerator includes cancellation and adjustment revenue while the
denominator counts sale invoices only. This is a project-defined metric and
must be interpreted using that definition.

## Data retention

Bronze preserves ingested source rows. Silver contains valid rows plus review
flags; rejected rows are written to quarantine with reasons. Gold is derived
from Silver-valid rows. The fact_sales table retains each row's source country
so dashboards and downstream filters do not have to infer country from the
customer dimension (which intentionally omits unknown customer IDs). Generated datasets and databases are not source files
and should not be committed.
