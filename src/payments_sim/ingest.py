"""Load the CSV files into DuckDB, exactly as they are (the RAW layer).

Two kinds of source, loaded two different ways:

1. OUR records (customers, merchants, payments): a full snapshot from our own
   system. Simply replaced on every run.

2. The BANK's files: one new file arrives every banking day. A real pipeline
   loads each file ONCE, the morning it arrives, and keeps a log so a re-run
   never loads the same file twice (that would double-count money).

After loading, the SQL files in sql/staging/ build clean views on top
of the raw tables (the bank's text formats translated into ours).

Every bank file is CHECKED before it is loaded (the SQL rules in
sql/checks/). A file that fails any check is rejected, written to
quarantine_log with the reasons, and loaded later only once a corrected
file arrives.

Run:
  make ingest                      -> our records + every bank file not loaded yet
  make ingest-day DAY=2026-12-02   -> our records + only that day's bank file

The answer keys (data/answer_key/) are deliberately NOT loaded.
"""

import argparse
from datetime import date
from pathlib import Path

import duckdb

SQL_DIR = Path(__file__).resolve().parents[2] / "sql"     # <project>/sql
STAGING_DIR = SQL_DIR / "staging"
CHECKS_DIR = SQL_DIR / "checks"

OUR_TABLES = {
    "raw_customers": "SELECT * FROM read_csv('{d}/customers.csv')",
    "raw_merchants": "SELECT * FROM read_csv('{d}/merchants.csv')",
    # rrn forced to text: as a number, any leading zeros would be lost
    "raw_payments": "SELECT * FROM read_csv('{d}/payments.csv', types = {{'rrn': 'VARCHAR'}})",
}

SETUP_SQL = """
-- Every bank column stays TEXT, exactly as the bank wrote it ("978.76", "02-12-2026").
CREATE TABLE IF NOT EXISTS raw_bank_settlement (
    SETTLEMENT_DATE VARCHAR, RRN VARCHAR, MERCHANT_ID VARCHAR, TXN_DATETIME VARCHAR,
    CHANNEL VARCHAR, GROSS_AMT VARCHAR, MDR_AMT VARCHAR, GST_AMT VARCHAR, NET_AMT VARCHAR,
    filename VARCHAR,          -- which file each row came from
    loaded_at TIMESTAMP        -- when our pipeline loaded it
);

-- One row per bank file ever loaded. The PRIMARY KEY makes a second entry impossible.
CREATE TABLE IF NOT EXISTS load_log (
    filename VARCHAR PRIMARY KEY,
    rows_loaded INTEGER,
    loaded_at TIMESTAMP
);

-- Bank files that FAILED the quality checks: not loaded, waiting for a human.
CREATE TABLE IF NOT EXISTS quarantine_log (
    filename VARCHAR,
    failed_checks VARCHAR,     -- e.g. "02_rrn_present (3 rows), 08_known_merchant (1 rows)"
    checked_at TIMESTAMP
);
"""


def load_our_records(con, data_dir) -> None:
    """Replace our own three tables with the latest snapshot."""
    for table, select_sql in OUR_TABLES.items():
        con.execute(f"CREATE OR REPLACE TABLE {table} AS " + select_sql.format(d=data_dir))


def run_checks(con) -> list[str]:
    """Run every check in sql/checks/ on the `incoming` table. Returns the ones that failed."""
    failed = []
    for check_file in sorted(CHECKS_DIR.glob("*.sql")):
        bad_rows = con.execute(check_file.read_text()).fetchone()[0]
        if bad_rows > 0:
            failed.append(f"{check_file.stem} ({bad_rows} rows)")
    return failed


def load_bank_file(con, path: Path) -> str:
    """Check ONE bank file, then load it, or reject it. Returns what happened."""
    if not path.exists():
        return "no file"                                   # Sunday or bank holiday: nothing sent

    already = con.execute("SELECT COUNT(*) FROM load_log WHERE filename = ?", [path.name]).fetchone()[0]
    if already:
        return "skipped (already loaded)"

    # 1. Read the file into a temporary waiting area ("incoming"), NOT the real table yet.
    try:
        con.execute(f"""CREATE OR REPLACE TEMP TABLE incoming AS
                        SELECT * FROM read_csv('{path}', all_varchar = true, filename = true)""")
        failed = run_checks(con)
    except duckdb.Error as e:                              # file so broken it can't even be read
        failed = [f"unreadable file: {str(e).splitlines()[0]}"]

    # 2. Any check failed -> reject: record why, load nothing.
    if failed:
        con.execute("INSERT INTO quarantine_log VALUES (?, ?, current_timestamp)",
                    [path.name, ", ".join(failed)])
        return "REJECTED: " + ", ".join(failed)

    # 3. All checks passed -> move it into the real table.
    # A TRANSACTION: both steps happen together, or neither does.
    # If the job crashes halfway, we never end up with rows loaded but not logged.
    con.execute("BEGIN TRANSACTION")
    con.execute("""INSERT INTO raw_bank_settlement BY NAME
                   SELECT *, current_timestamp AS loaded_at FROM incoming""")
    n = con.execute("SELECT COUNT(*) FROM incoming").fetchone()[0]
    con.execute("INSERT INTO load_log VALUES (?, ?, current_timestamp)", [path.name, n])
    con.execute("COMMIT")
    return f"loaded {n:,} rows (all checks passed)"


def build_staging(con) -> None:
    """Run every SQL file in sql/staging/: each one (re)creates a clean view."""
    for sql_file in sorted(STAGING_DIR.glob("*.sql")):
        con.execute(sql_file.read_text())


def bank_file_for(day: date, data_dir) -> Path:
    return Path(data_dir) / "bank" / f"SETTLEMENT_{day:%Y%m%d}.csv"


def load_raw(data_dir: str | Path = "data", db_path: str | Path = "data/payments.duckdb",
             day: date | None = None) -> dict[str, int]:
    """Our records + one day's bank file (if `day` is given) or every new bank file."""
    con = duckdb.connect(str(db_path))
    con.execute(SETUP_SQL)
    load_our_records(con, data_dir)

    if day is not None:
        files = [bank_file_for(day, data_dir)]
    else:
        files = sorted((Path(data_dir) / "bank").glob("SETTLEMENT_*.csv"))   # oldest first

    for path in files:
        print(f"  {path.name:<28} {load_bank_file(con, path)}")

    build_staging(con)

    tables = [*OUR_TABLES, "raw_bank_settlement", "load_log", "quarantine_log", "stg_bank_settlement"]
    counts = {t: con.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in tables}
    con.close()
    return counts


def main() -> None:
    parser = argparse.ArgumentParser(description="Load data into data/payments.duckdb")
    parser.add_argument("--day", type=date.fromisoformat, help="load only this day's bank file, e.g. 2026-12-02")
    args = parser.parse_args()

    print("bank files:")
    counts = load_raw(day=args.day)
    print("\ntables in data/payments.duckdb:")
    for table, n in counts.items():
        print(f"  {table:<22} {n:>6,} rows")


if __name__ == "__main__":
    main()
