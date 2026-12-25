"""Checks that the raw load copies every file faithfully."""

from datetime import date

import duckdb
import pytest

from payments_sim.config import PipelineError
from payments_sim.generate import generate, save
from payments_sim.ingest import load_raw


@pytest.fixture(scope="module")
def db(tmp_path_factory, small_cfg):
    """Generate a small dataset in a temporary folder and load it."""
    folder = tmp_path_factory.mktemp("data")
    tables = generate(small_cfg(days=21, per_day=300))     # 3 weeks: long enough for chargebacks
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
    assert c["raw_refunds"] == len(t["refunds"])
    assert c["raw_chargebacks"] == len(t["chargebacks"])
    assert c["raw_bank_settlement"] == len(t["settlement"])


def test_ids_stay_text(db):
    types = dict(db["con"].execute(
        "SELECT column_name, data_type FROM information_schema.columns WHERE table_name = 'raw_payments'"
    ).fetchall())
    assert types["rrn"] == "VARCHAR"


def test_an_empty_chargebacks_file_still_loads_with_the_right_types(tmp_path, small_cfg):
    """A quiet first day has no disputes yet: the file is just a header row."""
    tables = generate(small_cfg(days=1, per_day=200))
    assert len(tables["chargebacks"]) == 0
    save(tables, tmp_path)
    counts = load_raw(tmp_path, tmp_path / "db.duckdb")
    assert counts["raw_chargebacks"] == 0
    con = duckdb.connect(str(tmp_path / "db.duckdb"), read_only=True)
    types = dict(con.execute(
        "SELECT column_name, data_type FROM information_schema.columns WHERE table_name = 'raw_chargebacks'"
    ).fetchall())
    con.close()
    assert types["raised_at"] == "TIMESTAMP" and types["amount_paise"] == "BIGINT"


def test_an_old_database_gives_a_clear_message(tmp_path, small_cfg):
    """A payments.duckdb made before TXN_TYPE existed must say how to fix it, not crash."""
    save(generate(small_cfg(days=1, per_day=200)), tmp_path)
    con = duckdb.connect(str(tmp_path / "old.duckdb"))
    con.execute("CREATE TABLE raw_bank_settlement (SETTLEMENT_DATE VARCHAR, RRN VARCHAR)")
    con.close()
    with pytest.raises(PipelineError, match="Delete it"):
        load_raw(tmp_path, tmp_path / "old.duckdb")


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
def fresh(tmp_path, small_cfg):
    """A small dataset on disk and an EMPTY database, for day-by-day loading."""
    tables = generate(small_cfg(days=3, per_day=1000))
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


def test_new_data_never_mixes_with_an_old_database(tmp_path, small_cfg):
    """Re-generating must not leave the old load_log behind (it would skip the new bank files)."""
    save(generate(small_cfg(days=3, per_day=300)), tmp_path)
    load_raw(tmp_path, tmp_path / "payments.duckdb")
    new = generate(small_cfg(days=3, per_day=500))          # different data, same file names
    save(new, tmp_path)
    counts = load_raw(tmp_path, tmp_path / "payments.duckdb")
    assert counts["raw_bank_settlement"] == len(new["settlement"])
