-- RetailFlow Gold schema (SQLite-compatible reference DDL).
-- Types are intentionally portable; Azure SQL deployment can adapt TEXT to NVARCHAR.

CREATE TABLE IF NOT EXISTS fact_sales (
    invoice_id TEXT NOT NULL,
    product_id TEXT,
    customer_id TEXT,
    country TEXT,
    transaction_date TEXT NOT NULL,
    quantity INTEGER NOT NULL,
    unit_price REAL NOT NULL,
    revenue REAL NOT NULL,
    transaction_type TEXT NOT NULL CHECK (
        transaction_type IN ('sale', 'cancellation', 'adjustment', 'unknown')
    ),
    is_special_stock_code INTEGER NOT NULL DEFAULT 0,
    needs_review INTEGER NOT NULL DEFAULT 0,
    _batch_id TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_fact_sales_date ON fact_sales(transaction_date);
CREATE INDEX IF NOT EXISTS idx_fact_sales_invoice ON fact_sales(invoice_id);
CREATE INDEX IF NOT EXISTS idx_fact_sales_product ON fact_sales(product_id);
CREATE INDEX IF NOT EXISTS idx_fact_sales_customer ON fact_sales(customer_id);

CREATE TABLE IF NOT EXISTS dim_customer (
    customer_id TEXT PRIMARY KEY,
    country TEXT,
    first_transaction_date TEXT,
    last_transaction_date TEXT,
    total_orders INTEGER NOT NULL,
    total_net_revenue REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS dim_product (
    product_id TEXT PRIMARY KEY,
    description TEXT,
    total_quantity INTEGER NOT NULL,
    total_revenue REAL NOT NULL,
    order_count INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS daily_sales_summary (
    sales_date TEXT PRIMARY KEY,
    total_invoices INTEGER NOT NULL,
    total_units INTEGER NOT NULL,
    gross_sales REAL NOT NULL,
    cancellation_revenue REAL NOT NULL,
    adjustment_revenue REAL NOT NULL,
    net_sales REAL NOT NULL,
    return_cancellation_lines INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS country_sales_summary (
    country TEXT PRIMARY KEY,
    total_invoices INTEGER NOT NULL,
    total_units INTEGER NOT NULL,
    gross_sales REAL,
    net_sales REAL NOT NULL
);
