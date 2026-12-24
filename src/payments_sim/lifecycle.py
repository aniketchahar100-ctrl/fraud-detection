"""What happens AFTER a payment succeeds: refunds and chargebacks.

Refund vs chargeback (know this cold for interviews):
- REFUND: the MERCHANT gives money back, e.g. a returned order. It is a new
  transaction with its OWN RRN, linked to the original payment. It can be partial.
- CHARGEBACK: the CUSTOMER disputes the payment through their bank, weeks later,
  for the full amount. It refers to the ORIGINAL payment's RRN. Fraud is the
  classic reason, but some customers dispute genuine payments too ("friendly fraud").

Both only exist if they happened inside the simulated window: a dispute that
would arrive after the last day simply hasn't happened yet.
"""

import math
from datetime import datetime, timedelta

import pandas as pd

from .config import weighted_pick
from .payments import make_rrn

REFUND_COLUMNS = ["refund_id", "txn_id", "rrn", "created_at", "amount_paise", "is_partial", "status"]
CHARGEBACK_COLUMNS = ["chargeback_id", "txn_id", "rrn", "raised_at", "amount_paise", "reason"]
GENUINE_DISPUTE_REASONS = {"NOT_RECEIVED": 0.5, "NOT_AS_DESCRIBED": 0.3, "DUPLICATE_CHARGE": 0.2}


def window_end(cfg: dict) -> datetime:
    """The moment the simulated window ends (midnight after the last day)."""
    return datetime.combine(cfg["start_date"], datetime.min.time()) + timedelta(days=cfg["num_days"])


def make_refunds(cfg: dict, rng, payments: pd.DataFrame, merchants: pd.DataFrame,
                 fraud_txn_ids: set) -> pd.DataFrame:
    """Merchant refunds of successful, non-fraud payments. Fraud is disputed, not refunded."""
    r = cfg["refunds"]
    category = dict(zip(merchants["merchant_id"], merchants["merchant_category"]))
    end = window_end(cfg)
    counter = len(payments)                         # RRN counter continues after the payments'

    rows = []
    for p in payments.to_dict("records"):
        if p["status"] != "SUCCESS" or p["txn_id"] in fraud_txn_ids:
            continue
        if rng.random() >= r["rate"][category[p["merchant_id"]]]:
            continue                                # most payments are never refunded

        created_at = p["created_at"] + timedelta(days=rng.randint(0, r["max_delay_days"]),
                                                 seconds=rng.randint(600, 86_400))
        if created_at >= end:
            continue                                # would happen after the window: not yet

        is_partial = rng.random() < r["partial_share"]
        if is_partial:                              # 20-80% back, in whole rupees, at least ₹1
            rupees = max(1, round(p["amount_paise"] / 100 * rng.uniform(0.2, 0.8)))
            amount = min(rupees * 100, p["amount_paise"])
        else:
            amount = p["amount_paise"]
        rows.append({"txn_id": p["txn_id"], "created_at": created_at,
                     "amount_paise": amount, "is_partial": is_partial, "status": "SUCCESS"})

    df = pd.DataFrame(rows, columns=["txn_id", "created_at", "amount_paise", "is_partial", "status"])
    df = df.sort_values("created_at", ignore_index=True)
    df.insert(0, "refund_id", [f"rfnd_{i:07d}" for i in range(len(df))])
    # A refund is a NEW transaction, so it gets its OWN RRN
    df.insert(2, "rrn", [make_rrn(ts, counter + i) for i, ts in enumerate(df["created_at"])])
    return df[REFUND_COLUMNS]


def make_chargebacks(cfg: dict, rng, payments: pd.DataFrame, refunds: pd.DataFrame,
                     fraud_txn_ids: set) -> pd.DataFrame:
    """Customer disputes. Most fraud gets disputed; a few genuine payments do too."""
    c = cfg["chargebacks"]
    end = window_end(cfg)
    already_refunded = set(refunds["txn_id"])        # no dispute once the money came back

    rows = []
    for p in payments.to_dict("records"):
        if p["status"] != "SUCCESS" or p["txn_id"] in already_refunded:
            continue
        method = p["payment_method"]
        if p["txn_id"] in fraud_txn_ids:
            if rng.random() >= c["fraud_rate"][method]:
                continue                            # some fraud victims never dispute
            reason = "FRAUD"
        else:
            if rng.random() >= c["non_fraud_rate"][method]:
                continue
            # "friendly fraud": the customer claims fraud on a payment they really made
            reason = "FRAUD" if rng.random() < c["friendly_fraud_share"] else \
                weighted_pick(rng, GENUINE_DISPUTE_REASONS)

        delay_days = min(rng.lognormvariate(math.log(c["delay_median_days"]), c["delay_spread"]),
                         c["max_delay_days"])
        raised_at = (p["created_at"] + timedelta(days=delay_days)).replace(microsecond=0)   # whole seconds
        if raised_at >= end:
            continue                                # the dispute hasn't arrived yet
        rows.append({"txn_id": p["txn_id"], "rrn": p["rrn"],     # the ORIGINAL payment's RRN
                     "raised_at": raised_at, "amount_paise": p["amount_paise"], "reason": reason})

    df = pd.DataFrame(rows, columns=["txn_id", "rrn", "raised_at", "amount_paise", "reason"])
    df = df.sort_values("raised_at", ignore_index=True)
    df.insert(0, "chargeback_id", [f"cb_{i:07d}" for i in range(len(df))])
    return df[CHARGEBACK_COLUMNS]
