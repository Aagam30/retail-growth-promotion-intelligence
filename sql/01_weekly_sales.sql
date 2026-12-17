-- One row per store, product, and week with at least one transaction.
CREATE TEMP TABLE weekly_sales AS
SELECT
    store_id,
    product_id,
    week,
    COUNT(*) AS transaction_lines,
    SUM(quantity) AS recorded_quantity,
    SUM(CAST(sales_value AS DECIMAL(18, 2))) AS sales_usd
FROM transactions
GROUP BY store_id, product_id, week;

CREATE OR REPLACE TABLE weekly_sales_promotions AS
WITH promotion_flags AS (
    SELECT
        p.store_id,
        p.product_id,
        p.week,
        COUNT(*) AS promotion_records,
        BOOL_OR(p.display_location = '0') AS has_no_display,
        BOOL_OR(p.display_location <> '0') AS has_display,
        BOOL_OR(p.mailer_location = '0') AS has_no_mailer,
        BOOL_OR(p.mailer_location <> '0') AS has_mailer
    FROM promotions AS p
    SEMI JOIN weekly_sales USING (store_id, product_id, week)
    GROUP BY p.store_id, p.product_id, p.week
)
SELECT
    s.store_id,
    s.product_id,
    s.week,
    d.department,
    d.product_category,
    s.transaction_lines,
    s.recorded_quantity,
    s.sales_usd,
    COALESCE(p.promotion_records, 0) AS promotion_records,
    CASE
        WHEN p.has_no_display AND p.has_display THEN 'conflicting'
        WHEN p.has_display THEN 'display'
        WHEN p.has_no_display THEN 'no display'
        ELSE 'unknown'
    END AS display_status,
    CASE
        WHEN p.has_no_mailer AND p.has_mailer THEN 'conflicting'
        WHEN p.has_mailer THEN 'mailer'
        WHEN p.has_no_mailer THEN 'no mailer'
        ELSE 'unknown'
    END AS mailer_status
FROM weekly_sales AS s
LEFT JOIN products AS d USING (product_id)
LEFT JOIN promotion_flags AS p USING (store_id, product_id, week);

WITH expected AS (
    SELECT
        COUNT(*) AS line_count,
        COUNT(DISTINCT (store_id, product_id, week)) AS key_count,
        SUM(CAST(sales_value AS DECIMAL(18, 2))) AS sales_usd
    FROM transactions
), actual AS (
    SELECT
        SUM(transaction_lines) AS line_count,
        COUNT(*) AS row_count,
        COUNT(DISTINCT (store_id, product_id, week)) AS key_count,
        SUM(sales_usd) AS sales_usd
    FROM weekly_sales_promotions
)
SELECT CASE
    WHEN e.line_count IS DISTINCT FROM a.line_count
        OR e.key_count <> a.row_count
        OR a.row_count <> a.key_count
        OR e.sales_usd IS DISTINCT FROM a.sales_usd
    THEN ERROR('Weekly sales validation failed: check row counts, join keys, and sales totals.')
    ELSE a.row_count
END AS verified_weekly_rows,
a.line_count AS source_transaction_lines,
a.sales_usd AS verified_sales_usd
FROM expected AS e CROSS JOIN actual AS a;
