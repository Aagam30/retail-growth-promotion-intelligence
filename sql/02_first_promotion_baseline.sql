-- First case study: store 364, SKU 5569230, display in week 36.
-- Weeks 31 and 35 are the two most recent confirmed no-display weeks
-- for this store and SKU before the event. Keep the same weeks for all stores.
CREATE TEMP TABLE matched_store_sales AS
WITH promotion_schedule AS (
    SELECT
        store_id,
        week,
        MIN(CAST(display_location AS VARCHAR)) AS display_code,
        MIN(CAST(mailer_location AS VARCHAR)) AS mailer_code
    FROM promotions
    WHERE product_id = '5569230' AND week IN (31, 35, 36)
    GROUP BY store_id, week
    HAVING COUNT(display_location) = COUNT(*)
        AND COUNT(mailer_location) = COUNT(*)
        AND COUNT(DISTINCT display_location) = 1
        AND COUNT(DISTINCT mailer_location) = 1
), observed_store_weeks AS (
    SELECT DISTINCT store_id, week
    FROM transactions
    WHERE week IN (31, 35, 36)
), store_panel AS (
    SELECT
        p.*,
        COALESCE(w.sales_usd, 0) AS sales_usd
    FROM promotion_schedule AS p
    SEMI JOIN observed_store_weeks USING (store_id, week)
    LEFT JOIN weekly_sales_promotions AS w
        ON w.store_id = p.store_id AND w.week = p.week AND w.product_id = '5569230'
), treatment AS (
    SELECT *
    FROM store_panel
    WHERE store_id = '364'
        AND ((week < 36 AND display_code = '0') OR (week = 36 AND display_code <> '0'))
    QUALIFY COUNT(*) OVER () = 3
), store_totals AS (
    SELECT
        s.store_id,
        s.store_id = '364' AS treated,
        MAX(s.sales_usd) FILTER (WHERE s.week = 31) AS week_31_usd,
        MAX(s.sales_usd) FILTER (WHERE s.week = 35) AS week_35_usd,
        AVG(s.sales_usd) FILTER (WHERE s.week < 36) AS baseline_usd,
        MAX(s.sales_usd) FILTER (WHERE s.week = 36) AS week_36_usd
    FROM store_panel AS s
    JOIN treatment AS t USING (week, mailer_code)
    WHERE s.display_code = '0' OR s.store_id = '364'
    GROUP BY s.store_id
    HAVING COUNT(*) = 3
)
SELECT s.*
FROM store_totals AS s
CROSS JOIN (SELECT baseline_usd FROM store_totals WHERE treated) AS t
WHERE t.baseline_usd > 0
    AND (s.treated OR s.baseline_usd BETWEEN t.baseline_usd / 2 AND t.baseline_usd * 2);

WITH totals AS (
    SELECT
        MAX(baseline_usd) FILTER (WHERE treated) AS treated_baseline_usd,
        MAX(week_36_usd) FILTER (WHERE treated) AS actual_usd,
        COUNT(*) FILTER (WHERE NOT treated) AS control_count,
        SUM(baseline_usd) FILTER (WHERE NOT treated) AS control_baseline_usd,
        SUM(week_36_usd) FILTER (WHERE NOT treated) AS control_event_usd
    FROM matched_store_sales
), estimate AS (
    SELECT *,
        control_event_usd / control_baseline_usd AS control_sales_multiplier,
        treated_baseline_usd * control_event_usd / control_baseline_usd AS expected_usd
    FROM totals
), sensitivity AS (
    -- Recalculate expected sales after dropping each comparable store in turn.
    SELECT
        e.treated_baseline_usd * (e.control_event_usd - s.week_36_usd)
            / NULLIF(e.control_baseline_usd - s.baseline_usd, 0) AS expected_usd
    FROM estimate AS e
    CROSS JOIN matched_store_sales AS s
    WHERE NOT s.treated
)
SELECT
    CASE WHEN control_count >= 3 THEN control_count
        ELSE ERROR('At least three comparable stores and a valid target baseline are required.')
    END AS control_count,
    treated_baseline_usd,
    control_baseline_usd,
    control_event_usd,
    control_sales_multiplier,
    expected_usd,
    actual_usd,
    actual_usd - expected_usd AS estimated_lift_usd,
    100 * (actual_usd - expected_usd) / NULLIF(expected_usd, 0) AS estimated_lift_pct,
    (SELECT MIN(expected_usd) FROM sensitivity) AS sensitivity_min_expected_usd,
    (SELECT MAX(expected_usd) FROM sensitivity) AS sensitivity_max_expected_usd
FROM estimate;
