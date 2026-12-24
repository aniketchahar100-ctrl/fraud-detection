"""Quality checks: good files pass, each kind of damage is caught by the right check."""

import shutil
from datetime import date

import duckdb
import pandas as pd
import pytest

from payments_sim.generate import generate, save
from payments_sim.ingest import bank_file_for, load_raw

DAY = date(2026, 12, 3)


@pytest.fixture(scope="module")
def clean_data(tmp_path_factory, small_cfg):
    folder = tmp_path_factory.mktemp("clean")
    save(generate(small_cfg(days=3, per_day=1000)), folder)
    return folder


@pytest.fixture()
def data(clean_data, tmp_path):
    """A fresh copy of the clean data for each test, so damage never leaks between tests."""
    shutil.copytree(clean_data, tmp_path / "data")
    return tmp_path / "data"


def query(db, sql):
    con = duckdb.connect(str(db), read_only=True)
    result = con.execute(sql).fetchall()
    con.close()
    return result


def edit_bank_file(data, change):
    path = bank_file_for(DAY, data)
    df = pd.read_csv(path, dtype=str, keep_default_na=False)
    changed = change(df)                       # a change can edit df, or return a new one
    (df if changed is None else changed).to_csv(path, index=False)


def test_good_files_all_pass(data):
    """Including the planted recon mistakes: those are for reconciliation, not quality checks."""
    load_raw(data, data / "db.duckdb")
    assert query(data / "db.duckdb", "SELECT COUNT(*) FROM quarantine_log")[0][0] == 0


@pytest.mark.parametrize("column, bad_value, expected_check", [
    ("RRN",             "",                    "02_rrn_present"),
    ("NET_AMT",         "12,34.5x",            "03_amounts_readable"),
    ("TXN_DATETIME",    "2026/12/01",          "04_dates_readable"),
    ("GROSS_AMT",       "-5.00",               "05_amounts_have_right_sign"),
    ("TXN_TYPE",        "REVERSAL",            "10_known_txn_type"),
    ("NET_AMT",         "1.00",                "06_net_adds_up"),
    ("TXN_DATETIME",    "09-12-2026 10:00:00", "07_settled_after_payment"),
    ("MERCHANT_ID",     "M999",                "08_known_merchant"),
    ("SETTLEMENT_DATE", "04-12-2026",          "09_file_date_matches_name"),
])
def test_each_kind_of_damage_is_caught(data, column, bad_value, expected_check):
    def damage(df):
        df.loc[0, column] = bad_value              # break ONE cell in the first row
    edit_bank_file(data, damage)
    load_raw(data, data / "db.duckdb", day=DAY)
    rows = query(data / "db.duckdb", "SELECT failed_checks FROM quarantine_log")
    assert len(rows) == 1 and expected_check in rows[0][0]


def test_empty_file_is_caught(data):
    def remove_all_rows(df):
        return df.iloc[0:0]                    # keep the header, drop every row
    edit_bank_file(data, remove_all_rows)
    load_raw(data, data / "db.duckdb", day=DAY)
    assert "01_file_not_empty" in query(data / "db.duckdb", "SELECT failed_checks FROM quarantine_log")[0][0]


def test_rejected_file_is_not_loaded_and_a_fixed_file_is(data, clean_data):
    db = data / "db.duckdb"
    def blank_rrn(df):
        df.loc[0, "RRN"] = ""
    edit_bank_file(data, blank_rrn)
    load_raw(data, db, day=DAY)
    assert query(db, "SELECT COUNT(*) FROM raw_bank_settlement")[0][0] == 0     # nothing got in
    assert query(db, "SELECT COUNT(*) FROM load_log")[0][0] == 0                # not marked as done

    shutil.copy(bank_file_for(DAY, clean_data), bank_file_for(DAY, data))      # bank re-sends a good file
    load_raw(data, db, day=DAY)
    assert query(db, "SELECT COUNT(*) FROM raw_bank_settlement")[0][0] > 0      # now it loads
    assert query(db, "SELECT COUNT(*) FROM load_log")[0][0] == 1


def test_a_refund_with_a_positive_amount_is_caught(data):
    """A refund takes money BACK. A positive refund line would pay us twice."""
    def flip_a_refund(df):
        i = df.index[df["TXN_TYPE"] == "REFUND"][0]
        for col in ["GROSS_AMT", "NET_AMT"]:
            df.loc[i, col] = df.loc[i, col].lstrip("-")     # "-712.00" -> "712.00"
    edit_bank_file(data, flip_a_refund)
    load_raw(data, data / "db.duckdb", day=DAY)
    rows = query(data / "db.duckdb", "SELECT failed_checks FROM quarantine_log")
    assert len(rows) == 1 and "05_amounts_have_right_sign" in rows[0][0]
