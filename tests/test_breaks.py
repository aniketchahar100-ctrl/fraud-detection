"""Checks that the planted recon mistakes and their answer key agree exactly."""

import pytest

from payments_sim.config import load_config
from payments_sim.generate import generate


@pytest.fixture(scope="module")
def t():
    cfg = load_config()
    cfg["num_days"], cfg["payments_per_day"] = 3, 1000
    return generate(cfg)


def keys(t, kind):
    k = t["recon_answer_key"]
    return set(k.loc[k["break_type"] == kind, "rrn"])


def test_every_planted_type_is_present(t):
    found = set(t["recon_answer_key"]["break_type"])
    assert found == {"MISSING", "DUPLICATE", "AMOUNT_MISMATCH", "LATE", "STATUS_MISMATCH"}


def test_at_most_one_break_per_payment(t):
    assert t["recon_answer_key"]["rrn"].is_unique


def test_missing_and_extra_rows_are_fully_explained(t):
    p, bank = t["payments"], t["settlement"]
    ours = set(p.loc[p["status"] == "SUCCESS", "rrn"])
    theirs = set(bank["rrn"])
    assert ours - theirs == keys(t, "MISSING")            # we expected it, bank didn't pay
    assert theirs - ours == keys(t, "STATUS_MISMATCH")    # bank paid, we said FAILED


def test_duplicates_appear_exactly_twice(t):
    counts = t["settlement"]["rrn"].value_counts()
    assert set(counts[counts > 1].index) == keys(t, "DUPLICATE")
    assert (counts[counts > 1] == 2).all()


def test_late_and_wrong_amount_rows(t):
    k = t["recon_answer_key"]
    late = k[k["break_type"] == "LATE"]
    assert (late["bank_date"] > late["expected_date"]).all()
    wrong = k[k["break_type"] == "AMOUNT_MISMATCH"]
    assert (wrong["bank_net_paise"] < wrong["expected_net_paise"]).all()
