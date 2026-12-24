"""End-to-end: generate -> ingest -> dbt build, then check dbt's output against
what the generator KNOWS is true. This is the strongest test in the project:
if any step in between gets a single paisa wrong, it fails.
"""

import os
from datetime import date
from pathlib import Path

import duckdb
import pytest
from dbt.cli.main import dbtRunner

from payments_sim.evaluate import grade_recon
from payments_sim.generate import generate, save
from payments_sim.ingest import load_raw

DBT_DIR = Path(__file__).resolve().parents[1] / "dbt"


def build_warehouse(folder: Path, tables: dict, bank_days: list[date] | None = None):
    """Save the data, load it (all bank files, or only `bank_days`), run `dbt build`."""
    save(tables, folder)
    db = folder / "test.duckdb"
    if bank_days is None:
        load_raw(folder, db)
    for day in bank_days or []:
        load_raw(folder, db, day=day)                   # one morning at a time

    os.environ["PAYMENTS_DB"] = str(db)                 # point dbt at the TEST database
    result = dbtRunner().invoke([
        "build", "--quiet",
        "--project-dir", str(DBT_DIR), "--profiles-dir", str(DBT_DIR),
        "--target-path", str(folder / "target"), "--log-path", str(folder / "logs"),
    ])
    del os.environ["PAYMENTS_DB"]
    assert result.success, "dbt build failed: a model or a dbt test broke"
    return duckdb.connect(str(db))      # same settings as dbt's own open connection (else DuckDB refuses)


@pytest.fixture(scope="module")
def built(tmp_path_factory, small_cfg):
    # 3 weeks over Diwali: festival spikes, a bank holiday, refunds AND chargebacks all appear
    tables = generate(small_cfg(days=21, per_day=300, start=date(2026, 10, 26)))
    con = build_warehouse(tmp_path_factory.mktemp("e2e"), tables)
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


# ---------------------------------------------------------------- refunds & chargebacks
def test_bank_file_has_all_three_kinds_of_line(built):
    s = df(built, "SELECT txn_type, MIN(gross_paise) lo, MAX(gross_paise) hi FROM stg_bank_settlement GROUP BY 1")
    kinds = s.set_index("txn_type")
    assert set(kinds.index) == {"SALE", "REFUND", "CHARGEBACK"}
    assert kinds.loc["SALE", "lo"] > 0                           # money in
    assert kinds.loc["REFUND", "hi"] < 0                         # money taken back
    assert kinds.loc["CHARGEBACK", "hi"] < 0


def test_fact_refunds_and_chargebacks_match_the_generator(built):
    f = df(built, "SELECT * FROM fct_transactions")
    t = built["tables"]
    assert f["refunded_paise"].sum() == t["refunds"]["amount_paise"].sum()
    assert f["is_refunded"].sum() == t["refunds"]["txn_id"].nunique()
    assert set(f.loc[f["has_chargeback"], "txn_id"]) == set(t["chargebacks"]["txn_id"])


def test_kept_money_adds_up(built):
    """Sold - refunded - charged back = kept, to the paisa."""
    f = df(built, "SELECT * FROM fct_transactions")
    t = built["tables"]
    sold = f.loc[f["is_success"], "amount_paise"].sum()
    assert f["kept_paise"].sum() == sold - t["refunds"]["amount_paise"].sum() - t["chargebacks"]["amount_paise"].sum()


def test_daily_kpis_count_refunds_on_the_day_they_happened(built):
    k = df(built, "SELECT payment_date, refunds, chargebacks FROM daily_kpis")
    r = built["tables"]["refunds"]
    by_day = r.groupby(r["created_at"].dt.date).size()
    for day, n in by_day.items():
        assert k.loc[k["payment_date"].dt.date == day, "refunds"].item() == n
    assert k["chargebacks"].sum() == len(built["tables"]["chargebacks"])


def test_diwali_week_is_busier_than_the_week_after(built):
    k = df(built, "SELECT payment_date, total_payments FROM daily_kpis").set_index("payment_date")["total_payments"]
    diwali = k["2026-11-05":"2026-11-08"].mean()        # Dhanteras, Choti Diwali, Diwali
    after = k["2026-11-12":"2026-11-15"].mean()          # same weekdays, a week later
    assert diwali > 1.3 * after


# ---------------------------------------------------------------- Phase 4: reconciliation
def test_recon_finds_every_planted_break_and_nothing_else(built):
    key = built["tables"]["recon_answer_key"]
    breaks = df(built, "SELECT * FROM recon_breaks")
    g = grade_recon(key, breaks)
    assert g["planted"] > 0
    assert g["recall"] == 1.0, g["per_type"]                     # found all of them, with the right label
    assert g["precision"] == 1.0, g["false_alarm_rows"]          # and raised no false alarms
    assert g["right_money"] == g["planted"]                      # with the right rupee amount


def test_recon_dates_agree_with_the_answer_key(built):
    key = built["tables"]["recon_answer_key"].set_index("rrn")
    r = df(built, "SELECT * FROM recon_breaks WHERE txn_type = 'SALE'").set_index("rrn")
    timed = key[key["break_type"].isin(["LATE", "PARTIAL", "MISSING", "AMOUNT_MISMATCH", "DUPLICATE"])]
    assert (r.loc[timed.index, "expected_settlement_date"].dt.date == timed["expected_date"]).all()
    late = key[key["break_type"].isin(["LATE", "PARTIAL"])]
    assert (r.loc[late.index, "last_settlement_date"].dt.date == late["bank_date"]).all()
    assert r.loc[late.index, "banking_days_late"].between(1, 3).all()


def test_refunds_and_chargebacks_all_reconcile(built):
    r = df(built, "SELECT txn_type, recon_status FROM recon_results WHERE txn_type <> 'SALE'")
    assert len(r) == len(built["tables"]["refunds"]) + len(built["tables"]["chargebacks"])
    assert (r["recon_status"] == "MATCHED").all()


def test_break_money_signs_make_sense(built):
    b = df(built, "SELECT recon_status, money_direction, break_value_paise FROM recon_breaks")
    direction = b.groupby("recon_status")["money_direction"].unique().map(set)
    assert direction["MISSING"] == {"SHORT_PAID"}
    assert direction["DUPLICATE"] == {"OVER_PAID"}
    assert direction["STATUS_MISMATCH"] == {"OVER_PAID"}
    assert direction["LATE"] == {"TIMING_ONLY"}
    assert (b["break_value_paise"] > 0).all()


@pytest.fixture(scope="module")
def half_loaded(tmp_path_factory, small_cfg):
    """A week of payments, but only the FIRST TWO bank files have arrived so far."""
    tables = generate(small_cfg(days=7, per_day=300))
    days = sorted(tables["settlement"]["settlement_date"].unique())[:2]
    con = build_warehouse(tmp_path_factory.mktemp("half"), tables, bank_days=days)
    yield {"con": con, "as_of": days[-1]}
    con.close()


def test_not_due_yet_is_pending_not_missing(half_loaded):
    """Before a payment's settlement day, its absence is normal: PENDING, never a break."""
    r = df(half_loaded, "SELECT * FROM recon_results")
    as_of = half_loaded["as_of"]
    assert (r["as_of_date"].dt.date == as_of).all()
    pending = r[r["recon_status"] == "PENDING"]
    assert len(pending) > 0
    assert (pending["expected_settlement_date"].dt.date > as_of).all()
    missing = r[r["recon_status"] == "MISSING"]
    assert (missing["expected_settlement_date"].dt.date <= as_of).all()
