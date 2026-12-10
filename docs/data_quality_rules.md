# RetailFlow data-quality rules

The rule engine is implemented in `src/retailflow/validation.py`. Counts are
row counts and can overlap: one row may trigger more than one rule. By default, the future-date horizon is evaluated at validation time; pass `date_horizon` explicitly when a historical replay needs a fixed cutoff.

| ID | Rule | Outcome | Policy |
|---|---|---|---|
| R01 | missing_invoice | Quarantine | Invoice is required. |
| R02 | missing_stock_code | Quarantine | Product/stock code is required. |
| R03 | invalid_quantity | Quarantine | Quantity must parse as a number. |
| R04 | invalid_price | Quarantine | Price must be finite and numeric. |
| R05 | invalid_invoice_date | Quarantine | Invoice date must parse. |
| R06 | negative_price | Quarantine | Negative unit prices are not treated as ordinary retail prices. |
| R07 | zero_price | Quarantine | Zero-price lines are ambiguous except verified negative-quantity adjustments. |
| R08 | duplicate_line_item | Quarantine | Keep the earliest source row by batch and row number for an identical line key. |
| R09 | future_invoice_date | Review | Dates after the validation run date are retained and flagged; callers may pass an explicit fixed horizon for reproducible backfills. |
| R10 | missing_customer_id | Review | Guest/unknown customers remain in the fact data. |
| R11 | unknown_transaction_type | Review | Zero-quantity or unclassified events require review. |
| R12 | cancellation_positive_qty | Quarantine | A C-prefixed cancellation invoice with positive quantity violates the measured source convention. |
| R13 | zero_price_adjustment | Review | Negative-quantity adjustment at zero price is retained as a stock write-off / adjustment. |

## Transaction semantics

- `sale`: positive quantity on a normal invoice.
- `cancellation`: invoice starts with `C`; source convention is negative quantity.
- `adjustment`: non-cancellation negative quantity or invoice starts with `A`.
- `unknown`: quantity is zero or cannot be classified.

Negative quantities are not automatically rejected. A zero-price negative
adjustment is kept in Silver and flagged by R13; its signed line revenue is zero.
Positive-quantity zero-price records remain quarantined pending business review.

## Duplicate key and ordering

The canonical line key hashes invoice, stock code, quantity, unit price, and
invoice timestamp. Description is intentionally excluded because source
descriptions can vary for the same physical line. When duplicates exist, the
lowest `_row_num` within the batch is retained; later copies are quarantined.
A repeated product on an invoice is not enough to establish duplication.

## Revenue definitions

- Line revenue = quantity × unit price (signed).
- Gross revenue = sum of line revenue for `sale` rows.
- Cancellation revenue = sum of line revenue for `cancellation` rows (normally negative).
- Adjustment revenue = sum of line revenue for `adjustment` rows.
- Net revenue = gross + cancellation + adjustment revenue.
- AOV = net revenue divided by the number of distinct sale invoices.

Null customer identifiers are review flags, not rejection reasons. Special
stock codes are retained in the fact table and excluded from product dimension
rollups. All aggregate values must be computed from the actual processed data.
