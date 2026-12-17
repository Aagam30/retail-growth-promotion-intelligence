from pathlib import Path

import duckdb


PROJECT_DIR = Path(__file__).resolve().parent


def main():
    database = PROJECT_DIR / 'data' / 'retail.duckdb'
    if not database.is_file():
        raise SystemExit('Run setup_data.py to create the retail database first.')

    sql = (PROJECT_DIR / 'sql' / '01_weekly_sales.sql').read_text(encoding='utf-8')
    with duckdb.connect(str(database)) as connection:
        connection.begin()
        rows, lines, sales = connection.execute(sql).fetchone()
        connection.commit()

    print(f'Weekly rows: {rows:,}')
    print(f'Source transaction lines reconciled: {lines:,}')
    print(f'Sales reconciled: ${sales:,.2f}')


if __name__ == '__main__':
    main()
