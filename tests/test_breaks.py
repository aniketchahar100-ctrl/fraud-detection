"""Checks that the planted recon mistakes and their answer key agree exactly."""

import pytest

from payments_sim.generate import generate


@pytest.fixture(scope="module")
def t(small_cfg):
    return generate(small_cfg(days=3, per_day=1000))


def keys(t, kind):
    k = t["recon_answer_key"]
    return set(k.loc[k["break_type"] == kind, "rrn"])


def sales(t):
    """Only the SALE lines: mistakes are planted there, never on refunds or chargebacks."""
    s = t["settlement"]
    return s[s["txn_type"] == "SALE"]


def test_every_planted_type_is_present(t):
    found = set(t["recon_answer_key"]["break_type"])
    assert found == {"MISSING", "DUPLICATE", "AMOUNT_MISMATCH", "LATE", "PARTIAL", "STATUS_MISMATCH"}


def test_at_most_one_break_per_payment(t):
    assert t["recon_answer_key"]["rrn"].is_unique


def test_missing_and_extra_rows_are_fully_explained(t):
    p = t["payments"]
    ours = set(p.loc[p["status"] == "SUCCESS", "rrn"])
    theirs = set(sales(t)["rrn"])
    assert ours - theirs == keys(t, "MISSING")            # we expected it, bank didn't pay
    assert theirs - ours == keys(t, "STATUS_MISMATCH")    # bank paid, we said FAILED


def test_repeated_rrns_are_duplicates_or_partials(t):
    counts = sales(t)["rrn"].value_counts()
    repeated = counts[counts > 1]
    assert set(repeated.index) == keys(t, "DUPLICATE") | keys(t, "PARTIAL")
    assert (repeated == 2).all()


def test_duplicates_pay_double_but_partials_add_up(t):
    """How recon tells them apart: same RRN twice, but do the two lines add up?"""
    paid = sales(t).groupby("rrn")["net_paise"].sum()
    k = t["recon_answer_key"].set_index("rrn")
    for rrn in keys(t, "DUPLICATE"):
        assert paid[rrn] == 2 * k.loc[rrn, "expected_net_paise"]
    for rrn in keys(t, "PARTIAL"):
        assert paid[rrn] == k.loc[rrn, "expected_net_paise"]          # exact, not a paisa lost


def test_partial_parts_arrive_on_two_different_days(t):
    s = sales(t)
    for rrn in keys(t, "PARTIAL"):
        dates = s.loc[s["rrn"] == rrn, "settlement_date"]
        assert dates.nunique() == 2


def test_late_and_wrong_amount_rows(t):
    k = t["recon_answer_key"]
    late = k[k["break_type"] == "LATE"]
    assert (late["bank_date"] > late["expected_date"]).all()
    wrong = k[k["break_type"] == "AMOUNT_MISMATCH"]
    assert (wrong["bank_net_paise"] < wrong["expected_net_paise"]).all()
    assert (wrong["bank_net_paise"] > 0).all()                        # extra fee never exceeds the sale


def test_refund_and_chargeback_lines_are_never_broken(t):
    """Every refund appears in the bank file exactly once, for exactly its amount."""
    s = t["settlement"]
    bank_refunds = s[s["txn_type"] == "REFUND"].set_index("rrn")["gross_paise"]
    ours = t["refunds"].set_index("rrn")["amount_paise"]
    assert bank_refunds.index.is_unique
    assert (bank_refunds.sort_index() == -ours.sort_index()).all()
