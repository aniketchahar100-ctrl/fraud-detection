"""Checks for what happens after a payment: refunds and chargebacks."""

import pandas as pd
import pytest

from payments_sim.generate import generate
from payments_sim.lifecycle import window_end


@pytest.fixture(scope="module")
def t(small_cfg):
    cfg = small_cfg(days=30, per_day=300)                # a month: long enough for disputes
    return {**generate(cfg), "cfg": cfg}


def joined(t, name):
    """Refunds or chargebacks, with the original payment's columns next to them."""
    return t[name].merge(t["payments"], on="txn_id", suffixes=("", "_payment"))


def fraud_ids(t):
    k = t["fraud_answer_key"]
    return set(k.loc[k["label"] == "FRAUD", "txn_id"])


def test_there_are_refunds_and_chargebacks(t):
    assert len(t["refunds"]) > 0 and len(t["chargebacks"]) > 0
    assert t["refunds"]["is_partial"].any() and not t["refunds"]["is_partial"].all()


def test_only_successful_payments_are_refunded_or_disputed(t):
    assert (joined(t, "refunds")["status_payment"] == "SUCCESS").all()
    assert (joined(t, "chargebacks")["status"] == "SUCCESS").all()


def test_refund_never_exceeds_the_payment_and_comes_after_it(t):
    r = joined(t, "refunds")
    assert (r["amount_paise"] > 0).all()
    assert (r["amount_paise"] <= r["amount_paise_payment"]).all()
    assert (r.loc[~r["is_partial"], "amount_paise"] == r.loc[~r["is_partial"], "amount_paise_payment"]).all()
    assert (r["created_at"] > r["created_at_payment"]).all()


def test_chargebacks_use_the_original_rrn_for_the_full_amount(t):
    c = joined(t, "chargebacks")
    assert (c["rrn"] == c["rrn_payment"]).all()
    assert (c["amount_paise"] == c["amount_paise_payment"]).all()
    assert c["txn_id"].is_unique                          # a payment is disputed at most once


def test_nothing_happens_after_the_window_ends(t):
    end = pd.Timestamp(window_end(t["cfg"]))
    assert (t["refunds"]["created_at"] < end).all()
    assert (t["chargebacks"]["raised_at"] < end).all()


def test_fraud_is_disputed_not_refunded(t):
    fraud = fraud_ids(t)
    assert not set(t["refunds"]["txn_id"]) & fraud              # a fraudster asks for no refund
    disputed = set(t["chargebacks"]["txn_id"])
    assert disputed & fraud                                     # victims do dispute
    assert disputed - fraud                                     # and a few genuine payments too


def test_a_refunded_payment_is_never_also_charged_back(t):
    assert not set(t["refunds"]["txn_id"]) & set(t["chargebacks"]["txn_id"])
