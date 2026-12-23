"""Step 2.1: load the CSV files into a DuckDB database, exactly as they are.

Run with: make ingest   (or: uv run python -m payments_sim.ingest)

This is the RAW layer: a faithful copy of what arrived, nothing fixed or
cleaned. If something looks wrong later, we can always check what the
file really said. Cleaning happens in later steps, never here.

The answer keys (data/answer_key/) are deliberately NOT loaded: the
pipeline must never see them.
"""

from pathlib import Path

import duckdb

RAW_TABLES = {
    # table name          SQL that reads the file(s)
    "raw_customers": "SELECT * FROM read_csv('{d}/customers.csv')",
    "raw_merchants": "SELECT * FROM read_csv('{d}/merchants.csv')",
    # rrn forced to text: as a number, any leading zeros would be lost
    "raw_payments": "SELECT * FROM read_csv('{d}/payments.csv', types = {{'rrn': 'VARCHAR'}})",
    # ALL bank columns kept as text, exactly as the bank wrote them ("978.76", "02-12-2026"),
    # plus the name of the file each row came from
    "raw_bank_settlement": "SELECT * FROM read_csv('{d}/bank/*.csv', all_varchar = true, filename = true)",
}


def load_raw(data_dir: str | Path = "data", db_path: str | Path = "data/payments.duckdb") -> dict[str, int]:
    """Create (or replace) one raw table per source. Returns {table: row count}."""
    con = duckdb.connect(str(db_path))
    counts = {}
    for table, select_sql in RAW_TABLES.items():
        con.execute(f"CREATE OR REPLACE TABLE {table} AS " + select_sql.format(d=data_dir))
        counts[table] = con.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
    con.close()
    return counts


def main() -> None:
    counts = load_raw()
    print("loaded into data/payments.duckdb:")
    for table, n in counts.items():
        print(f"  {table:<22} {n:>6,} rows")


if __name__ == "__main__":
    main()
