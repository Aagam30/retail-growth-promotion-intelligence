from pathlib import Path

import duckdb
import pyreadr


PROJECT_DIR = Path(__file__).resolve().parent
RAW_DIR = PROJECT_DIR / 'data' / 'raw'
DATABASE = PROJECT_DIR / 'data' / 'retail.duckdb'
SOURCES = {
    'products': 'products.rda',
    'transactions': 'transactions.rds',
    'promotions': 'promotions.rds',
}
ROWS_PER_BATCH = 2_000_000


def load_table(connection, table_name, path):
    object_name = table_name if path.suffix == '.rda' else None
    offset = 0
    while True:
        frame = pyreadr.read_r(path, row_offset=offset, row_limit=ROWS_PER_BATCH)[object_name]
        connection.register('source_rows', frame)
        try:
            if offset == 0:
                connection.execute(f'CREATE OR REPLACE TABLE {table_name} AS SELECT * FROM source_rows')
            else:
                connection.execute(f'INSERT INTO {table_name} SELECT * FROM source_rows')
        finally:
            connection.unregister('source_rows')
        if len(frame) < ROWS_PER_BATCH:
            break
        offset += len(frame)
        print(f'  {offset:,} rows loaded from {path.name}', flush=True)
        del frame


def main():
    missing_files = [filename for filename in SOURCES.values() if not (RAW_DIR / filename).is_file()]
    if missing_files:
        raise SystemExit(f'Missing files in {RAW_DIR}: {", ".join(missing_files)}')

    with duckdb.connect(str(DATABASE)) as connection:
        connection.begin()
        for table_name, filename in SOURCES.items():
            print(f'Loading {filename}...', flush=True)
            load_table(connection, table_name, RAW_DIR / filename)
        connection.commit()

        for table_name in SOURCES:
            (count,) = connection.execute(f'SELECT COUNT(*) FROM {table_name}').fetchone()
            print(f'{table_name}: {count:,} rows')
    print(f'Database ready: {DATABASE}')


if __name__ == '__main__':
    main()
