-- One-week displays across six grocery categories with two pre-event
-- observations and two consecutive post-event weeks.
CREATE TEMP TABLE category_week AS
SELECT store_id, week, product_category, SUM(sales_usd) AS sales_usd
FROM weekly_sales_promotions
WHERE product_category IN ('SOFT DRINKS', 'BAG SNACKS', 'BAKED BREAD/BUNS/ROLLS',
    'CHEESE', 'CANDY - CHECKLANE', 'COLD CEREAL')
GROUP BY store_id, week, product_category;

CREATE TEMP TABLE category_schedule AS
SELECT
    p.store_id, p.product_id, p.week, d.product_category,
    MIN(CAST(p.display_location AS VARCHAR)) AS display_code,
    MIN(CAST(p.mailer_location AS VARCHAR)) AS mailer_code
FROM promotions AS p
JOIN products AS d USING (product_id)
SEMI JOIN category_week USING (store_id, week, product_category)
GROUP BY p.store_id, p.product_id, p.week, d.product_category
HAVING COUNT(p.display_location) = COUNT(*)
    AND COUNT(p.mailer_location) = COUNT(*)
    AND COUNT(DISTINCT p.display_location) = 1
    AND COUNT(DISTINCT p.mailer_location) = 1;

CREATE TEMP TABLE event_weeks AS
WITH scheduled_events AS (
    SELECT e.store_id, e.product_id, e.week AS event_week, MAX(b.week) AS older_baseline_week
    FROM category_schedule AS e
    JOIN category_schedule AS b
        ON b.store_id = e.store_id AND b.product_id = e.product_id
        AND b.week BETWEEN e.week - 6 AND e.week - 2
        AND b.display_code = '0'
    WHERE e.display_code <> '0'
    GROUP BY e.store_id, e.product_id, e.week
), event_panel AS (
    SELECT
        e.store_id || ':' || e.product_id || ':' || e.event_week AS event_id,
        e.store_id, e.product_id, s.product_category, e.event_week, s.week, s.mailer_code,
        s.week - e.event_week AS relative_week,
        CASE WHEN s.week < e.event_week THEN 'Before'
            WHEN s.week = e.event_week THEN 'During'
            ELSE 'After'
        END AS phase
    FROM scheduled_events AS e
    JOIN category_schedule AS s
        ON s.store_id = e.store_id AND s.product_id = e.product_id
        AND s.week IN (e.older_baseline_week, e.event_week - 1, e.event_week, e.event_week + 1, e.event_week + 2)
        AND (s.week = e.event_week OR s.display_code = '0')
)
SELECT * FROM event_panel
QUALIFY COUNT(*) OVER (PARTITION BY event_id) = 5;

CREATE TEMP TABLE matched_weekly_sales AS
WITH category_display_counts AS (
    SELECT store_id, week, product_category, COUNT(*) FILTER (WHERE display_code <> '0') AS display_count
    FROM category_schedule
    GROUP BY store_id, week, product_category
), panel AS (
    SELECT
        e.event_id, e.store_id AS target_store_id, e.product_id, e.product_category, e.event_week, e.week,
        e.relative_week, e.phase, s.store_id, s.store_id = e.store_id AS treated,
        COALESCE(w.sales_usd, 0) AS sku_sales_usd,
        c.sales_usd - COALESCE(w.sales_usd, 0) AS other_sales_usd,
        a.display_count - CAST(s.display_code <> '0' AS INTEGER) AS other_display_count
    FROM event_weeks AS e
    JOIN category_schedule AS s
        ON s.product_id = e.product_id AND s.week = e.week AND s.mailer_code = e.mailer_code
        AND (s.store_id = e.store_id OR s.display_code = '0')
    JOIN category_week AS c ON c.store_id = s.store_id AND c.week = s.week AND c.product_category = e.product_category
    JOIN category_display_counts AS a
        ON a.store_id = s.store_id AND a.week = s.week AND a.product_category = e.product_category
    LEFT JOIN weekly_sales_promotions AS w
        ON w.store_id = s.store_id AND w.week = s.week AND w.product_id = s.product_id
), baseline AS (
    SELECT
        event_id, store_id, treated,
        AVG(sku_sales_usd) FILTER (WHERE phase = 'Before') AS sku_baseline,
        AVG(other_sales_usd) FILTER (WHERE phase = 'Before') AS other_baseline,
        AVG(sku_sales_usd + other_sales_usd) FILTER (WHERE phase = 'Before') AS category_baseline
    FROM panel
    GROUP BY event_id, store_id, treated
    HAVING COUNT(*) = 5
), eligible AS (
    SELECT b.event_id, b.store_id
    FROM baseline AS b
    JOIN baseline AS t ON t.event_id = b.event_id AND t.treated
    WHERE t.sku_baseline > 0 AND t.other_baseline > 0
        AND b.sku_baseline BETWEEN t.sku_baseline / 2 AND t.sku_baseline * 2
        AND b.category_baseline BETWEEN t.category_baseline / 2 AND t.category_baseline * 2
        AND b.other_baseline > 0
), viable_events AS (
    SELECT event_id
    FROM eligible
    GROUP BY event_id
    HAVING COUNT(*) >= 4
)
SELECT p.*
FROM panel AS p
JOIN eligible USING (event_id, store_id)
SEMI JOIN viable_events USING (event_id);

CREATE TEMP TABLE promotion_weekly AS
WITH pools AS (
    SELECT
        event_id, target_store_id AS store_id, product_id, product_category, event_week, week, relative_week, phase,
        COUNT(*) FILTER (WHERE NOT treated) AS control_count,
        SUM(sku_sales_usd) FILTER (WHERE treated) AS actual_sku_usd,
        SUM(other_sales_usd) FILTER (WHERE treated) AS actual_other_usd,
        SUM(sku_sales_usd) FILTER (WHERE NOT treated) AS control_sku_usd,
        SUM(other_sales_usd) FILTER (WHERE NOT treated) AS control_other_usd,
        MAX(other_display_count) FILTER (WHERE treated) AS other_display_count,
        AVG(other_display_count) FILTER (WHERE NOT treated) AS control_avg_other_display_count
    FROM matched_weekly_sales
    GROUP BY ALL
), expected AS (
    SELECT *,
        control_sku_usd * SUM(actual_sku_usd) FILTER (WHERE phase = 'Before') OVER event
            / SUM(control_sku_usd) FILTER (WHERE phase = 'Before') OVER event AS expected_sku_usd,
        control_other_usd * SUM(actual_other_usd) FILTER (WHERE phase = 'Before') OVER event
            / SUM(control_other_usd) FILTER (WHERE phase = 'Before') OVER event AS expected_other_usd
    FROM pools
    WINDOW event AS (PARTITION BY event_id)
)
SELECT *,
    actual_sku_usd + actual_other_usd AS actual_category_usd,
    expected_sku_usd + expected_other_usd AS expected_category_usd,
    actual_sku_usd - expected_sku_usd AS sku_lift_usd,
    actual_other_usd - expected_other_usd AS other_lift_usd,
    actual_sku_usd + actual_other_usd - expected_sku_usd - expected_other_usd AS category_lift_usd
FROM expected;

CREATE TEMP TABLE promotion_events AS
WITH store_totals AS (
    SELECT
        event_id, store_id, treated,
        SUM(sku_sales_usd) FILTER (WHERE phase = 'Before') AS pre_sku,
        SUM(other_sales_usd) FILTER (WHERE phase = 'Before') AS pre_other,
        SUM(sku_sales_usd) FILTER (WHERE phase <> 'Before') AS evaluation_sku,
        SUM(other_sales_usd) FILTER (WHERE phase <> 'Before') AS evaluation_other
    FROM matched_weekly_sales
    GROUP BY event_id, store_id, treated
), event_totals AS (
    SELECT
        event_id,
        MAX(pre_sku) FILTER (WHERE treated) AS target_pre_sku,
        MAX(pre_other) FILTER (WHERE treated) AS target_pre_other,
        MAX(evaluation_sku + evaluation_other) FILTER (WHERE treated) AS target_evaluation_sales,
        SUM(pre_sku) FILTER (WHERE NOT treated) AS control_pre_sku,
        SUM(pre_other) FILTER (WHERE NOT treated) AS control_pre_other,
        SUM(evaluation_sku) FILTER (WHERE NOT treated) AS control_evaluation_sku,
        SUM(evaluation_other) FILTER (WHERE NOT treated) AS control_evaluation_other
    FROM store_totals
    GROUP BY event_id
), leave_one_out AS (
    SELECT
        e.event_id,
        e.target_evaluation_sales
            - e.target_pre_sku * (e.control_evaluation_sku - s.evaluation_sku) / (e.control_pre_sku - s.pre_sku)
            - e.target_pre_other * (e.control_evaluation_other - s.evaluation_other)
                / (e.control_pre_other - s.pre_other) AS net_lift_usd
    FROM event_totals AS e
    JOIN store_totals AS s USING (event_id)
    WHERE NOT s.treated
), sensitivity AS (
    SELECT event_id, MIN(net_lift_usd) AS min_net_lift_usd, MAX(net_lift_usd) AS max_net_lift_usd
    FROM leave_one_out
    GROUP BY event_id
), summary AS (
    SELECT
        event_id, store_id, product_id, product_category, event_week, control_count,
        MIN(week) AS older_baseline_week,
        MAX(week) FILTER (WHERE phase = 'Before') AS recent_baseline_week,
        AVG(actual_category_usd) FILTER (WHERE phase = 'Before') AS before_avg_category_usd,
        SUM(actual_category_usd) FILTER (WHERE phase = 'During') AS during_actual_category_usd,
        SUM(expected_category_usd) FILTER (WHERE phase = 'During') AS during_expected_category_usd,
        SUM(sku_lift_usd) FILTER (WHERE phase = 'During') AS during_sku_lift_usd,
        SUM(other_lift_usd) FILTER (WHERE phase = 'During') AS during_other_lift_usd,
        SUM(category_lift_usd) FILTER (WHERE phase = 'During') AS during_category_lift_usd,
        SUM(actual_category_usd) FILTER (WHERE phase = 'After') AS after_actual_category_usd,
        SUM(expected_category_usd) FILTER (WHERE phase = 'After') AS after_expected_category_usd,
        SUM(sku_lift_usd) FILTER (WHERE phase = 'After') AS after_sku_lift_usd,
        SUM(other_lift_usd) FILTER (WHERE phase = 'After') AS after_other_lift_usd,
        SUM(category_lift_usd) FILTER (WHERE phase = 'After') AS after_category_lift_usd,
        SUM(category_lift_usd) FILTER (WHERE phase <> 'Before') AS net_category_lift_usd,
        MAX(other_display_count) FILTER (WHERE phase = 'During') AS other_displays_during,
        MAX(control_avg_other_display_count) FILTER (WHERE phase = 'During') AS control_avg_other_displays_during
    FROM promotion_weekly
    GROUP BY ALL
)
SELECT
    s.*,
    p.min_net_lift_usd,
    p.max_net_lift_usd,
    EXISTS (
        SELECT 1 FROM summary AS other
        WHERE other.event_id <> s.event_id AND other.store_id = s.store_id
            AND other.product_category = s.product_category AND ABS(other.event_week - s.event_week) <= 2
    ) AS overlaps_another_event,
    CASE
        WHEN s.net_category_lift_usd > 0.005 AND p.min_net_lift_usd > 0.005 THEN 'Positive across controls'
        WHEN s.net_category_lift_usd < -0.005 AND p.max_net_lift_usd < -0.005 THEN 'Negative across controls'
        ELSE 'Sensitive to controls'
    END AS net_lift_assessment
FROM summary AS s
JOIN sensitivity AS p USING (event_id);
