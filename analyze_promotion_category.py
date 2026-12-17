from pathlib import Path

import duckdb


PROJECT_DIR = Path(__file__).resolve().parent


def main():
    database = PROJECT_DIR / 'data' / 'retail.duckdb'
    if not database.is_file():
        raise SystemExit('Run setup_data.py and build_weekly_sales.py first.')

    sql = (PROJECT_DIR / 'sql' / '03_promotion_category_analysis.sql').read_text(encoding='utf-8')
    with duckdb.connect(str(database), read_only=True) as connection:
        connection.execute(sql)
        count, invalid = connection.execute('''
            WITH weekly_checks AS (
                SELECT
                    event_id, COUNT(*) AS weeks, COUNT(DISTINCT week) AS distinct_weeks,
                    COUNT(*) FILTER (WHERE phase = 'Before') AS before_weeks,
                    COUNT(*) FILTER (WHERE phase = 'During') AS during_weeks,
                    COUNT(*) FILTER (WHERE phase = 'After') AS after_weeks,
                    SUM(category_lift_usd) FILTER (WHERE phase = 'Before') AS before_gap
                FROM promotion_weekly
                GROUP BY event_id
            )
            SELECT COUNT(*), COUNT(*) FILTER (
                WHERE w.event_id IS NULL OR w.weeks <> 5 OR w.distinct_weeks <> 5
                    OR w.before_weeks <> 2 OR w.during_weeks <> 1 OR w.after_weeks <> 2
                    OR e.control_count < 3 OR ABS(w.before_gap) > 0.000001
                    OR ABS(e.during_category_lift_usd - e.during_sku_lift_usd - e.during_other_lift_usd) > 0.000001
                    OR ABS(e.after_category_lift_usd - e.after_sku_lift_usd - e.after_other_lift_usd) > 0.000001
                    OR ABS(e.net_category_lift_usd - e.during_category_lift_usd - e.after_category_lift_usd) > 0.000001
                    OR ISFINITE(e.net_category_lift_usd) IS NOT TRUE OR ISFINITE(e.min_net_lift_usd) IS NOT TRUE
                    OR ISFINITE(e.max_net_lift_usd) IS NOT TRUE
            )
            FROM promotion_events AS e
            LEFT JOIN weekly_checks AS w USING (event_id)
        ''').fetchone()
        if not count or invalid:
            raise RuntimeError(f'Promotion analysis validation failed for {invalid} of {count} events.')

        output_dir = PROJECT_DIR / 'data' / 'processed'
        output_dir.mkdir(parents=True, exist_ok=True)
        connection.execute('''
            COPY (SELECT * FROM promotion_events ORDER BY product_category, event_week, event_id) TO ? (HEADER)
        ''', [str(output_dir / 'promotion_events.csv')])
        connection.execute('''
            COPY (SELECT * FROM promotion_weekly ORDER BY event_id, week) TO ? (HEADER)
        ''', [str(output_dir / 'promotion_weekly.csv')])

        print(f'{count} promotions analyzed and verified.')
        print('Category | Net lift assessment | Events')
        for category, assessment, events in connection.execute('''
            SELECT product_category, net_lift_assessment, COUNT(*)
            FROM promotion_events
            GROUP BY ALL
            ORDER BY product_category, net_lift_assessment
        ''').fetchall():
            print(f'{category} | {assessment} | {events}')
        print(f'Exports: {output_dir}')


if __name__ == '__main__':
    main()
