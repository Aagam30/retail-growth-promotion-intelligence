from pathlib import Path

import duckdb


PROJECT_DIR = Path(__file__).resolve().parent


def main():
    database = PROJECT_DIR / 'data' / 'retail.duckdb'
    if not database.is_file():
        raise SystemExit('Run setup_data.py and build_weekly_sales.py first.')

    sql = (PROJECT_DIR / 'sql' / '02_first_promotion_baseline.sql').read_text(encoding='utf-8')
    with duckdb.connect(str(database), read_only=True) as connection:
        result = connection.execute(sql)
        summary = dict(zip((column[0] for column in result.description), result.fetchone(), strict=True))

        print('Store    Role         Week 31    Week 35    Week 36')
        for store, treated, week_31, week_35, week_36 in connection.execute('''
            SELECT store_id, treated, week_31_usd, week_35_usd, week_36_usd
            FROM matched_store_sales
            ORDER BY treated DESC, store_id
        ''').fetchall():
            role = 'Displayed' if treated else 'Comparable'
            print(f'{store:<8} {role:<11} ${week_31:>8.2f}  ${week_35:>8.2f}  ${week_36:>8.2f}')

    print(f"\nComparable stores: {summary['control_count']}")
    print(f"Control sales: ${summary['control_baseline_usd']:.2f} to ${summary['control_event_usd']:.2f}")
    print(f"Expected: ${summary['expected_usd']:.2f}")
    print(f"Actual: ${summary['actual_usd']:.2f}")
    print(f"Estimated lift: ${summary['estimated_lift_usd']:+.2f} ({summary['estimated_lift_pct']:+.1f}%)")
    print(
        'Expected sales after dropping one control at a time: '
        f"${summary['sensitivity_min_expected_usd']:.2f} to ${summary['sensitivity_max_expected_usd']:.2f}"
    )


if __name__ == '__main__':
    main()
