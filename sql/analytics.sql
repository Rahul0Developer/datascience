-- RetailFlow business analytics.
-- Run after the Gold tables have been materialized by the Python pipeline.

-- 1. Daily net revenue, with sales, cancellations and adjustments visible.
SELECT sales_date, gross_sales, cancellation_revenue,
       adjustment_revenue, net_sales
FROM daily_sales_summary
ORDER BY sales_date;

-- 2. Monthly revenue trend. The signed revenue field includes cancellation
--    and adjustment events; gross revenue includes sale events only.
SELECT substr(transaction_date, 1, 7) AS sales_month,
       ROUND(SUM(CASE WHEN transaction_type = 'sale' THEN revenue ELSE 0 END), 2) AS gross_revenue,
       ROUND(SUM(CASE WHEN transaction_type = 'cancellation' THEN revenue ELSE 0 END), 2) AS cancellation_revenue,
       ROUND(SUM(CASE WHEN transaction_type = 'adjustment' THEN revenue ELSE 0 END), 2) AS adjustment_revenue,
       ROUND(SUM(revenue), 2) AS net_revenue
FROM fact_sales
GROUP BY substr(transaction_date, 1, 7)
ORDER BY sales_month;

-- 3. Top products by net line revenue (special stock codes are excluded from
--    dim_product by the Python transformation).
SELECT product_id, description, total_quantity, total_revenue, order_count
FROM dim_product
ORDER BY total_revenue DESC
LIMIT 10;

-- 4. Country contribution.
SELECT country, total_invoices, total_units, gross_sales, net_sales
FROM country_sales_summary
ORDER BY net_sales DESC;

-- 5. Return/cancellation volume and signed value.
SELECT transaction_type, COUNT(*) AS line_count,
       COUNT(DISTINCT invoice_id) AS invoice_count,
       SUM(quantity) AS net_units,
       ROUND(SUM(revenue), 2) AS signed_revenue
FROM fact_sales
WHERE transaction_type IN ('cancellation', 'adjustment')
GROUP BY transaction_type;

-- 6. Average order value: total net revenue divided by distinct sale invoices.
--    This definition includes cancellation/adjustment value in the numerator.
SELECT ROUND(
         SUM(revenue) * 1.0 /
         NULLIF(COUNT(DISTINCT CASE WHEN transaction_type = 'sale' THEN invoice_id END), 0),
         2
       ) AS average_order_value
FROM fact_sales;

-- 7. Records requiring manual review.
SELECT transaction_type, COUNT(*) AS review_lines,
       COUNT(DISTINCT invoice_id) AS affected_invoices
FROM fact_sales
WHERE needs_review = 1
GROUP BY transaction_type
ORDER BY review_lines DESC;
