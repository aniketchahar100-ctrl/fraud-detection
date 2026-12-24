"""End-to-end: generate -> ingest -> dbt build, then check dbt's output against
what the generator KNOWS is true. This is the strongest test in the project:
if any step in between gets a single paisa wrong, it fails.
"""

import os
from pathlib import Path

import duckdb
import pytest
from dbt.cli.main import dbtRunner

from payments_sim.config import load_config
from payments_sim.generate import generate, save
from payments_sim.ingest import load_raw

DBT_DIR = Path(__file__).resolve().parents[1] / "dbt"


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    folder = tmp_path_factory.mktemp("e2e")
    cfg = load_config()
    cfg["num_days"], cfg["payments_per_day"] = 3, 1000
    tables = generate(cfg)
    save(tables, folder)
    db = folder / "test.duckdb"
    load_raw(folder, db)

    os.environ["PAYMENTS_DB"] = str(db)                 # point dbt at the TEST database
    result = dbtRunner().invoke([
        "build", "--quiet",
        "--project-dir", str(DBT_DIR), "--profiles-dir", str(DBT_DIR),
        "--target-path", str(folder / "target"), "--log-path", str(folder / "logs"),
    ])
    del os.environ["PAYMENTS_DB"]
    assert result.success, "dbt build failed: a model or a dbt test broke"

    con = duckdb.connect(str(db))      # same settings as dbt's own open connection (else DuckDB refuses)
    yield {"con": con, "tables": tables}
    con.close()


def df(built, sql):
    return built["con"].execute(sql).df()


def test_bank_staging_has_proper_types(built):
    types = dict(built["con"].execute(
        "SELECT column_name, data_type FROM information_schema.columns WHERE table_name = 'stg_bank_settlement'"
    ).fetchall())
    assert types["settlement_date"] == "DATE"
    assert types["txn_datetime"] == "TIMESTAMP"
    for col in ["gross_paise", "mdr_paise", "gst_paise", "net_paise"]:
        assert types[col] == "BIGINT", col


def test_bank_staging_is_exact_to_the_paisa(built):
    s = df(built, "SELECT * FROM stg_bank_settlement")
    truth = built["tables"]["settlement"]
    for col in ["gross_paise", "mdr_paise", "gst_paise", "net_paise"]:
        assert s[col].sum() == truth[col].sum(), col


def test_bank_staging_dates_match(built):
    s = df(built, "SELECT * FROM stg_bank_settlement").sort_values(["rrn", "settlement_date"]).reset_index(drop=True)
    t = built["tables"]["settlement"].sort_values(["rrn", "settlement_date"]).reset_index(drop=True)
    assert list(s["settlement_date"].dt.date) == list(t["settlement_date"])
    assert (s["txn_datetime"] == t["txn_datetime"]).all()


def test_stg_payments_extra_columns(built):
    p = df(built, "SELECT * FROM stg_payments")
    assert len(p) == len(built["tables"]["payments"])
    assert (p["is_success"] == (p["status"] == "SUCCESS")).all()
    rupee_type = built["con"].execute(
        "SELECT data_type FROM information_schema.columns "
        "WHERE table_name = 'stg_payments' AND column_name = 'amount_rupees'"
    ).fetchone()[0]
    assert rupee_type.startswith("DECIMAL"), rupee_type                # never a float for money
    assert (p["amount_rupees"] * 100 == p["amount_paise"]).all()        # exact decimal: no rounding needed


# ---------------------------------------------------------------- Step 3.3: marts
def test_fact_has_every_payment_once(built):
    f = df(built, "SELECT txn_id FROM fct_transactions")
    assert len(f) == len(built["tables"]["payments"])
    assert f["txn_id"].is_unique


def test_daily_kpis_match_the_generator(built):
    k = df(built, "SELECT * FROM daily_kpis")
    p = built["tables"]["payments"]
    assert k["total_payments"].sum() == len(p)
    assert k["successful_payments"].sum() == (p["status"] == "SUCCESS").sum()
    assert len(k) == p["created_at"].dt.date.nunique()


def test_dims_cover_every_customer_and_merchant(built):
    assert len(df(built, "SELECT * FROM dim_customer")) == len(built["tables"]["customers"])
    assert len(df(built, "SELECT * FROM dim_merchant")) == len(built["tables"]["merchants"])


def test_unusual_device_flag_catches_planted_new_devices(built):
    """The fact table's flag must be TRUE for every payment we planted from a new phone."""
    key = built["tables"]["fraud_answer_key"]
    planted = set(key.loc[key["pattern"] == "new_device", "txn_id"])
    flagged = set(df(built, "SELECT txn_id FROM fct_transactions WHERE is_unusual_device")["txn_id"])
    assert planted and planted <= flagged       # <= means "is contained in"
