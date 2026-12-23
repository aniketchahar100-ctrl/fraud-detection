"""Checks that the raw load copies every file faithfully."""

from datetime import date

import duckdb
import pytest

from payments_sim.config import load_config
from payments_sim.generate import generate, save
from payments_sim.ingest import load_raw


@pytest.fixture(scope="module")
def db(tmp_path_factory):
    """Generate a small dataset in a temporary folder and load it."""
    folder = tmp_path_factory.mktemp("data")
    cfg = load_config()
    cfg["num_days"], cfg["payments_per_day"] = 3, 1000
    tables = generate(cfg)
    save(tables, folder)
    counts = load_raw(folder, folder / "test.duckdb")
    con = duckdb.connect(str(folder / "test.duckdb"), read_only=True)
    yield {"tables": tables, "counts": counts, "con": con}
    con.close()


def test_row_counts_match_the_files(db):
    t, c = db["tables"], db["counts"]
    assert c["raw_customers"] == len(t["customers"])
    assert c["raw_merchants"] == len(t["merchants"])
    assert c["raw_payments"] == len(t["payments"])
    assert c["raw_bank_settlement"] == len(t["settlement"])


def test_ids_stay_text(db):
    types = dict(db["con"].execute(
        "SELECT column_name, data_type FROM information_schema.columns WHERE table_name = 'raw_payments'"
    ).fetchall())
    assert types["rrn"] == "VARCHAR"


def test_bank_file_kept_exactly_as_sent(db):
    row = db["con"].execute("SELECT SETTLEMENT_DATE, NET_AMT, filename FROM raw_bank_settlement LIMIT 1").fetchone()
    assert row[0][2] == "-"                        # still DD-MM-YYYY text
    assert "." in row[1]                           # still rupees with decimals
    assert "SETTLEMENT_" in row[2]                 # we know which file it came from


def test_answer_keys_are_not_loaded(db):
    tables = {r[0] for r in db["con"].execute("SHOW TABLES").fetchall()}
    assert not any("answer" in name or "label" in name or "break" in name for name in tables)


# ---------------------------------------------------------------- Step 2.2: daily batch
@pytest.fixture()
def fresh(tmp_path):
    """A small dataset on disk and an EMPTY database, for day-by-day loading."""
    cfg = load_config()
    cfg["num_days"], cfg["payments_per_day"] = 3, 1000
    tables = generate(cfg)
    save(tables, tmp_path)
    return {"data": tmp_path, "db": tmp_path / "daily.duckdb", "tables": tables}


def bank_rows(db_path):
    con = duckdb.connect(str(db_path), read_only=True)
    n = con.execute("SELECT COUNT(*) FROM raw_bank_settlement").fetchone()[0]
    con.close()
    return n


def test_loading_the_same_day_twice_does_not_double_count(fresh):
    day = date(2026, 12, 2)
    first = load_raw(fresh["data"], fresh["db"], day=day)
    second = load_raw(fresh["data"], fresh["db"], day=day)
    assert first["raw_bank_settlement"] > 0
    assert second["raw_bank_settlement"] == first["raw_bank_settlement"]   # nothing added
    assert second["load_log"] == 1


def test_a_day_without_a_file_is_not_an_error(fresh):
    counts = load_raw(fresh["data"], fresh["db"], day=date(2026, 12, 6))   # Sunday: no file
    assert counts["raw_bank_settlement"] == 0
    assert counts["load_log"] == 0


def test_day_by_day_equals_loading_everything(fresh):
    files = sorted((fresh["data"] / "bank").glob("SETTLEMENT_*.csv"))
    for f in files:                                                         # one "morning" at a time
        load_raw(fresh["data"], fresh["db"], day=date(int(f.stem[11:15]), int(f.stem[15:17]), int(f.stem[17:19])))
    assert bank_rows(fresh["db"]) == len(fresh["tables"]["settlement"])
    full = load_raw(fresh["data"], fresh["db"])                             # catch-up run: nothing new
    assert full["raw_bank_settlement"] == len(fresh["tables"]["settlement"])
    assert full["load_log"] == len(files)


# ---------------------------------------------------------------- Step 2.3: staging
def stg(db):
    return db["con"].execute("SELECT * FROM stg_bank_settlement").df()


def test_staging_has_proper_types(db):
    types = dict(db["con"].execute(
        "SELECT column_name, data_type FROM information_schema.columns WHERE table_name = 'stg_bank_settlement'"
    ).fetchall())
    assert types["settlement_date"] == "DATE"
    assert types["txn_datetime"] == "TIMESTAMP"
    for col in ["gross_paise", "mdr_paise", "gst_paise", "net_paise"]:
        assert types[col] == "BIGINT", col


def test_staging_money_is_exact_to_the_paisa(db):
    """Rupees text -> paise must give back EXACTLY what the generator wrote."""
    s = stg(db)
    original = db["tables"]["settlement"]
    for col in ["gross_paise", "mdr_paise", "gst_paise", "net_paise"]:
        assert s[col].sum() == original[col].sum(), col
    assert (s["net_paise"] == s["gross_paise"] - s["mdr_paise"] - s["gst_paise"]).all()


def test_staging_dates_match_the_original(db):
    s = stg(db).sort_values(["rrn", "settlement_date"]).reset_index(drop=True)
    o = db["tables"]["settlement"].sort_values(["rrn", "settlement_date"]).reset_index(drop=True)
    assert list(s["settlement_date"].dt.date) == list(o["settlement_date"])
    assert (s["txn_datetime"] == o["txn_datetime"]).all()
