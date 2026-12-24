"""Checks for the bank settlement file."""

from datetime import date

import pandas as pd
import pytest

from payments_sim.config import load_config
from payments_sim.generate import generate
from payments_sim.settlement import add_banking_days, bank_fee_paise, is_banking_day, make_settlement


@pytest.fixture(scope="module")
def cfg():
    return load_config()


@pytest.fixture(scope="module")
def tables(small_cfg):
    return generate(small_cfg(days=14, per_day=300))      # 2 weeks: some refunds and chargebacks


def test_correct_bank_file_has_only_successful_payments(cfg, tables):
    p, r, c = tables["payments"], tables["refunds"], tables["chargebacks"]
    correct = make_settlement(cfg, p, r, c)               # before mistakes are planted
    ok_rrns = set(p.loc[p["status"] == "SUCCESS", "rrn"])
    assert set(correct.loc[correct["txn_type"] == "SALE", "rrn"]) == ok_rrns
    assert set(correct.loc[correct["txn_type"] == "REFUND", "rrn"]) == set(r["rrn"])
    assert set(correct.loc[correct["txn_type"] == "CHARGEBACK", "rrn"]) == set(c["rrn"])


def test_money_back_lines_are_negative_with_no_fee(tables):
    s = tables["settlement"]
    back = s[s["txn_type"].isin(["REFUND", "CHARGEBACK"])]
    assert len(back) > 0
    assert (back["gross_paise"] < 0).all()
    assert (back["mdr_paise"] == 0).all() and (back["gst_paise"] == 0).all()   # the fee is not returned


def test_rrns_are_unique_12_digit_strings(tables):
    rrn = pd.concat([tables["payments"]["rrn"], tables["refunds"]["rrn"]])   # a refund gets its own RRN
    assert rrn.is_unique
    assert rrn.str.fullmatch(r"\d{12}").all()


def test_net_is_gross_minus_fees(tables):
    s = tables["settlement"]
    assert (s["net_paise"] == s["gross_paise"] - s["mdr_paise"] - s["gst_paise"]).all()


def test_settled_after_payment_and_only_on_banking_days(cfg, tables):
    s = tables["settlement"]
    assert (s["settlement_date"] > s["txn_datetime"].dt.date).all()
    assert all(is_banking_day(d, cfg) for d in s["settlement_date"])


def test_upi_mdr_is_off_by_default(cfg):
    """NPCI postponed the UPI MDR, so with the default settings UPI carries no fee."""
    assert cfg["fees"]["upi_mdr_live"] is False
    assert bank_fee_paise(50_000 * 100, "UPI", cfg) == (0, 0)


@pytest.mark.parametrize("amount_rupees, method, expected_mdr_rupees", [
    (2000, "UPI", 0),          # up to ₹2,000: free
    (3000, "UPI", 12),         # 0.4% of 3,000
    (100000, "UPI", 300),      # 0.4% would be 400 -> capped at 300
    (1000, "CARD", 18),        # 1.8% of 1,000
])
def test_fee_rules_when_upi_mdr_is_live(cfg, amount_rupees, method, expected_mdr_rupees):
    live = {**cfg, "fees": {**cfg["fees"], "upi_mdr_live": True}}     # switch it on, just for this test
    mdr, gst = bank_fee_paise(amount_rupees * 100, method, live)
    assert mdr == expected_mdr_rupees * 100
    assert gst == round(mdr * 0.18)


def test_banking_calendar(cfg):
    assert add_banking_days(date(2026, 12, 4), 1, cfg) == date(2026, 12, 5)    # Fri -> Sat (1st Sat, open)
    assert add_banking_days(date(2026, 12, 11), 1, cfg) == date(2026, 12, 14)  # Fri -> Mon (2nd Sat + Sun closed)
    assert add_banking_days(date(2026, 12, 24), 1, cfg) == date(2026, 12, 28)  # Christmas, 4th Sat, Sun -> Mon
    assert add_banking_days(date(2026, 11, 9), 1, cfg) == date(2026, 11, 11)   # 10 Nov: Diwali (Balipratipada) holiday
