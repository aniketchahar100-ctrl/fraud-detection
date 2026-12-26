"""Fraud review budget: is it worth paying analysts to review more alerts?

A tiny hand-made example where every answer can be worked out on paper, then a check on the
real test warehouse that "today" on the curve is exactly the graded "rules + model" setup.
"""

import pandas as pd
import pytest

from payments_sim.config import load_config
from payments_sim.evaluate import alert_budget, fraud_report, review_cost_per_alert, review_order
from payments_sim.fraud_model import run as run_fraud_model


def test_review_order_puts_rule_alerts_first_then_the_riskiest():
    test = pd.DataFrame({"txn_id": list("abcde"), "amount_paise": [100_000, 20_000, 5_000, 1_000, 500]})
    order = review_order(test, rule_ids={"b", "d"}, scores=pd.Series([0.9, 0.2, 0.8, 0.1, 0.05]))
    assert order["txn_id"].tolist() == ["b", "d", "a", "c", "e"]


def test_alert_budget_on_paper():
    # in review order: b (fraud, ₹200), d (not), a (fraud, ₹1,000), c (not), e (not)
    test = pd.DataFrame({"txn_id": list("abcde"), "amount_paise": [100_000, 20_000, 5_000, 1_000, 500]})
    order = review_order(test, rule_ids={"b", "d"}, scores=pd.Series([0.9, 0.2, 0.8, 0.1, 0.05]))
    # ₹100 a review. After k reviews: stopped ₹200, 200, 1200, 1200, 1200 -> net ₹100, 0, 900, 800, 700
    b, curve = alert_budget(order, fraud_ids={"a", "b"}, days=1, cost_per_alert=100, current_alerts=2,
                            minutes_per_alert=30, hours_per_day=5, max_per_day=5, step=1)
    assert b["current"]["net_per_day"] == 0 and b["current"]["value_recall"] == pytest.approx(200 / 1200)
    assert b["best"]["alerts"] == 3 and b["best"]["net_per_day"] == 900
    assert b["best"]["value_recall"] == 1 and b["best"]["precision"] == pytest.approx(2 / 3)
    assert b["best"]["analysts"] == pytest.approx(3 * 30 / 60 / 5)          # 1.5 hours of reviewing / 5
    assert curve["net_per_day"].tolist() == [0, 100, 0, 900, 800, 700]
    # dearer reviews never make a bigger budget worth it
    best_by_cost = [s["alerts"] for s in b["sensitivity"]]
    assert best_by_cost == sorted(best_by_cost, reverse=True)


def test_review_cost_comes_from_the_config():
    cfg = load_config()
    r = cfg["fraud_review"]
    assert review_cost_per_alert(cfg) == pytest.approx(
        r["analyst_cost_per_year"] / r["analyst_hours_per_year"] / 60 * r["minutes_per_alert"])


def test_today_on_the_curve_is_the_graded_rules_plus_model_setup(built):
    run_fraud_model(built["con"])
    r = fraud_report(built["folder"], built["db"])
    today, both = r["budget"]["current"], r["both"]
    assert today["alerts"] == both["alerts"]
    assert today["value_recall"] == pytest.approx(both["value_recall"])
    assert today["precision"] == pytest.approx(both["precision"])
    assert r["budget"]["best"]["net_per_day"] >= today["net_per_day"]
