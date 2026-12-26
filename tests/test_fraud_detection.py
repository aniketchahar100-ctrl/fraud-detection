"""Phase 5: fraud features, SQL rules and the ML model, end to end.

Uses the shared `built` warehouse (see conftest.py): data -> ingest -> dbt build.
"""

from datetime import date

import pandas as pd
import pytest
from sklearn.metrics import average_precision_score

from payments_sim.config import PipelineError
from payments_sim.evaluate import grade_alerts, top_k
from payments_sim.fraud_model import (
    FEATURES,
    labels_known_on,
    load_features,
    prepare,
    run,
    split_by_time,
    train,
)


def df(con, sql):
    return con.execute(sql).df()


def fraud_ids(tables):
    k = tables["fraud_answer_key"]
    return set(k.loc[k["label"] == "FRAUD", "txn_id"])


# ---------------------------------------------------------------- features
def test_one_feature_row_per_payment(built):
    f = df(built["con"], "SELECT txn_id FROM int_payment_features")
    assert len(f) == len(built["tables"]["payments"]) and f["txn_id"].is_unique


def test_velocity_counts_earlier_payments(built):
    """Every payment in a burst after the first sees the earlier ones in its last 10 minutes."""
    f = df(built["con"], "SELECT txn_id, payments_last_10min FROM int_payment_features")
    k = built["tables"]["fraud_answer_key"]
    bursts = f[f["txn_id"].isin(k.loc[k["pattern"] == "burst", "txn_id"])]
    assert bursts["payments_last_10min"].max() >= 5


@pytest.fixture(scope="module")
def truncated(tmp_path_factory, built, warehouse):
    """The SAME payments, but cut off after 10 days, as if the rest hadn't happened yet."""
    t = built["tables"]
    cutoff = pd.Timestamp(date(2026, 11, 5))
    payments = t["payments"][t["payments"]["created_at"] < cutoff]
    keep = set(payments["txn_id"])
    early = {**t,
             "payments": payments,
             "refunds": t["refunds"][t["refunds"]["txn_id"].isin(keep) & (t["refunds"]["created_at"] < cutoff)],
             "chargebacks": t["chargebacks"][t["chargebacks"]["txn_id"].isin(keep)
                                             & (t["chargebacks"]["raised_at"] < cutoff)]}
    con = warehouse(tmp_path_factory.mktemp("truncated"), early)
    yield con
    con.close()


def test_features_never_use_the_future(built, truncated):
    """THE point-in-time test: a payment's features must be identical whether or not
    later payments exist. If any differ, a feature is peeking at the future."""
    cols = "txn_id, amount_vs_typical, payments_last_10min, payments_last_24h, prior_payments, " \
           "is_new_device, city_changed, minutes_since_prev, implied_speed_kmh"
    early = df(truncated, f"SELECT {cols} FROM int_payment_features ORDER BY txn_id")
    full = df(built["con"], f"SELECT {cols} FROM int_payment_features ORDER BY txn_id")
    full = full[full["txn_id"].isin(early["txn_id"])].reset_index(drop=True)
    assert len(early) > 1000
    pd.testing.assert_frame_equal(early, full)


# ---------------------------------------------------------------- rules
def test_rules_flag_fraud_far_above_chance(built):
    t = built["tables"]
    alerts = set(df(built["con"], "SELECT txn_id FROM fraud_alerts")["txn_id"])
    fraud = fraud_ids(t)
    precision = len(alerts & fraud) / len(alerts)
    base_rate = len(fraud) / len(t["payments"])
    assert precision > 10 * base_rate                    # a flagged payment is 10x+ likelier to be fraud
    assert len(alerts & fraud) / len(fraud) > 0.4        # and they catch a good share of it


def test_velocity_rule_catches_bursts(built):
    a = df(built["con"], "SELECT txn_id FROM fraud_alerts WHERE rule_velocity")
    k = built["tables"]["fraud_answer_key"]
    burst = set(k.loc[k["pattern"] == "burst", "txn_id"])
    assert len(set(a["txn_id"]) & burst) / len(burst) > 0.5


# ---------------------------------------------------------------- model
def test_model_never_sees_the_answer_or_the_outcome():
    leaky = {"txn_id", "customer_id", "is_success", "status", "disputed_as_fraud", "fraud_disputed_on",
             "label", "pattern"}
    assert not leaky & set(FEATURES)


def test_time_split_trains_on_the_past_only(built):
    f = load_features(built["con"])
    is_test, first_test_day = split_by_time(f, test_days=7)
    assert (pd.to_datetime(f.loc[~is_test, "payment_date"]) < first_test_day).all()
    assert (pd.to_datetime(f.loc[is_test, "payment_date"]) >= first_test_day).all()
    assert is_test.any() and (~is_test).any()


def test_model_never_learns_from_disputes_raised_later(built):
    """Look-ahead bias in the LABELS: an old payment disputed only after the test period
    began must not be a fraud label in training. (An earlier version got this wrong.)"""
    trained_on, first_test_day = run(built["con"])
    raised = pd.to_datetime(trained_on["fraud_disputed_on"])
    learned = trained_on["disputed_as_fraud"]
    assert learned.any() and (raised[learned] < first_test_day).all()
    too_late = raised >= first_test_day
    assert too_late.any(), "the test data should contain late disputes, or this proves nothing"
    assert not learned[too_late].any()


def test_labels_known_on_a_day():
    f = pd.DataFrame({"fraud_disputed_on": pd.to_datetime(["2026-11-19", "2026-11-20", None])})
    assert labels_known_on(f, pd.Timestamp("2026-11-20")).tolist() == [True, False, False]


def test_model_refuses_to_train_without_enough_disputes(truncated):
    """10 days of data: disputes take weeks to arrive, so there's almost nothing to learn from."""
    with pytest.raises(PipelineError, match="disputed as fraud"):
        run(truncated)


def test_model_scores_every_payment(built):
    run(built["con"])
    s = df(built["con"], "SELECT * FROM ml_fraud_scores")
    assert len(s) == len(built["tables"]["payments"]) and s["txn_id"].is_unique
    assert s["fraud_score"].between(0, 1).all()
    assert s["is_test_period"].any()


def test_model_is_reproducible(built):
    f = load_features(built["con"])
    x, y = prepare(f), f["txn_id"].isin(fraud_ids(built["tables"]))
    a = train(x, y).predict_proba(x)[:, 1]
    b = train(x, y).predict_proba(load_features(built["con"]).pipe(prepare))[:, 1]
    assert (a == b).all()


def test_model_learns_the_fraud_patterns(built):
    """Given correct labels for the training weeks, the model must rank the test weeks'
    fraud far above chance. Average precision: 1.0 = every fraud ranked first,
    chance = the share of payments that are fraud (under 1%)."""
    f = load_features(built["con"])
    is_test, _ = split_by_time(f)
    y = f["txn_id"].isin(fraud_ids(built["tables"]))
    x = prepare(f)
    model = train(x[~is_test], y[~is_test])
    truth = y[is_test]
    assert truth.sum() >= 20                                  # enough fraud to measure
    ap = average_precision_score(truth, model.predict_proba(x[is_test])[:, 1])
    assert ap > 20 * truth.mean()


def test_grade_alerts_counts_correctly():
    """A tiny hand-made example where we know every answer."""
    key = pd.DataFrame({"txn_id": ["a", "b", "c"], "label": ["FRAUD", "FRAUD", "LOOKALIKE"],
                        "pattern": ["burst", "new_device", "phone_upgrade"]})
    payments = pd.DataFrame({"txn_id": ["a", "b", "c", "d"], "amount_paise": [100, 300, 50, 10]})
    g = grade_alerts(key, payments, pd.Series([True, False, True, True]))
    assert (g["alerts"], g["caught"], g["fraud"]) == (3, 1, 2)
    assert g["precision"] == 1 / 3 and g["recall"] == 0.5
    assert g["value_recall"] == 100 / 400                  # caught ₹1 of ₹4 stolen
    assert g["lookalikes_flagged"] == 1
    assert g["recall_by_pattern"] == {"burst": 1.0, "new_device": 0.0}


def test_top_k_picks_the_highest_scores():
    flagged = top_k(pd.Series([0.1, 0.9, 0.5, 0.9]), 2)
    assert flagged.tolist() == [False, True, False, True]
