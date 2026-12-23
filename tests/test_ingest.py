"""Checks that the raw load copies every file faithfully."""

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
