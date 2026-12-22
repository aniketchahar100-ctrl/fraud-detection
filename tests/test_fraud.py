"""Checks that planted fraud looks the way we claim, and never leaks into the data."""

from datetime import timedelta

import pytest

from payments_sim.config import load_config
from payments_sim.generate import generate


@pytest.fixture(scope="module")
def t():
    cfg = load_config()                  # full week: fraud needs enough data to hide in
    return generate(cfg)


def labelled(t, pattern):
    """Payments rows for one pattern, joined with the answer key."""
    key = t["fraud_answer_key"]
    ids = key.loc[key["pattern"] == pattern, "txn_id"]
    return t["payments"][t["payments"]["txn_id"].isin(ids)]


def test_answer_key_never_leaks_into_payments(t):
    assert "label" not in t["payments"].columns
    assert "pattern" not in t["payments"].columns


def test_every_label_points_to_a_real_payment(t):
    assert t["fraud_answer_key"]["txn_id"].isin(t["payments"]["txn_id"]).all()


def test_all_patterns_present(t):
    found = set(t["fraud_answer_key"]["pattern"])
    assert found == {"burst", "unusual_amount", "new_device", "impossible_travel",
                     "phone_upgrade", "real_trip", "big_purchase"}


def test_bursts_happen_within_10_minutes(t):
    for _, burst in labelled(t, "burst").groupby("customer_id"):
        assert len(burst) >= 6
        assert burst["created_at"].max() - burst["created_at"].min() <= timedelta(minutes=10)


def test_new_device_is_not_the_customers_usual_phone(t):
    usual = dict(zip(t["customers"]["customer_id"], t["customers"]["device_id"]))
    for _, r in labelled(t, "new_device").iterrows():
        assert r["device_id"] != usual[r["customer_id"]]


def test_impossible_travel_is_a_different_city_within_an_hour(t):
    p = t["payments"].sort_values("created_at")
    for _, r in labelled(t, "impossible_travel").iterrows():
        mine = p[p["customer_id"] == r["customer_id"]]
        before = mine[mine["created_at"] < r["created_at"]].iloc[-1]
        assert before["city"] != r["city"]
        assert r["created_at"] - before["created_at"] <= timedelta(minutes=60)


def test_phone_upgrade_persists(t):
    """The difference from fraud: a real new phone keeps being used."""
    p = t["payments"]
    for _, first in labelled(t, "phone_upgrade").iterrows():
        mine = p[p["customer_id"] == first["customer_id"]]
        after = mine[mine["created_at"] >= first["created_at"]]
        assert (after["device_id"] == first["device_id"]).all()
