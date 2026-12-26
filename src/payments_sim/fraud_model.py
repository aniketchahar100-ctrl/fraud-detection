"""Fraud model: learn which payments look like fraud, score every payment.   Run: make fraud-model

Rules (fraud_alerts) catch the patterns we already know about. A model can weigh
many signals at once: a slightly-new device AND a bigger amount AND late at night.

Where do the training labels come from? In real life nobody hands you an answer
key. You learn about fraud when a customer DISPUTES a payment (a chargeback with
reason FRAUD), weeks later, and only for some of it. So we train on exactly that:
noisy, late, incomplete labels. The answer key is used only to GRADE the result,
in evaluate.py, never here.

Time split: train on older payments, test on the most recent ones, like using a
model on next month's payments. The LABELS are cut off at the same moment: a dispute
raised after the test month begins is invisible to training, even when the payment
itself is old. Using it would be look-ahead bias: learning from news not yet received.
"""

from datetime import datetime, timezone

import duckdb
import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier

from .config import PipelineError

# Columns from int_payment_features the model may use. NOT is_success: in real time
# we score a payment BEFORE we know whether it succeeds.
NUMERIC = ["amount_paise", "amount_vs_typical", "payments_last_10min", "payments_last_24h",
           "prior_payments", "minutes_since_prev", "km_from_prev", "implied_speed_kmh", "payment_hour"]
FLAGS = ["is_new_device", "is_away_from_home", "city_changed", "is_night", "is_high_risk_category"]
CATEGORIES = ["merchant_category", "payment_method"]
FEATURES = NUMERIC + FLAGS + CATEGORIES

TEST_DAYS = 30
MIN_DISPUTES = 5          # fewer fraud disputes than this to learn from = don't even try


def load_features(con) -> pd.DataFrame:
    """Every payment's features, plus the day it was disputed as fraud (empty if it never was)."""
    return con.execute("""
        SELECT f.*, c.chargeback_date AS fraud_disputed_on
        FROM int_payment_features f
        LEFT JOIN stg_chargebacks c ON c.txn_id = f.txn_id AND c.is_fraud_claim
        ORDER BY f.txn_id   -- a fixed row order: DuckDB works in parallel, and a different order
                            -- each run would train a slightly different model
    """).df()


def labels_known_on(df: pd.DataFrame, day: pd.Timestamp) -> pd.Series:
    """What we knew by the start of `day`: True if a fraud dispute had ALREADY been raised.
    A recent fraud nobody has disputed yet counts as normal, exactly as it would in real life."""
    return pd.to_datetime(df["fraud_disputed_on"]) < day


def prepare(df: pd.DataFrame) -> pd.DataFrame:
    """The feature table in the shape the model wants: numbers, and categories marked as such."""
    x = df[FEATURES].copy()
    x[FLAGS] = x[FLAGS].astype("float")            # True/False -> 1.0/0.0 (missing stays NaN)
    x[NUMERIC] = x[NUMERIC].astype("float")
    for col in CATEGORIES:
        x[col] = x[col].astype("category")
    return x


def split_by_time(df: pd.DataFrame, test_days: int = TEST_DAYS) -> tuple[pd.Series, pd.Timestamp]:
    """True for the TEST period, False for the training period. The test period is the last
    `test_days` days, or the last third of the data if that is shorter (so short test
    datasets still keep two thirds for training)."""
    first_day, last_day = pd.Timestamp(df["payment_date"].min()), pd.Timestamp(df["payment_date"].max())
    test_days = max(1, min(test_days, ((last_day - first_day).days + 1) // 3))
    first_test_day = last_day - pd.Timedelta(days=test_days - 1)
    return pd.to_datetime(df["payment_date"]) >= first_test_day, first_test_day


def train(x: pd.DataFrame, y: pd.Series) -> HistGradientBoostingClassifier:
    """Gradient-boosted trees: many small decision trees, each fixing the last one's mistakes.
    Handles missing values (a first-time customer has no 'typical amount') by itself."""
    model = HistGradientBoostingClassifier(
        max_iter=300, learning_rate=0.05, max_leaf_nodes=31, l2_regularization=1.0,
        class_weight="balanced",            # fraud is under 1% of payments: weight it up
        categorical_features="from_dtype", random_state=0)
    return model.fit(x, y)


def save_scores(con, df: pd.DataFrame, scores: np.ndarray, is_test: pd.Series) -> None:
    out = pd.DataFrame({
        "txn_id": df["txn_id"],
        "fraud_score": scores,                  # 0 = looks normal, 1 = looks like fraud (not rounded:
                                                #   rounding creates ties, and ties make "top 1,000" random)
        "is_test_period": is_test.to_numpy(),   # scores on training payments are optimistic
        "trained_on": "fraud chargebacks",
        "scored_at": datetime.now(timezone.utc).replace(tzinfo=None),
    })
    con.register("scores", out)
    con.execute("CREATE OR REPLACE TABLE ml_fraud_scores AS SELECT * FROM scores")
    con.unregister("scores")


def run(con) -> tuple[pd.DataFrame, pd.Timestamp]:
    """Train on the older payments, using only disputes raised before the test period starts;
    score every payment, save the scores."""
    df = load_features(con)
    is_test, first_test_day = split_by_time(df)
    df["disputed_as_fraud"] = labels_known_on(df, first_test_day)
    x, y = prepare(df), df["disputed_as_fraud"]
    if y[~is_test].sum() < MIN_DISPUTES:
        raise PipelineError(f"only {int(y[~is_test].sum())} payments had been disputed as fraud "
                         f"by {first_test_day.date()}; need {MIN_DISPUTES}+ to learn from. Generate more days of data.")
    model = train(x[~is_test], y[~is_test])
    save_scores(con, df, model.predict_proba(x)[:, 1], is_test)
    return df[~is_test], first_test_day


def main(db_path="data/payments.duckdb") -> None:
    con = duckdb.connect(str(db_path))
    try:
        trained_on, first_test_day = run(con)
    except PipelineError as e:
        raise SystemExit(str(e))
    finally:
        con.close()
    y = trained_on["disputed_as_fraud"]

    print(f"trained on {len(trained_on):,} payments before {first_test_day.date()} "
          f"({int(y.sum()):,} disputed as fraud)")
    print("scored every payment -> table ml_fraud_scores")
    print("grade it against the answer key with: make evaluate")


if __name__ == "__main__":
    main()
