"""Payments: who paid whom, how much, when, and did it work."""

import math
from datetime import datetime, timedelta
from itertools import accumulate

import pandas as pd

from .behaviour import add_location_errors, add_trips, retries
from .config import weighted_pick
from .seasonality import category_weight, day_volume_factor


def make_payments(cfg: dict, rng, customers: pd.DataFrame, merchants: pd.DataFrame) -> pd.DataFrame:
    customer_rows = customers.to_dict("records")
    merchant_rows = merchants.to_dict("records")
    # Running totals of the weights, worked out ONCE. Passing these as cum_weights
    # saves random.choices from re-adding every weight on every payment
    # (same results, about 25x faster at 10,000+ customers).
    cum_activity = list(accumulate(customers["activity"].tolist()))
    cum_hours = list(accumulate(cfg["hour_weights"]))
    start = datetime.combine(cfg["start_date"], datetime.min.time())
    window_end = start + timedelta(days=cfg["num_days"])
    second_device_use = cfg["behaviour"]["second_device_use"]

    rows = []
    for d in range(cfg["num_days"]):
        day = start + timedelta(days=d)
        n_payments = round(cfg["payments_per_day"] * day_volume_factor(day.date(), cfg))
        # In the festive season, electronics and fashion shops get picked more often
        cum_merchants = list(accumulate(
            category_weight(m["merchant_category"], day.date(), cfg) for m in merchant_rows))

        for _ in range(n_payments):
            customer = rng.choices(customer_rows, cum_weights=cum_activity)[0]   # heavy users picked more
            merchant = rng.choices(merchant_rows, cum_weights=cum_merchants)[0]
            method = customer["payment_method"]

            price = cfg["category_price"][merchant["merchant_category"]]
            amount_rupees = max(1, round(rng.lognormvariate(math.log(price["median"]), price["spread"])))

            if rng.random() < cfg["success_rate"][method]:
                status, failure_reason = "SUCCESS", None
            else:
                status = "FAILED"
                failure_reason = weighted_pick(rng, cfg["failure_reasons"][method])

            hour = rng.choices(range(24), cum_weights=cum_hours)[0]
            created_at = day + timedelta(hours=hour, minutes=rng.randint(0, 59), seconds=rng.randint(0, 59))

            device = customer["device_id"]                  # their usual phone...
            # pd.notna, not a plain `if`: pandas stores "no second device" as NaN, and NaN counts as True
            if pd.notna(customer["second_device_id"]) and rng.random() < second_device_use:
                device = customer["second_device_id"]       # ...or sometimes their laptop

            payment = {
                "created_at": created_at,
                "customer_id": customer["customer_id"],
                "merchant_id": merchant["merchant_id"],
                "payment_method": method,
                "amount_paise": amount_rupees * 100,    # money as whole paise, never decimals
                "status": status,
                "failure_reason": failure_reason,
                "device_id": device,
                "city": customer["home_city"],          # where the payment was made from (trips change it below)
            }
            rows.append(payment)
            rows += retries(cfg, rng, payment, window_end)   # failed? they often try again

    add_trips(cfg, rng, rows, customers)
    add_location_errors(cfg, rng, rows)
    return pd.DataFrame(rows)       # no IDs yet: fraud may still add or move payments


def assign_ids(df: pd.DataFrame) -> pd.DataFrame:
    """Sort by time, then hand out IDs in that order, like a real system."""
    df = df.sort_values("created_at", ignore_index=True)
    df.insert(0, "txn_id", [f"pay_{i:07d}" for i in range(len(df))])
    df.insert(1, "rrn", [make_rrn(ts, i) for i, ts in enumerate(df["created_at"])])
    return df


def make_rrn(ts: datetime, counter: int) -> str:
    """12-digit Retrieval Reference Number, shared by us AND the bank.

    Common format: Y DDD HH NNNNNN
      Y      last digit of the year      (2026 -> 6)
      DDD    day of the year             (1 Dec -> 335)
      HH     hour                        (19)
      NNNNNN running counter, so every RRN is unique
    Always a STRING: as a number, leading zeros would be lost.
    """
    return f"{ts.year % 10}{ts.timetuple().tm_yday:03d}{ts.hour:02d}{counter % 1_000_000:06d}"
