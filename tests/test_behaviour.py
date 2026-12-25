"""Checks for normal behaviour that looks a bit like fraud: retries, second devices, trips."""

from datetime import timedelta

import pandas as pd
import pytest

from payments_sim.generate import generate, save


@pytest.fixture(scope="module")
def t(small_cfg):
    cfg = small_cfg(days=14, per_day=500)
    return {**generate(cfg), "cfg": cfg}


def genuine(t) -> pd.DataFrame:
    """Payments of customers the simulator never touched with fraud or look-alikes."""
    touched = set(t["fraud_answer_key"]["customer_id"])
    return t["payments"][~t["payments"]["customer_id"].isin(touched)]


def test_failed_payments_are_often_retried(t):
    """A retry = same customer, shop and amount, a few seconds to minutes after a failure."""
    p = t["payments"].sort_values(["customer_id", "created_at"])
    prev = p.groupby("customer_id").shift(1)
    gap = (p["created_at"] - prev["created_at"]).dt.total_seconds()
    lo, hi = t["cfg"]["behaviour"]["retry_delay_seconds"]
    is_retry = ((prev["status"] == "FAILED") & (p["merchant_id"] == prev["merchant_id"])
                & (p["amount_paise"] == prev["amount_paise"]) & gap.between(lo, hi))
    failed = (p["status"] == "FAILED").sum()
    assert 0.3 < is_retry.sum() / failed < 0.8               # many, not all, failures get retried
    assert (prev.loc[is_retry, "device_id"] == p.loc[is_retry, "device_id"]).all()


def test_no_payment_after_the_window(t):
    end = pd.Timestamp(t["cfg"]["start_date"]) + timedelta(days=t["cfg"]["num_days"])
    assert (t["payments"]["created_at"] < end).all()


def test_some_customers_use_two_devices(t):
    g = genuine(t)
    devices = g.groupby("customer_id")["device_id"].nunique()
    share = (devices == 2).mean()
    assert 0.05 < share < 0.30                               # about 20% own a laptop too
    assert devices.max() <= 2                                # genuine people: phone + maybe laptop


def test_our_customer_records_only_know_the_registered_phone(t, tmp_path):
    save(t, tmp_path)
    saved = pd.read_csv(tmp_path / "customers.csv")
    assert "second_device_id" not in saved.columns
    assert saved["device_id"].notna().all()


def test_genuine_customers_never_teleport(t):
    """Travel takes hours. A genuine city change minutes after the last payment can only be
    a wrong location lookup, which is rare (location_error_rate)."""
    g = genuine(t).sort_values(["customer_id", "created_at"])
    prev = g.groupby("customer_id").shift(1)
    jump = (g["city"] != prev["city"]) & prev["city"].notna()
    fast = jump & ((g["created_at"] - prev["created_at"]) < timedelta(hours=t["cfg"]["behaviour"]["min_travel_hours"]))
    assert fast.sum() <= 4 * t["cfg"]["behaviour"]["location_error_rate"] * len(g)
    assert jump.sum() > 0                                    # but people DO travel


def test_some_genuine_payments_are_away_from_home(t):
    home = t["customers"].set_index("customer_id")["home_city"]
    g = genuine(t)
    away = (g["city"] != g["customer_id"].map(home)).mean()
    assert 0.005 < away < 0.10
