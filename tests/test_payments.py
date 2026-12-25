"""Automatic checks. Run with: make test

Each test protects one promise about the data. If a future change breaks
a promise, the test fails and tells you before bad data goes anywhere.
"""

from datetime import date

import pytest

from payments_sim.config import load_config
from payments_sim.generate import generate
from payments_sim.seasonality import category_weight, day_volume_factor


@pytest.fixture(scope="module")
def tables(small_cfg):
    return generate(small_cfg(days=2, per_day=300))     # small & fast for tests


def test_same_seed_gives_same_data(small_cfg):
    cfg = small_cfg(days=1, per_day=100)
    a, b = generate(cfg), generate(cfg)
    assert a["payments"].equals(b["payments"])


def test_amounts_are_positive_whole_paise(tables):
    amounts = tables["payments"]["amount_paise"]
    assert (amounts > 0).all()
    assert amounts.dtype == "int64"


def test_txn_ids_unique_and_in_time_order(tables):
    p = tables["payments"]
    assert p["txn_id"].is_unique
    assert p["created_at"].is_monotonic_increasing


def test_every_payment_points_to_real_customer_and_merchant(tables):
    p = tables["payments"]
    assert p["customer_id"].isin(tables["customers"]["customer_id"]).all()
    assert p["merchant_id"].isin(tables["merchants"]["merchant_id"]).all()


def test_failure_reasons_match_payment_method(tables):
    p = tables["payments"]
    upi_reasons = set(p.loc[p["payment_method"] == "UPI", "failure_reason"].dropna())
    card_reasons = set(p.loc[p["payment_method"] == "CARD", "failure_reason"].dropna())
    assert "OTP not completed" not in upi_reasons
    assert "Wrong UPI PIN" not in card_reasons


def test_success_has_no_failure_reason(tables):
    p = tables["payments"]
    assert p.loc[p["status"] == "SUCCESS", "failure_reason"].isna().all()
    assert p.loc[p["status"] == "FAILED", "failure_reason"].notna().all()


# TODO(you): write test_weekend_busier_than_weekday
# Hint: use cfg["num_days"] = 7, count payments per day name, and
#       assert Saturday's count is bigger than Monday's.


# ---------------------------------------------------------------- calendar: salary days & festivals
def test_festivals_and_salary_days_raise_volume():
    cfg = load_config()
    ordinary = day_volume_factor(date(2026, 12, 16), cfg)           # a plain Wednesday
    assert day_volume_factor(date(2026, 12, 2), cfg) > ordinary     # Wednesday, but salary week
    dhanteras, week_later = date(2026, 11, 6), date(2026, 11, 13)    # both Fridays
    assert day_volume_factor(dhanteras, cfg) > 1.4 * day_volume_factor(week_later, cfg)
    assert day_volume_factor(date(2026, 10, 21), cfg) > ordinary    # a Wednesday in the festive sale season


def test_festive_season_boosts_electronics_and_fashion_only():
    cfg = load_config()
    assert category_weight("Electronics", date(2026, 10, 15), cfg) > 1
    assert category_weight("Groceries", date(2026, 10, 15), cfg) == 1
    assert category_weight("Electronics", date(2026, 12, 15), cfg) == 1     # season over


def test_generated_days_follow_the_calendar(small_cfg):
    """Dhanteras (6 Nov) must really get more payments than a week later (13 Nov, also a Friday)."""
    p = generate(small_cfg(days=8, per_day=400, start=date(2026, 11, 6)))["payments"]
    per_day = p.groupby(p["created_at"].dt.date).size()
    assert per_day[date(2026, 11, 6)] > 1.3 * per_day[date(2026, 11, 13)]


def test_every_payment_has_a_device_and_a_city(tables):
    p = tables["payments"]
    assert p["device_id"].notna().all() and p["city"].notna().all()
    assert p["device_id"].str.fullmatch(r"dev_[0-9a-f]{8}").all()
